#!/usr/bin/env python3
"""Convert the user's original EDF4.1 MISSION/ ZIP, *campaign only*.

Accepts raw BVM/RMPA and the original 89/98-entry MissionList SGO files.
This source mode never substitutes DLC or declares the entire 147-mission pack
complete. Each mission uses the real, maintained 138+9 ``build_one`` pipeline.
Generated game payloads and source text remain in the private output directory;
only the source-safe summary may be shared as project research.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'components/missions/tools'))
sys.path.insert(0, str(ROOT/'tools'))
from build_raw_edf41_missions import EXPECTED, BEFORE_IDS, build_one, mission_ids_from_list, sgo  # noqa: E402
from build_online_extra_missions import reference_order, reusable, original_before_fingerprints  # noqa: E402
from stage_resume_r65 import mission_converter_source_digest  # noqa: E402

SCHEMA = 'EDF41_R164_ORIGINAL_98_CAMPAIGN_ZIP_SOURCE_CONVERSION_V1'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ZipMissionSource:
    """Read raw MISSION/ paths without extracting any copyrighted resource."""

    def __init__(self, archive: ZipFile):
        self.archive = archive
        self.index: dict[str, str] = {}
        for info in archive.infolist():
            name = info.filename
            parts = PurePosixPath(name).parts
            if (name.startswith('/') or '\\' in name or
                    any(part in ('.', '..') for part in parts)):
                raise ValueError(f'unsafe ZIP path: {name!r}')
            if info.is_dir():
                continue
            key = name.upper()
            if key in self.index:
                raise ValueError(f'duplicate ZIP mission identity: {key}')
            self.index[key] = name

    def has(self, rel: str) -> bool:
        return rel.upper() in self.index

    def read(self, rel: str) -> bytes:
        return self.archive.read(self.index[rel.upper()])


def read_original_roster(source: ZipMissionSource) -> tuple[list[str], list[str], dict[str, list], dict]:
    required = ('MISSION/MISSIONLIST.SGO', 'MISSION/MISSIONTEXT.SGO',
                'MISSION/ONLINEMISSIONLIST.SGO', 'MISSION/ONLINEMISSIONTEXT.SGO')
    if not all(source.has(path) for path in required):
        raise ValueError('archive lacks original offline/online MissionList/Text SGO pair')
    offline = mission_ids_from_list(source.read(required[0]))
    online = mission_ids_from_list(source.read(required[2]))
    if offline != EXPECTED['campaign']:
        raise ValueError('original 89-row offline MissionList disagrees with canonical order')
    expected_online, _ = reference_order(offline)
    if online != expected_online or len(set(online)) != 98:
        raise ValueError('original 98-row online MissionList disagrees with verified order')
    offline_text = sgo.plain(sgo.read(source.read(required[1]))[1])['table']
    online_text = sgo.plain(sgo.read(source.read(required[3]))[1])['table']
    if len(offline_text) != 89 or len(online_text) != 98:
        raise ValueError('source MissionText row count differs from source MissionList')
    offline_metadata = dict(zip(offline, offline_text))
    online_metadata = dict(zip(online, online_text))
    differences = [mid for mid in offline if offline_metadata[mid] != online_metadata[mid]]
    for mid in online:
        if not source.has(f'MISSION/{mid}/MISSION.BVM') or not source.has(f'MISSION/{mid}/MISSION.RMPA'):
            raise ValueError(f'{mid}: incomplete original campaign MISSION.BVM/RMPA pair')
        before = original_before_fingerprints(source, mid)
        if before is None:
            raise ValueError(f'{mid}: incomplete original BEFORE pair')
    if sorted(mid for mid in online if original_before_fingerprints(source, mid)) != sorted(BEFORE_IDS):
        raise ValueError('original campaign BEFORE pairs differ from canonical four')
    evidence = {
        'original_offline_list_sha256': sha(source.read(required[0])),
        'original_online_list_sha256': sha(source.read(required[2])),
        'offline_and_online_text_different_for_shared_missions': len(differences),
        'offline_campaign': 89,
        'original_online_exclusive': 9,
        'original_campaign_total': 98,
        'missing_unprovided_dlc1': len(EXPECTED['dlc1']),
        'missing_unprovided_dlc2': len(EXPECTED['dlc2']),
        'expected_eventual_unique_missions': 147,
    }
    # Offline texts are authoritative for the original 89. Nine additional
    # missions use their original online texts, not community placeholders.
    titles = dict(offline_metadata)
    titles.update({mid: online_metadata[mid] for mid in online if mid not in titles})
    return offline, online, titles, evidence


def cache_signature(root: Path) -> str:
    """Invalidates resume when *any* shared mission converter changes."""
    parts = (mission_converter_source_digest(root),
             sha((root/'components/missions/tools/build_original_campaign_zip_r164.py').read_bytes()),
             sha((root/'tools/build_online_extra_missions.py').read_bytes()),
             sha((root/'tools/edf41_online_98_reference.json').read_bytes()))
    return sha(''.join(parts).encode('ascii'))


def write_atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.partial')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def source_safe_summary(rows: list[dict], evidence: dict, archive_sha: str) -> dict:
    """No game script, original name literal, actor XYZ, or text in shareable result."""
    friends = [r['friend_spawn_contract'] for r in rows]
    nav = [r['mission_nav_source_contract'] for r in rows]
    move = [r['movement_script_parity_contract'] for r in rows]
    movement_types = ('SetAiMoveSpeed', 'SetAiRoute', 'SetAiPath')
    return {
        'schema': SCHEMA,
        'source': 'USER_SUPPLIED_ORIGINAL_EDF41_CAMPAIGN_ZIP',
        'source_archive_sha256': archive_sha,
        'original_roster_evidence': evidence,
        'converted_mission_count': len(rows),
        'source_qualified_static_maps': sum(n['source_map_status']=='STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC' for n in nav),
        'source_ready_for_diagnostic_HKT_probe': sum(n['source_mission_map_and_RMPA_ready_for_native_HKT_probe'] for n in nav),
        'original_named_NPC_spawn_points_qualified': sum(len(n['source_static_friend_spawns_uniquely_matching_mission_RMPA']) for n in nav),
        'original_friend_native_sites': sum(f.get('friend_native_sites_total', 0) for f in friends),
        'native_movement_sites': sum(m['native_movement_sites_total'] for m in move),
        'active_AC_movement_calls': sum(m['active_AC_movement_calls'] for m in move),
        'dormant_movement_sites': sum(m['dormant_unemitted_source_movement_sites'] for m in move),
        'static_route_path_names_preserved': sum(m['active_route_and_path_static_names_verified'] for m in move),
        'movement_by_call': {t: sum(m['active_by_native'].get(t,0) for m in move) for t in movement_types},
        'all_AC_source_checks_passed': len(rows)==98 and all(r['ok'] for r in rows),
        'original_BVM_and_RMPA_files_in_public_output': False,
        'DLC1_and_DLC2_source_converted': False,
        'NAV_terrain_collision_and_EDF6_runtime_verified': False,
        'full_147_both_modes_product_qualified': False,
    }


def run(zip_path: Path, out: Path, work: Path, *, public_summary: Path | None = None) -> dict:
    root = ROOT
    script_hash = cache_signature(root)
    with ZipFile(zip_path) as archive:
        if bad := archive.testzip():
            raise ValueError(f'integrity failure in original ZIP member: {bad}')
        source = ZipMissionSource(archive)
        offline, online, titles, evidence = read_original_roster(source)
        archive_hash = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        rows = []
        for index, mid in enumerate(online, 1):
            raw_text = titles[mid]
            title = str(raw_text[2]).strip() if len(raw_text)>2 else mid
            desc = str(raw_text[3]) if len(raw_text)>3 else ''
            metadata_hash = sha(json.dumps({'id':mid, 'title':title, 'description':desc},
                                           ensure_ascii=False, sort_keys=True).encode('utf-8'))
            cache = out/'_rows'/f'{mid}.json'
            if cache.is_file():
                try:
                    cached = json.loads(cache.read_text(encoding='utf-8'))
                    if reusable(cached, source, out, script_hash, metadata_hash):
                        print(f'[original EDF4.1 campaign {index}/98] {mid}: CACHE HIT', flush=True)
                        rows.append(cached)
                        continue
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            print(f'[original EDF4.1 campaign {index}/98] {mid}: converting', flush=True)
            row = build_one('campaign', mid, title, desc, source.read, source.has, out, work)
            row['script_sha256'] = script_hash
            row['metadata_input_sha256'] = metadata_hash
            before = original_before_fingerprints(source, mid)
            if before is None or bool(before) != bool(row['before']):
                raise ValueError(f'{mid}: original BEFORE pair changed during source conversion')
            row.update(before)
            if not row['ok']:
                raise ValueError(f'{mid}: original EDF4.1 source produced unqualified AC')
            write_atomic_json(cache, row)
            rows.append(row)
    if [r['id'] for r in rows] != online:
        raise ValueError('converted campaign report order differs from original online MissionList')
    result = source_safe_summary(rows, evidence, archive_hash)
    if not result['all_AC_source_checks_passed']:
        raise ValueError('original 98 campaign conversion failed final source checks')
    write_atomic_json(out/'R164_ORIGINAL_CAMPAIGN_PRIVATE_SOURCE_REPORT.json',
                      {'schema':SCHEMA, 'rows': rows, 'summary': result, 'offline_order': offline,
                       'online_order': online})
    if public_summary:
        write_atomic_json(public_summary, result)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--mission-zip', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--work', type=Path)
    ap.add_argument('--public-summary', type=Path)
    args = ap.parse_args()
    run(args.mission_zip.resolve(), args.out.resolve(),
        (args.work or (args.out/'_work')).resolve(),
        public_summary=args.public_summary.resolve() if args.public_summary else None)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
