"""Carry EDF4.1 SK vertex materials and tangent inputs through the FMB mass buffer."""

from __future__ import annotations

from dataclasses import dataclass
import struct

import numpy as np

from sk_terrain import Shfb


MASS_BYTES = 80
MARKER = 0x534B3431
VERSION = 1
FIELD_MODE = 41
LOD_FIELD_MODE = 44      # maps/shaders/sk_field_render.hlsl with EDF6's stock vertex shader
MAX_LAYERS = 16
VERTEX_BYTES = 40
MATERIAL_BYTES = MASS_BYTES * 2


@dataclass(frozen=True)
class BlockInputs:
    layers: tuple[int, ...]
    vertices: bytes

    def mass_records(self, origin: tuple[float, float, float], materials: tuple[bytes, ...], *,
                     block_origin: tuple[float, float] | None = None,
                     geometry: np.ndarray | None = None) -> bytes:
        version = VERSION if geometry is None else VERSION + 1
        header = struct.pack('<3I3f', MARKER, version, len(self.layers), *origin)
        suffix = b''
        if geometry is not None:
            if geometry.shape != (33, 33, 6) or block_origin is None:
                raise ValueError('Invalid source LOD block geometry')
            header += struct.pack('<2f', *block_origin)
            # Two vertices per native element, in aligned four-component rows.
            # This keeps position and normal as independent structured loads.
            records = np.zeros((545, 5, 4), dtype='<f4')
            points = np.zeros((1090, 6), dtype='<f4')
            points[:1089] = geometry.reshape(1089, 6)
            records[:, 0, :3] = points[::2, :3]
            records[:, 1, :3] = points[::2, 3:]
            records[:, 2, :3] = points[1::2, :3]
            records[:, 3, :3] = points[1::2, 3:]
            suffix = records.tobytes()
        return header.ljust(MASS_BYTES, b'\0') + self.vertices + b''.join(materials[i] for i in self.layers) + suffix


def pack_material(projections, slices) -> bytes:
    """Store the three EDF4.1 projections as actual affine row coefficients."""
    if len(projections) != 3 or len(slices) != 3:
        raise ValueError('SHFB material needs base, detail and normal descriptors')
    data = b''.join(np.asarray(rows, dtype='<f4').reshape(2, 4).tobytes() for rows in projections)
    data += struct.pack('<3I', *(0xffffffff if index is None else index for index in slices))
    return data.ljust(MATERIAL_BYTES, b'\0')


def load_blocks(raw: bytes, field: Shfb) -> dict[tuple[int, int], BlockInputs]:
    """Keep the source block's own alpha order, half weights and tangent sample heights."""
    bx, bz = field.block_cells
    blocks_x, blocks_z = field.blocks
    field_at, pairs_at, pair_count = struct.unpack_from('<3I', raw, 0x50)
    block_at = struct.unpack_from('<I', raw, 0x38)[0]
    w, h = field.width, field.height
    height_bits = np.frombuffer(raw, '<u4', w * h, field_at).astype('<u2')
    pairs = np.frombuffer(raw, '<u2', pair_count * 2, pairs_at).reshape(-1, 2)
    vertices_per_block = (bx + 1) * (bz + 1)
    if (bx, bz) != (32, 32) or len(field.layers) > MAX_LAYERS:
        raise ValueError('SHFB does not match the shader block format')

    output = {}
    for k in range(blocks_x * blocks_z):
        at = block_at + k * 32
        cx, cz, layers_rel, n_layers, start_rel, n_vertices = struct.unpack_from('<2IiIiI', raw, at + 8)
        if (cx, cz) != (bx, bz):
            continue
        if not 0 < n_layers <= MAX_LAYERS or n_vertices != vertices_per_block:
            raise ValueError(f'SHFB block {k} has invalid source alpha dimensions')
        layers = tuple(int(v) for v in np.frombuffer(raw, '<u4', n_layers, at + layers_rel))
        if len(set(layers)) != n_layers or any(v >= len(field.layers) for v in layers):
            raise ValueError(f'SHFB block {k} has invalid material indices')
        starts = np.frombuffer(raw, '<u4', n_vertices, at + start_rel).astype(np.int64)
        ends = np.minimum(np.append(starts[1:], starts[-1] + n_layers + 1), starts + n_layers + 1)
        if (ends <= starts).any() or ends.max() > pair_count:
            raise ValueError(f'SHFB block {k} has invalid paint runs')

        # A record carries sixteen source half weights and four more halfwords.
        # Two records occupy one extra 80-byte element of the native buffer.
        data = np.zeros((n_vertices + n_vertices % 2, VERTEX_BYTES // 2), dtype='<u2')
        processed = np.zeros(n_vertices, dtype=bool)
        for offset in range(n_layers + 1):
            vertices, = np.nonzero((starts + offset < ends) & ~processed)
            selected = pairs[starts[vertices] + offset]
            slots, weight_bits = selected.T
            accepted = (weight_bits.view('<f2') > 0) & (slots < n_layers)
            indices, slots = vertices[accepted], slots[accepted]
            if (data[indices, slots] != 0).any():
                raise ValueError(f'SHFB block {k} repeats a material in one paint run')
            data[indices, slots] = weight_bits[accepted]
            processed[vertices[~accepted]] = True

        if (data[:n_vertices, :MAX_LAYERS] == 0).all(axis=1).any():
            raise ValueError(f'SHFB block {k} has a vertex with no positive source weight')
        block_z, block_x = divmod(k, blocks_x)
        zz, xx = np.indices((bz + 1, bx + 1), dtype=np.int64)
        xx = xx.ravel() + block_x * bx
        zz = zz.ravel() + block_z * bz
        # The source VS looks up the centre and the +4 m X/Z neighbours
        # in the actual half-float buffer. It clamps at dimensions minus 3.
        for dest, (dx, dz) in enumerate(((0, 0), (2, 0), (0, 2)), start=16):
            indices = np.minimum(zz + dz, h - 3) * w + np.minimum(xx + dx, w - 3)
            data[:n_vertices, dest] = height_bits[indices]
        output[block_z, block_x] = BlockInputs(layers, data.tobytes())
    if not output:
        raise ValueError('SHFB does not contain any drawable shader blocks')
    return output
