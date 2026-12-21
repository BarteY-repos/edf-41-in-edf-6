"""EDF4.1 SHFB terrain collision as donor-free EDF6 mesh inputs."""

from dataclasses import dataclass
import struct

import numpy as np

import map_legacy
from material_palette_sk import PaletteSpec, storage_userdata_config
import sgo
from source_mesh import SourceMesh


@dataclass(frozen=True)
class SkFieldCollision:
    name: str
    origin: tuple[float, float, float]
    cell: tuple[float, float]
    heights: np.ndarray
    materials: np.ndarray
    material_codes: tuple[int, ...]
    tile_cells: int = 20

    @classmethod
    def from_shfb(cls, name: str, origin: tuple[float, float, float], data: bytes):
        if data[:8] != b'MAPB\x03\0\0\0':
            raise ValueError('SHFB v3 source is required')
        width, height = struct.unpack_from('<2I', data, 8)
        cell = struct.unpack_from('<2f', data, 0x18)
        layer_offset, layer_count = struct.unpack_from('<2I', data, 0x3c)
        sample_offset = struct.unpack_from('<I', data, 0x50)[0]
        layers = []
        for index in range(layer_count):
            layer = layer_offset + index * 0x14
            relative = struct.unpack_from('<i', data, layer + 0x10)[0]
            config = {}
            if relative:
                pos = layer + relative
                if data[pos:pos + 8] != b'SGO\0\x02\x01\0\0':
                    raise ValueError('invalid SHFB material descriptor')
                config = sgo.load(data=data[pos:map_legacy.sgo_extent(data, pos)])
            material = config.get('material', 0)
            if type(material) is not int or not 0 <= material <= 255:
                raise ValueError('SHFB contact material does not fit the target surface-class field')
            layers.append(material)
        samples = np.frombuffer(data, dtype='<u2', count=2 * width * height, offset=sample_offset)
        samples = samples.reshape(height, width, 2)
        if samples[:, :, 1].max() >= layer_count or not all(c > 0 for c in cell):
            raise ValueError('SHFB contains an invalid contact sample')
        source = samples[:, :, 0].astype(np.uint32)
        # EDF41.exe 1266B0 uses the nonzero half sign, biased exponent and mantissa
        # directly for collision. IEEE subnormals are decoded differently by the GPU.
        height_bits = ((source & 0x8000) << 16) | ((((source >> 10) & 31) + 112) << 23) | ((source & 1023) << 13)
        height_bits[source == 0] = 0
        heights = height_bits.view(np.float32)
        # EDF41.exe EE0E2 ignores the triangle selector in the heightfield shape key.
        # The source material comes from sample (column, row) for both cell faces.
        values = np.asarray(layers, dtype=np.uint8)[samples[:-1, :-1, 1]]
        codes = tuple(int(value) for value in np.unique(values))
        return cls(name, origin, cell, heights, values, codes)

    @property
    def mesh_count(self) -> int:
        rows, cols = self.materials.shape
        return ((rows + self.tile_cells - 1) // self.tile_cells) * ((cols + self.tile_cells - 1) // self.tile_cells)

    @property
    def palette(self) -> PaletteSpec:
        return PaletteSpec(self.name, tuple(storage_userdata_config(code) for code in self.material_codes))

    def body_record(self) -> dict:
        # EDF41.exe 1266B0 installs a fixed body with filter 0x0F and these coefficients.
        return {
            'name': self.name,
            'material': {'friction': 0.8, 'restitution': 0.4, 'responseType': 1},
            'collidable': {'broadPhaseHandle': {'collisionFilterInfo': 0x0f, 'objectQualityType': 0}},
            'motion': {'type': 5, 'motionState': {'transform': (1, 0, 0, 0, 0, 1, 0, 0,
                                                               0, 0, 1, 0, 0, 0, 0, 1)}},
        }

    def meshes(self):
        nr, nc = self.materials.shape
        step = self.tile_cells
        ox, oy, oz = self.origin
        cx, cz = self.cell
        indices = np.searchsorted(self.material_codes, self.materials)
        for r0 in range(0, nr, step):
            r1 = min(r0 + step, nr)
            for c0 in range(0, nc, step):
                c1 = min(c0 + step, nc)
                iy, ix = np.meshgrid(np.arange(r0, r1 + 1), np.arange(c0, c1 + 1), indexing='ij')
                coords = np.stack((ox + ix * cx, self.heights[iy, ix] + oy, oz + iy * cz), axis=-1)
                width = c1 - c0 + 1
                a = ((iy[:-1, :-1] - r0) * width + (ix[:-1, :-1] - c0)).ravel()
                b, c, d = a + 1, a + width, a + width + 1
                # The original sampled-heightfield's always-false flip selects B--C.
                faces = np.stack((a, c, b, b, c, d), axis=1).reshape(-1, 3)
                tags = tuple(np.repeat(indices[r0:r1, c0:c1].ravel(), 2).tolist())
                yield SourceMesh(tuple(map(tuple, coords.reshape(-1, 3).tolist())),
                                 tuple(map(tuple, faces.tolist())), tags, 0.0, 'SHFB')
