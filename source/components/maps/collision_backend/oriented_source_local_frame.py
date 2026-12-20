"""Source-derived oriented three-vertex frames for the native 11/11/10 codec.

The R193 feasibility probe and the opt-in R194 actual compound serializer use
this *same* frame construction. No authored vertex or face is discarded here.
"""
from __future__ import annotations

import struct

import numpy as np
from scipy.spatial.transform import Rotation

from compressed_mesh import _f32, quantize_vertex
from compact_collision import CompoundChild, pack_shape_instance, transform_vertex


def _cross(a: np.ndarray) -> tuple[np.ndarray, float]:
    v = np.cross(a[1]-a[0], a[2]-a[0])
    return v, float(np.linalg.norm(v))


def _packed_triangle(local: np.ndarray) -> np.ndarray:
    """Reproduce target 3-axis binary32 section parms and 11/11/10 bits."""
    local = np.asarray([tuple(_f32(v) for v in row) for row in local], dtype=np.float64)
    mins = local.min(axis=0)
    maxs = local.max(axis=0)
    aabb = tuple(_f32(v) for v in (*mins, *maxs))
    indices = [quantize_vertex(p, aabb) for p in local]
    parms = tuple(_f32(x) for x in (
        *aabb[:3], (aabb[3]-aabb[0])/2047.,
        (aabb[4]-aabb[1])/2047., (aabb[5]-aabb[2])/1023.))
    return np.asarray([(parms[0]+parms[3]*(q&2047),
                        parms[1]+parms[4]*((q>>11)&2047),
                        parms[2]+parms[5]*((q>>22)&1023)) for q in indices])


def _r140_face_status(source: np.ndarray, candidate: np.ndarray) -> dict:
    n1, a1 = _cross(source)
    n2, a2 = _cross(candidate)
    dot = float(np.dot(n1,n2)/max(a1*a2, 1e-15))
    max_error = float(np.linalg.norm(source-candidate,axis=1).max())
    orientation = ((a1 <= 1e-4 and a2 <= 1e-4) or
                   (a1 > 1e-4 and a2 > 1e-4 and dot > 0 and
                    (dot >= .9 or a1 <= .05)))
    return {'orientation':bool(orientation), 'geometry':max_error <= .25,
            'max_error_m':max_error, 'dot':dot, 'source_double_area':a1,
            'candidate_double_area':a2}


def local_frame_face(source, *, allow_collinear_zero_area=False) -> dict:
    """Invert a source face using actual binary32 native instance fields.

    A strictly collinear original face has NO contact normal to preserve. Only
    an explicitly authorized research caller may encode its source line in a
    deterministic local frame, and only if native readback is still zero-area.
    """
    points = np.asarray(source, dtype=np.float64)
    if (points.shape != (3,3) or not np.isfinite(points).all()):
        raise ValueError('R193 requires finite source triangle')
    n, length = _cross(points)
    if length <= 1e-15 and not allow_collinear_zero_area:
        raise ValueError('R193 source triangle has no definable plane')
    _, first, second, _ = max(
        (float(np.linalg.norm(points[y]-points[x])), x,y,z)
        for x,y,z in ((0,1,2),(1,2,0),(2,0,1)))
    e1 = points[second]-points[first]
    edge_length=float(np.linalg.norm(e1))
    if edge_length<=1e-15:
        raise ValueError('R193 source triangle has no usable edge')
    e1 /= edge_length
    if length <= 1e-15:
        # This selects a *codec frame*, not a claimed physical contact normal.
        # Use the world axis least parallel to the actual source line.
        axis=np.eye(3)[int(np.argmin(np.abs(e1)))]
        n=np.cross(e1,axis)
        n/=np.linalg.norm(n)
    else:
        n /= length
    e2 = np.cross(n,e1)
    frame = np.column_stack((e1,e2,n))
    q = Rotation.from_matrix(frame).as_quat().astype(np.float32)
    origin = np.asarray([_f32(x) for x in points[first]], dtype=np.float64)
    local = (points-origin) @ frame
    decoded = _packed_triangle(local)
    child=CompoundChild(shape_item=1,
                        vertices=tuple(tuple(float(v) for v in p) for p in local),
                        rotation=tuple(float(v) for v in q),
                        translation=tuple(float(v) for v in origin))
    instance_bytes=pack_shape_instance(child)
    wire_q=struct.unpack_from('<4f',instance_bytes,0)
    wire_t=struct.unpack_from('<3f',instance_bytes,16)
    wire_s=struct.unpack_from('<3f',instance_bytes,32)
    restored=np.asarray([transform_vertex(tuple(v),wire_q,wire_t,wire_s)
                         for v in decoded],dtype=np.float64)
    if length<=1e-15 and _cross(restored)[1]>1e-4:
        raise ValueError('R218 zero-area original source face became a native contact triangle')
    axis_decoded = _packed_triangle(points-origin) + origin
    return {'source':points, 'restored':restored,
            'local_status':_r140_face_status(points,restored),
            'old_axis_status':_r140_face_status(points,axis_decoded),
            'quat':tuple(float(x) for x in q),
            'origin':tuple(float(x) for x in origin),
            'local_vertices':local}
