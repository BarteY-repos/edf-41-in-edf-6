"""Replay R227/R228 terrain, vegetation and render archives from installed EDF4.1."""
from __future__ import annotations

import argparse
import json
import sys
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend(str(ROOT / path) for path in ('components/maps/pylib', 'components/missions/tools'))

from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES, sha

import build_pool
import bigmap
import fmb
import fmex
import legacy_assets
import map_legacy
import numpy as np
import rmpa_legacy
import sk_map
import sk_normal_inputs
import sk_shader_data
import sk_terrain
import sk_uv


def verify_full_lattice(doc: fmb.Fmb, field: sk_terrain.Shfb, raw: bytes,
                        origin: tuple[float, float, float], source_vertices: np.ndarray | None = None,
                        procedural_lod: bool = False) -> dict:
    """Compare decoded FMB geometry against the original draw blocks and height-buffer reads."""
    ox, oy, oz = origin
    cx, cz = field.cell
    blocks_off = struct.unpack_from('<I', raw, 0x38)[0]
    nx, nz = field.blocks
    bx, bz = field.block_cells
    source_blocks = {(i // nx, i % nx) for i in range(nx * nz)
                     if struct.unpack_from('<2I', raw, blocks_off + 32 * i + 8) == (bx, bz)}
    cells = np.zeros(((max(z for z, _ in source_blocks) + 1) * bz,
                      (max(x for _, x in source_blocks) + 1) * bx), dtype=bool)
    samples = np.zeros((cells.shape[0] + 1, cells.shape[1] + 1), dtype=bool)
    source_heights = (field.heights.astype(np.float64) + oy).astype(np.float32)
    for leaf in doc.leaves.values():
        mesh, = leaf.meshes
        step_x, step_z, cols, rows, x0, z0, _, _ = mesh.grid
        if (step_x, step_z) != (cx, cz):
            raise ValueError('FMB simplified the original SK cell size')
        c0, r0 = round((x0 - ox) / cx), round((z0 - oz) / cz)
        i1, j1 = r0 + rows, c0 + cols
        if (r0 % bz or c0 % bx or (rows, cols) != (bz, bx)
                or (r0 // bz, c0 // bx) not in source_blocks):
            raise ValueError('FMB leaf is outside the original field')
        coverage = cells[r0:i1, c0:j1]
        if coverage.any() or len(mesh.indices) != 6 * coverage.size:
            raise ValueError('FMB duplicates or omits original field triangles')
        # Expand the original strip independently, retaining the shared diagonal.
        indices = np.asarray(mesh.indices).reshape(rows, cols, 6)
        upper_left = (np.arange(rows)[:, None] * (cols + 1) + np.arange(cols)[None, :])
        native_strip = upper_left[:, :, None] + np.asarray([0, 1, cols + 1, 1, cols + 2, cols + 1])
        expected_indices = np.arange(indices.size).reshape(indices.shape) if procedural_lod else native_strip
        if not np.array_equal(indices, expected_indices):
            raise ValueError('FMB changed the diagonal of the full-detail SHFB draw strip')
        coverage[:] = True
        checked = np.asarray(leaf.verts, dtype=np.float32)
        if procedural_lod:
            source_block = source_vertices[r0:i1 + 1, c0:j1 + 1].reshape(-1, 6)
            if not np.array_equal(checked, source_block[native_strip.reshape(-1)]):
                raise ValueError('Expanded FMB draw stream lost native positions or normals')
            count = rows * cols
            data_at = mesh.weight_off + count * sk_shader_data.MASS_BYTES
            _, version, layers = struct.unpack_from('<3I', leaf.blob, data_at)
            pos = data_at + (1 + 545 + 2 * layers) * sk_shader_data.MASS_BYTES
            native_geometry = np.frombuffer(leaf.blob, dtype='<f4', offset=pos, count=545 * 20).reshape(545, 5, 4)
            pairs = native_geometry[:, :4, :3].reshape(1090, 6)
            checked = pairs[:1089].reshape(rows + 1, cols + 1, 6)
            if version != 2 or not np.array_equal(checked.reshape(-1, 6), source_block):
                raise ValueError('LOD vertex buffer lost original source geometry')
        else:
            checked = checked.reshape(rows + 1, cols + 1, 6)
        xyz = checked[:, :, :3]
        iy, ix = np.meshgrid(np.arange(r0, i1 + 1), np.arange(c0, j1 + 1), indexing='ij')
        src_y = np.minimum(iy, field.height - 3)
        src_x = np.minimum(ix, field.width - 3)
        expected = np.stack((ox + ix * cx, source_heights[src_y, src_x], oz + iy * cz), axis=-1).astype(np.float32)
        if source_vertices is None:
            if not np.array_equal(xyz, expected):
                raise ValueError('FMB heights or coordinates differ from the original full lattice')
        else:
            if not np.array_equal(xyz[:, :, 1], expected[:, :, 1]):
                raise ValueError('Original shader heights differ from the source grid')
            if not np.array_equal(checked, source_vertices[r0:i1 + 1, c0:j1 + 1]):
                raise ValueError('FMB did not preserve the original shader positions and base normals')
        samples[iy, ix] = True
    if not cells.all() or not samples.all():
        raise ValueError('FMB omitted some of the original field')
    return {'samples': samples.size, 'cells': cells.size, 'triangles': 2 * cells.size,
            'step_m': [cx, cz], 'source_strip_diagonal': 'B-C', 'source_blocks': len(source_blocks),
            'draw_extent_xz_m': [cells.shape[1] * cx, cells.shape[0] * cz],
            'source_height_sample_count': field.width * field.height,
            'source_shader_vertex_readback': source_vertices is not None}


def verify_authored_uv(fmb_data: bytes, field: sk_terrain.Shfb, origin: tuple[float, float, float], extent) -> dict:
    """Read the actual output orientation records and check the source affine projections."""
    at = struct.unpack_from('<I', fmb_data, 0x10)[0]
    count, material_off, orientation_count, orientation_off = struct.unpack_from('<4I', fmb_data, at)
    if count != len(field.layers) or orientation_count == 0:
        raise ValueError('FMB did not preserve the source material table')
    lo, hi = field.lowest + origin[1], field.highest + origin[1]
    dx, dz = extent
    corners = np.asarray([(origin[0] + x, y, origin[2] + z, 1)
                          for x in (0, dx) for y in (lo, hi) for z in (0, dz)])
    max_error = 0.0
    checked = 0
    for index, layer in enumerate(field.layers):
        pair = struct.unpack_from('<2I', fmb_data, at + material_off + index * 0x50)
        for texture, orientation in zip(layer.color_settings, pair):
            if orientation >= orientation_count:
                raise ValueError('FMB layer refers beyond its orientation table')
            binary = struct.unpack_from('<8f', fmb_data, at + orientation_off + orientation * 0x20)
            source_rows = sk_uv.source_rows(texture, origin)
            target_rows = sk_uv.target_rows(binary)
            max_error = max(max_error, float(np.abs(corners @ (source_rows - target_rows).T).max()))
            checked += 1
    if not checked or max_error > 0.0002:
        raise ValueError(f'FMB projection differs from source after binary float rounding: {max_error}')
    return {'authored_affine_projections': checked, 'maximum_corner_uv_delta': max_error}


def _build_map(root: Path, stage: Path, name: str, step_samples: int, authored_uv: bool, vertex_readback,
               source_shader: bool, source_lod: bool) -> dict:
    source, rows = ArchiveSet(root), {}
    vertex_report = (json.loads((vertex_readback / 'SOURCE_SK_VERTEX_READBACK.json').read_bytes())
                     if vertex_readback else None)
    mac_path, rab_path = f'MAP/{name}.MAC', f'MAP/{name}.RAB'
    original_mac, original_rab = source.read(mac_path), source.read(rab_path)
    converted = bigmap.Marc.parse(map_legacy.mac_from_legacy(original_mac, scene_sgos='edf6'))
    cables = map_legacy.cable_graph(converted.get('map.mapb'))
    converted.files = [
        (member, rmpa_legacy.rmpa_from_legacy(data, cables)) if member.lower().endswith('.rmpa')
        else (member, map_legacy.trb_from_legacy(data)) if member.lower().endswith('.trb')
        else (member, data) for member, data in converted.files
    ]
    shfb = converted.get(sk_map.find_shfb(converted))
    field = sk_terrain.parse(shfb)
    origin = sk_map.field_origin(converted.get('map.mapb'), sk_map.find_shfb(converted))
    vertices = None
    if vertex_report is not None:
        record = vertex_report['maps'][name]
        raw = (vertex_readback / f'{name}.vertices').read_bytes()
        if (sha(shfb) != record['shfb_sha256'] or sha(raw) != record['positions_and_normals_sha256']
                or record['samples'] != 1025 * 1025):
            raise ValueError(f'{name}: shader readback does not match the original field')
        capture = np.frombuffer(raw, dtype='<f4').reshape(1025, 1025, 6)
        vertices = np.concatenate((capture[:, :, 3:] + np.asarray(origin, dtype=np.float32),
                                   capture[:, :, :3]), axis=2)
    vegetation = sk_terrain.vegetation(shfb, field.extent[0])
    normals = sk_normal_inputs.read_normals(field, converted.files, original_rab)
    converted_rab = legacy_assets.convert_archive(original_rab, map_part=True)
    terrain = sk_map.terrain(converted, converted_rab, None, name, step_samples=step_samples,
                             authored_uv=authored_uv, source_vertices=vertices, source_shader=source_shader,
                             authored_normals=normals if source_shader else None, source_lod=source_lod)
    rendered_mac = terrain.mac.build()
    fmb_doc = fmb.parse(terrain.fmb)
    if fmb.build(fmb_doc) != terrain.fmb:
        raise ValueError(f'{name}: complete FMB roundtrip changed bytes')
    groups = fmex.read_table2(terrain.fmb)
    at = int.from_bytes(terrain.fmb[0x18:0x1C], 'little')
    if terrain.fmb[at:at + len(vegetation.jitters)] != vegetation.jitters:
        raise ValueError(f'{name}: vegetation jitter bytes changed')
    assets = {
        mac_path: rendered_mac, rab_path: terrain.rab,
        f'MAP/{sk_map.fmb_file(name)}': terrain.fmb,
    }
    for path, data in assets.items():
        (stage / path).write_bytes(data)
    table, count = struct.unpack_from('<2I', terrain.fmb, 0x20)
    shader_rows = sorted({struct.unpack_from('<3I', terrain.fmb, table + 28 * i) for i in range(count)})
    rows[name] = {
        'source_mac_sha256': sha(original_mac), 'source_rab_sha256': sha(original_rab),
        'files_sha256': {path: sha(data) for path, data in assets.items()},
        'shader_rows': shader_rows,
        'fmb_chunks': len(fmb_doc.chunks), 'vegetation_group_count': len(groups),
        'normal_texture': ('SOURCE_BC3' if normals else 'SOURCE_ABSENT') if source_shader
                          else 'R228_GENERATED_NEUTRAL_BC5',
        'authored_normal_input': None if normals is None else {
            'source_name': normals.source_name,
            'source_sha256': sha(normals.source_bytes),
            'bc3_array_sha256': sha(normals.bc3_array),
            'layer_slices': normals.layer_slices,
        },
    }
    if step_samples == 1:
        rows[name]['full_lattice_readback'] = verify_full_lattice(fmb_doc, field, shfb, origin, vertices, source_lod)
    if authored_uv:
        extent = rows[name].get('full_lattice_readback', {}).get('draw_extent_xz_m', field.extent)
        rows[name]['authored_color_uv_readback'] = verify_authored_uv(terrain.fmb, field, origin, extent)
    if source_shader:
        texture = [file for file in sk_normal_inputs.mdb.rab_read(terrain.rab).files
                   if file.name == f'{name.lower()}_normal.dds']
        expected = [] if normals is None else [normals.bc3_array]
        if [file.data for file in texture] != expected:
            raise ValueError(f'{name}: source BC3 differs after packing the map RAB')
        for leaf in fmb_doc.leaves.values():
            mesh, = leaf.meshes
            count = mesh.grid[2] * mesh.grid[3]
            header = mesh.weight_off + count * sk_shader_data.MASS_BYTES
            version = sk_shader_data.VERSION + int(source_lod)
            if struct.unpack_from('<2I', leaf.blob, header) != (sk_shader_data.MARKER, version):
                raise ValueError(f'{name}: packed FMB mass buffer lost source shader data')
            shader_table = struct.unpack_from('<I', terrain.fmb, 0x20)[0]
            shader_index = struct.unpack_from('<I', leaf.blob, mesh.base + 0x28)[0]
            mode = struct.unpack_from('<I', terrain.fmb, shader_table + shader_index * 28 + 4)[0]
            expected_mode = sk_shader_data.LOD_FIELD_MODE if source_lod else sk_shader_data.FIELD_MODE
            if mode != expected_mode:
                raise ValueError(f'{name}: packed FMB chose the wrong shader mode')
        rows[name]['source_shader_mass_blocks'] = len(fmb_doc.leaves)
        rows[name]['source_shader_mode'] = sk_shader_data.LOD_FIELD_MODE if source_lod else sk_shader_data.FIELD_MODE
    print(f'[terrain] {name}: {len(fmb_doc.chunks)} FMB chunks, {len(groups)} vegetation groups', flush=True)
    return rows[name]


def build_sk_visuals(source: ArchiveSet, stage: Path, *, step_samples: int = sk_map.STEP,
                     authored_uv: bool = False, vertex_readback: Path | None = None,
                     source_shader: bool = False, source_lod: bool = False, levels=None) -> dict:
    root = Path(source.handles[0].path).parent
    names = [name for name in sorted(ORIGINAL_MAP_FAMILIES)
             if name.startswith('SK_') and (levels is None or name in levels)]
    jobs = [(root, stage, name, step_samples, authored_uv, vertex_readback, source_shader, source_lod) for name in names]
    rows = dict(zip(names, build_pool.run(_build_map, jobs), strict=True))
    return {'maps': rows, 'renderer_runtime': 'NOT_TESTED', 'collision_built': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edf41', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--vertex-readback', type=Path, required=True,
                        help='Directory produced by read_sk_vertices.py')
    parser.add_argument('--source-shader', action='store_true', help='Emit source material and normal data for the SK shader')
    parser.add_argument('--source-lod', action='store_true')
    parser.add_argument('--map', action='append', choices=sorted(name for name in ORIGINAL_MAP_FAMILIES if name.startswith('SK_')))
    args = parser.parse_args()
    (args.output / 'MAP').mkdir(parents=True, exist_ok=False)
    report = build_sk_visuals(ArchiveSet(args.edf41), args.output, step_samples=1, authored_uv=True,
                              vertex_readback=args.vertex_readback, source_shader=args.source_shader,
                              source_lod=args.source_lod, levels=args.map)
    (args.output / 'SK_GEOMETRY_UV_READBACK.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
