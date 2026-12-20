#!/usr/bin/env python3
"""R256: create-only R6 object build restricted to actual original M146/M304.

`--plan-only` needs only the two original compiled AC and frozen R246/R6
source evidence. The real build calls the EXISTING R6 converter with exactly
its 20 source roots, validates all 75 generated logical files, uses the shared
production vehicle-fidelity checks, and writes a private source-game package.
This cannot attest native EDF6 stock SGOs, audio or gameplay.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys

HERE = Path(__file__).resolve().parent
OBJECTS = HERE.parent
for part in (HERE, OBJECTS / 'pylib'):
    if str(part) not in sys.path:
        sys.path.insert(0, str(part))

from audit_mission_static_object_closure_r246 import (  # noqa: E402
    REF_RE, _closure_index, _norm_file, _norm_object, inspect as r246_inspect,
)
from object_fidelity_vehicle_gates_r256 import (  # noqa: E402
    ROOTS as VEHICLE_ROOTS, check_fidelity_vehicles,
)

SCHEMA = 'EDF41_R256_TWO_ORIGINAL_PILOT_R6_20_ROOT_75_FILE_BUILD_PLAN_V1'
EXPECTED_MISSIONS = {'M146', 'M304'}
EXPECTED_ROOTS, EXPECTED_FILES = 20, 75
FROZEN_ROOTS, FROZEN_FILES = 114, 333


def selection(missions: dict[str, Path], closure: dict, retained_r246: dict) -> dict:
    if set(missions) != EXPECTED_MISSIONS:
        raise ValueError('R256 requires both original M146/M304 source ACs')
    if (closure.get('object_count') != FROZEN_ROOTS
            or closure.get('file_count') != FROZEN_FILES
            or len(closure.get('source_roots', [])) != FROZEN_ROOTS):
        raise ValueError('frozen R6 114/333 object closure changed')
    current = r246_inspect(missions, closure)
    if current != retained_r246:
        raise ValueError('actual original AC and frozen R246 census mismatch')
    all_roots = _closure_index(closure)
    roots = set()
    for path in missions.values():
        ac = path.read_text(encoding='utf-8')
        roots.update({_norm_object(m.group(1)) for m in REF_RE.finditer(ac)} & all_roots.keys())
    expected_files = set().union(*(all_roots[r] for r in roots))
    if (len(roots) != EXPECTED_ROOTS or len(expected_files) != EXPECTED_FILES
            or current['unique_frozen_source_roots'] != EXPECTED_ROOTS
            or current['unique_frozen_logical_generated_files'] != EXPECTED_FILES):
        raise ValueError('pilot source roots or logical file closure unexpectedly changed')
    lookup = {_norm_object(o['object']): o for o in closure['objects']}
    by_root = {root: lookup[root] for root in sorted(roots)}
    if any(not isinstance(row.get('source_root'), str) or
           root not in (_norm_object(row['source_root']),
                        _norm_object('EDF41/' + row['source_root']))
           for root, row in by_root.items()):
        raise ValueError('frozen R6 generator source-root binding changed')
    selected_source_names = tuple(row['source_root'] for row in by_root.values())
    if len(set(selected_source_names)) != len(roots):
        raise ValueError('duplicate generator source root')
    # Shield Hector adds a non-frozen source-reachable child and needs the
    # full R6 reachability gate; do not silently skip that functional rule.
    if any('HECTOR401' in root for root in roots):
        raise ValueError('Shield Hector requires full R6 source-reachable delta gate')
    return {'r246': current, 'roots': by_root, 'files': expected_files,
            'generator_names': selected_source_names}


def safe_plan(pilot: dict, closure: dict) -> dict:
    vehicle_roots = [root for root in VEHICLE_ROOTS.values() if root in pilot['roots']]
    weapon = {p for p in pilot['files'] if p.startswith('WEAPON/')}
    return {
        'schema': SCHEMA,
        'status': 'EXACT_20_ROOT_75_LOGICAL_FILE_SOURCE_BUILD_PLAN__NO_GAME_BYTES_BUILT',
        'original_source_mission_count': 2,
        'original_source_AC_sha256': {
            row['mission']: row['actual_source_AC_sha256']
            for row in pilot['r246']['source_missions']
        },
        'original_R246_census_replayed_exactly': True,
        'frozen_R6_total_source_roots': closure['object_count'],
        'frozen_R6_total_logical_files': closure['file_count'],
        'required_pilot_source_roots': len(pilot['roots']),
        'required_pilot_logical_files': len(pilot['files']),
        'pilot_OBJECT_logical_files': sum(p.startswith('OBJECT/') for p in pilot['files']),
        'pilot_NPC_WEAPON_logical_files': sum(p.startswith('WEAPON/EDF41_NPC/') for p in weapon),
        'pilot_fidelity_vehicle_WEAPON_logical_files': sum(
            p.startswith('WEAPON/EDF41_VEHICLE/') for p in weapon),
        'pilot_vehicle_fidelity_roots_needing_shared_R6_semantic_gate': len(vehicle_roots),
        'remaining_native_EDF6_direct_stock_SGO_names_without_byte_proof':
            pilot['r246']['unresolved_unique_direct_SGO_references'],
        'real_R6_source_object_build_completed': False,
        'game_resources_released': False,
        'original_SGO_model_and_file_names_exported': False,
        'native_EDF6_stock_bytes_audio_active_NAV_runtime_qualified': False,
        'installable_MissionBundle': False,
    }


def verify_generated(data: dict, blobs: dict[str, bytes], pilot: dict,
                     inherited_reference: dict, *, parse_sgo) -> dict:
    """Fail closed on all 75 roots/deps and inherited hashes before packing."""
    if data.get('skipped'):
        raise ValueError('R6 source-object converter skipped a pilot root')
    expected_roots = pilot['roots']
    generated_rows = data.get('objects', []) + data.get('stock_completions', [])
    by_root = {_norm_object(x['object']): x for x in generated_rows}
    if len(by_root) != len(generated_rows) or set(by_root) != set(expected_roots):
        raise ValueError('R6 generated source-root set differs from exact pilot subset')
    for root, row in expected_roots.items():
        actual = by_root[root]
        if (str(actual.get('class')) != str(row['class'])
                or {_norm_file(x) for x in actual.get('files', [])}
                != {_norm_file(x) for x in row['files']}):
            raise ValueError('R6 object class or generated dependency scope drift')
    observed = {_norm_file(p): p for p in data.get('files', {})}
    if len(observed) != len(data.get('files', {})) or set(observed) != pilot['files']:
        raise ValueError('R6 75 logical-file closure missing/extra/duplicated')
    included = {_norm_file(p): p for p in blobs}
    shared = {_norm_file(p): v for p, v in data.get('shared', {}).items()}
    if (len(included) != len(blobs) or len(shared) != len(data.get('shared', {}))
            or set(included) & set(shared)
            or set(included) | set(shared) != pilot['files']):
        raise ValueError('R6 original payload/shared source file coverage incomplete')
    inherited = {_norm_file(p): digest for p, digest in inherited_reference['files'].items()}
    fidelity = {p for p in pilot['files'] if p.startswith('WEAPON/EDF41_VEHICLE/')}
    fidelity.update(root for root in VEHICLE_ROOTS.values() if root in pilot['roots'])
    for logical in sorted(pilot['files']):
        rel = observed[logical]
        digest = data['files'][rel]
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError('R6 generated source hash missing or malformed')
        if logical in included:
            if sha256(blobs[included[logical]]).hexdigest() != digest:
                raise ValueError('R6 actual source-generated game blob hash drift')
        else:
            source_rel = shared[logical].replace('\\', '/')
            p = PurePosixPath(source_rel)
            if p.is_absolute() or not p.parts or any(x in ('.', '..') for x in p.parts):
                raise ValueError('R6 shared source path escapes vetted project scope')
            source = OBJECTS.joinpath(*p.parts)
            if not source.is_file() or source.is_symlink() or sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError('R6 shared source checksum or file missing')
        if logical not in fidelity and inherited.get(logical, '').lower() != digest.lower():
            raise ValueError('R6 inherited original game-object SHA mismatch')
    gate = check_fidelity_vehicles(pilot['files'], parse_sgo)
    return {'status': 'PASS_SOURCE_OBJECT_SUBSET__RUNTIME_UNQUALIFIED',
            'exact_root_count': len(expected_roots),
            'exact_logical_file_count': len(observed),
            'converted_blob_count': len(included),
            'shared_repository_file_count': len(shared),
            'inherited_SHA_matching_non_fidelity_files': len(pilot['files'] - fidelity),
            'fidelity_semantics': gate,
            'external_stock_SGO_audio_and_runtime_proven': False}


def build(pilot: dict, edf41: Path, edf6: Path, out: Path,
          inherited_reference: dict) -> dict:
    """Real game-owned build; create-only output, no automatic installation."""
    if out.exists() or out.is_symlink():
        raise ValueError('private object build output must not already exist')
    import make_edf41_objects as gen
    import rabpool
    result, files = gen.build(str(edf41), str(edf6), pilot['generator_names'])
    casefold = {_norm_file(name): name for name in files}
    if len(casefold) != len(files):
        raise ValueError('R6 generated object paths collide under case-folding')
    checked = verify_generated(
        result, files, pilot, inherited_reference,
        parse_sgo=lambda rel: gen.sgo.load(data=files[casefold[_norm_file(rel)]]),
    )
    stock = {name: src for row in result.get('stock_completions', [])
             for name, src in row.get('members_from', {}).items()}
    packed = rabpool.pack(files, stock)
    if not packed:
        raise ValueError('R6 pack produced zero real object archives')
    for name in packed:
        p = PurePosixPath(name.replace('\\', '/'))
        if (p.is_absolute() or len(p.parts) < 2 or p.parts[0].upper() not in ('OBJECT', 'WEAPON')
                or any(seg in ('', '.', '..') for seg in p.parts)):
            raise ValueError('R6 packed object file escaped mission-only scope')
    # All validation precedes the first output write; never erase user output.
    out.mkdir(parents=True, exist_ok=False)
    written = []
    for path, raw in sorted(packed.items()):
        dest = out / 'objects' / Path(*path.replace('\\', '/').split('/'))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as f:
            f.write(raw)
        written.append({'path': path, 'bytes': len(raw), 'sha256': sha256(raw).hexdigest()})
    with (out / 'objects.json').open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write('\n')
    summary = {
        'schema': 'EDF41_R256_TWO_MISSION_OBJECT_SUBSET_PRIVATE_REAL_BUILD_V1',
        **checked, 'packed_file_count': len(written), 'packed_files': written,
        'native_stock_bytes_audio_active_NAV_or_gameplay_qualified': False,
        'not_ready_for_installation': True,
    }
    with (out / 'OBJECT_SUBSET_SUMMARY.json').open('x', encoding='utf-8') as f:
        json.dump(summary, f, indent=2, sort_keys=True)
        f.write('\n')
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--mode', choices=('plan', 'build'), default='plan')
    ap.add_argument('--mission', action='append', required=True, help='M146=original/AC and M304=original/AC')
    ap.add_argument('--closure', required=True, type=Path)
    ap.add_argument('--r246', required=True, type=Path)
    ap.add_argument('--reference', type=Path, help='frozen R6 original hash reference, required for build')
    ap.add_argument('--edf41', type=Path, help='actual user-owned EDF4.1 install, build only')
    ap.add_argument('--edf6', type=Path, help='actual user-owned EDF6 install, build only')
    ap.add_argument('--out', required=True, type=Path,
                    help='create-only safe JSON report (plan) or private object directory (build)')
    args = ap.parse_args(argv)
    missions = {}
    for spec in args.mission:
        name, sep, path = spec.partition('=')
        if not sep or not path or name in missions:
            ap.error('each original source AC requires one unique M###=path')
        missions[name] = Path(path)
    if args.out.exists() or args.out.is_symlink():
        ap.error('output must be create-only; refusing to overwrite user data')
    closure = json.loads(args.closure.read_text(encoding='utf-8'))
    saved = json.loads(args.r246.read_text(encoding='utf-8'))
    pilot = selection(missions, closure, saved)
    if args.mode == 'plan':
        rep = safe_plan(pilot, closure)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open('x', encoding='utf-8') as f:
            json.dump(rep, f, indent=2, sort_keys=True)
            f.write('\n')
    else:
        if not (args.edf41 and args.edf6 and args.reference):
            ap.error('real build requires both user-owned game roots and R6 hash reference')
        rep = build(pilot, args.edf41, args.edf6, args.out,
                    json.loads(args.reference.read_text(encoding='utf-8')))
    print(json.dumps({'schema': rep['schema'], 'status': rep['status'],
                      'source_root_count': len(pilot['roots']),
                      'logical_file_count': len(pilot['files'])}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
