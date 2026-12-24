#!/usr/bin/env python3
"""Verify hashes and coverage across the private integrated BETA147 stage."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def check(path: Path, expected: str) -> None:
    digest = sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(data)
    if digest.hexdigest() != expected:
        raise ValueError(f'file digest differs: {path}')


def verify(stage: Path) -> dict:
    report_file = stage / 'MISSION_SOURCE_REPORT.json'
    source = load(report_file)
    if source['installation_allowed'] or (stage / 'bundle.json').exists():
        raise ValueError('unqualified state appears installable')
    if source['counts'] != dict(campaign=98, dlc1=26, dlc2=23):
        raise ValueError('incomplete original mission roster')
    if any(not row['ok'] or row['engine_diagnostics']['warning'] or row['engine_diagnostics']['error']
           for row in source['rows']):
        raise ValueError('mission report has a warning or failed conversion')

    hashes = {
        **source['files_sha256'],
        **source['metadata']['files_sha256'],
        **{f'MAP/{name}.MAC': row['native_sha256'] for name, row in source['map_scenes']['maps'].items()},
    }
    for stem, row in source['weather']['pairs'].items():
        hashes[f'MAP/{stem}.MAE'] = row['mae_sha256']
        hashes[f'MAP/{stem}.RAB'] = row['rab_sha256']
    for name, row in source['map_visuals']['non_sk']['maps'].items():
        hashes[f'map_visuals/non_sk/MAP/{name}.RAB'] = row['native_sha256']
    hashes.update({f'map_visuals/sk/{path}': digest for path, digest in source['map_visuals']['sk']['shaders'].items()})
    for row in source['map_visuals']['sk']['maps'].values():
        hashes.update({f'map_visuals/sk/{path}': digest for path, digest in row['files_sha256'].items()})
    for path, digest in hashes.items():
        check(stage / path, digest)

    prereqs = source['runtime_prerequisites']
    for kind in ('objects', 'audio'):
        check(stage / prereqs[kind]['report'], prereqs[kind]['sha256'])
    check(stage / prereqs['compatibility']['path'], prereqs['compatibility']['sha256'])
    audio_report = stage / prereqs['audio']['report']
    audio = load(audio_report)
    for group in audio['groups']:
        for file in group['written']:
            check(audio_report.parent / file['path'], file['sha256'])

    object_report = stage / prereqs['objects']['report']
    objects = load(object_report)
    check(object_report.parent / 'objects.json', objects['objects_json_sha256'])
    for file in objects['written']:
        check(object_report.parent / 'objects' / file['path'], file['sha256'])

    return {
        'stage_report_sha256': sha256(report_file.read_bytes()).hexdigest(),
        'mission_counts': source['counts'],
        'mission_and_before_files': len(source['files_sha256']),
        'metadata_files': len(source['metadata']['files_sha256']),
        'source_weather_pairs': source['weather']['count'],
        'weather_profiles_required_by_mission_scripts': source['weather']['required_mission_profiles'],
        'mac_scenes': source['map_scenes']['map_count'],
        'non_sk_model_archives': source['map_visuals']['non_sk']['archives'],
        'sk_source_visuals': len(source['map_visuals']['sk']['maps']),
        'audio_files': audio['output_count'],
        'object_roots': objects['object_count'],
        'object_logical_files': objects['logical_file_count'],
        'object_packed_files_verified': len(objects['written']),
        'core_outputs_verified': len(hashes),
        'compatibility_dll_sha256': prereqs['compatibility']['sha256'],
        'runtime': source['runtime'],
        'installable': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    print(json.dumps(verify(parser.parse_args().stage), indent=2))
