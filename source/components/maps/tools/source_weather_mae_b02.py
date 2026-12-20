#!/usr/bin/env python3
"""B02: assemble source-owned weather MAEs only from verified actual inputs.

The source RMPA is a required, SHA-pinned input.  This tool never synthesizes
local-cubemap geometry, copies stock EDF6 weather, or silently falls back.
Reuse the project's MARC, RMPA, DSGO and RAB implementations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'pylib'))
import bigmap  # noqa: E402
import dsgo  # noqa: E402
import mdb  # noqa: E402
import rmpa_legacy  # noqa: E402

from verify_weather_donor import check_bytes

HEX64 = re.compile(r'^[0-9a-f]{64}$')
AREA = re.compile(r'^[a-z0-9_]+\.rmpa$')


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_local_cubemap_rmpa(payload: bytes, expected_sha: str) -> dict:
    """Enforce the known EDF6 runtime crash guard at the source-MAE boundary.

    The megawiki documents an EDF+0x1135991 crash for weather RMPA whose
    *group* names are EnvmapArea / EnvmapCapture instead of local_cubemap.
    R199 recovered the actual R1E source-derived 540-byte RMPA: its shape
    and point group names are local_cubemap, while its *item* names are
    EDF41_GLOBAL_ENVMAP. Validating the item name was a false negative.
    """
    if not isinstance(expected_sha, str) or not HEX64.fullmatch(expected_sha):
        raise ValueError('an explicit source weather RMPA SHA256 is required')
    if sha(payload) != expected_sha:
        raise ValueError('source weather RMPA SHA256 mismatch')
    document, _ = rmpa_legacy.decode6(payload)
    shape_groups = [group for sec in document['shapes']['list']
                    for group in sec['items']]
    shapes = [shape for group in shape_groups for shape in group['items']]
    if (not shape_groups or not shapes or any(
            group.get('name') != 'local_cubemap' for group in shape_groups)
            or any(not shape.get('name') or shape.get('type') != 'Rectangle'
                   or not shape.get('data') for shape in shapes)):
        raise ValueError('source weather RMPA must have local_cubemap shape groups and real rectangle geometry')
    point_groups = [group for sec in document['points']['list']
                    for group in sec['items']]
    if not point_groups or any(
            group.get('name') != 'local_cubemap' for group in point_groups):
        raise ValueError('source weather RMPA must have local_cubemap spawn groups')
    spawns = [point for group in point_groups for point in group['items']]
    if not spawns:
        raise ValueError('source weather RMPA must contain real cubemap spawn points')
    if any(not point.get('name') for point in spawns):
        raise ValueError('source weather RMPA has unnamed cubemap spawn')
    return {'sha256': expected_sha, 'bytes': len(payload),
            'local_cubemap_shape_count': len(shapes), 'spawn_count': len(spawns)}


def verify_source_mae(mae: bytes, expected_area: str,
                      expected_rmpa_sha: str, *, weather: str | None = None) -> dict:
    if not isinstance(expected_area, str) or not AREA.fullmatch(expected_area):
        raise ValueError('invalid explicitly selected source weather RMPA area')
    arc = bigmap.Marc.parse(mae)
    names = [name.casefold() for name, _ in arc.files]
    if names != [expected_area, 'weathers.dsgo']:
        raise ValueError('weather MAE must contain only the source RMPA and weathers.dsgo')
    rmpa = arc.files[0][1]
    report = verify_local_cubemap_rmpa(rmpa, expected_rmpa_sha)
    raw_dsgo = arc.files[1][1]
    if expected_area.encode('utf-16le') not in raw_dsgo:
        raise ValueError('weather DSGO does not reference the embedded source RMPA area')
    if weather:
        doc = dsgo.parse(raw_dsgo)
        from verify_weather_donor import check_stock_profile
        # The already existing R74 builder emits the EDF6 type-2 profile blob.
        errs = check_stock_profile(doc, raw_dsgo, weather)
        if errs:
            raise ValueError('source weather profile ABI invalid: ' + '; '.join(errs))
    return report


def assemble_pre_rab_source_mae(rmpa: bytes, rmpa_sha: str, area: str,
                                compiled_dsgo: bytes, *, weather: str) -> tuple[bytes, dict]:
    """Reused source-MAE assembler when an ORIGINAL weather RAB is not staged.

    The resulting MAE is a verifiable *pre-RAB* product, not a source
    MAE+RAB pair or a complete shippable weather resource.
    """
    verify_local_cubemap_rmpa(rmpa, rmpa_sha)
    mae = bigmap.Marc(5, [(area, rmpa), ('weathers.dsgo', compiled_dsgo)]).build()
    geometry = verify_source_mae(mae, area, rmpa_sha, weather=weather)
    return mae, {
        'mae_sha256': sha(mae),
        'weather_rmpa': geometry,
        'source_mae_structure_and_abi_pass': True,
        'original_source_RAB_dependency_verified': False,
        'complete_weather_resource_pair': False,
        'installable': False,
    }


def assemble(mae_rmpa: bytes, rmpa_sha: str, area: str,
             compiled_dsgo: bytes, original_rab: bytes, *, weather: str,
             expected_rab_sha: str, envmap_texture: str) -> tuple[bytes, dict]:
    """Make a genuine two-block MAE; validate before returning any bytes."""
    verify_local_cubemap_rmpa(mae_rmpa, rmpa_sha)
    if not HEX64.fullmatch(expected_rab_sha) or sha(original_rab) != expected_rab_sha:
        raise ValueError('original source RAB SHA256 mismatch')
    archive = mdb.rab_read(original_rab)
    if not archive.files or envmap_texture.casefold() not in {
            member.name.casefold() for member in archive.files}:
        raise ValueError('original source RAB missing its source EnvmapTexture')
    mae, pre_rab = assemble_pre_rab_source_mae(
        mae_rmpa, rmpa_sha, area, compiled_dsgo, weather=weather)
    cubemap = pre_rab['weather_rmpa']
    structural = check_bytes(mae, original_rab, source_weather_profile=weather)
    if not structural['pass'] or structural['mode'] != 'source_weather':
        raise ValueError('existing source MAE/RAB validator failed: ' + str(structural['errors']))
    return mae, {'mae_sha256': sha(mae), 'rab_sha256': expected_rab_sha,
                 'weather_rmpa': cubemap, 'weather': weather,
                 'offline_structural_pass': True, 'runtime_pass': False}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--map', required=True)
    ap.add_argument('--weather', required=True)
    ap.add_argument('--weather-rmpa', type=Path, required=True)
    ap.add_argument('--weather-rmpa-sha256', required=True)
    ap.add_argument('--area', required=True)
    ap.add_argument('--dsgo', type=Path, required=True)
    ap.add_argument('--rab', type=Path, required=True)
    ap.add_argument('--rab-sha256', required=True)
    ap.add_argument('--source-envmap-texture', required=True)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    mae, report = assemble(args.weather_rmpa.read_bytes(), args.weather_rmpa_sha256,
                           args.area, args.dsgo.read_bytes(), args.rab.read_bytes(),
                           weather=args.weather, expected_rab_sha=args.rab_sha256,
                           envmap_texture=args.source_envmap_texture)
    expected_name = f'{args.map}_{args.weather}.MAE'
    if args.output.name != expected_name:
        raise ValueError(f'output must retain original source name {expected_name}')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(mae)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
