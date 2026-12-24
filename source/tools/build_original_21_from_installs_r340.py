#!/usr/bin/env python3
"""R340: rebuild the 21 real EDF4.1 mission scripts and 17 menu metadata files.

Only two retail game directories are inputs. Read assets from their installed
CPKs; never accept previously converted mission/stage archives. The output is
PRIVATE CONTENT, not yet a complete or installable MissionBundle: native maps,
source-paired weather, navigation, objects, audio and the DLL are separate gates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'components/missions/tools'),
                str(ROOT / 'components/missions/pylib'),
                str(ROOT / 'components/missions/community'),
                str(ROOT / 'components/metadata/tools')]
from build_raw_edf41_missions import (  # noqa: E402
    ArchiveSet as Edf41Archives, EXPECTED, build_one, mission_ids_from_list,
)
import build_edf41_missionpack_metadata as metadata  # noqa: E402

SCHEMA = 'EDF41_R340_DIRECT_CPK_21_MISSIONS_AND_METADATA_V1'
MAP_WEATHER = (
    ('M515', 'NW_HILLYCITY_LIGHT', 'EVENING'),
    ('M104', 'NW_HILLYCITY_LIGHT', 'CLOUDY2'),
    ('M105', 'NW_UNDERGROUND01', 'FINE'),
    ('M111_2', 'NW_HILLYCITY_LIGHT', 'FINE'),
    ('M116', 'NW_UNDERGROUND01', 'FINE'),
    ('M405', 'NW_HILLYCITY_LIGHT', 'SUNSET'),
    ('M124', 'NW_UNDERGROUND01', 'FINE'),
    ('M504', 'NW_UNDERGROUND01', 'FINE'),
    ('M603', 'NW_HILLYCITY_LIGHT', 'CLOUDY'),
    ('M122', 'NW_HILLYCITY_LIGHT', 'EVENING'),
    ('MP003', 'NW_HILLYCITY_LIGHT', 'SUNSET'),
    ('M132', 'IG_WRECKTOWN01', 'EVENING'),
    ('M144', 'NW_HILLYCITY_LIGHT', 'FINECLOUD'),
    ('M164', 'NW_HILLYCITY_LIGHT', 'CLOUDY2'),
    ('MP004', 'IG_WRECKTOWN01', 'EVENING'),
    ('M007', 'NW_HILLYCITY_LIGHT', 'CLOUDY2'),
    ('M146', 'IG_HORNETCAVE01', 'FINE'),
    ('M158', 'IG_HORNETCAVE01', 'FINE'),
    ('M304', 'NW_HILLYCITY_LIGHT', 'FINE'),
    ('M152', 'IG_WRECKTOWN01', 'EVENING'),
    ('M208', 'NW_HILLYCITY_LIGHT', 'CLOUDY'),
)
PILOTS = ('M146', 'M304')
MODES = ('OFFLINE', 'ONLINE')
SETMAP = re.compile(
    r'pushstr\s+"app:/Map/([^"\r\n]+)\.mac"\s*\n'
    r'\s*pushstr\s+"([^"\r\n]+)"\s*\n\s*cuscall0\s+100\s+// SetMap',
    re.IGNORECASE,
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def source_setmap(asm_path: Path) -> tuple[str, str]:
    """Re-attest the map and weather written in the original mission BVM."""
    text = asm_path.read_text(encoding='utf-8', errors='replace')
    matches = {(m.upper(), w.upper()) for m, w in SETMAP.findall(text)}
    if len(matches) != 1:
        raise ValueError(f'original mission SetMap is not uniquely static: {sorted(matches)}')
    return next(iter(matches))


def selected_ids(source) -> list[str]:
    """Pin the R337 roster, but prove its order and members from retail CPK."""
    offline = mission_ids_from_list(source.read('MISSION/MISSIONLIST.SGO'))
    online = mission_ids_from_list(source.read('MISSION/ONLINEMISSIONLIST.SGO'))
    nine = json.loads((ROOT / 'tools/edf41_online_98_reference.json').read_text(encoding='utf-8'))['nine']
    extras = {x['id'] for x in nine}
    if offline != EXPECTED['campaign'] or len(online) != 98 or len(set(online)) != 98:
        raise ValueError('EDF4.1 installed campaign roster does not match verified source')
    if set(online) != set(offline) | extras or [x for x in online if x in offline] != offline:
        raise ValueError('EDF4.1 original 98 online mission order drift')
    mapping = {mid: (name, weather) for mid, name, weather in MAP_WEATHER}
    if len(mapping) != 21:
        raise AssertionError('source reference contains duplicate mission IDs')
    ids = [mid for mid in online if mid in mapping]
    if ids != [row[0] for row in MAP_WEATHER]:
        raise ValueError('R337 21-mission selection no longer matches retail online order')
    for mid in ids:
        for suffix in ('MISSION.BVM', 'MISSION.RMPA', 'IMAGE.DDS'):
            if not source.has(f'MISSION/{mid}/{suffix}'):
                raise ValueError(f'{mid}: original installed source lacks {suffix}')
    return ids


def retail_preflight(source, retail) -> dict:
    ids = selected_ids(source)
    for name in sorted({row[1] for row in MAP_WEATHER}):
        for ext in ('MAC', 'MAD', 'RAB'):
            if not source.has(f'MAP/{name}.{ext}'):
                raise ValueError(f'EDF4.1 CPK missing original MAP/{name}.{ext}')
    for mode in MODES:
        for rel in [f'MISSION/MISSIONLIST.{mode}.LIST.SGO',
                    f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB'] + [
                        f'MISSION/MISSIONLIST.{mode}.TXT.{loc}.SGO'
                        for loc in metadata.LOCALES]:
            retail.read(rel)
        original = retail.read(f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB')
        entries = metadata.mission_thumbnail_rab.parse_rab_bytes(original)['entries']
        if len(entries) != 147:
            raise ValueError(f'EDF6 {mode} native image count differs from expected 147')
    stock_config = retail.read('DEFAULTPACKAGE/CONFIG.SGO')
    metadata._mode_config(stock_config, metadata.PACKS['campaign'], source.read('DEFAULTPACKAGE/CONFIG.SGO'))
    return {'EDF41_original_mission_count': len(ids),
            'EDF41_original_map_core_inputs': 12,
            'EDF6_original_stock_thumbnail_entries_per_mode': 147,
            'input_contract': 'INSTALLED_EDF41_AND_EDF6_CPK_ONLY'}


def build_metadata(source, retail, ids: list[str], dest: Path, scratch: Path) -> dict:
    """Rebuild from EDF6 retail templates + original EDF4.1 online art/text.

    R337's two original pilots were inserted ahead of 19 newer additions.
    Preserve that order to permit independent comparison with the old oracle.
    """
    original_order = mission_ids_from_list(source.read('MISSION/ONLINEMISSIONLIST.SGO'))
    text_rows = metadata.sgo.plain(metadata.sgo.read(
        source.read('MISSION/ONLINEMISSIONTEXT.SGO'))[1])['table']
    if len(text_rows) != len(original_order):
        raise ValueError('EDF4.1 online text/list cardinality mismatch')
    translated, provenance = metadata._patch_text_rows(text_rows, None, None)
    row_by_id = {mid: i for i, mid in enumerate(original_order)}
    localized = {loc: [translated[loc][row_by_id[mid]] for mid in ids]
                 for loc in metadata.LOCALES}
    from PIL import Image
    import io
    thumbs: dict[str, bytes] = {}
    for mid in ids:
        original = source.read(f'MISSION/{mid}/IMAGE.DDS')
        with Image.open(io.BytesIO(original)) as img:
            if img.size != (660, 330):
                raise ValueError(f'{mid}: original thumbnail is not 660x330')
        thumbs[mid] = metadata._resize_dds(original)
    cfg = metadata.PACKS['campaign']
    written: dict[str, dict] = {}

    def store(relative: str, raw: bytes) -> None:
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        written[relative] = {'bytes': len(raw), 'sha256': sha(raw)}

    store('metadata/CONFIG.SGO', metadata._mode_config(
        retail.read('DEFAULTPACKAGE/CONFIG.SGO'), cfg, source.read('DEFAULTPACKAGE/CONFIG.SGO')))
    for mode in MODES:
        ls, keys = metadata._list_bytes(
            retail.read(f'MISSION/MISSIONLIST.{mode}.LIST.SGO'), ids, cfg)
        store(f'metadata/{mode}.LIST.SGO', ls)
        for loc in metadata.LOCALES:
            data = metadata._txt_bytes(
                retail.read(f'MISSION/MISSIONLIST.{mode}.TXT.{loc}.SGO'),
                localized[loc])
            store(f'metadata/{mode}.TXT.{loc}.SGO', data)
        path = dest / 'metadata' / f'{mode}.IMAGE.RAB'
        info = metadata._pack_image(path, keys, thumbs, ids)
        written[f'metadata/{mode}.IMAGE.RAB'] = {
            'bytes': path.stat().st_size, 'sha256': info['sha256']}

        # Independently obtain the 147 unchanged commercial EDF6 image entries
        # from the *installed* retail Root.cpk. Never ship them with the builder.
        stock = scratch / f'retail_{mode}.IMAGE.RAB'
        stock.write_bytes(retail.read(f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB'))
        pilots = {metadata.mission_thumbnail_rab.entry_name_from_display_key(
            f'EDF41/{mid}'): thumbs[mid] for mid in PILOTS}
        with_pilots = scratch / f'with_pilots_{mode}.IMAGE.RAB'
        metadata.mission_thumbnail_rab.patch_rab(stock, with_pilots, pilots)
        additions = {metadata.mission_thumbnail_rab.entry_name_from_display_key(
            f'EDF41/{mid}'): thumbs[mid] for mid in ids if mid not in PILOTS}
        relative = f'override/MISSION/MISSIONLIST.{mode}.IMAGE.RAB'
        merged = dest / relative
        merged.parent.mkdir(parents=True, exist_ok=True)
        result = metadata.mission_thumbnail_rab.patch_rab(with_pilots, merged, additions)
        if (result['before_entries'] != 149 or result['after_entries'] != 168
                or result['unchanged_payloads_verified'] != 149):
            raise ValueError(f'{mode}: source artwork + 147 stock image closure failed')
        stock_entries = metadata.mission_thumbnail_rab.parse_rab_bytes(stock.read_bytes())['entries']
        expanded_entries = metadata.mission_thumbnail_rab.parse_rab_bytes(merged.read_bytes())['entries']
        if expanded_entries[:147] != stock_entries:
            raise ValueError(f'{mode}: retail EDF6 stock thumbnail bytes changed')
        written[relative] = {'bytes': merged.stat().st_size,
                             'sha256': metadata.sha_file(merged)}
    if len(written) != 17:
        raise ValueError(f'expected 17 actual metadata files, got {len(written)}')
    return {'written': written, 'count': 17, 'retail_stock_entries_preserved': 147,
            'original_EDF41_thumbnails': 21,
            'localization_provenance': provenance}


def run(edf41: Path, edf6: Path, out: Path | None) -> dict:
    if not edf41.is_dir() or not edf6.is_dir():
        raise ValueError('EDF4.1 and EDF6 installed game directories are both required')
    original = Edf41Archives(edf41)
    retail = metadata.ArchiveSet(edf6)
    attestation = retail_preflight(original, retail)
    report = {'schema': SCHEMA, 'status': 'PREFLIGHT_ONLY', 'inputs': attestation,
              'four_map_families': sorted({r[1] for r in MAP_WEATHER}),
              'nine_source_weather_profiles': sorted({f'{r[1]}_{r[2]}' for r in MAP_WEATHER}),
              'R337_21_original_source_roster': [r[0] for r in MAP_WEATHER],
              'runtime': 'NOT_TESTED', 'installation_allowed': False}
    if out is None:
        return report
    out = out.resolve()
    if out.exists() or out.is_symlink() or not out.parent.is_dir():
        raise ValueError('output must be a fresh path with an existing parent')
    if any(p.casefold() in ('mods', 'missionbundles') for p in out.parts):
        raise ValueError('refusing to write this unqualified stage inside Mods/MissionBundles')
    with tempfile.TemporaryDirectory(prefix='.edf41_r340_', dir=out.parent) as tmp:
        scratch = Path(tmp)
        stage = scratch / 'result'
        stage.mkdir()
        ids = [r[0] for r in MAP_WEATHER]
        online = mission_ids_from_list(original.read('MISSION/ONLINEMISSIONLIST.SGO'))
        original_text = metadata.sgo.plain(metadata.sgo.read(
            original.read('MISSION/ONLINEMISSIONTEXT.SGO'))[1])['table']
        if len(online) != len(original_text):
            raise ValueError('EDF4.1 online mission titles missing')
        names = dict(zip(online, original_text))
        converted = []
        for i, (mid, map_name, weather) in enumerate(MAP_WEATHER, 1):
            row_text = names[mid]
            title = str(row_text[2]).strip() if len(row_text) > 2 else mid
            desc = str(row_text[3]) if len(row_text) > 3 else ''
            print(f'[source {i}/21] {mid} : {map_name}_{weather}', flush=True)
            row = build_one('campaign', mid, title, desc, original.read, original.has,
                            stage, scratch / 'mission_work')
            if (not row['ok'] or row['validation']['errors'] or
                    row['validation']['warnings'] or row['before'] or
                    row['engine_diagnostics']['warning'] or row['engine_diagnostics']['error']):
                raise ValueError(f'{mid}: original mission conversion/validation failed')
            actual_map_weather = source_setmap(
                scratch / 'mission_work' / 'campaign' / mid / 'MISSION.asm')
            if actual_map_weather != (map_name, weather):
                raise ValueError(f'{mid}: live original source SetMap changed: '
                                 f'{actual_map_weather!r} != {(map_name, weather)!r}')
            row['original_map'] = map_name
            row['original_weather'] = weather
            converted.append(row)
        meta = build_metadata(original, retail, ids, stage, scratch)
        report.update({'status': '21_MISSIONS_AND_17_METADATA_FROM_LIVE_CPK__NOT_INSTALLABLE',
                       'source_AC_RMPA_count': 42, 'metadata': meta,
                       'rows': converted,
                       'maps_native_collision_weather_NAV': 'NOT_BUILT',
                       'objects_audio_compatibility_DLL': 'NOT_BUILT',
                       'missionbundle': 'NOT_BUILT',
                       'runtime': 'NOT_TESTED', 'installation_allowed': False})
        (stage / 'R340_DIRECT_CPK_BUILD_REPORT.json').write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        (stage / 'DO_NOT_INSTALL.txt').write_text(
            'Incomplete original-source conversion stage, not a MissionBundle.\n'
            'Native maps, source weather, NAV, objects, audio and plugin DLL still needed.\n',
            encoding='utf-8')
        os.rename(stage, out)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--edf41', required=True, type=Path, help='installed EDF4.1 game root')
    ap.add_argument('--edf6', required=True, type=Path, help='installed EDF6 game root')
    ap.add_argument('--out', type=Path, help='new PRIVATE content-stage directory')
    args = ap.parse_args()
    summary = run(args.edf41, args.edf6, args.out)
    print(json.dumps({'status': summary['status'], 'missions': len(MAP_WEATHER),
                      'metadata_files': summary.get('metadata', {}).get('count', 0),
                      'installation_allowed': False}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
