"""Rebuild EDF6 MAE and pair it with the installed EDF4.1 weather textures."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAPS = ROOT / 'components/maps'
sys.path.append(str(MAPS / 'tools'))

import map_legacy
import rmpa_legacy
import source_weather_sgo_b02 as source_sgo
from source_weather_mae_b02 import assemble
from source_weather_rmpa import load_historical_bridge, original_rect_to_r1e_bridge_json, source_move_limit_lineage
from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES, sha


def build_weather(source: ArchiveSet, stage: Path, scenes: dict) -> dict:
    vendor = MAPS / 'vendor/weather'
    bridge, compiler = source_sgo._load_r74(vendor)
    build_rmpa = load_historical_bridge(vendor)
    jobs = {}
    for map_name in sorted(ORIGINAL_MAP_FAMILIES):
        mac = source.read(f'MAP/{map_name}.MAC')
        mac_sha = scenes['maps'][map_name]['source_sha256']
        profiles = source_sgo.extract(mac, None, mac_sha256=mac_sha)
        _, members = map_legacy.parse_marc_lenient(mac)
        source_doc, _ = rmpa_legacy.decode5(dict(members)['map.rmpa'])
        rmpa = build_rmpa(original_rect_to_r1e_bridge_json(source_doc))
        target_doc, _ = rmpa_legacy.decode6(rmpa)
        source_move_limit_lineage(source_doc, target_doc)
        area = map_name.lower() + '.rmpa'
        for profile in profiles.values():
            stem = f'{map_name}_{profile.name}'
            rab_path = f'MAP/{stem}.RAB'
            try:
                rab = source.read(rab_path)
                compiled = source_sgo.compile_source_dsgo(profile, area, bridge, compiler)
                mae, evidence = assemble(
                    rmpa, sha(rmpa), area, compiled, rab, weather=profile.name,
                    expected_rab_sha=sha(rab), envmap_texture=profile.members['EnvmapTexture'],
                )
            except (KeyError, ValueError, RuntimeError) as error:
                raise ValueError(f'{stem}: source weather qualification failed: {error}') from error
            (stage / f'MAP/{stem}.MAE').write_bytes(mae)
            (stage / rab_path).write_bytes(rab)
            jobs[stem] = {**evidence, 'source_archive': Path(source.entries[rab_path][0].path).name}
        print(f'[weather] {map_name}: {len(profiles)} source pairs', flush=True)

    return {'pairs': jobs, 'count': len(jobs), 'runtime': 'NOT_TESTED'}
