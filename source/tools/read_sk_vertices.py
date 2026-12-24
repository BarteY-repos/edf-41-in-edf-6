"""Run EDF4.1's own SK terrain vertex shader on each map's height table and keep its positions and base normals.

The shader comes from the player's EDF41.exe. It runs on WARP, the software renderer of Windows (d3d11.dll), so no GPU,
driver or extra program is needed.
"""
from __future__ import annotations

import ctypes as c
import json
import struct
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / path) for path in ('components/maps/pylib', 'components/missions/tools')]

from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES

import bigmap
import map_legacy
import numpy as np
import sk_map

CELLS = 1024
SHADER_AT, SHADER_SIZE = 0x9C6030, 34428
SHADER_SHA256 = '0364577bbeee2d519f01455aca620d5569e3ecf805aeb06c911f787d336b4348'
VERTEX_BUFFER, CONSTANT_BUFFER, SHADER_RESOURCE, STREAM_OUTPUT = 1, 4, 8, 16


class _BufferDesc(c.Structure):
    _fields_ = [(name, c.c_uint) for name in ('bytes', 'usage', 'bind', 'cpu', 'misc', 'stride')]


class _Data(c.Structure):
    _fields_ = [('data', c.c_void_p), ('row', c.c_uint), ('slice', c.c_uint)]


class _Element(c.Structure):
    _fields_ = [('semantic', c.c_char_p)] + [(name, c.c_uint) for name in
                                             ('index', 'format', 'slot', 'offset', 'input_class', 'step')]


class _Capture(c.Structure):
    _fields_ = [('stream', c.c_uint), ('semantic', c.c_char_p), ('index', c.c_uint),
                ('start', c.c_ubyte), ('count', c.c_ubyte), ('slot', c.c_ubyte)]


def _call(obj, slot: int, *args, checked: bool = False):
    """Call method `slot` of a COM object; every argument is already a ctypes value."""
    table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
    kinds = [c.c_void_p if isinstance(arg, (c.Array, c._Pointer)) or arg is None else type(arg) for arg in args]
    values = [c.cast(arg, c.c_void_p) if kind is c.c_void_p and arg is not None else arg
              for kind, arg in zip(kinds, args)]
    result = c.WINFUNCTYPE(c.c_long if checked else None, c.c_void_p, *kinds)(table[slot])(obj, *values)
    if checked and result < 0:
        raise OSError(f'Direct3D 11 method {slot} failed: HRESULT {result & 0xffffffff:#x}')


class Reader:
    """A WARP device with the shader bound, reading its stream output."""

    def __init__(self, shader: bytes) -> None:
        self._objects = []
        self.device, self.context = c.c_void_p(), c.c_void_p()
        create = c.WinDLL('d3d11.dll', winmode=0x800).D3D11CreateDevice      # System32
        create.restype = c.c_long
        create.argtypes = [c.c_void_p, c.c_uint, c.c_void_p, c.c_uint, c.c_void_p, c.c_uint, c.c_uint,
                           c.c_void_p, c.c_void_p, c.c_void_p]
        result = create(None, 5, None, 0, None, 0, 7, c.byref(self.device), None, c.byref(self.context))
        if result < 0:
            raise OSError(f'Cannot start the Windows software renderer (WARP): HRESULT {result & 0xffffffff:#x}')
        self._objects += [self.device, self.context]
        code, size = c.create_string_buffer(shader, len(shader)), c.c_size_t(len(shader))
        vertex = self._new(12, code, size, None)
        element = (_Element * 1)(_Element(b'POSITION', 0, 16, 0, 0, 0, 0))
        layout = self._new(11, element, c.c_uint(1), code, size)
        captures = (_Capture * 2)(_Capture(0, b'NORMAL', 0, 0, 3, 0), _Capture(0, b'TEXCOORD', 0, 0, 3, 0))
        geometry = self._new(14, code, size, captures, c.c_uint(2), (c.c_uint * 1)(24), c.c_uint(1),
                             c.c_uint(0xffffffff), None)
        _call(self.context, 17, layout)
        _call(self.context, 24, c.c_uint(1))                    # points
        _call(self.context, 11, vertex, None, c.c_uint(0))
        _call(self.context, 23, geometry, None, c.c_uint(0))

    def _new(self, slot: int, *args) -> c.c_void_p:
        out = c.c_void_p()
        _call(self.device, slot, *args, c.pointer(out), checked=True)
        self._objects.append(out)
        return out

    def _buffer(self, size: int, bind: int, data: bytes | None = None, stride: int = 0, staging: bool = False):
        desc = _BufferDesc(size, 3 if staging else 0, bind, 0x20000 if staging else 0, 0x40 if stride else 0, stride)
        content = None
        if data is not None:
            raw = c.create_string_buffer(data, len(data))
            content = c.pointer(_Data(c.cast(raw, c.c_void_p), 0, 0))
        return self._new(3, c.pointer(desc), content)

    def run(self, table: bytes, width: int, height: int) -> bytes:
        """The normal and position (six floats) of each of the (CELLS + 1)^2 drawn grid points."""
        sample = np.arange(CELLS + 1)
        # EDF41.exe 0xF4B00 writes a block's vertex positions as UNORM16; the shader multiplies them by 64 m.
        axis = (sample // 32).astype('<f4') + (sample % 32 * 65535 // 32).astype('<f4') / np.float32(65535)
        points = np.stack(np.broadcast_arrays(axis[None, :], axis[:, None]), axis=-1).astype('<f4').tobytes()
        count = (CELLS + 1) ** 2
        system, world, user = np.zeros(48, '<f4'), np.eye(3, 4, dtype='<f4'), np.zeros(532, '<f4')
        for at in (0, 16, 32):
            system[at:at + 16] = np.eye(4).reshape(-1)
        user[[0, 2]], user[12], user[13] = 64, width, height
        constants = [self._buffer(len(raw), CONSTANT_BUFFER, raw)
                     for raw in (system.tobytes(), world.tobytes(), user.tobytes())]
        vertices = self._buffer(len(points), VERTEX_BUFFER, points)
        view = self._new(7, self._buffer(len(table), SHADER_RESOURCE, table, 4), None)
        size = count * 24
        captured, staging = self._buffer(size, STREAM_OUTPUT), self._buffer(size, 0, staging=True)
        zero = (c.c_uint * 1)(0)
        _call(self.context, 18, c.c_uint(0), c.c_uint(1), c.pointer(vertices), (c.c_uint * 1)(8), zero)
        _call(self.context, 7, c.c_uint(0), c.c_uint(3), (c.c_void_p * 3)(*(item.value for item in constants)))
        _call(self.context, 25, c.c_uint(2), c.c_uint(1), c.pointer(view))
        _call(self.context, 37, c.c_uint(1), c.pointer(captured), zero)
        _call(self.context, 13, c.c_uint(count), c.c_uint(0))
        _call(self.context, 37, c.c_uint(0), None, None)
        _call(self.context, 47, staging, captured)
        mapped = _Data()
        _call(self.context, 14, staging, c.c_uint(0), c.c_uint(1), c.c_uint(0), c.pointer(mapped), checked=True)
        try:
            return c.string_at(mapped.data, size)
        finally:
            _call(self.context, 15, staging, c.c_uint(0))

    def close(self) -> None:
        while self._objects:
            _call(self._objects.pop(), 2)


def source_shader(edf41: Path) -> bytes:
    """EDF4.1's terrain vertex shader, checked by its hash."""
    with (edf41 / 'EDF41.exe').open('rb') as file:
        file.seek(SHADER_AT)
        shader = file.read(SHADER_SIZE)
    if sha256(shader).hexdigest() != SHADER_SHA256:
        raise ValueError('EDF41.exe is a different version: the SK terrain shader is not where it should be. '
                         'Let Steam verify the EDF 4.1 files and try again.')
    return shader


def capture(edf41: Path, output: Path) -> None:
    """Write `<map>.vertices` for the seven SK maps, and the report build_sk_source_visuals reads."""
    shader = source_shader(edf41)
    source = ArchiveSet(edf41)
    output.mkdir()
    reports = {}
    reader = Reader(shader)
    try:
        for level in sorted(name for name in ORIGINAL_MAP_FAMILIES if name.startswith('SK_')):
            mac = bigmap.Marc.parse(map_legacy.mac_from_legacy(source.read(f'MAP/{level}.MAC'), scene_sgos='edf6'))
            raw = mac.get(sk_map.find_shfb(mac))
            width, height = struct.unpack_from('<2I', raw, 8)
            field_at, = struct.unpack_from('<I', raw, 0x50)
            table = raw[field_at:field_at + 4 * width * height]
            data = reader.run(table, width, height)
            points = np.frombuffer(data, '<f4').reshape(CELLS + 1, CELLS + 1, 6)
            normals, xyz = points[:, :, :3], points[:, :, 3:]
            zz, xx = np.indices((CELLS + 1, CELLS + 1))
            words = np.frombuffer(table, '<u4').reshape(height, width)
            heights = words[np.minimum(zz, height - 3), np.minimum(xx, width - 3)].astype('<u2')

            def axis(sample):
                bits = (sample % 32 * 65535 // 32).astype(np.float32)
                return np.float32(64) * ((sample // 32).astype(np.float32) + bits / np.float32(65535))

            expected = np.stack((axis(xx), heights.view('<f2').astype(np.float32), axis(zz)), axis=-1)
            if not np.array_equal(xyz, expected):
                raise ValueError(f'{level}: the shader positions differ from the height table')
            if not (np.abs(np.linalg.norm(normals, axis=2) - 1) <= 0.00001).all():
                raise ValueError(f'{level}: the shader gave invalid normals')
            (output / f'{level}.vertices').write_bytes(data)
            reports[level] = {'positions_and_normals_sha256': sha256(data).hexdigest(),
                              'shfb_sha256': sha256(raw).hexdigest(), 'samples': (CELLS + 1) ** 2}
            print(f'[terrain] {level}: read the original positions and normals', flush=True)
    finally:
        reader.close()
    (output / 'SOURCE_SK_VERTEX_READBACK.json').write_text(
        json.dumps({'source_shader_sha256': SHADER_SHA256, 'maps': reports}, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    capture(*map(Path, sys.argv[1:]))
