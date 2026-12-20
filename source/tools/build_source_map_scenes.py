"""Rebuild EDF6 MAC scene archives directly from installed EDF4.1 CPKs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / 'components/maps/pylib'))

import bigmap
import map_legacy
from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES, sha


def build_scenes(source: ArchiveSet, stage: Path) -> dict:
    witness_path = ROOT / 'components/maps/evidence/R214_B03_B05_ALL16_ORIGINAL_SCENE_MAC_NATIVE_MAPB_MAPO_SOURCE_SAFE_2026-11-25.json'
    witnesses = json.loads(witness_path.read_text(encoding='utf-8'))['results']
    if set(witnesses) != set(ORIGINAL_MAP_FAMILIES):
        raise ValueError('R214 scene references differ from the BETA147 map roster')

    map_dir = stage / 'MAP'
    map_dir.mkdir()
    rows = {}
    for name in sorted(ORIGINAL_MAP_FAMILIES):
        rel = f'MAP/{name}.MAC'
        original = source.read(rel)
        source_hash = sha(original)
        native = map_legacy.mac_from_legacy(original, scene_sgos='edf6')
        native_hash = sha(native)
        issues = bigmap.verify(native)
        if issues:
            raise ValueError(f'{rel}: native scene readback failed: {issues[:3]}')
        witness = witnesses[name]
        known_source = source_hash == witness['original_mac_sha256']
        if known_source and native_hash != witness['native_mac_sha256_not_exported']:
            raise ValueError(f'{rel}: native scene bytes drifted from the exact R214 replay')

        parsed = bigmap.Marc.parse(native)
        rows[name] = {
            'source_archive': Path(source.entries[rel.upper()][0].path).name,
            'source_sha256': source_hash,
            'native_sha256': native_hash,
            'r214_exact_replay': known_source,
            'mapb_records': bigmap.MapB(parsed.get('map.mapb')).rec_n,
        }
        (stage / rel).write_bytes(native)

    return {
        'schema': 'EDF41_DIRECT_CPK_MAC_SCENES_V1',
        'map_count': len(rows),
        'runtime': 'NOT_TESTED',
        'maps': rows,
    }
