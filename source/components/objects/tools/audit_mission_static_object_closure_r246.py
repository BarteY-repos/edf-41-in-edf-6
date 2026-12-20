#!/usr/bin/env python3
"""Offline-only static AC object-reference subset of the existing object closure.

This is not an object converter and cannot attest EDF6 stock ownership,
dynamic loads, generated-file byte compatibility, or gameplay. Its input
contains existing source-compiled AC and the frozen mission-object manifest.
The source-safe report exposes counts and hashes, never private SGO names.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

SCHEMA = 'EDF41_R246_STATIC_SOURCE_AC_OBJECT_CLOSURE_AUDIT_V1'
REF_RE = re.compile(r'(?i)app:/object/([a-z0-9_.\-/]+\.sgo)\b')
MISSION_RE = re.compile(r'[A-Za-z][A-Za-z0-9_]{1,31}\Z')


def _norm_object(raw: str) -> str:
    name = raw.replace('\\', '/').upper()
    parts = name.split('/')
    if (not parts or any(part in ('', '.', '..') for part in parts)
            or not name.endswith('.SGO')):
        raise ValueError('unsafe or malformed source object reference')
    return name if name.startswith('OBJECT/') else 'OBJECT/' + name


def _closure_index(closure: dict) -> dict[str, frozenset[str]]:
    if (not isinstance(closure, dict)
            or not isinstance(closure.get('objects'), list)
            or not isinstance(closure.get('files'), list)):
        raise ValueError('missing existing mission object closure')
    files = {_norm_file(name) for name in closure['files']}
    if len(files) != len(closure['files']):
        raise ValueError('duplicate frozen logical object file')
    by_root = {}
    for row in closure['objects']:
        if not isinstance(row, dict) or not isinstance(row.get('files'), list):
            raise ValueError('malformed frozen object closure entry')
        root = _norm_object(row['object'])
        if root in by_root:
            raise ValueError('duplicate frozen object root')
        children = frozenset(_norm_file(name) for name in row['files'])
        if not children or not children <= files:
            raise ValueError('frozen root refers to missing logical object file')
        by_root[root] = children
    if not by_root:
        raise ValueError('empty frozen object closure')
    return by_root


def _norm_file(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError('non-string logical file')
    name = value.replace('\\', '/').upper()
    parts = name.split('/')
    if not parts or any(part in ('', '.', '..') for part in parts):
        raise ValueError('unsafe frozen logical file path')
    return name


def inspect(missions: dict[str, Path], closure: dict) -> dict:
    """Preserve unresolved native-stock references as explicit blockers."""
    if not missions or len(missions) != len(set(missions)):
        raise ValueError('one or more unique original source missions required')
    roots = _closure_index(closure)
    seen, unresolved, all_files = set(), set(), set()
    rows = []
    for mission, ac_path in sorted(missions.items()):
        if not isinstance(mission, str) or MISSION_RE.fullmatch(mission) is None:
            raise ValueError('invalid mission ID')
        p = Path(ac_path)
        if not p.is_file() or p.suffix.upper() != '.AC':
            raise ValueError('source-compiled mission AC is missing')
        raw = p.read_bytes()
        if not raw or b'\0' in raw:
            raise ValueError('source-compiled AC must be nonempty text')
        try:
            source = raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('source-compiled AC has invalid UTF-8') from exc
        refs = {_norm_object(match.group(1)) for match in REF_RE.finditer(source)}
        matched = refs & roots.keys()
        unknown = refs - roots.keys()
        files = set().union(*(roots[name] for name in matched)) if matched else set()
        seen.update(matched)
        unresolved.update(unknown)
        all_files.update(files)
        rows.append({
            'mission': mission,
            'actual_source_AC_sha256': sha256(raw).hexdigest(),
            'static_direct_object_SGO_references': len(refs),
            'frozen_source_object_roots_referenced': len(matched),
            'frozen_logical_generated_files_required': len(files),
            'stock_or_other_unresolved_direct_SGO_references': len(unknown),
        })
    return {
        'schema': SCHEMA,
        'status': 'PARTIAL_STATIC_CLOSURE__UNRESOLVED_STOCK_OR_OTHER_REFERENCES'
                  if unresolved else 'PARTIAL_STATIC_CLOSURE__ALL_DIRECT_REFERENCES_IN_FROZEN_CLOSURE',
        'source_missions': rows,
        'mission_count': len(rows),
        'unique_direct_references': len(seen | unresolved),
        'unique_frozen_source_roots': len(seen),
        'unique_frozen_logical_generated_files': len(all_files),
        'unresolved_unique_direct_SGO_references': len(unresolved),
        'original_SGO_names_paths_XYZ_exported': False,
        'unresolved_refs_assumed_to_be_EDF6_stock': False,
        'dynamic_object_dependencies_and_audio_qualified': False,
        'actual_generated_object_files_or_EDF6_stock_present': False,
        'gameplay_runtime_qualified': False,
        'installable_MissionBundle': False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mission', action='append', required=True,
                        help='original mission ID=source-compiled AC path; repeat')
    parser.add_argument('--closure', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    missions = {}
    for spec in args.mission:
        ident, sep, name = spec.partition('=')
        if not sep or not name or ident in missions:
            parser.error('mission must use unique ID=path')
        missions[ident] = Path(name)
    if args.out.exists() or args.out.is_symlink():
        parser.error('source-safe output must be create-only')
    report = inspect(missions, json.loads(args.closure.read_text(encoding='utf-8')))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write('\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'source_missions'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
