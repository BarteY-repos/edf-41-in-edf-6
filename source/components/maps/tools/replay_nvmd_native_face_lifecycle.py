"""Replay stock EDF6 C-face access and native MAPB destruction in memory."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys

import unicorn as ux
from unicorn import x86_const as x


EXPECTED_DLL = '0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916'
BASE = 0x180000000
STACK = 0x62000000
RETURN = 0x63000000
DATA = 0x64000000


class NativeFaceFilter:
    def __init__(self, dll, nvmd):
        if sha256(dll).hexdigest() != EXPECTED_DLL:
            raise ValueError('This analysis is pinned to the audited native build')
        self.vm = vm = ux.Uc(ux.UC_ARCH_X86, ux.UC_MODE_64)
        pe, = struct.unpack_from('<I', dll, 0x3c)
        count, = struct.unpack_from('<H', dll, pe + 6)
        opt, = struct.unpack_from('<H', dll, pe + 20)
        image_size, = struct.unpack_from('<I', dll, pe + 24 + 56)
        vm.mem_map(BASE, (image_size + 4095) & ~4095)
        for i in range(count):
            _, _, rva, size, offset = struct.unpack_from('<8s4I', dll, pe + 24 + opt + i * 40)
            if size:
                vm.mem_write(BASE + rva, dll[offset:offset + size])
        vm.mem_map(RETURN, 4096)
        vm.mem_map(STACK, 65536)
        vm.mem_map(DATA, 2 * 1024 * 1024)
        self.world = DATA
        self.query = DATA + 0x3000
        self.handle = DATA + 0x4000
        self.arguments = DATA + 0x5000
        self.agent = DATA + 0x6000
        self.c_ref = DATA + 0x7000
        self.mask = DATA + 0x8000
        self.nvmd = DATA + 0x18000
        self.mesh = DATA + 0x80000
        self.mesh_faces = self.mesh + 0x200
        self.edge = self.mesh + 0x300
        self.edge_query = self.mesh + 0x400
        self.mesh_instance = self.mesh + 0x500
        self.tile_array = self.mesh + 0x600
        self.mesh_context = self.mesh + 0x700
        self.header = struct.unpack_from('<11I', nvmd)
        _, version, self.a_count, _, self.a_at, self.b_count, self.b_at, self.c_count, self.c_at, _, _ = self.header
        if version != 0x130 or max(self.a_count, self.b_count) >= 65535:
            raise ValueError('Unexpected stock NVMD layout')
        vm.mem_write(self.nvmd, nvmd)
        self.write(self.world + 0x28, '<Q', self.nvmd)
        self.write(self.world + 0x38, '<Q', self.mask)
        self.write(self.world + 0x48, '<Q', self.b_count)
        self.write(self.world + 0x88, '<Q', self.agent)
        self.write(self.handle + 4, '<I', 1)
        self.write(self.arguments + 8, '<QQ', self.handle, self.query)
        self.write(self.query + 0x70, '<QQ', self.c_ref, self.c_ref + 4)
        # A two-face view of an actual pair of neighbouring stock polygons.
        self.write(self.arguments, '<Q', self.mesh_context)
        self.write(self.mesh_context + 0x38, '<QI', self.tile_array, 1)
        self.write(self.tile_array, '<Q', self.mesh_instance)
        self.write(self.mesh_instance + 0x20, '<Q', self.mesh)
        self.write(self.mesh + 0x20, '<I', 2)
        self.write(self.mesh + 0x30, '<I', 1)
        self.write(self.mesh + 0x50, '<I', 1)
        self.write(self.mesh + 0xc0, '<Q', self.edge)
        self.write(self.mesh + 0x120, '<Q', self.mesh_faces)
        self.write(self.edge + 0xc, '<I', 1)
        self.activate_every_owner()

    def write(self, at, fmt, *values):
        self.vm.mem_write(at, struct.pack(fmt, *values))

    def activate_every_owner(self):
        self.vm.mem_write(self.mask, b'\x01' * self.b_count)

    def call(self, rva, *args):
        vm = self.vm
        sp = STACK + 0xf000 - 8
        self.write(sp, '<Q', RETURN)
        vm.reg_write(x.UC_X86_REG_RSP, sp)
        vm.reg_write(x.UC_X86_REG_RAX, 0)
        for reg, value in zip((x.UC_X86_REG_RCX, x.UC_X86_REG_RDX, x.UC_X86_REG_R8, x.UC_X86_REG_R9), args):
            vm.reg_write(reg, value)
        vm.emu_start(BASE + rva, RETURN, count=4000)
        if vm.reg_read(x.UC_X86_REG_RIP) != RETURN:
            raise RuntimeError(f'Native EDF.dll call at {rva:#x} did not return')
        return vm.reg_read(x.UC_X86_REG_RAX) & 0xff

    def check_face(self, c, threshold):
        self.write(self.c_ref, '<I', c)
        self.write(self.agent + 0x104, '<f', threshold)
        allowed = self.call(0xF3E60, self.world, self.arguments)
        if allowed not in (0, 1):
            raise RuntimeError('Native filter did not return a boolean')
        return bool(allowed)

    def collapse(self, owner, b):
        self.call(0xF39A0, self.world, owner, 1)
        if self.vm.mem_read(self.mask + b, 1) != bytearray(1):
            raise RuntimeError(f'Native collapse did not clear the mask selected by A[{owner}]')

    def exercise(self, c, neighbour, owner, b, label, bfloat, role):
        thresholds = (bfloat - max(abs(bfloat) / 4, 0.125), bfloat + max(abs(bfloat) / 4, 0.125))
        expected = ((True, True), (False, False)) if role == 'field0' else ((False, True), (True, True))
        def replay(index, adjacent):
            self.activate_every_owner()
            self.write(self.query + 0x38, '<Q', self.edge_query if adjacent is not None else 0)
            if adjacent is not None:
                self.write(self.mesh_faces, '<2I', index, adjacent)
            before = tuple(self.check_face(index, t) for t in thresholds)
            self.collapse(owner, b)
            after = tuple(self.check_face(index, t) for t in thresholds)
            if (before, after) != expected:
                raise ValueError(f'Unexpected transition for {role}, owner {owner}, C[{index}] adjacent={adjacent}')

        def paths(index, adjacent):
            replay(index, None)
            if adjacent is not None:
                replay(index, adjacent)

        paths(c, neighbour)
        # Flip the observed stock label without changing its threshold.
        self.write(self.nvmd + self.b_at + b * 8, '<I', 3 - label)
        paths(c, neighbour)
        self.write(self.nvmd + self.b_at + b * 8, '<I', label)
        # Move the referenced stock record without replacing any semantics.
        # The equivalent face now supplies the corrected physical row number.
        new_c = self.c_count - 1
        if new_c == c:
            new_c -= 1
        at = self.nvmd + self.c_at + 6 * c
        other = self.nvmd + self.c_at + 6 * new_c
        a = bytes(self.vm.mem_read(at, 6))
        z = bytes(self.vm.mem_read(other, 6))
        self.vm.mem_write(at, z)
        self.vm.mem_write(other, a)
        paths(new_c, c if neighbour == new_c else neighbour)
        self.vm.mem_write(at, a)
        self.vm.mem_write(other, z)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf6', 'suite-tools', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    parser.add_argument('--map', dest='maps', action='append', required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(args.suite_tools), str(args.project / 'source/components/missions/tools')]
    from build_raw_edf41_missions import ArchiveSet
    import native_object_nav

    archive = ArchiveSet(args.edf6)
    dll = (args.edf6 / 'EDF.dll').read_bytes()
    report = {}
    for level in args.maps:
        variants = {}
        for suffix in ('NAVMESH_H', 'NAVMESH'):
            hkt, nvmd = (archive.read(f'MAP/{level}.{suffix}.{ext}') for ext in ('HKT', 'NVMD'))
            stock = native_object_nav.World(hkt, nvmd)
            original = NativeFaceFilter(dll, nvmd)
            output = {}
            for label, used in [('field0', stock.on), ('field1', stock.under)]:
                cases = []
                for b, faces in used.items():
                    if not 0 < b < len(stock.nvmd.b) or b not in stock.nvmd.a:
                        continue
                    state, height = stock.nvmd.b[b]
                    if state in (1, 2) and math.isfinite(height) and height > 0:
                        for face in faces:
                            c = face.data
                            if stock.nvmd.c[c][:2] == ((b, 0) if label == 'field0' else (0, b)):
                                neighbour = next((other.data for other in stock.neighbours(face)
                                                  if stock.nvmd.c[other.data][:2] == (0, 0)), None)
                                cases.append((c, neighbour, stock.nvmd.a.index(b), b, state, height))
                                break
                proven = cases if len(cases) <= 64 else cases[::math.ceil(len(cases) / 64)]
                for case in proven:
                    original.exercise(*case, label)
                output[label] = {'observed_stock_owners': len(cases), 'tested': len(proven),
                                 'tested_real_neutral_neighbours': sum(c[1] is not None for c in proven),
                                 'label_and_c_position_invariant': len(proven)}
            variants[suffix] = {'native_nvmd_sha256': sha256(nvmd).hexdigest(), 'roles': output}
            print(level, suffix, output, flush=True)
        report[level] = variants
    with args.output.open('x', encoding='utf-8') as file:
        json.dump({'dll_sha256': EXPECTED_DLL, 'scope': 'NATIVE_FACE_AND_EDGE_ACCESS_AND_MAPB_MASK',
                   'compiled_or_exported_any_asset': False, 'maps': report}, file, indent=2)
        file.write('\n')


if __name__ == '__main__':
    main()
