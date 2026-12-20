"""Read actual EDF6 native collider faces against original EDF4.1 Heigen MAD.

This is a source-bound, experimental map-physics postflight, not a NAV
generator and not a runtime owner/filter/contact qualification.  It compares
the *serialized* shapes, not the input triangle counts or visual RAB proxies.
Only aggregate errors and private source identities are returned in reports.
"""
from __future__ import annotations

from hashlib import sha256
import math

import numpy as np
from scipy.spatial import cKDTree

import hkcms
from edf41_source_static_mesh_bridge import (
    HEIGEN_STATIC_TRIANGLES, heigen_exact_source_static_bodies,
)


SCHEMA = 'EDF41_R119_HEIGEN_SERIALIZED_NATIVE_SOURCE_STATIC_FIDELITY_V1'
MAX_VERTEX_DISPLACEMENT_M = 0.001  # 1 mm, both original EDF6 donor families measured below 0.003 mm
MAX_TRIANGLE_DISPLACEMENT_M = 0.002
MIN_ORIENTED_NORMAL_DOT = 0.98


def _canonical_triangles(triangles: np.ndarray) -> np.ndarray:
    t = np.asarray(triangles, dtype=np.float64)
    if t.ndim != 3 or t.shape[1:] != (3, 3) or not len(t) or not np.isfinite(t).all():
        raise ValueError('invalid original/native collider triangle array')
    # Sort *vertices of each triangle* only for geometric matching.  Keep the
    # original winding separately for an orientation check after correspondence.
    order = np.lexsort((t[:, :, 2], t[:, :, 1], t[:, :, 0]))
    return np.take_along_axis(t, order[:, :, None], axis=1).reshape(len(t), 9)


def _triangle_normal(triangles: np.ndarray) -> np.ndarray:
    t = np.asarray(triangles, dtype=np.float64)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    length = np.linalg.norm(n, axis=1)
    if not np.isfinite(length).all() or np.count_nonzero(length > 1e-9) != len(length):
        raise ValueError('degenerate/nonfinite original or native collider face')
    return n / length[:, None]


def _normal_with_area(triangles: np.ndarray):
    """Keep original degenerate facets for geometry parity, no invented normal."""
    t = np.asarray(triangles,dtype=np.float64)
    n = np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    length = np.linalg.norm(n,axis=1)
    if not np.isfinite(length).all():
        raise ValueError('nonfinite original/native source collision normal')
    safe = np.maximum(length,1e-15)
    return n/safe[:,None],length


def _native_shapes(native_hkt: bytes, required_names) -> dict[str, np.ndarray]:
    # hkcms is a second binary decoder, separate from the Havok2020
    # hkfile.TagReader that validates the real final MAD at the callsite.
    tag = hkcms.Tag(native_hkt)
    shapes = hkcms.bodies(tag)
    if not set(required_names) <= set(shapes):
        raise ValueError('actual native collision omitted original static body')
    result = {}
    for name in sorted(required_names):
        shape = shapes[name]
        kind = tag.item(shape)[0]
        if kind == 'hknpCompressedMeshShape':
            decoder = hkcms.Cms
        elif kind == 'hknpCompoundShape':
            decoder = hkcms.Compound
        else:
            raise ValueError(f'{name}: unexpected native static shape {kind}')
        result[name] = np.asarray(decoder(tag, bytearray(native_hkt), shape).triangles(), dtype=np.float64)
    return result


def compare_serialized_static_faces(native_hkt: bytes, original_hkt41: bytes,
                                    *, vertex_tolerance_m=MAX_VERTEX_DISPLACEMENT_M,
                                    triangle_tolerance_m=MAX_TRIANGLE_DISPLACEMENT_M,
                                    source_bodies: dict | None = None) -> dict:
    """Require actual native shapes to retain every source static face in 3D.

    Bidirectional geometric triangle matching detects missing, moved, merged,
    or replaced faces even when counts remain unchanged.  Oriented normals
    catch flipped contact surfaces.  No claimed physical NPC activation.
    """
    if not (math.isfinite(vertex_tolerance_m) and 0 < vertex_tolerance_m <= 0.001
            and math.isfinite(triangle_tolerance_m) and 0 < triangle_tolerance_m <= 0.002):
        raise ValueError('unsupported Heigen native triangle fidelity tolerance')
    original = source_bodies if source_bodies is not None else heigen_exact_source_static_bodies(original_hkt41)
    required_counts = {name:len(body.triangles) for name,body in original.items()}
    if not required_counts:
        raise ValueError('source MAD has no selected static collider bodies')
    native = _native_shapes(native_hkt, required_counts)
    rows = {}
    worst_vertex = worst_triangle = 0.0
    lowest_dot = 1.0
    total_unoriented = 0
    for name in sorted(required_counts):
        src, dst = np.asarray(original[name].triangles, dtype=np.float64), native[name]
        if len(src) != len(dst) or len(src) != required_counts[name]:
            raise ValueError(f'{name}: native face count differs from source MAD')
        src_v = src.reshape(-1, 3)
        dst_v = dst.reshape(-1, 3)
        # Directed nearest-neighbor distances in BOTH directions, so a moved
        # isolated source vertex cannot be masked by a nearby target triangle.
        src_to_dst_v = cKDTree(dst_v).query(src_v, workers=1)[0]
        dst_to_src_v = cKDTree(src_v).query(dst_v, workers=1)[0]
        vertex_error = float(max(src_to_dst_v.max(), dst_to_src_v.max()))
        src_geom, dst_geom = _canonical_triangles(src), _canonical_triangles(dst)
        forward_err, forward_ids = cKDTree(dst_geom).query(src_geom, workers=1)
        reverse_err, reverse_ids = cKDTree(src_geom).query(dst_geom, workers=1)
        # A 9D distance is the Euclidean error over all nine face coordinates;
        # quantify it distinctly from individual-vertex displacement.
        triangle_error = float(max(forward_err.max(), reverse_err.max()))
        if source_bodies is None:
            # R119 Heigen's original nondegenerate contract stays unchanged.
            sn, dn = _triangle_normal(src), _triangle_normal(dst)
            normal_dot = float(min(np.sum(sn * dn[forward_ids], axis=1).min(),
                                   np.sum(dn * sn[reverse_ids], axis=1).min()))
            unoriented = 0
        else:
            # The seven-SK R80 corpus includes actual zero-area source faces
            # (e.g. source guardrails/water). Retain them geometrically; an
            # orientation test on a zero normal is mathematically undefined.
            # A materially nondegenerate source face must *still* match a
            # materially nondegenerate native face and preserve winding.
            sn,slen = _normal_with_area(src)
            dn,dlen = _normal_with_area(dst)
            fvalid = (slen>1e-6)&(dlen[forward_ids]>1e-6)
            rvalid = (dlen>1e-6)&(slen[reverse_ids]>1e-6)
            if np.any((slen>1e-4)&~fvalid) or np.any((dlen>1e-4)&~rvalid):
                raise ValueError(f'{name}: a real oriented source facet degenerated during native serialization')
            dots = []
            if np.any(fvalid):
                dots.append(float(np.sum(sn[fvalid]*dn[forward_ids[fvalid]],axis=1).min()))
            if np.any(rvalid):
                dots.append(float(np.sum(dn[rvalid]*sn[reverse_ids[rvalid]],axis=1).min()))
            normal_dot=min(dots) if dots else 1.0
            unoriented=int(np.count_nonzero(~fvalid))
        if vertex_error > vertex_tolerance_m or triangle_error > triangle_tolerance_m:
            raise ValueError(f'{name}: native shape drift (vertex {vertex_error:.6f} m, '
                             f'triangle {triangle_error:.6f} m)')
        if normal_dot < MIN_ORIENTED_NORMAL_DOT:
            raise ValueError(f'{name}: serialized native contact-face winding changed '
                             f'(minimum normal dot {normal_dot:.7f})')
        worst_vertex = max(worst_vertex, vertex_error)
        worst_triangle = max(worst_triangle, triangle_error)
        lowest_dot = min(lowest_dot, normal_dot)
        total_unoriented += unoriented
        rows[name] = {
            'original_faces': len(src), 'native_faces': len(dst),
            'bidirectional_max_vertex_error_m': round(vertex_error, 8),
            'bidirectional_max_triangle_9d_error_m': round(triangle_error, 8),
            'min_oriented_normal_dot': round(normal_dot, 8),
            'source_faces_without_defined_native_orientation':unoriented,
        }
    return {
        'schema': SCHEMA if source_bodies is None else 'EDF41_R120_SEVEN_SK_SERIALIZED_SOURCE_STATIC_FIDELITY_V1',
        'original_collision_hkt_sha256': sha256(original_hkt41).hexdigest(),
        'actual_native_collision_hkt_sha256': sha256(native_hkt).hexdigest(),
        'source_static_faces_verified': sum(required_counts.values()),
        'source_static_bodies_verified': len(required_counts),
        'max_vertex_error_m': round(worst_vertex, 8),
        'max_triangle_9d_error_m': round(worst_triangle, 8),
        'min_oriented_normal_dot': round(lowest_dot, 8),
        'source_faces_without_defined_native_orientation':total_unoriented,
        'bodies': rows,
        'source_native_contact_geometry_fidelity': 'PASS_OFFLINE_SERIALIZED',
        'active_gameplay_collision_and_NPC_nav_qualified': False,
    }
