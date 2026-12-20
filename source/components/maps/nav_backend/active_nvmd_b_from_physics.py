#!/usr/bin/env python3
"""Source-only EDF6 NVMD B.float producer for provably single-body placements.

The height is the exact vertical support of a Havok 2020 shape after the
native EDF6 MAPB Rz*Ry*Rx transform, in *model local* coordinates.  The caller
supplies the active MAPB owner indices; this does not guess A links, B state,
NVMD C face classification or NPC collision/query semantics.  Models with
multiple physical bodies, unsupported shapes, or uncertain body ownership are
blocked, not given an optimistic closest-height selector.

No original game geometry, body positions or other retail bytes are embedded.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from pathlib import Path
import struct
import sys

_MAP_ROOT = Path(__file__).resolve().parent.parent
for _component in (_MAP_ROOT / 'pylib', _MAP_ROOT / 'backend'):
    if str(_component) not in sys.path:
        sys.path.insert(0, str(_component))

import numpy as np
from tagreader2015 import TagReader
import hkcms
import hkfile
import hkshape
import hktag


class ActiveBGeometryError(ValueError):
    pass


def _need(condition, reason):
    if not condition:
        raise ActiveBGeometryError(reason)


def _yrow(angles):
    """Vertical projection of native EDF6 Rz*Ry*Rx, with MAPB angles in degrees."""
    _need(len(angles) == 3 and all(math.isfinite(float(x)) for x in angles),
          "invalid MAPB Euler angles")
    rx, ry, rz = (math.radians(float(v)) for v in angles)
    sx, cx = math.sin(rx), math.cos(rx)
    sy, cy = math.sin(ry), math.cos(ry)
    sz, cz = math.sin(rz), math.cos(rz)
    return np.asarray((sz * cy, sz * sy * sx + cz * cx,
                       sz * sy * cx - cz * sx), dtype=np.float64)


def exact_support_top(components, body_pos, angles):
    """No observed/native B.float is an input to this geometric prediction."""
    row = _yrow(angles)
    bp = np.asarray(body_pos, dtype=np.float64)
    _need(bp.shape == (3,) and np.isfinite(bp).all(), "invalid body translation")
    values = []
    for points, radius in components:
        p = np.asarray(points, dtype=np.float64)
        _need(p.ndim == 2 and p.shape[1] == 3 and p.shape[0] > 0 and
              np.isfinite(p).all() and math.isfinite(float(radius)) and radius >= 0,
              "invalid exact Havok geometry")
        values.append(float(np.max((p + bp) @ row)) + float(radius))
    _need(bool(values), "empty exact collider")
    top = max(values)
    _need(math.isfinite(top), "nonfinite collider top")
    try:
        return struct.unpack("<f", struct.pack("<f", top))[0]
    except (OverflowError, struct.error) as exc:
        raise ActiveBGeometryError("collider top outside float32") from exc


def _convex_components(shape):
    h = hkshape.convex_hull(shape)
    if h is not None and h[1]:
        radius, verts, _ = h
        return [(np.asarray(verts, dtype=np.float64), float(radius))]
    if shape.type.full_name != "hknpCompoundShape":
        return None
    out = []
    for q, tr, scale, child in hkshape.instances(shape):
        if child is None:
            continue
        h = hkshape.convex_hull(child)
        if h is None or not h[1]:
            return None
        radius, verts, _ = h
        if any(abs(float(x) - 1.0) > 1e-6 for x in scale):
            return None  # convex radius scale is not qualified
        points = []
        for vertex in verts:
            scaled = tuple(float(vertex[k]) * float(scale[k]) for k in range(3))
            rotated = hkshape.rotate(q, scaled)
            points.append(tuple(rotated[k] + tr[k] for k in range(3)))
        out.append((np.asarray(points, dtype=np.float64), float(radius)))
    return out or None


def _body_name(reader, index):
    _need(0 < index < len(reader.items), "invalid body name reference")
    item = reader.items[index]
    base = reader.dataStart + item.offset
    return reader.d[base:base + item.count].split(b"\0")[0].decode("utf8", "replace")


def exact_bodies_by_stem(physics, wanted_stems):
    """Decode exact native collision bodies, preserving counts of rejected bodies.

    A stem with one decoded body but another unsupported body is *ambiguous*.
    `all_counts` makes that distinction; never infer a selector from decoded
    candidates alone.  Original physics bytes stay in memory.
    """
    reader = TagReader(physics)
    _need(reader.sdkVersion == "20200100", "requires native Havok 2020 physics")
    systems = [x for x in reader.items if x.typ and x.typ.name == "hknpPhysicsSystemData"]
    _need(len(systems) == 1, "expected exactly one native physics system")
    body_index = struct.unpack_from("<I", reader.d,
                                    reader.dataStart + systems[0].offset + 8)[0]
    _need(0 < body_index < len(reader.items), "native physics body array missing")
    bodies = reader.items[body_index]
    pos = reader.dataStart + bodies.offset
    tag = hktag.Tag(physics)
    mutable = bytearray(physics)
    by_name = hkcms.bodies(tag)
    graph = hkfile.Physics.read(physics)
    graph_bodies = {body.name: body for body in graph.bodies()}
    allowed = set(wanted_stems)
    decoded = defaultdict(list)
    all_counts = Counter()
    rejections = Counter()
    for index in range(bodies.count):
        record = pos + 160 * index
        name = _body_name(reader, struct.unpack_from("<I", reader.d, record + 20)[0])
        if "." not in name:
            continue
        stem = name.split(".", 1)[0].lower()
        if stem not in allowed:
            continue
        all_counts[stem] += 1
        quat = struct.unpack_from("<4f", reader.d, record + 64)
        if any(abs(float(q) - v) > 1e-6 for q, v in zip(quat, (0, 0, 0, 1))):
            rejections["nonidentity_body_quaternion"] += 1
            continue
        shape_index = struct.unpack_from("<I", reader.d, record)[0]
        _need(0 < shape_index < len(reader.items) and reader.items[shape_index].typ,
              "native body shape reference invalid")
        kind = reader.items[shape_index].typ.name
        tagged_index = by_name.get(name)
        _need(tagged_index is not None and tag.item(tagged_index)[0] == kind,
              "native body shape identity inconsistent")
        components = None
        try:
            if kind == "hknpCompressedMeshShape":
                triangles = hkcms.Cms(tag, mutable, tagged_index).triangles()
                components = [(np.asarray(triangles, dtype=np.float64).reshape(-1, 3), 0.0)]
            elif kind == "hknpCompoundShape":
                try:
                    triangles = hkcms.Compound(tag, mutable, tagged_index).triangles()
                    components = [(np.asarray(triangles, dtype=np.float64).reshape(-1, 3), 0.0)]
                except (NotImplementedError, ValueError, IndexError):
                    components = _convex_components(graph_bodies[name].shape)
            else:
                components = _convex_components(graph_bodies[name].shape)
        except (NotImplementedError, ValueError, IndexError, KeyError):
            components = None
        if not components:
            rejections["unsupported_shape_" + kind] += 1
            continue
        body_pos = struct.unpack_from("<3f", reader.d, record + 48)
        decoded[stem].append({
            "kind": kind, "body_pos": tuple(float(x) for x in body_pos),
            "components": components,
        })
    return decoded, all_counts, rejections


def plan_unambiguous_b_heights(physics, mapb, active_owners, *, fail_on_blocked=True):
    """Produce B.float per MAPB record without a native B.float oracle.

    Returns `(heights_by_MAPB_index, blocked_reason_by_index)` in partial mode.
    The default refuses a partial result.  Neither mode writes active NVMD:
    state 1/2, C classification, Havok filters and agent clearance are not
    determined by a support-height observation.
    """
    owners = tuple(active_owners)
    if len(set(owners)) != len(owners) or any(
        isinstance(i, bool) or not isinstance(i, int) or i < 0 or i >= mapb.rec_n
        for i in owners
    ):
        raise ActiveBGeometryError("invalid or duplicate active MAPB owner")
    stems = {i: mapb.def_name(mapb.def_index(i)).lower().rsplit(".", 1)[0]
             for i in owners}
    decoded, counts, rejections = exact_bodies_by_stem(physics, stems.values())
    heights, blocked = {}, {}
    for index in owners:
        stem = stems[index]
        candidates = decoded.get(stem, ())
        if counts.get(stem, 0) != 1:
            blocked[index] = "no_native_body" if counts.get(stem, 0) == 0 else "multiple_native_bodies"
            continue
        if len(candidates) != 1:
            blocked[index] = "native_body_shape_unsupported"
            continue
        body = candidates[0]
        angles = struct.unpack_from("<3f", mapb.record(index), 0x10)
        # This native body-local offset convention was established separately
        # for box shapes and other exact Havok models in the EDF6 R129 corpus.
        translation = (0, 0, 0) if body["kind"] == "hknpBoxShape" else body["body_pos"]
        heights[index] = exact_support_top(body["components"], translation, angles)
    if blocked and fail_on_blocked:
        reason = Counter(blocked.values())
        raise ActiveBGeometryError("single-body B height denied for " + str(dict(reason)))
    return heights, blocked
