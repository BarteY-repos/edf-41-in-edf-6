"""Replay EDF4.1's single-body map model registration up to the world insertion."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import numpy as np
import unicorn as ux
from unicorn import x86_const as x


EXPECTED_EXE = '39b4abf7fe722175741a5e0a154063b27ef8c589a1aa5f86c84853571ac7bda8'
BASE = 0x140000000
STACK = 0x62000000
RETURN = 0x63000000
DATA = 0x64000000


def replay(image, source_body, actor_matrix, filter_layer, replacement=None):
    if sha256(image).hexdigest() != EXPECTED_EXE:
        raise ValueError('Native pose evidence was collected on a different EDF41.exe')
    vm = ux.Uc(ux.UC_ARCH_X86, ux.UC_MODE_64)
    pe, = struct.unpack_from('<I', image, 0x3c)
    count, = struct.unpack_from('<H', image, pe + 6)
    opt, = struct.unpack_from('<H', image, pe + 20)
    size, = struct.unpack_from('<I', image, pe + 24 + 56)
    vm.mem_map(BASE, (size + 4095) & ~4095)
    for i in range(count):
        _, _, rva, length, offset = struct.unpack_from('<8s4I', image, pe + 24 + opt + i * 40)
        if length:
            vm.mem_write(BASE + rva, image[offset:offset + length])
    for address, length in ((DATA, 4096), (RETURN, 4096), (STACK, 65536)):
        vm.mem_map(address, length)

    def write(address, fmt, *values):
        vm.mem_write(address, struct.pack(fmt, *values))

    def read(address, fmt):
        return struct.unpack(fmt, vm.mem_read(address, struct.calcsize(fmt)))

    captures = []
    looked_up = []
    resource, template, parent, matrix = (DATA + i * 0x100 for i in range(4))
    write(resource + 0x20, '<Q', template)
    write(resource + 0x30, '<Q', 1)
    write(template + 0x10, '<4f', *source_body[3])
    write(template + 0x20, '<4f', 0., 0., 0., 1.)
    write(matrix, '<16f', *actor_matrix.ravel())
    sp = STACK + 0xf000 - 8
    write(sp, '<Q', RETURN)
    for reg, value in ((x.UC_X86_REG_RSP, sp), (x.UC_X86_REG_RCX, resource), (x.UC_X86_REG_RDX, parent),
                       (x.UC_X86_REG_R8, matrix), (x.UC_X86_REG_R9, filter_layer)):
        vm.reg_write(reg, value)

    start, stop = BASE + 0x114380, RETURN
    if replacement:
        mapo, entry, name = replacement
        mapped = DATA + 0x10000
        vm.mem_map(mapped, (len(mapo) + 4095) & ~4095)
        vm.mem_write(mapped, mapo)
        wreck, manager, control, handle = (DATA + i * 0x100 for i in range(4, 8))
        write(wreck + 0x60, '<16f', *actor_matrix.ravel())
        write(wreck + 0xf8, '<Q', manager)
        write(wreck + 0x108, '<Q', mapped + entry)
        write(manager + 0x28, '<Q', manager)
        write(control, '<IIQ', 1, 1, resource)
        write(handle, '<Q', control)
        bp = STACK + 0xe000
        write(bp + 0x90, '<16f', *np.eye(4, dtype=np.float32).ravel())
        for reg, value in ((x.UC_X86_REG_RSP, STACK + 0xd000), (x.UC_X86_REG_RBP, bp),
                           (x.UC_X86_REG_RSI, wreck), (x.UC_X86_REG_R13, parent), (x.UC_X86_REG_R15, 0)):
            vm.reg_write(reg, value)
        start, stop = BASE + 0x114fbc, BASE + 0x115150

    def hook(uc, address, _length, _user):
        if address == BASE + 0x1482a0:
            if uc.reg_read(x.UC_X86_REG_RCX) != parent:
                raise ValueError('The single-body registration changed its owner')
            desc = uc.reg_read(x.UC_X86_REG_RDX)
            captures.append({
                'placement_translation': read(desc + 0x10, '<4f'),
                'placement_quaternion': read(desc + 0x20, '<4f'),
                'filter_layer': read(desc, '<I')[0],
            })
        if address == BASE + 0x144800:
            path = uc.reg_read(x.UC_X86_REG_R8)
            extension = uc.reg_read(x.UC_X86_REG_R9)
            encoded = (name + '\x00').encode('utf-16-le')
            if (not mapped <= path <= mapped + len(mapo) - len(encoded)
                    or vm.mem_read(path, len(encoded)) != encoded
                    or vm.mem_read(extension, 8) != 'hkt\x00'.encode('utf-16-le')):
                raise ValueError('The fixed wreck requested a different model collision resource')
            looked_up.append(name)
            uc.reg_write(x.UC_X86_REG_RAX, handle)
        stack = uc.reg_read(x.UC_X86_REG_RSP)
        uc.reg_write(x.UC_X86_REG_RIP, read(stack, '<Q')[0])
        uc.reg_write(x.UC_X86_REG_RSP, stack + 8)

    # Keep the loader, pose write and body descriptor copy native. The actual
    # world allocator and process cookie validation are outside this replay.
    for rva in (0x1482a0, 0x666520):
        vm.hook_add(ux.UC_HOOK_CODE, hook, begin=BASE + rva, end=BASE + rva)
    if replacement:
        vm.hook_add(ux.UC_HOOK_CODE, hook, begin=BASE + 0x144800, end=BASE + 0x144800)
    vm.emu_start(start, stop, count=10000)
    if vm.reg_read(x.UC_X86_REG_RIP) != stop or len(captures) != 1:
        raise RuntimeError('Original single-body loader did not reach one world insertion')
    result, = captures
    if result['filter_layer'] != filter_layer or not np.array_equal(result['placement_translation'], actor_matrix[3]):
        raise ValueError('Original single-body loader did not overwrite the pose with the placement')
    if replacement:
        if looked_up != [name]:
            raise ValueError('Original fixed wreck did not request the source collision exactly once')
        result['mapo_resource_requested'] = name
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf41', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    args = parser.parse_args()
    p = args.project
    sys.path[:0] = [str(p / 'source/components/missions/tools'), str(p / 'source/components/missions/pylib'),
                    str(p / 'source/components/maps/pylib'), str(p / 'reference_r338/components/maps/backend')]
    from build_raw_edf41_missions import ArchiveSet
    from bigmap import DEF, MapB
    from edf41_source_mad import e41_bodies
    from map_legacy import MAPO_ENT, mapb_from_legacy, parse_marc_lenient
    from source_collision_lifecycle import placements
    from source_model_nav_geometry import crash_holder_type

    game = ArchiveSet(args.edf41)
    level = 'SK_VALLEY01'
    mac, mad = (game.read(f'MAP/{level}.{ext}') for ext in ('MAC', 'MAD'))
    placement = next(item for item in placements(mac) if item.index == 311)
    reader, bodies = e41_bodies(mad)
    bridge, = (body for body in bodies if body.name == 'sk_valleybridge1.sk_valleybridge1_col')
    rubble, = (body for body in bodies if body.name == 'sk_valleybridge1_gr.sk_valleybridge1_gr')
    motion = reader.objects[bridge.body_id].values['motion'].values
    body_matrix = np.asarray(motion['motionState'].values['transform'], dtype=np.float32).reshape((4, 4))
    if (placement.model_hkt_request != 'sk_valleybridge1.hkt' or not np.array_equal(body_matrix[:3], np.eye(4)[:3])
            or any(placement.rotation_degrees) or body_matrix[3, 2] == 0):
        raise ValueError('The original bridge geometry or actor pose has changed')
    matrix = np.eye(4, dtype=np.float32)
    matrix[3, :3] = placement.position
    image = (args.edf41 / 'EDF41.exe').read_bytes()
    captured = replay(image, body_matrix, matrix, 13)
    if not np.allclose(captured['placement_quaternion'], (0., 0., 0., 1.), atol=1e-6, rtol=0):
        raise ValueError('Original single-body loader changed the bridge orientation')
    control = matrix.copy()
    control[3, 2] += 17
    translated = replay(image, body_matrix, control, 13)
    _, members = parse_marc_lenient(mac)
    members = dict(members)
    mapb = MapB(mapb_from_legacy(members['map.mapb']))
    settings = crash_holder_type(mapb, mapb.def_index(placement.index), DEF)
    mapo = members['map.mapo']
    entry = struct.unpack_from('<I', mapo, 8)[0] + placement.index * MAPO_ENT
    rubble_motion = reader.objects[rubble.body_id].values['motion'].values
    rubble_matrix = np.asarray(rubble_motion['motionState'].values['transform'], dtype=np.float32).reshape((4, 4))
    if settings != 0 or not np.array_equal(rubble_matrix, np.eye(4)):
        raise ValueError('The audited source bridge wreck configuration has changed')
    damaged = replay(image, rubble_matrix, matrix, 16, (mapo, entry, placement.entry_collision.resources[0][1]))
    report = {
        'edf41_sha256': EXPECTED_EXE, 'source_mac_sha256': sha256(mac).hexdigest(),
        'source_mad_sha256': sha256(mad).hexdigest(), 'placement': placement.index, 'original_body': bridge.name,
        'stored_havok_translation': body_matrix[3, :3].tolist(), 'world_insertion': captured,
        'fixed_wreck_body': rubble.name, 'fixed_wreck_insertion': damaged, 'source_crash_holder_type': settings,
        'control_world_insertion': translated, 'compiled_or_exported_any_asset': False,
    }
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(report, file, indent=2)
        file.write('\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
