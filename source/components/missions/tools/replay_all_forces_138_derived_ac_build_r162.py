#!/usr/bin/env python3
"""R162: build-test the *converted* All Forces 138 EDF5 BVM -> EDF6 AC.

The archive is not raw EDF4.1 CPK. Generated AC/RMPA are kept in a private
temporary directory unless a separate private destination is explicitly given.
Neither this report nor its source-only distribution contains mission scripts,
retail point XYZ, or a claim that the nine online-exclusive sources were built.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
for folder in (ROOT/'components/missions/tools', ROOT/'components/missions/pylib',
               ROOT/'components/missions/adapter', ROOT/'components/maps/tools'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import build_raw_edf41_missions as original_builder
import bvm41
import friend_spawn_contract_r131 as friend_calls
import mission_movement_parity_r163 as movement
import mission_nav_source_contract_r157 as map_contract
import replay_all_forces_derived_npc_hkt_r161 as derived
import rmpa_legacy

SCHEMA = 'EDF41_R162_ALL_FORCES_EDF5_DERIVED_138_AC_AND_FRIEND_PARITY_V1'
EXPECTED_ZIP_SHA = '72941e0e8bbe2728bbf8beba84b41bf486d995824e80250624a265cd2c4fc6e3'
SCRIPTS = {'campaign': 'missions', 'dlc1': 'mp01/missions', 'dlc2': 'mp02/missions'}
FRIEND_NAMES = {1010:'CreateFriend', 1011:'CreateFriendSquad',
                1012:'CreateFriendGroup', 1013:'CreateFriendGroup'}
AC_FRIEND = re.compile(r'(?m)^[ \t]*(?:[A-Za-z_][\w]*[ \t]*=[ \t]*)?'
                       r'(CreateFriend(?:Squad|Group)?)\([ \t]*"([^"\r\n]+)"')


class DerivedACBuildError(ValueError):
    pass


def source_friend_references(converted_bvm: bytes, point_names: Counter):
    """Count every original EDF5 native *site*, including dormant functions."""
    wanted = {(bvm41.OP_NAT0, n) for n in friend_calls.POINT_ARGUMENTS}
    prog = bvm41.parse(converted_bvm)
    sites = {(fn.name, pc, ins.v) for fn in prog.funcs for pc, ins in enumerate(fn.code)
             if (ins.op, ins.v) in wanted}
    calls = bvm41.native_calls(prog, wanted, friend_calls.SOURCE_SIGNATURES)
    if {(fn, pc, ins.v) for fn, pc, ins, _ in calls} != sites:
        raise DerivedACBuildError('source native stack walk did not cover all friend sites')
    named = []
    for fn, pc, ins, args in calls:
        arg = args[friend_calls.POINT_ARGUMENTS[ins.v]]
        if (len(arg.literals) != 1 or len(arg.values) != 1 or
                any(kind != 's' or value is None for kind, value in arg.values)):
            raise DerivedACBuildError(f'{fn}/{pc}: dynamic/multi-name native friend')
        name = next(iter(arg.literals))
        if point_names[name] != 1:
            raise DerivedACBuildError(f'{fn}/{pc}: absent/ambiguous converted mission RMPA name')
        named.append((fn, FRIEND_NAMES[ins.v], name))
    return tuple(named)


source_active_functions = movement.source_active_functions


def generated_friend_references(ac_source: str):
    return Counter(AC_FRIEND.findall(ac_source))


def verify_friend_parity(source_sites, active_functions, emitted):
    active = Counter((call, name) for fn, call, name in source_sites
                     if fn in active_functions)
    dormant = Counter((call, name) for fn, call, name in source_sites
                      if fn not in active_functions)
    if active != emitted:
        missing = sum((active - emitted).values())
        added = sum((emitted - active).values())
        raise DerivedACBuildError(f'AC friend call/name parity drift: missing={missing}, extra={added}')
    return active, dormant


def decoded_finite_point_names(converted_rmpa: bytes):
    doc, _ = rmpa_legacy.decode6(converted_rmpa)
    counts = Counter()
    for section in doc['points']['list']:
        for point_set in section.get('items', []):
            for point in point_set['items']:
                pos = point['pos']
                if (len(pos) != 4 or any(not isinstance(v, bytes) or len(v) != 4
                                         for v in pos)):
                    raise DerivedACBuildError('converted RMPA point has invalid float32 words')
                xyz = (struct.unpack('>f', v)[0] for v in pos[:3])
                if not all(math.isfinite(v) for v in xyz):
                    raise DerivedACBuildError('converted RMPA has nonfinite point XYZ')
                counts[point['name']] += 1
    return counts


def assert_exact_roster(rows):
    expected = original_builder.EXPECTED
    actual = {pack: {row['id'] for row in rows if row['pack'] == pack}
              for pack in SCRIPTS}
    if any(actual[pack] != set(expected[pack]) or
           len(expected[pack]) != len(actual[pack]) for pack in SCRIPTS):
        raise DerivedACBuildError('derived 138 mission IDs differ from original builder roster')
    if any('M001' in ids for ids in expected.values()):
        raise DerivedACBuildError('original M001 fixture unexpectedly became a roster mission')


def run(*, all_forces_zip: Path, private_stage_dir: Path | None = None):
    if derived.sha_file(all_forces_zip) != EXPECTED_ZIP_SHA:
        raise DerivedACBuildError('All Forces archive is not the SHA-locked converted corpus')
    if private_stage_dir is not None and private_stage_dir.exists():
        raise DerivedACBuildError('private stage destination already exists; no overwrites')
    canonical = map_contract.canonical_original_maps(
        ROOT/'components/maps/upstream/edf41_maps.py')
    total = Counter()
    ledger = []
    with ZipFile(all_forces_zip) as z, TemporaryDirectory(prefix='edf41_r162_private_') as td:
        rows = derived.converted_mission_rows(z, canonical)
        assert_exact_roster(rows)
        scratch = Path(td)
        stage = scratch/'stage'
        for row in rows:
            pack, mid = row['pack'], row['id']
            stem = f'edf41port/{SCRIPTS[pack]}/{mid}/'
            bvm = z.read(stem+'MISSION.BVM')
            rmpa = z.read(stem+'MISSION.RMPA')
            point_names = decoded_finite_point_names(rmpa)
            source_sites = source_friend_references(bvm, point_names)
            work = scratch/'work'/pack/mid
            work.mkdir(parents=True)
            in_bvm, in_asm = work/'MISSION.BVM', work/'MISSION.asm'
            out_ac, diagnostics = work/'MISSION.AC', work/'transpile.txt'
            in_bvm.write_bytes(bvm)
            with redirect_stdout(io.StringIO()):
                original_builder.decompile(in_bvm, in_asm)
                quality = original_builder.transpile(in_asm, out_ac, diagnostics)
            if not quality['ok']:
                raise DerivedACBuildError(f'{pack}/{mid}: AC compile or diagnostic failure')
            ac_source = out_ac.read_text(encoding='utf-8-sig')
            bvm_map = map_contract._map_site(bvm)[2]
            ac_map, ac_count = map_contract.main_usercode_map_calls(ac_source)
            if bvm_map is None or ac_count != 1 or ac_map != (bvm_map,):
                raise DerivedACBuildError(f'{pack}/{mid}: converted BVM Map -> AC drift')
            active, dormant = verify_friend_parity(
                source_sites, source_active_functions(in_asm.read_text(encoding='utf-8')),
                generated_friend_references(ac_source))
            motion = movement.inspect(
                bvm, in_asm.read_text(encoding='utf-8'), ac_source)
            expected_before = mid in original_builder.BEFORE_IDS and pack == 'campaign'
            before_names = [stem+'BEFORE.'+ext for ext in ('BVM', 'RMPA')]
            if (all(n in z.namelist() for n in before_names)) != expected_before or \
                    (before_names[0] in z.namelist()) != (before_names[1] in z.namelist()):
                raise DerivedACBuildError(f'{pack}/{mid}: converted BEFORE pair drift')
            dest = stage/pack/'missions'/mid
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out_ac, dest/'MISSION.AC')
            (dest/'MISSION.RMPA').write_bytes(rmpa)
            if expected_before:
                for suffix, name in zip(('BVM', 'RMPA'), before_names):
                    (dest/('BEFORE.'+suffix)).write_bytes(z.read(name))
            ledger.append({
                'pack': pack, 'id': mid, 'original_map_family_from_converted_BVM':row['derived_map_name'],
                'converted_EDF5_BVM_SHA256': sha256(bvm).hexdigest(),
                'converted_EDF6_RMPA_SHA256': sha256(rmpa).hexdigest(),
                'generated_AC_SHA256': sha256(out_ac.read_bytes()).hexdigest(),
                'converted_RMPA_point_records': sum(point_names.values()),
                'source_friend_native_sites': len(source_sites),
                'emitted_AC_friend_calls': sum(active.values()),
                'dormant_unreachable_source_friend_sites': sum(dormant.values()),
                'native_movement_sites': motion['native_movement_sites_total'],
                'emitted_AC_movement_calls': motion['active_AC_movement_calls'],
                'dormant_unreachable_source_movement_sites': motion[
                    'dormant_unemitted_source_movement_sites'],
                'static_AI_route_path_names_preserved': motion[
                    'active_route_and_path_static_names_verified'],
                'AI_movement_by_native': motion['active_by_native'],
                'before_pair_present': expected_before,
                'source_derived_Map_to_AC_verified': True,
                'engine_warnings': quality['engine_diagnostics']['warning'],
                'engine_errors': quality['engine_diagnostics']['error'],
            })
            total.update({'converted_bvm_to_ac_ok': 1, 'converted_Map_to_ac_ok': 1,
                          'native_friend_sites': len(source_sites),
                          'AC_friend_calls': sum(active.values()),
                          'dormant_source_friend_sites': sum(dormant.values()),
                          'native_movement_sites': motion['native_movement_sites_total'],
                          'AC_movement_calls': motion['active_AC_movement_calls'],
                          'dormant_source_movement_sites': motion[
                              'dormant_unemitted_source_movement_sites'],
                          'static_AI_route_path_names_preserved': motion[
                              'active_route_and_path_static_names_verified'],
                          'BEFORE_pairs': int(expected_before)})
        if private_stage_dir is not None:
            private_stage_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(stage), str(private_stage_dir))
    dormant_rows = [{k: row[k] for k in ('pack', 'id', 'source_friend_native_sites',
                     'emitted_AC_friend_calls', 'dormant_unreachable_source_friend_sites')}
                    for row in ledger if row['dormant_unreachable_source_friend_sites']]
    return {
        'schema': SCHEMA, 'status': '138_CONVERTED_SOURCE_TO_EDF6_AC_OFFLINE_ONLY',
        'source_is_raw_EDF41_CPK': False, 'original_147_build_complete': False,
        'AI_movement_script_parity_checked': True,
        'AI_movement_route_owner_and_ground_contact_checked': False,
        'EDF6_runtime_NPC_nav_qualified': False, 'original_retail_XYZ_exposed': False,
        'All_Forces_ZIP_SHA256': EXPECTED_ZIP_SHA,
        'expected_exact_138_mission_ids': True, 'M001_original_fixture_is_not_in_147_roster': True,
        'online_exclusive_9_original_missions_not_built': 9,
        'private_stage_written': private_stage_dir is not None,
        'counts': dict(total), 'dormant_friend_source_regions': dormant_rows,
        'missions': ledger,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-forces-zip', required=True, type=Path)
    parser.add_argument('--out-report', required=True, type=Path)
    parser.add_argument('--private-stage-dir', type=Path)
    opts = parser.parse_args(argv)
    result = run(all_forces_zip=opts.all_forces_zip,
                 private_stage_dir=opts.private_stage_dir)
    opts.out_report.parent.mkdir(parents=True, exist_ok=True)
    opts.out_report.write_text(json.dumps(result, sort_keys=True, ensure_ascii=False,
                                          indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'counts':result['counts'],
                      'runtime':'NOT_TESTED'}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
