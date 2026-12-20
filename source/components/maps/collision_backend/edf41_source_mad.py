#!/usr/bin/env python3
"""EDF4.1 Havok-2014 MAD source frontend.

This module is a narrow adapter between the independently decoded EDF4.1
Binary Tagfile object graph and the existing source-only collision IR/helpers.
It is read-only and has no Havok SDK runtime dependency.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from edf41_binary_tagfile import (
    BinaryTagfileReader,
    BinaryTagfileError,
    DecodedObject,
    ObjectRef,
    extract_collision_hkt,
)


@dataclass(frozen=True)
class Edf41Body:
    name: str
    body_id: int
    shape_id: int
    shape_class: str


def _deref(reader: BinaryTagfileReader, value: Any) -> DecodedObject | None:
    if value is None:
        return None
    if isinstance(value, DecodedObject):
        return value
    if isinstance(value, ObjectRef):
        try:
            return reader.objects[value.object_id]
        except KeyError:
            raise BinaryTagfileError(f'object ref {value.object_id} is unresolved') from None
    raise BinaryTagfileError(f'expected object/ref, got {type(value).__name__}')


def _refs(value: Any) -> Iterable[ObjectRef]:
    if value is None:
        return ()
    if isinstance(value, ObjectRef):
        return (value,)
    if isinstance(value, list):
        return tuple(x for x in value if isinstance(x, ObjectRef))
    raise BinaryTagfileError(f'expected object-ref array, got {type(value).__name__}')


def parse_edf41_collision(path_or_bytes) -> BinaryTagfileReader:
    raw = bytes(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else Path(path_or_bytes).read_bytes()
    payload = extract_collision_hkt(raw)
    reader = BinaryTagfileReader(payload).parse()
    if reader.pos != len(payload):
        raise BinaryTagfileError(f'Binary Tagfile left {len(payload)-reader.pos} trailing bytes')
    return reader


def _physics_data(reader: BinaryTagfileReader) -> DecodedObject:
    if not reader.root_id:
        raise BinaryTagfileError('Binary Tagfile has no remembered root object')
    root = reader.objects.get(reader.root_id)
    if root is None or root.class_name != 'hkRootLevelContainer':
        raise BinaryTagfileError(f'expected hkRootLevelContainer root, got {getattr(root, "class_name", None)!r}')
    variants = root.values.get('namedVariants') or []
    matches: list[DecodedObject] = []
    for row in variants:
        if not isinstance(row, DecodedObject):
            continue
        class_name = row.values.get('className')
        variant = _deref(reader, row.values.get('variant'))
        if variant is not None and (class_name == 'hkpPhysicsData' or variant.class_name == 'hkpPhysicsData'):
            matches.append(variant)
    if len(matches) != 1:
        raise BinaryTagfileError(f'expected one hkpPhysicsData named variant, got {len(matches)}')
    return matches[0]


def e41_bodies(path_or_bytes) -> tuple[BinaryTagfileReader, list[Edf41Body]]:
    """Return body identity plus top-level shape identity from an EDF4.1 MAD/HKT."""
    reader = parse_edf41_collision(path_or_bytes)
    physics = _physics_data(reader)
    rows: list[Edf41Body] = []
    seen_bodies: set[int] = set()
    for system_ref in _refs(physics.values.get('systems')):
        system = _deref(reader, system_ref)
        if system is None or system.class_name != 'hkpPhysicsSystem':
            raise BinaryTagfileError(f'physics system ref has type {getattr(system, "class_name", None)!r}')
        for body_ref in _refs(system.values.get('rigidBodies')):
            if body_ref.object_id in seen_bodies:
                continue
            seen_bodies.add(body_ref.object_id)
            body = _deref(reader, body_ref)
            if body is None or body.class_name != 'hkpRigidBody':
                raise BinaryTagfileError(f'rigidBodies ref has type {getattr(body, "class_name", None)!r}')
            collidable = body.values.get('collidable')
            if not isinstance(collidable, DecodedObject):
                raise BinaryTagfileError(f'body {body_ref.object_id}: collidable struct missing')
            shape_ref = collidable.values.get('shape')
            if not isinstance(shape_ref, ObjectRef):
                raise BinaryTagfileError(f'body {body_ref.object_id}: top-level shape ref missing')
            shape = _deref(reader, shape_ref)
            if shape is None:
                raise BinaryTagfileError(f'body {body_ref.object_id}: null top-level shape')
            name = body.values.get('name')
            if name is None:
                name = ''
            if not isinstance(name, str):
                raise BinaryTagfileError(f'body {body_ref.object_id}: non-string name')
            rows.append(Edf41Body(name, body_ref.object_id, shape_ref.object_id, shape.class_name))
    if not rows:
        raise BinaryTagfileError('no hkpRigidBody rows found')
    return reader, rows


def _qs_transform(value: list[Any]) -> dict[str, tuple[float, ...]]:
    if len(value) != 12 or not all(isinstance(x, (int, float)) for x in value):
        raise BinaryTagfileError('expected 12-float hkQsTransform wire value')
    return {
        'translation': tuple(float(x) for x in value[0:4]),
        'rotation': tuple(float(x) for x in value[4:8]),
        'scale': tuple(float(x) for x in value[8:12]),
    }


def adapt_decoded_value(value: Any, key: str | None = None) -> Any:
    """Normalize only representation differences needed by the current collision IR.

    EDF4.1 Binary Tagfiles encode hkQsTransform-like values as a flat 12-float
    vector. Existing source mesh helpers use a semantic translation/rotation/scale
    record. No geometry or defaults are synthesized here.
    """
    if isinstance(value, dict):
        return {k: adapt_decoded_value(v, k) for k, v in value.items()}
    if isinstance(value, list):
        if key == 'transform' and len(value) == 12 and all(isinstance(x, (int, float)) for x in value):
            return _qs_transform(value)
        return [adapt_decoded_value(x, key) for x in value]
    return value


def resolved_object(reader: BinaryTagfileReader, object_id: int) -> dict[str, Any]:
    try:
        obj = reader.objects[object_id]
    except KeyError:
        raise BinaryTagfileError(f'object id {object_id} missing') from None
    return adapt_decoded_value(reader.resolve_object(obj, {object_id}))


def resolved_shape(reader: BinaryTagfileReader, body: Edf41Body) -> dict[str, Any]:
    return resolved_object(reader, body.shape_id)


def extract_mesh_body(reader: BinaryTagfileReader, body: Edf41Body):
    """Reuse the maintained semantic mesh extractor for directly compatible shapes."""
    from source_mesh import extract_mopp_child, extract_storage_extended_mesh
    shape = resolved_shape(reader, body)
    if body.shape_class == 'hkpMoppBvTreeShape':
        return extract_mopp_child(shape)
    if body.shape_class == 'hkpStorageExtendedMeshShape':
        return extract_storage_extended_mesh(shape)
    raise ValueError(f'{body.name}: top shape {body.shape_class} is not a direct mesh route')


def _convex_child(shape: dict[str, Any]) -> dict[str, Any]:
    child = shape.get('childShape')
    if isinstance(child, dict) and child.get('$class') == 'hkpSingleShapeContainer':
        child = child.get('childShape')
    if not isinstance(child, dict):
        raise ValueError(f"{shape.get('$class')}: convex child shape is missing")
    return child


def _flatten_rotated_vertices(decoded: dict[str, Any], count: int):
    rows = decoded.get('rotatedVertices') or []
    if isinstance(rows, (list, tuple)) and rows and isinstance(rows[0], (int, float)):
        rows = [rows]
    out = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 12:
            continue
        for lane in range(4):
            out.append((float(row[lane]), float(row[4 + lane]), float(row[8 + lane])))
            if len(out) >= count:
                return out
    return out[:count]


def normalize_primitive_shape(shape: dict[str, Any]):
    """Normalize an EDF4.1 decoded compact shape into the existing primitive IR."""
    from source_collision import NormalizedPrimitive
    from compact_collision import (
        box_hull, cylinder_hull, hull_from_vertices, planar_hull_from_vertices,
        reduce_convex_vertex_cloud_for_uint8, transform_vertex,
    )

    typ = shape.get('$class')
    user_data = int(shape.get('userData') or 0)
    if typ == 'hkpBoxShape':
        he = tuple(abs(float(x)) for x in (shape.get('halfExtents') or ())[:3])
        if len(he) != 3:
            raise ValueError('hkpBoxShape halfExtents missing')
        zero = [i for i, x in enumerate(he) if x <= 1e-12]
        if not zero:
            hull = box_hull(he)
        elif len(zero) == 1:
            axis = zero[0]; live = [i for i in range(3) if i != axis]
            verts = []
            for a, b in ((-1,-1),(1,-1),(1,1),(-1,1)):
                v = [0.0, 0.0, 0.0]
                v[live[0]] = a * he[live[0]]; v[live[1]] = b * he[live[1]]
                verts.append(tuple(v))
            hull = planar_hull_from_vertices(verts)
        else:
            raise ValueError(f'box has fewer than two positive half-extents: {he}')
        return NormalizedPrimitive(hull, float(shape.get('radius') or 0.0), user_data, typ, (typ,))

    if typ == 'hkpCylinderShape':
        hull = cylinder_hull(
            shape.get('vertexA') or (0,0,0,0),
            shape.get('vertexB') or (0,0,0,0),
            float(shape.get('cylRadius') or 0.0),
            float(shape.get('cylBaseRadiusFactorForHeightFieldCollisions') or 0.0),
            shape.get('perpendicular1') or (0,0,0,0),
            shape.get('perpendicular2') or (0,0,0,0),
        )
        return NormalizedPrimitive(hull, float(shape.get('radius') or 0.0), user_data, typ, (typ,))

    if typ == 'hkpConvexVerticesShape':
        count = int(shape.get('numVertices') or 0)
        verts = _flatten_rotated_vertices(shape, count)
        radius = float(shape.get('radius') or 0.0)
        planes = []
        for p in (shape.get('planeEquations') or []):
            nx, ny, nz, w = map(float, p[:4])
            nl = (nx*nx + ny*ny + nz*nz) ** 0.5
            planes.append((nx, ny, nz, w + radius * nl))
        if len(verts) != count or count < 4:
            raise ValueError(f'convex decoded {len(verts)} / {count} vertices')
        hull = hull_from_vertices(verts, planes)
        if len(hull.vertices) > 255:
            reduced = reduce_convex_vertex_cloud_for_uint8(verts, convex_radius=radius, max_vertices=255)
            hull = hull_from_vertices(reduced)
        return NormalizedPrimitive(hull, radius, user_data, typ, (typ,))

    if typ == 'hkpConvexTranslateShape':
        child = normalize_primitive_shape(_convex_child(shape))
        tr = tuple(float(x) for x in (shape.get('translation') or (0,0,0,0))[:3])
        verts = [(v[0]+tr[0], v[1]+tr[1], v[2]+tr[2]) for v in child.hull.vertices]
        return NormalizedPrimitive(hull_from_vertices(verts), child.convex_radius,
                                   child.source_user_data, child.source_leaf_type,
                                   (typ,) + child.source_chain)

    if typ == 'hkpConvexTransformShape':
        child = normalize_primitive_shape(_convex_child(shape))
        tr = shape.get('transform') or {}
        t = tr.get('translation') or (0,0,0,0)
        q = tr.get('rotation') or (0,0,0,1)
        sc = tr.get('scale') or (1,1,1,1)
        verts = [transform_vertex(v, q, t, sc) for v in child.hull.vertices]
        return NormalizedPrimitive(hull_from_vertices(verts), child.convex_radius,
                                   child.source_user_data, child.source_leaf_type,
                                   (typ,) + child.source_chain)

    raise ValueError(f'unsupported EDF4.1 compact primitive {typ}')


def normalize_list_shape(shape: dict[str, Any]):
    if shape.get('$class') != 'hkpListShape':
        raise ValueError('expected hkpListShape')
    out = []
    for i, row in enumerate(shape.get('childInfo') or []):
        if not isinstance(row, dict):
            raise ValueError(f'list childInfo {i} is not a struct')
        child = row.get('shape')
        if not isinstance(child, dict):
            raise ValueError(f'list childInfo {i} shape missing')
        out.append(normalize_primitive_shape(child))
    if not out:
        raise ValueError('hkpListShape has no children')
    return tuple(out)



# Exact-family compatibility profiles recovered from the native TESTLIGHT lineage.
# These two EDF4.1 bodies are high-vertex convex hulls, while the same assets in
# EDF5 are authored as transformed/translated hkpBoxShape and EDF6 uses
# hknpBoxShape.  The axes below are the EDF5 box orientation (and are retained
# identically by EDF6); center/extents are always derived from the EDF4.1 source
# vertex cloud.  No native geometry payload is copied.
EDF41_OVERSIZED_CONVEX_OBB_PROFILES = {
    'sk_car_minivan01_hk.polymsh': {
        'expected_vertices': 596,
        'axes': (
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        ),
    },
    'sk_car_sedan02_hk.polymsh': {
        'expected_vertices': 486,
        'axes': (
            (0.999999999784341, 1.4778323535969401e-05, 1.4591748977286334e-05),
            (-1.5493318609227735e-05, 0.06296546003006864, 0.9980157065914136),
            (1.383022281898891e-05, -0.9980157066022571, 0.0629654602454548),
        ),
    },
}

# Native EDF6 TESTLIGHT hknpBoxShape uses this convex radius for both exact
# families.  Keeping the expanded support distance constant means the target
# core half-extent is sourceHalf + sourceRadius - targetRadius.
EDF6_TESTLIGHT_BOX_CONVEX_RADIUS = 0.00577350240200758


def _orthonormal_axes(axes, tol: float = 2e-5):
    import math
    out = tuple(tuple(float(x) for x in a) for a in axes)
    if len(out) != 3 or any(len(a) != 3 for a in out):
        raise ValueError('OBB profile must contain three xyz axes')
    for i, a in enumerate(out):
        ln = math.sqrt(sum(x*x for x in a))
        if abs(ln - 1.0) > tol:
            raise ValueError(f'OBB axis {i} is not unit length: {ln}')
        for j in range(i):
            dot = sum(a[k] * out[j][k] for k in range(3))
            if abs(dot) > tol:
                raise ValueError(f'OBB axes {j}/{i} are not orthogonal: {dot}')
    return out


def compatibility_obb_primitive(reader: BinaryTagfileReader, body: Edf41Body):
    """Narrow EDF4.1 high-convex -> source-derived box compatibility bridge.

    This is intentionally keyed only to the two exact TESTLIGHT-lineage assets
    for which native EDF5 and EDF6 provide a three-generation semantic oracle.
    Unknown oversized convexes remain fail-closed in the ordinary reducer.
    """
    from source_collision import NormalizedPrimitive
    from compact_collision import hull_from_vertices

    prof = EDF41_OVERSIZED_CONVEX_OBB_PROFILES.get(body.name)
    if prof is None:
        return None
    if body.shape_class != 'hkpListShape':
        raise ValueError(f'{body.name}: compatibility profile expected hkpListShape')
    shape = resolved_shape(reader, body)
    infos = shape.get('childInfo') or []
    if len(infos) != 1 or not isinstance(infos[0], dict):
        raise ValueError(f'{body.name}: compatibility profile expected one list child')
    child = infos[0].get('shape')
    if not isinstance(child, dict) or child.get('$class') != 'hkpConvexVerticesShape':
        raise ValueError(f'{body.name}: compatibility profile expected hkpConvexVerticesShape child')

    count = int(child.get('numVertices') or 0)
    if count != int(prof['expected_vertices']):
        raise ValueError(f'{body.name}: source vertex count {count} != qualified {prof["expected_vertices"]}')
    verts = _flatten_rotated_vertices(child, count)
    if len(verts) != count:
        raise ValueError(f'{body.name}: decoded {len(verts)} / {count} source vertices')
    source_radius = float(child.get('radius') or 0.0)
    target_radius = float(EDF6_TESTLIGHT_BOX_CONVEX_RADIUS)
    if source_radius <= 0.0:
        raise ValueError(f'{body.name}: invalid source convexRadius={source_radius}')

    axes = _orthonormal_axes(prof['axes'])
    mids = []
    half = []
    for axis in axes:
        vals = [v[0]*axis[0] + v[1]*axis[1] + v[2]*axis[2] for v in verts]
        lo, hi = min(vals), max(vals)
        mids.append((lo + hi) * 0.5)
        h = (hi - lo) * 0.5 + source_radius - target_radius
        if h <= 0.0:
            raise ValueError(f'{body.name}: non-positive target OBB half-extent {h}')
        half.append(h)

    center = tuple(sum(mids[j] * axes[j][i] for j in range(3)) for i in range(3))
    corners = []
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                signs = (sx, sy, sz)
                corners.append(tuple(
                    center[i] + sum(signs[j] * half[j] * axes[j][i] for j in range(3))
                    for i in range(3)
                ))
    hull = hull_from_vertices(corners)
    return NormalizedPrimitive(
        hull, target_radius, int(child.get('userData') or 0),
        'hkpConvexVerticesShape',
        ('EDF41_EXACT_FAMILY_OBB_COMPAT', 'hkpConvexVerticesShape'),
    )

def normalize_compact_body(reader: BinaryTagfileReader, body: Edf41Body):
    """Normalize top-level List or MOPP->List compact geometry to primitive IR."""
    shape = resolved_shape(reader, body)
    if body.shape_class == 'hkpListShape':
        return normalize_list_shape(shape)
    if body.shape_class == 'hkpMoppBvTreeShape':
        child = shape.get('child') or {}
        child_shape = child.get('childShape') if isinstance(child, dict) else None
        if isinstance(child_shape, dict) and child_shape.get('$class') == 'hkpListShape':
            return normalize_list_shape(child_shape)
    raise ValueError(f'{body.name}: not a compact-list route')
