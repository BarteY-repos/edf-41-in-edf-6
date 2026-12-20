"""R120: 3D collision surface parity across native mesh re-triangulation.

The R119 Heigen verifier intentionally checks per-triangle identity. Original
EDF4.1 water/architectural hulls can have equivalent surfaces with a changed
triangle diagonal after the native EDF6 compressed-mesh bake. Compare real
3D filled surfaces in both directions, preserving vertex coverage and face
winding; never confuse this with active NPC contacts or NAV clearance.
"""
from __future__ import annotations

import math
from hashlib import sha256

import numpy as np
from scipy.spatial import cKDTree

from heigen_native_static_fidelity_r119 import _native_shapes
from source_nav_swept_sphere_clearance_r56 import point_triangle_distance_sq

SURFACE_TOLERANCE_M = 0.004
MAX_VERTEX_DISPLACEMENT_M = 0.001
# Native compressed-mesh baking can re-triangulate non-coplanar hulls. Local
# facet normals are *not* invariant under this operation; report their minimum
# for contact-physics research but do not use it as an equivalence gate.
# Geometry within 4 mm is only a positional static-shape qualification.


def _surface_direction(src: np.ndarray, dst: np.ndarray, *, max_distance: float):
    bounds_lo=np.min(dst,axis=1)
    bounds_hi=np.max(dst,axis=1)
    errors=[];normal_dots=[];degenerate=0
    samples=((1/3,1/3,1/3),(.5,.5,0.),(0.,.5,.5),(.5,0.,.5))
    eps=max_distance*1.01
    for tri in src:
        cross=np.cross(tri[1]-tri[0],tri[2]-tri[0]);clen=float(np.linalg.norm(cross))
        normal=cross/clen if clen>1e-6 else None
        if normal is None:degenerate+=1
        for a,b,c in samples:
            p=a*tri[0]+b*tri[1]+c*tri[2]
            possible=np.flatnonzero(np.all(bounds_lo<=p+eps,axis=1)&
                                    np.all(bounds_hi>=p-eps,axis=1))
            if not len(possible):
                raise ValueError('original face surface has no opposite-mesh AABB support')
            best=float('inf');best_dot=None
            for j in possible:
                other=dst[j]
                d2=point_triangle_distance_sq(p,other)
                if d2 < best:
                    best=d2
                if normal is not None and d2 <= max_distance*max_distance:
                    other_cross=np.cross(other[1]-other[0],other[2]-other[0]);onorm=float(np.linalg.norm(other_cross))
                    if onorm>1e-6:
                        dot=float(np.dot(normal,other_cross/onorm))
                        best_dot=dot if best_dot is None else max(best_dot,dot)
            error=math.sqrt(max(0.,best))
            if error>max_distance:
                raise ValueError(f'original and native filled collision surfaces differ by {error:.5f}m')
            errors.append(error)
            if normal is not None and best_dot is not None:
                normal_dots.append(best_dot)
    return max(errors,default=0.), min(normal_dots,default=1.),degenerate,len(errors)


def compare_source_native_surfaces(native_hkt: bytes, source_bodies: dict, *,
                                   max_distance_m=SURFACE_TOLERANCE_M) -> dict:
    if not (0<max_distance_m<=SURFACE_TOLERANCE_M and math.isfinite(max_distance_m)):
        raise ValueError('unqualified source/native surface tolerance')
    native=_native_shapes(native_hkt,source_bodies)
    worst_v=worst_s=0.;normal=1.;degens=0;sample_count=0;rows={}
    for name in sorted(source_bodies):
        src=np.asarray(source_bodies[name].triangles,dtype=np.float64)
        dst=np.asarray(native[name],dtype=np.float64)
        if not len(src) or not len(dst) or not np.isfinite(src).all() or not np.isfinite(dst).all():
            raise ValueError(f'{name}: missing or nonfinite native/source collision geometry')
        aa=src.reshape(-1,3);bb=dst.reshape(-1,3)
        vertex_error=max(float(cKDTree(aa).query(bb,workers=1)[0].max()),
                         float(cKDTree(bb).query(aa,workers=1)[0].max()))
        if vertex_error>MAX_VERTEX_DISPLACEMENT_M:
            raise ValueError(f'{name}: source/native collision vertices displaced {vertex_error:.5f}m')
        try:
            f,fn,deg,n1=_surface_direction(src,dst,max_distance=max_distance_m)
            b,bn,_deg,n2=_surface_direction(dst,src,max_distance=max_distance_m)
        except ValueError as exc:
            raise ValueError(f'{name}: {exc}') from exc
        worst_v=max(worst_v,vertex_error);worst_s=max(worst_s,f,b)
        normal=min(normal,fn,bn);degens+=deg;sample_count+=n1+n2
        rows[name]={
            'original_facets':len(src),'native_facets':len(dst),
            'max_vertex_displacement_m':round(vertex_error,8),
            'max_surface_sample_distance_m':round(max(f,b),8),
            'min_defined_oriented_normal_dot':round(min(fn,bn),8),
            'original_degenerate_facets_without_defined_normal':deg,
        }
    return {
        'schema':'EDF41_R120_SEVEN_SK_NATIVE_FILLED_COLLISION_SURFACE_PARITY_V1',
        'status':'SOURCE_NATIVE_COLLISION_POSITIONAL_SURFACE_PASS__NORMAL_AND_RUNTIME_NOT_QUALIFIED',
        'original_source_static_templates':len(rows),
        'original_source_faces':sum(len(body.triangles) for body in source_bodies.values()),
        'native_faces':sum(len(native[name]) for name in native),
        'bidirectional_filled_triangle_samples':sample_count,
        'source_degenerate_faces_preserved_geometrically':degens,
        'max_vertex_displacement_m':round(worst_v,8),
        'max_filled_surface_deviation_m':round(worst_s,8),
        'minimum_defined_contact_normal_dot':round(normal,8),
        'surface_normals_qualified':False,
        'actual_native_HKT_SHA256':sha256(native_hkt).hexdigest(),
        'bodies':rows,
        'active_EDF6_collision_filter_or_NPC_qualified':False,
        'installable':False,
    }
