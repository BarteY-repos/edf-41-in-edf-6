"""EDF4.1 SHFB UV construction and EDF6 planar orientation transport."""

import math
import struct

import numpy as np


_Y_REFLECTION = np.diag((1.0, -1.0, 1.0))
_THIRD_COLUMN_REFLECTION = np.diag((1.0, 1.0, -1.0))


def _rx(angle):
    s, c = math.sin(angle), math.cos(angle)
    return np.array(((1, 0, 0), (0, c, s), (0, -s, c)), dtype=np.float64)


def _ry(angle):
    s, c = math.sin(angle), math.cos(angle)
    return np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)), dtype=np.float64)


def _rz(angle):
    s, c = math.sin(angle), math.cos(angle)
    return np.array(((c, s, 0), (-s, c, 0), (0, 0, 1)), dtype=np.float64)


def _authored(setting):
    raw = struct.unpack('<11f', struct.pack('<11I', *setting.parameter_words))
    tx, ty, tz, x, y, z, sx, sy, sz = raw[1:10]
    if not all(math.isfinite(value) for value in raw[:10]) or not all(s > 0 for s in (sx, sy, sz)):
        raise ValueError('SHFB texture settings contain an invalid projection')
    # EDF41.exe F2F20 applies X, Z, Y, fixed X=-90 degrees, then scales the UV axes.
    rotation = _rx(math.radians(x)) @ _rz(math.radians(z)) @ _ry(math.radians(y)) @ _rx(-math.pi / 2)
    return rotation, np.array((sx, sy, sz)), np.array((tx, ty, tz))


def source_rows(setting, origin):
    """Source shader's affine U and V rows, expressed in world coordinates."""
    rotation, scale, translation = _authored(setting)
    vectors = (rotation * scale).T
    offset = translation - vectors @ np.asarray(origin)
    return np.column_stack((vectors, offset))[:2]


def fmb_orientation(setting, origin) -> tuple[float, ...]:
    """Transport a source color/detail projection to EDF6's Euler, size, offset format."""
    rotation, scale, translation = _authored(setting)
    basis = _Y_REFLECTION @ rotation @ _THIRD_COLUMN_REFLECTION
    sine_y = float(np.clip(-basis[0, 2], -1, 1))
    angle_y = math.asin(sine_y)
    if abs(sine_y) >= 1.0 - 1e-12:
        angle_x = math.atan2(sine_y * basis[1, 0], basis[1, 1])
        angle_z = 0.0
    else:
        angle_x = math.atan2(basis[1, 2], basis[2, 2])
        angle_z = math.atan2(basis[0, 1], basis[0, 0])
    m = (rotation * scale).T
    offset = (translation - m @ np.asarray(origin)) / scale
    return (math.degrees(angle_x), math.degrees(angle_y), math.degrees(angle_z),
            *(1.0 / scale), *offset[:2])


def target_rows(orientation):
    """FieldRender planar shader projection decoded from the serialized FMB 0x20 record."""
    x, y, z, sx, sy, sz, u, v = orientation
    rotation = _rx(math.radians(x)) @ _ry(math.radians(y)) @ _rz(math.radians(z))
    matrix = (_Y_REFLECTION @ rotation / np.array((sx, sy, sz))).T
    return np.column_stack((matrix, (u / sx, v / sy, 0)))[:2]
