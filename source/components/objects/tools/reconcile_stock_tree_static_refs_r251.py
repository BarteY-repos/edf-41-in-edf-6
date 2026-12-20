#!/usr/bin/env python3
"""R251: historical tree/F filename evidence for unresolved R246 AC SGO refs.

The user's UTF-16 Windows `tree /F` inventories document paths under the
unpacked Root.cpk directories. A filename listing is NOT a binary SHA, proof
of unmodified stock bytes, a replacement object build, or runtime approval.
This source-safe tool deliberately withholds individual SGO names/paths.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from audit_mission_static_object_closure_r246 import (
    REF_RE, _closure_index, _norm_object, inspect as inspect_r246,
)

SCHEMA = 'EDF41_R251_HISTORICAL_ROOT_CPK_OBJECT_NAME_RECONCILIATION_V1'
DIRECTORY = re.compile(r'^((?:│   |    )*)(?:├───|└───)([^/\\]+)$')
FILE = re.compile(r'^((?:│   |    )+)([^\s│├└/\\][^/\\]*)$')
MOD_INDICATORS = frozenset(('MODLOADER.INI', 'MODLOADER.LOG', 'MODS.RAR', 'EDF.DLL'))


def parse_tree_file(path: Path) -> tuple[frozenset[str], dict]:
    """Read Windows tree /F UTF-16 or UTF-8; accept ONLY Root.cpk_unpacked/OBJECT.

    Both directory ancestors and indentation must match. Merely finding a
    basename somewhere in the computer's tree must never pass this check.
    """
    raw = Path(path).read_bytes()
    if not raw:
        raise ValueError('empty tree inventory')
    try:
        if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
            source = raw.decode('utf-16')
        else:
            source = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError('invalid encoded tree inventory') from exc
    if not source.startswith('Folder PATH listing for volume'):
        raise ValueError('input is not a Windows tree /F listing')

    stack: list[str] = []
    seen_root, seen_object, entries = 0, 0, set()
    root_mod_entries = set()
    for line_number, line in enumerate(source.splitlines(), 1):
        directory = DIRECTORY.fullmatch(line)
        if directory:
            depth = len(directory.group(1)) // 4
            if depth > len(stack):
                raise ValueError('invalid tree directory indentation')
            name = directory.group(2)
            if name in ('.', '..'):
                raise ValueError('invalid tree directory name')
            stack = stack[:depth] + [name]
            if depth == 0 and name.casefold() == 'root.cpk_unpacked':
                seen_root += 1
            if (len(stack) == 2 and stack[0].casefold() == 'root.cpk_unpacked'
                    and stack[1].casefold() == 'object'):
                seen_object += 1
            continue
        file = FILE.fullmatch(line)
        if not file:
            continue
        if len(file.group(1)) // 4 != len(stack) + 1:
            raise ValueError(f'invalid tree file indentation at line {line_number}: '
                             f'file depth {len(file.group(1)) // 4}, '
                             f'active directory count {len(stack)}')
        name = file.group(2)
        if name in ('.', '..'):
            raise ValueError('invalid tree file name')
        if not stack and name.upper() in MOD_INDICATORS:
            root_mod_entries.add(name.upper())
        if (len(stack) >= 2 and stack[0].casefold() == 'root.cpk_unpacked'
                and stack[1].casefold() == 'object' and name.upper().endswith('.SGO')):
            key = 'OBJECT/' + '/'.join(s.upper() for s in stack[2:] + [name])
            if key in entries:
                raise ValueError('duplicate canonical SGO path in inventory')
            entries.add(key)

    if seen_root != 1 or seen_object != 1 or not entries:
        raise ValueError('unique nonempty Root.cpk_unpacked/OBJECT tree required')
    return frozenset(entries), {
        'archive_sha256': sha256(raw).hexdigest(),
        'object_SGO_filename_count': len(entries),
        'install_root_modloader_indicator_present': bool(root_mod_entries),
    }


def reconcile(missions: dict[str, Path], closure: dict, r246_report: dict,
              edf6_tree: Path, edf5_tree: Path) -> dict:
    """Reconcile only refs not covered by frozen source objects; fail on drift."""
    previous = inspect_r246(missions, closure)
    if previous != r246_report:
        raise ValueError('original R246 census or AC hashes drifted')
    roots = _closure_index(closure)
    inventory6, evidence6 = parse_tree_file(edf6_tree)
    inventory5, evidence5 = parse_tree_file(edf5_tree)
    unresolved_all = set()
    mission_rows = []
    for ident, path in sorted(missions.items()):
        raw = Path(path).read_bytes()
        unknown = {_norm_object(m.group(1)) for m in REF_RE.finditer(raw.decode('utf-8'))} - roots.keys()
        unresolved_all.update(unknown)
        mission_rows.append({
            'mission': ident,
            'R246_unresolved_direct_SGO_count': len(unknown),
            'historical_EDF6_ROOT_OBJECT_filename_attested': len(unknown & inventory6),
            'historical_EDF5_ROOT_OBJECT_filename_attested': len(unknown & inventory5),
            'not_found_in_historical_EDF6_ROOT_OBJECT_tree': len(unknown - inventory6),
        })
    return {
        'schema': SCHEMA,
        'status': 'HISTORICAL_FILENAME_ONLY__NO_BINARY_OR_RUNTIME_ATTESTATION',
        'edf6_tree': evidence6,
        'edf5_tree': evidence5,
        'r246_schema': previous['schema'],
        'source_missions': mission_rows,
        'R246_unresolved_unique_direct_SGO_count': len(unresolved_all),
        'historical_EDF6_ROOT_OBJECT_filenames_attested_unique': len(unresolved_all & inventory6),
        'historical_EDF5_ROOT_OBJECT_filenames_attested_unique': len(unresolved_all & inventory5),
        'not_found_in_historical_EDF6_ROOT_OBJECT_tree_unique': len(unresolved_all - inventory6),
        'individual_SGO_names_or_paths_exported': False,
        'stock_file_bytes_or_SGO_hashes_verified': False,
        'historical_tree_proves_unmodified_clean_EDF6_install': False,
        'current_real_EDF6_object_files_present': False,
        'source_generated_75_logical_object_files_present': False,
        'audio_event_dynamic_and_runtime_verified': False,
        'installable_MissionBundle': False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mission', action='append', required=True,
                        help='mission ID=source-compiled AC path; repeat')
    parser.add_argument('--closure', type=Path, required=True)
    parser.add_argument('--r246-report', type=Path, required=True)
    parser.add_argument('--edf6-tree', type=Path, required=True)
    parser.add_argument('--edf5-tree', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    missions = {}
    for arg in args.mission:
        ident, sep, path = arg.partition('=')
        if not sep or not path or ident in missions:
            parser.error('mission must be unique ID=path')
        missions[ident] = Path(path)
    if args.out.exists() or args.out.is_symlink():
        parser.error('output must be create-only')
    report = reconcile(missions,
                       json.loads(args.closure.read_text(encoding='utf-8')),
                       json.loads(args.r246_report.read_text(encoding='utf-8')),
                       args.edf6_tree, args.edf5_tree)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write('\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
