"""Build the dedicated EDF6 FieldRender shaders of the SK terrain (FMB mode 44).

Each file is the player's own stock EDF6 shader with one pixel program replaced: components/maps/shaders/
sk_field_render.hlsl, EDF4.1's SK material path. Windows' d3dcompiler_47.dll compiles it. Stock paths are not replaced.
"""
from __future__ import annotations

import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / path) for path in ('components/maps/vendor', 'components/maps/pylib',
                                              'components/missions/tools', 'components/missions/pylib')]

from build_raw_edf41_missions import cpk, crilayla
from edf6shader import dxbc
from edf6shader.shader_sgo import ShaderSgo

import sk_shader_data

SOURCE = ROOT / 'components/maps/shaders/sk_field_render.hlsl'
FOLDER = 'MAP/SHADER/DX11'
SLOT = ('Deferred', 0, 4)


def shader_names(fmb_rows) -> set[str]:
    """The files the FMB shader rows (materials, mode, phase) ask for."""
    return {f'MAP_FIELD_RENDER{count}_{mode}_14_{phase}.SGO' for count, mode, phase in fmb_rows}


def build_shaders(edf6: Path, output: Path, rows) -> dict[str, str]:
    """Write the shaders of `rows` under `output`; {path: sha256}."""
    archive = cpk.Cpk(str(edf6 / 'DX11.cpk'))
    index = {(folder.upper(), name.upper()): key for key in archive.index for folder, name in (key,)}

    def read(name: str) -> bytes:
        entry = archive.index[index[FOLDER, name]]
        with open(archive.path, 'rb') as file:
            file.seek(archive.base + int(entry['FileOffset']))
            data = file.read(int(entry['FileSize']))
        return crilayla.decompress(data) if int(entry['ExtractSize']) != int(entry['FileSize']) else data

    program = dxbc.compile_hlsl(SOURCE, 'ps_5_0')
    written = {}
    for count, mode, phase in sorted(rows):
        if mode != sk_shader_data.LOD_FIELD_MODE or phase not in (0, 1, 2):
            raise ValueError(f'unexpected SK shader row {count}, {mode}, {phase}')
        name, = shader_names([(count, mode, phase)])
        if (FOLDER, name) in index:
            raise ValueError(f'{name} exists in EDF6: the SK shader would replace it')
        # The stock far phase (2) has no normal texture; the SK program needs it and fades it itself, as 4.1 does.
        stock = ShaderSgo(read(f'MAP_FIELD_RENDER{count}_1_14_{int(phase == 1)}.SGO'))
        slot, = [item for item in stock.shaders if item.profile == 'ps_5_0' and item.path == SLOT]
        data = stock.repack({slot.id: program})
        for before, after in zip(stock.shaders, ShaderSgo(data).shaders, strict=True):
            if before.path != after.path or (before.data == after.data) == (before.id == slot.id):
                raise ValueError(f'{name}: the wrong shader changed')
        target = output / FOLDER / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written[f'{FOLDER}/{name}'] = sha256(data).hexdigest()
    return written
