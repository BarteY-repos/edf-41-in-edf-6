"""Verify stock mixed C faces against the native EDF6 access predicate."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys

import unicorn as ux
from unicorn import x86_const as x

from replay_nvmd_native_face_lifecycle import BASE, DATA, EXPECTED_DLL, NativeFaceFilter


def mixed_rows(data):
    _, _, _, _, _, _, _, count, offset, *_ = struct.unpack_from('<11I', data)
    return {i: (support, obstruction) for i, (support, obstruction, _) in enumerate(
        struct.iter_unpack('<3H', data[offset:offset + 6 * count]))
        if 0 < support < 65535 and 0 < obstruction < 65535}


def exercise(vm, c, adjacent, a_support, a_obstruction, b_support, b_obstruction, height, nvmd):
    thresholds = (height - max(abs(height) / 4, 0.125), height + max(abs(height) / 4, 0.125))
    combinations = ((False, False), (True, False), (False, True), (True, True))
    orders = (None, *((c, other) for other in adjacent), *((other, c) for other in adjacent))
    for pair in orders:
        vm.write(vm.query + 0x38, '<Q', 0 if pair is None else vm.edge_query)
        if pair:
            vm.write(vm.mesh_faces, '<2I', *pair)
        source_c = c if pair is None else pair[0]
        rows = [nvmd.c[index][:2] for index in (pair or (c,))]
        same_obstruction = pair is not None and rows[0][1] == rows[1][1]
        for lose_support, lose_obstruction in combinations:
            vm.activate_every_owner()
            if lose_support:
                vm.collapse(a_support, b_support)
            if lose_obstruction:
                vm.collapse(a_obstruction, b_obstruction)
            blocked = {b for b, lost in ((b_support, lose_support), (b_obstruction, lose_obstruction)) if lost}
            support_active = not any(support in blocked for support, _ in rows)
            for ignore_height in (False, True):
                vm.write(vm.agent + 0xe8, '<B', 8 if ignore_height else 0)
                required = max((nvmd.b[b][1] for _, b in rows if b and b not in blocked), default=0.0)
                expected = tuple(support_active and (ignore_height or same_obstruction or t >= required)
                                 for t in thresholds)
                actual = tuple(vm.check_face(source_c, t) for t in thresholds)
                if actual != expected:
                    raise ValueError(f'C[{c}] mixed owner outcome {actual} differs from {expected}, edge {pair}')


def verify_cost(vm, nvmd):
    wrapper, result = DATA + 0xa000, DATA + 0xb000
    vm.write(wrapper + 0x18, '<Q', vm.world)
    vm.write(vm.query + 0x38, '<Q', 0)
    vm.write(vm.arguments + 0x30, '<4f', 1., 2., 3., 4.)
    vm.write(vm.agent + 0xe8, '<I', 0)
    vm.write(vm.agent + 0xf8, '<3f', 4.5, 1.25, 2.75)
    tested = {}

    def cookie(uc, _address, _size, _user):
        sp = uc.reg_read(x.UC_X86_REG_RSP)
        uc.reg_write(x.UC_X86_REG_RIP, struct.unpack('<Q', uc.mem_read(sp, 8))[0])
        uc.reg_write(x.UC_X86_REG_RSP, sp + 8)

    address = BASE + 0x12d8770
    hook = vm.vm.hook_add(ux.UC_HOOK_CODE, cookie, begin=address, end=address)
    try:
        for cost_class in range(3):
            c = next((i for i, row in enumerate(nvmd.c) if row == (0, 0, cost_class)), None)
            if c is None:
                continue
            vm.write(vm.c_ref, '<I', c)
            multipliers = []
            for handle, factors in ((0, (4., 1., 2.)), (1, (4.5, 1.25, 2.75))):
                vm.write(vm.handle + 4, '<I', handle)
                vm.call(0xF1440, wrapper, result, vm.arguments)
                actual = struct.unpack('<4f', vm.vm.mem_read(result, 16))
                factor = factors[cost_class]
                if actual != tuple(factor * n for n in (1, 2, 3, 4)):
                    raise ValueError(f'C[{c}] produced wrong native traversal cost multiplier')
                multipliers.append(factor)
            tested[cost_class] = multipliers
    finally:
        vm.vm.hook_del(hook)
        vm.write(vm.handle + 4, '<I', 1)
    return tested


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf6', 'suite-tools', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    parser.add_argument('--map', dest='maps', action='append', required=True)
    args = parser.parse_args()
    p = args.project
    sys.path[:0] = [str(args.suite_tools), str(p / 'source/components/missions/tools'),
                    str(p / 'source/components/missions/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    from active_nvmd_face_bindings import FaceBinding, plan_face_bindings
    import native_object_nav

    installed = ArchiveSet(args.edf6)
    dll = (args.edf6 / 'EDF.dll').read_bytes()
    census = {}
    for name in sorted(installed.entries):
        if name.endswith('.NVMD'):
            mixed = mixed_rows(installed.read(name))
            census[name] = {'mixed_rows': len(mixed), 'same_owner': sum(a == b for a, b in mixed.values())}
    checks = {}
    for level in args.maps:
        suffix = 'NAVMESH_H'
        hkt, nvmd = (installed.read(f'MAP/{level}.{suffix}.{ext}') for ext in ('HKT', 'NVMD'))
        world = native_object_nav.World(hkt, nvmd)
        vm = NativeFaceFilter(dll, nvmd)
        a = {}
        for ordinal, b in enumerate(world.nvmd.a):
            a.setdefault(b, ordinal)
        used = {}
        for face, row in world.rows_of.items():
            if 0 < row[0] < 65535 and 0 < row[1] < 65535:
                used.setdefault(face.data, face)
        tested = neutral_pairs = same_obstruction_pairs = 0
        excluded = {}
        bindings, observed = [], []
        for i, face in used.items():
            support, obstruction = world.nvmd.c[i][:2]
            if support == obstruction or support not in a or obstruction not in a:
                excluded[i] = 'owners_not_independently_addressable'
                continue
            _, height = world.nvmd.b[obstruction]
            if not math.isfinite(height) or height <= 0:
                excluded[i] = 'no_positive_obstruction_height'
                continue
            neighbours = {other.data for other in world.neighbours(face)}
            neutral = next((index for index in sorted(neighbours) if world.nvmd.c[index][:2] == (0, 0)), None)
            same = next((index for index in sorted(neighbours)
                         if world.nvmd.c[index][1] == obstruction
                         and world.nvmd.c[index][0] in (0, support)), None)
            adjacent = tuple(index for index in (neutral, same) if index is not None)
            exercise(vm, i, adjacent, a[support], a[obstruction], support, obstruction, height, world.nvmd)
            bindings.append(FaceBinding(a[support], a[obstruction], world.nvmd.c[i][2]))
            observed.append(world.nvmd.c[i])
            tested += 1
            neutral_pairs += neutral is not None
            same_obstruction_pairs += same is not None
        if bindings:
            plan = plan_face_bindings(world.nvmd.a, world.nvmd.b, bindings)
            if tuple(plan.rows[i] for i in plan.face_indices) != tuple(observed):
                raise ValueError(f'{level}: a planned mixed face lost one owner or its cost class')
        checks[level] = {'stock_nvmd_sha256': sha256(nvmd).hexdigest(),
                         'stock_hkt_sha256': sha256(hkt).hexdigest(),
                         'mixed_rows_used_by_real_faces': len(used), 'mixed_rows_tested': tested,
                         'neutral_adjacent_pairs_tested_both_directions': neutral_pairs,
                         'same_obstruction_pairs_tested_both_directions': same_obstruction_pairs,
                         'planned_owner_pairs_and_cost_classes_verified': len(bindings),
                         'native_cost_class_multipliers': verify_cost(vm, world.nvmd),
                         'rows_excluded': excluded}
        print(level, checks[level], flush=True)
    result = {'canonical_edf6_sha256': EXPECTED_DLL, 'nvmd_tables': census, 'native_replay': checks,
              'compiled_or_exported_any_asset': False}
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, indent=2)
        file.write('\n')


if __name__ == '__main__':
    main()
