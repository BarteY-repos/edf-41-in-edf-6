"""Build mode-specific metadata from the same CPKs as the BETA147 scripts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / 'components/metadata/tools'))

import build_edf41_missionpack_metadata as metadata

MODES = ('OFFLINE', 'ONLINE')


def build_metadata(story, retail, dlc: dict, roster: dict[str, list[str]],
                   stage: Path, scratch: Path) -> dict:
    config = retail.read('DEFAULTPACKAGE/CONFIG.SGO')
    offline_ids = metadata.mission_ids(story.read('MISSION/MISSIONLIST.SGO'))
    online_ids = metadata.mission_ids(story.read('MISSION/ONLINEMISSIONLIST.SGO'))
    balance = {'campaign': story.read('DEFAULTPACKAGE/CONFIG.SGO'),
               'dlc1': dlc['mp01'].read('PACKAGE.SGO'), 'dlc2': dlc['mp02'].read('PACKAGE.SGO')}
    counts = {}
    additions = {}
    stock_images = {
        mode: retail.read(f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB') for mode in MODES
    }

    def localized_rows(read, text_name, ids, app_id):
        raw = read(f'MISSION/{text_name}.SGO')
        text_rows = metadata.sgo.plain(metadata.sgo.read(raw)[1])['table']
        localized, _ = metadata._patch_text_rows(text_rows, None, app_id)
        return {locale: dict(zip(ids, rows, strict=True)) for locale, rows in localized.items()}

    for kind, cfg in metadata.PACKS.items():
        ids = roster[kind]
        if kind == 'campaign':
            if ids != online_ids:
                raise ValueError('campaign metadata order differs from installed online roster')
            raw_thumbs = {mid: story.read(f'MISSION/{mid}/IMAGE.DDS') for mid in ids}
            offline = localized_rows(story.read, 'MISSIONTEXT', offline_ids, None)
            online = localized_rows(story.read, 'ONLINEMISSIONTEXT', online_ids, None)
            text = {
                'OFFLINE': {locale: online[locale] | offline[locale] for locale in metadata.LOCALES},
                'ONLINE': online,
            }
        else:
            archive = dlc['mp01' if kind == 'dlc1' else 'mp02']
            if ids != metadata.mission_ids(archive.read('MISSION/MISSIONLIST.SGO')):
                raise ValueError(f'{kind}: metadata order differs from installed DLC roster')
            raw_thumbs = metadata._raw_source_thumbs(
                archive.read('MISSION/MISSIONIMAGE.RAB'), ids
            )
            localized = localized_rows(archive.read, 'MISSIONTEXT', ids, archive.app_id)
            text = dict.fromkeys(MODES, localized)

        thumbs = {mid: metadata._resize_dds(raw_thumbs[mid]) for mid in ids}
        pack_root = stage / kind / 'metadata'
        metadata._write(pack_root / 'CONFIG.SGO', metadata._mode_config(config, cfg, balance[kind]))
        counts[kind] = {}
        for mode in MODES:
            list_template = retail.read(f'MISSION/MISSIONLIST.{mode}.LIST.SGO')
            list_data, keys = metadata._list_bytes(list_template, ids, cfg)
            metadata._write(pack_root / f'{mode}.LIST.SGO', list_data)
            for locale in metadata.LOCALES:
                template = retail.read(f'MISSION/MISSIONLIST.{mode}.TXT.{locale}.SGO')
                rows = [text[mode][locale][mid] for mid in ids]
                metadata._write(pack_root / f'{mode}.TXT.{locale}.SGO', metadata._txt_bytes(template, rows))
            image = metadata._pack_image(pack_root / f'{mode}.IMAGE.RAB', keys, thumbs, ids)
            counts[kind][mode] = image['entries']
            for mid, key in zip(ids, keys, strict=True):
                entry = metadata.mission_thumbnail_rab.entry_name_from_display_key(key)
                additions[entry] = thumbs[mid]

    if len(additions) != 147 or len({key.casefold() for key in additions}) != 147:
        raise ValueError('expected 147 unique EDF4.1 thumbnail keys')
    override = stage / 'override' / 'MISSION'
    override.mkdir(parents=True)
    for mode, raw in stock_images.items():
        source = scratch / f'retail_{mode}.IMAGE.RAB'
        source.write_bytes(raw)
        merged = override / f'MISSIONLIST.{mode}.IMAGE.RAB'
        result = metadata.mission_thumbnail_rab.patch_rab(source, merged, additions)
        if (result['before_entries'], result['after_entries'],
                result['unchanged_payloads_verified']) != (147, 294, 147):
            raise ValueError(f'{mode}: unexpected stock and original artwork closure')

    paths = sorted([*stage.glob('*/metadata/*'), *override.iterdir()])
    if len(paths) != 47:
        raise ValueError(f'metadata file count differs from 3 packs and 2 base overrides: {len(paths)}')
    return {
        'slots_by_pack_and_mode': counts,
        'edf41_thumbnail_count': len(additions),
        'edf6_thumbnails_preserved_per_mode': 147,
        'localization': 'Original JA and EN. EN fallback for CN, KR and SC.',
        'runtime': 'NOT_TESTED',
        'files_sha256': {path.relative_to(stage).as_posix(): metadata.sha_file(path) for path in paths},
    }
