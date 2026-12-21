"""Rebuild and verify non-SK base model archives from installed EDF4.1 CPKs."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / 'components/maps/pylib'))

import build_pool
import legacy_assets
import mdb
from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES, sha


def _build_map(root: Path, stage: Path, name: str) -> dict:
    source = ArchiveSet(root)
    path = f'MAP/{name}.RAB'
    original = source.read(path)
    converted = legacy_assets.convert_archive(original, map_part=True)
    before, after = mdb.rab_read(original), mdb.rab_read(converted)
    if before.version != 0x110 or before.version != after.version or before.folders != after.folders:
        raise ValueError(f'{path}: archive version or folders changed')
    if mdb.rab_write(after) != converted:
        raise ValueError(f'{path}: native archive failed exact readback')
    maps, textures = 0, 0
    for src, dst in zip(before.files, after.files, strict=True):
        if (src.name, src.folder, src.flag) != (dst.name, dst.folder, dst.flag):
            raise ValueError(f'{path}: identity, order or preload flags changed for {src.name}')
        if src.name.casefold().endswith('.dds'):
            if src.stored != dst.stored:
                raise ValueError(f'{path}: source texture bytes changed for {src.name}')
            textures += 1
            continue
        if not src.name.casefold().endswith('.mdb'):
            raise ValueError(f'{path}: unexpected archive member {src.name}')
        payload = mdb.cmpl_decompress(dst.stored)
        model = mdb.mdb_read(payload)
        if model.version != 0x20 or mdb.mdb_write(model) != payload:
            raise ValueError(f'{path}: native MDB failed exact readback for {src.name}')
        maps += 1
    (stage / path).write_bytes(converted)
    row = {'source_sha256': sha(original), 'native_sha256': sha(converted),
                  'converted_models': maps, 'source_dds_preserved': textures}
    print(f'[models] {name}: {maps} MDB, {textures} original DDS', flush=True)
    return row


def build_non_sk_models(source: ArchiveSet, stage: Path) -> dict:
    root = Path(source.handles[0].path).parent
    names = [name for name in sorted(ORIGINAL_MAP_FAMILIES) if not name.startswith('SK_')]
    rows = dict(zip(names, build_pool.run(_build_map, [(root, stage, name) for name in names]), strict=True))
    return {'archives': len(rows), 'maps': rows, 'renderer_runtime': 'NOT_TESTED'}
