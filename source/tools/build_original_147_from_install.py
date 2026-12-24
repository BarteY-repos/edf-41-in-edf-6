#!/usr/bin/env python3
"""Build a private BETA147 mission-script and map-scene stage from an EDF4.1 installation."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'components/missions/tools'))

from build_original_campaign_zip_r164 import read_original_roster
from build_raw_edf41_missions import (
    ArchiveSet, BEFORE_IDS, assert_order, build_one, edf41dlc, file_sha,
    mission_ids_from_list, sgo,
)
from build_source_map_scenes import build_scenes
from build_147_source_metadata import build_metadata, metadata
from build_source_weather import build_weather
from build_runtime_prerequisites import build_runtime_prerequisites
from build_non_sk_source_models import build_non_sk_models
from build_sk_shaders import build_shaders
from build_sk_source_visuals import build_sk_visuals
from read_sk_vertices import capture


def run(edf41: Path, edf6: Path, output: Path, *, object_cache: Path | None = None) -> dict:
    edf41, edf6, output = edf41.resolve(), edf6.resolve(), output.resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError('output must be a fresh path with an existing parent')
    if any(output.is_relative_to(root.resolve()) for root in (edf41, edf6)) or any(
        part.casefold() in {'mods', 'missionbundles'} for part in output.parts
    ):
        raise ValueError('the private source stage must be outside the game and mod roots')
    if object_cache is not None:
        object_cache = object_cache.resolve()
        if any(object_cache.is_relative_to(path) for path in (edf41, edf6, output)) or any(
            part.casefold() in {'mods', 'missionbundles'} for part in object_cache.parts
        ):
            raise ValueError('the generated object cache must be outside the game and output roots')

    story = ArchiveSet(edf41)
    retail = metadata.ArchiveSet(edf6)
    _, campaign, titles, roster_evidence = read_original_roster(story)
    dlc = edf41dlc.find(str(edf41))
    if set(dlc) != {'mp01', 'mp02'}:
        raise ValueError(f'expected both original mission DLCs, found {sorted(dlc)}')

    packs = [('campaign', campaign, titles, story.read, story.has)]
    for kind, mount in (('dlc1', 'mp01'), ('dlc2', 'mp02')):
        archive = dlc[mount]
        ids = mission_ids_from_list(archive.read('MISSION/MISSIONLIST.SGO'))
        assert_order(kind, ids)
        texts = sgo.plain(sgo.read(archive.read('MISSION/MISSIONTEXT.SGO'))[1])['table']
        packs.append((kind, ids, dict(zip(ids, texts, strict=True)), archive.read, archive.files.__contains__))

    if len({mid for _, ids, _, _, _ in packs for mid in ids}) != 147:
        raise ValueError('installed roster must contain 147 distinct mission IDs')

    with tempfile.TemporaryDirectory(prefix='.edf41_147_', dir=output.parent) as temp:
        scratch = Path(temp)
        stage, work = scratch / 'result', scratch / 'mission_work'
        rows = []
        expected_paths = set()
        for kind, ids, texts, read, has in packs:
            for index, mid in enumerate(ids, 1):
                print(f'[{kind} {index}/{len(ids)}] {mid}', flush=True)
                text = texts[mid]
                title = str(text[2]).strip() if len(text) > 2 else mid
                description = str(text[3]) if len(text) > 3 else ''
                row = build_one(kind, mid, title, description, read, has, stage, work)
                if not row['ok'] or row['before'] != (kind == 'campaign' and mid in BEFORE_IDS):
                    raise ValueError(f'{kind}/{mid}: failed script or BEFORE qualification')
                rows.append(row)

                target = Path(kind) / 'missions' / mid
                expected_paths.update(target / filename for filename in ('MISSION.AC', 'MISSION.RMPA'))
                if row['before']:
                    expected_paths.update(target / filename for filename in ('BEFORE.BVM', 'BEFORE.RMPA'))

        paths = {path.relative_to(stage) for path in stage.rglob('*') if path.is_file()}
        if paths != expected_paths:
            raise ValueError('built mission and BEFORE paths differ from the installed roster')
        files = {path.as_posix(): file_sha(stage / path) for path in sorted(paths)}
        report = {
            'schema': 'EDF41_BETA147_DIRECT_CPK_MISSION_STAGE_V1',
            'source_installation': str(edf41.resolve()),
            'source_campaign': roster_evidence,
            'counts': {kind: len(ids) for kind, ids, _, _, _ in packs},
            'before_missions': sorted(BEFORE_IDS),
            'runtime': 'NOT_TESTED',
            'installation_allowed': False,
            'files_sha256': files,
            'rows': rows,
        }
        report['map_scenes'] = build_scenes(story, stage)
        report['metadata'] = build_metadata(
            story, retail, dlc, {kind: ids for kind, ids, _, _, _ in packs}, stage, scratch
        )
        report['weather'] = build_weather(story, stage, report['map_scenes'])
        required_weather = {
            f"{contract['source_map_name']}_{contract['source_weather_literal']}".upper()
            for row in rows for contract in [row['mission_nav_source_contract']]
        }
        missing_weather = required_weather - report['weather']['pairs'].keys()
        if missing_weather:
            raise ValueError(f'original mission profiles missing qualified MAE/RAB: {sorted(missing_weather)}')
        report['weather']['required_mission_profiles'] = len(required_weather)
        visuals = stage / 'map_visuals'
        non_sk, sk = visuals / 'non_sk', visuals / 'sk'
        (non_sk / 'MAP').mkdir(parents=True)
        (sk / 'MAP').mkdir(parents=True)
        vertices = scratch / 'sk_vertices'
        capture(edf41, vertices)
        report['map_visuals'] = {
            'non_sk': build_non_sk_models(story, non_sk),
            'sk': build_sk_visuals(story, sk, step_samples=1, authored_uv=True, vertex_readback=vertices,
                                   source_shader=True, source_lod=True),
        }
        report['map_visuals']['sk']['shaders'] = build_shaders(
            edf6, sk, {tuple(row) for info in report['map_visuals']['sk']['maps'].values() for row in info['shader_rows']})
        report['runtime_prerequisites'] = build_runtime_prerequisites(
            edf41, edf6, stage, scratch, object_cache
        )
        (stage / 'MISSION_SOURCE_REPORT.json').write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
        )
        stage.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edf41', required=True, type=Path, help='installed EDF4.1 game root')
    parser.add_argument('--edf6', required=True, type=Path, help='installed EDF6 game root')
    parser.add_argument('--out', required=True, type=Path, help='new private source-stage directory')
    parser.add_argument('--object-cache', type=Path, help='optional local R6 build cache')
    args = parser.parse_args()
    report = run(args.edf41, args.edf6, args.out, object_cache=args.object_cache)
    print(json.dumps({'counts': report['counts'], 'files': len(report['files_sha256']),
                      'mac_scenes': report['map_scenes']['map_count'],
                      'metadata_files': len(report['metadata']['files_sha256']),
                      'source_weather_pairs': report['weather']['count'],
                      'non_sk_model_archives': report['map_visuals']['non_sk']['archives'],
                      'sk_visual_maps': len(report['map_visuals']['sk']['maps']),
                      'runtime_prerequisites': sorted(report['runtime_prerequisites']),
                      'runtime': report['runtime']}, indent=2))


if __name__ == '__main__':
    main()
