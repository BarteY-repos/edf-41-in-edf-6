"""Compare original EDF4.1 non-SK MOPP faces with serialized EDF6 collision.

This is a source-geometry gate for Havok 2014 -> Havok 2020 map conversion,
not an NPC-clearance, MAPB owner-selection, or runtime Havok filter test.
Original triangles stay in memory. Only aggregate errors and hashes leave it.
"""
from __future__ import annotations

from hashlib import sha256
import math

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching
from scipy.spatial import cKDTree

import hkcms
from edf41_source_mad import e41_bodies, extract_mesh_body, resolved_shape


class NonSKMeshFidelityError(ValueError):
    pass


def match_oriented_faces(source, native, *, max_vertex_error_m=0.25,
                         min_normal_dot=0.90,
                         include_native_match_indices=False,
                         source_material_tags=None,native_material_tags=None):
    """Match faces regardless of serialized order and vertex starting corner.

    Uses a bijection between face centroids and a symmetric three-vertex
    distance plus oriented normal. A duplicate/tied centroid rejects the
    profile rather than silently pairing two different faces. The 25 cm
    ceiling accommodates coarse packed vertex quantization on large meshes;
    it is a diagnostic ceiling, not a native NPC runtime tolerance.
    """
    s = np.asarray(source, dtype=np.float64)
    n = np.asarray(native, dtype=np.float64)
    if (s.ndim != 3 or s.shape[1:] != (3, 3) or n.shape != s.shape or
            not len(s) or not np.isfinite(s).all() or not np.isfinite(n).all()):
        raise NonSKMeshFidelityError('missing, changed or nonfinite collider faces')
    if not math.isfinite(max_vertex_error_m) or not 0 < max_vertex_error_m <= .25:
        raise NonSKMeshFidelityError('invalid maximum geometric displacement')
    if not math.isfinite(min_normal_dot) or not 0.9 <= min_normal_dot <= 1.:
        raise NonSKMeshFidelityError('invalid orientation threshold')
    if (source_material_tags is None)!=(native_material_tags is None):
        raise NonSKMeshFidelityError('source/native material tags must be supplied together')
    if source_material_tags is not None:
        src_tags=np.asarray(source_material_tags)
        dst_tags=np.asarray(native_material_tags)
        if (src_tags.shape!=(len(s),) or dst_tags.shape!=(len(n),) or
                not np.issubdtype(src_tags.dtype,np.integer) or
                not np.issubdtype(dst_tags.dtype,np.integer)):
            raise NonSKMeshFidelityError('source/native material tag arrays malformed')

    sn = np.cross(s[:, 1]-s[:, 0], s[:, 2]-s[:, 0])
    nn = np.cross(n[:, 1]-n[:, 0], n[:, 2]-n[:, 0])
    sl = np.linalg.norm(sn, axis=1)
    nl = np.linalg.norm(nn, axis=1)
    # The compressed-mesh section ordering is unrelated to input order, and
    # several source triangles may have the same centroid. A nearest-centroid
    # *single* match can therefore report a false normal reversal or miss a
    # missing duplicate. Construct an orientation/geometry-qualified sparse
    # bipartite graph, then require one native face per original source face.
    count = len(s)
    nearest = min(12, count)
    near_dist, near_ids = cKDTree(n.mean(axis=1)).query(s.mean(axis=1), k=nearest)
    near_dist = np.asarray(near_dist).reshape(count, nearest)
    near_ids = np.asarray(near_ids).reshape(count, nearest)
    source_rows, native_cols = [], []
    for start in range(0, count, 512):
        end = min(start+512, count)
        cand = near_ids[start:end]
        target = n[cand]
        d = np.linalg.norm(s[start:end, None, :, None, :] -
                           target[:, :, None, :, :], axis=4)
        max_vertex = np.maximum(np.min(d, axis=3).max(axis=2),
                                np.min(d, axis=2).max(axis=2))
        target_sl = nl[cand]
        source_sl = sl[start:end, None]
        coincident_degenerate = (source_sl <= 1e-4) & (target_sl <= 1e-4)
        dot = np.sum(sn[start:end, None, :] * nn[cand], axis=2) / np.maximum(
            source_sl * target_sl, 1e-15)
        orientations = coincident_degenerate | (
            (source_sl > 1e-4) & (target_sl > 1e-4) &
            (dot > 0.) & ((dot >= min_normal_dot) | (source_sl <= .05)))
        good = ((near_dist[start:end] <= max_vertex_error_m) &
                (max_vertex <= max_vertex_error_m) & orientations)
        if source_material_tags is not None:
            good &= (src_tags[start:end,None]==dst_tags[cand])
        r, c = np.nonzero(good)
        source_rows.extend((r+start).tolist())
        native_cols.extend(cand[r, c].tolist())
    if not source_rows:
        raise NonSKMeshFidelityError('no native faces retain source location and orientation')
    graph = csr_matrix((np.ones(len(source_rows), dtype=np.int8),
                        (source_rows, native_cols)), shape=(count, count))
    indices = maximum_bipartite_matching(graph, perm_type='column')
    if np.any(indices < 0):
        raise NonSKMeshFidelityError(
            'no complete source-to-native oriented face bijection '
            f'(unmatched={int(np.count_nonzero(indices < 0))}, '
            f'no_candidate={int(np.count_nonzero(np.diff(graph.indptr)==0))})')
    matched = n[indices]
    ds = np.linalg.norm(s.mean(axis=1)-matched.mean(axis=1), axis=1)
    d = np.linalg.norm(s[:, :, None, :] - matched[:, None, :, :], axis=3)
    max_error = float(max(np.min(d, axis=2).max(), np.min(d, axis=1).max()))
    valid = (sl > 1e-4) & (nl[indices] > 1e-4)
    dots = np.sum(sn[valid] * nn[indices][valid], axis=1) / (sl[valid] * nl[indices][valid])
    lowest = float(dots.min()) if len(dots) else 1.
    result={'faces':count, 'max_centroid_error_m':round(float(ds.max()), 8),
            'max_vertex_error_m':round(max_error, 8),
            'min_oriented_normal_dot':round(lowest, 8),
            'degenerate_source_faces':int((~valid).sum())}
    if include_native_match_indices:
        # Diagnostic-only one-to-one mapping for R194 source material parity.
        # Never expose these original per-face indices in source-safe reports.
        result['native_match_indices']=indices
    return result


def verify_mesh_faces(original_edf41_mad: bytes, native_edf6_collision_hkt: bytes,
                      *, max_vertex_error_m=0.25):
    reader, bodies = e41_bodies(original_edf41_mad)
    tag = hkcms.Tag(native_edf6_collision_hkt)
    native_by_name = hkcms.bodies(tag)
    selected = []
    skipped = {}
    for body in bodies:
        if body.shape_class != 'hkpMoppBvTreeShape':
            skipped[body.name] = 'not_MOPP'
            continue
        outer = resolved_shape(reader, body)
        child = (outer.get('child') or {}).get('childShape')
        if not isinstance(child, dict) or child.get('$class') != 'hkpStorageExtendedMeshShape':
            skipped[body.name] = 'not_direct_storage_mesh'
            continue
        selected.append(body)
    if not selected:
        raise NonSKMeshFidelityError('no direct source MOPP mesh bodies to verify')
    results = {}
    for body in selected:
        ix = native_by_name.get(body.name)
        if ix is None or tag.item(ix)[0] != 'hknpCompressedMeshShape':
            raise NonSKMeshFidelityError('native compressed mesh missing: ' + body.name)
        mesh = extract_mesh_body(reader, body)
        s = np.asarray(mesh.vertices, dtype=np.float64)[np.asarray(mesh.triangles, dtype=np.int64)]
        n = np.asarray(hkcms.Cms(tag, bytearray(native_edf6_collision_hkt), ix).triangles(),
                       dtype=np.float64)
        try:
            results[body.name] = match_oriented_faces(s, n, max_vertex_error_m=max_vertex_error_m)
        except NonSKMeshFidelityError as exc:
            raise NonSKMeshFidelityError(f'{body.name}: {exc}') from exc
    return {'schema':'EDF41_R140_NONSK_ORIGINAL_TO_NATIVE_MOPP_FACE_FIDELITY_V1',
            'original_MAD_sha256':sha256(original_edf41_mad).hexdigest(),
            'actual_native_collision_hkt_sha256':sha256(native_edf6_collision_hkt).hexdigest(),
            'original_rigid_bodies':len(bodies),
            'direct_MOPP_bodies_verified':len(selected),
            'faces_verified':sum(x['faces'] for x in results.values()),
            'excluded_shape_classes':skipped,
            'max_vertex_error_ceiling_m':max_vertex_error_m,
            'max_observed_vertex_error_m':max(x['max_vertex_error_m'] for x in results.values()),
            'min_oriented_normal_dot':min(x['min_oriented_normal_dot'] for x in results.values()),
            'source_native_MOPP_face_fidelity':'PASS_OFFLINE_SERIALIZED_SUBSET',
            'runtime_collision_filter_and_NPC_navigation_qualified':False,
            'bodies':results}
