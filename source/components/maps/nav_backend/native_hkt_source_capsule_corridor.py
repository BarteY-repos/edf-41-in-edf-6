#!/usr/bin/env python3
"""R150: exact original MAD static-triangle contact along R149 *raw* HKT XYZ.

Every raw segment is supported by one serialized source HKT face. Map that
face back to ONE original triangle by all polygon vertices and its centroid,
then exclude ONLY that exact supporting triangle from the continuous upright
spine-rectangle versus static-triangle distance check (R89 mathematics).

Contacts include unqualified Havok filters and nearby floor surfaces; results
are diagnostic geometry witnesses, never EDF6 NPC passability or a nav carve.
No original source geometry is stored in the source-safe aggregate result.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math

from native_hkt_corridor_waypoints import NativeCorridorPath,_face_segment_supported
from source_nav_cave_capsule_sweep_r89 import (
    capsule_swept_spine_surface, triangle_triangle_distance_sq,
)

RADII_M=(.25,.5,.75)
HEIGHT_M=2.6
FLOOR_GAP_M=.03
INDEX_M=8.
MAX_TRIANGLES=35000
MAX_GRID_REFERENCES=200000
MAX_GRID_CELLS_PER_QUERY=10000
VERTEX_Y_TOLERANCE_M=.004
CENTROID_Y_TOLERANCE_M=.001
EPS=1.e-10


class NativeSourceCapsuleError(ValueError):
    pass


def _bbox(points,padding=0.):
    points=tuple(points)
    return (tuple(min(p[i] for p in points)-padding for i in range(3)),
            tuple(max(p[i] for p in points)+padding for i in range(3)))


def _overlap(a,b):
    return all(a[0][i]<=b[1][i]+EPS and b[0][i]<=a[1][i]+EPS for i in range(3))


def _normal_y(tri):
    a,b,c=tri
    u=tuple(b[k]-a[k] for k in range(3))
    v=tuple(c[k]-a[k] for k in range(3))
    ny=u[2]*v[0]-u[0]*v[2]
    norm=math.sqrt((u[1]*v[2]-u[2]*v[1])**2+ny**2+
                   (u[0]*v[1]-u[1]*v[0])**2)
    return ny/norm if norm>1.e-12 else 0.


def _source_y(tri,x,z,*,epsilon=1.e-4):
    a,b,c=tri
    ux,uz=b[0]-a[0],b[2]-a[2]
    vx,vz=c[0]-a[0],c[2]-a[2]
    dx,dz=x-a[0],z-a[2]
    den=ux*vz-uz*vx
    if abs(den)<1.e-10:return None
    s=(dx*vz-dz*vx)/den
    t=(ux*dz-uz*dx)/den
    if s< -epsilon or t< -epsilon or s+t>1.+epsilon:return None
    return a[1]+s*(b[1]-a[1])+t*(c[1]-a[1])


@dataclass(frozen=True)
class SourceCapsuleRouteAudit:
    source_faces_checked: int
    distinct_original_support_facet_ids: int
    raw_continuous_source_segments: int
    by_radius: dict
    native_runtime_clearance_qualified: bool=False


class OriginalTriangleGrid:
    """Bounded full-map index of exact 2014 MOPP triangles, no baked proxies."""

    def __init__(self,triangles,*,cell_m=INDEX_M):
        if not math.isfinite(cell_m) or not 1.<=cell_m<=64.:
            raise NativeSourceCapsuleError('invalid bounded source grid cell')
        if not 0<len(triangles)<=MAX_TRIANGLES:
            raise NativeSourceCapsuleError('original static MOPP facet count outside budget')
        self.triangles=tuple(tuple(tuple(float(v) for v in p) for p in tri)
                             for tri in triangles)
        self.cell_m=cell_m
        bins=defaultdict(list);refs=0;bounds=[];normals=[]
        for tri_id,tri in enumerate(self.triangles):
            if len(tri)!=3 or any(len(p)!=3 or not all(math.isfinite(v) for v in p)
                                 for p in tri):
                raise NativeSourceCapsuleError('invalid exact original MOPP 3D triangle')
            box=_bbox(tri)
            bounds.append(box);normals.append(_normal_y(tri))
            for x in range(math.floor(box[0][0]/cell_m),math.floor(box[1][0]/cell_m)+1):
                for z in range(math.floor(box[0][2]/cell_m),math.floor(box[1][2]/cell_m)+1):
                    bins[x,z].append(tri_id);refs+=1
                    if refs>MAX_GRID_REFERENCES:
                        raise NativeSourceCapsuleError('original full-map static index budget exceeded')
        self.index={k:tuple(v) for k,v in bins.items()}
        self.bounds=tuple(bounds)
        self.normals=tuple(normals)
        self.reference_count=refs

    def query(self,box):
        xmin,xmax=math.floor(box[0][0]/self.cell_m),math.floor(box[1][0]/self.cell_m)
        zmin,zmax=math.floor(box[0][2]/self.cell_m),math.floor(box[1][2]/self.cell_m)
        if (xmax-xmin+1)*(zmax-zmin+1)>MAX_GRID_CELLS_PER_QUERY:
            raise NativeSourceCapsuleError('unbounded source collision candidate window')
        candidates=set()
        for x in range(xmin,xmax+1):
            for z in range(zmin,zmax+1):candidates.update(self.index.get((x,z),()))
        return tuple(i for i in sorted(candidates) if _overlap(box,self.bounds[i]))

    def native_face_source_owner(self,face):
        """Demand one original facet for *all* serialized polygon vertices."""
        if len(face.polygon)<3:
            raise NativeSourceCapsuleError('native face has no area')
        cx,cy,cz=face.centroid
        tolerance=VERTEX_Y_TOLERANCE_M
        box=((cx-.01,cy-.01,cz-.01),(cx+.01,cy+.01,cz+.01))
        owners=[]
        for i in self.query(box):
            if self.normals[i]<.69999:continue
            tri=self.triangles[i]
            y=_source_y(tri,cx,cz)
            if y is None or abs(y-cy)>CENTROID_Y_TOLERANCE_M:continue
            if all((y0:=_source_y(tri,x,z)) is not None and abs(y0-py)<=tolerance
                   for x,py,z in face.polygon):
                owners.append(i)
        if len(owners)!=1:
            raise NativeSourceCapsuleError(
                f'native face original static facet identity not unique ({len(owners)} candidates)')
        return owners[0]

    def probe_source_segment(self,path,support_id,*,radius,height=HEIGHT_M,
                             floor_gap=FLOOR_GAP_M,candidates=None):
        """R150 exact distance kernel reused by R151 shortcuts and R153 routing.

        Returns original non-own triangle IDs (private, in-memory) and count of
        exact 3D triangle distances. Filtering/classification is the caller's
        explicit policy; an upward source facet is NOT silently walkable.
        """
        if not isinstance(support_id,int) or not 0<=support_id<len(self.triangles):
            raise NativeSourceCapsuleError('invalid exact source support facet')
        spine=capsule_swept_spine_surface(path,radius=radius,
                                          height=height,floor_gap=floor_gap)
        box=_bbox((v for tri in spine for v in tri),radius)
        if candidates is None:candidates=self.query(box)
        contacts=[];checks=0
        for tri_id in candidates:
            if tri_id==support_id or not _overlap(box,self.bounds[tri_id]):continue
            checks+=1;tri=self.triangles[tri_id]
            if (triangle_triangle_distance_sq(spine[0],tri)<=radius*radius+EPS or
                triangle_triangle_distance_sq(spine[1],tri)<=radius*radius+EPS):
                contacts.append(tri_id)
        return tuple(contacts),checks

    def sweep_raw_corridor(self,route:NativeCorridorPath,faces,*,radii=RADII_M,
                           height=HEIGHT_M,floor_gap=FLOOR_GAP_M):
        if (route is None or not route.face_path or
            len(route.raw_xyz)!=len(route.face_path)+1 or
            any(not 0<=fid<len(faces) for fid in route.face_path)):
            raise NativeSourceCapsuleError('R149 native raw XYZ face/path identity missing')
        if not radii or tuple(sorted(set(radii)))!=tuple(radii):
            raise NativeSourceCapsuleError('diagnostic radii must be strictly increasing')
        # Source-mapping failure must be atomic, before any clearance result.
        owned={fid:self.native_face_source_owner(faces[fid]) for fid in set(route.face_path)}
        outcomes={r:Counter() for r in radii}
        for j,face_id in enumerate(route.face_path):
            path=route.raw_xyz[j:j+2]
            if not _face_segment_supported(faces[face_id],path[0],path[1]):
                raise NativeSourceCapsuleError('raw 3D segment not supported by its original serialized HKT face')
            support=owned[face_id]
            # Query one padded 3D bbox for all profiles, then test exactly.
            low=(min(p[0] for p in path)-max(radii),
                 min(p[1] for p in path)-max(radii),
                 min(p[2] for p in path)-max(radii))
            high=(max(p[0] for p in path)+max(radii),
                  max(p[1] for p in path)+height+max(radii),
                  max(p[2] for p in path)+max(radii))
            nearby=self.query((low,high))
            for radius in radii:
                counters=outcomes[radius]
                counters['raw_native_face_segments_swept']+=1
                touched=Counter()
                contacts,checks=self.probe_source_segment(path,support,
                    radius=radius,height=height,floor_gap=floor_gap,candidates=nearby)
                counters['exact_source_triangle_distance_tests']+=checks
                for tri_id in contacts:
                    alignment=self.normals[tri_id]
                    kind='upward_adjacent_floor' if alignment>=.70 else (
                        'downward_roof' if alignment<=-.70 else 'wall_or_slope')
                    touched[kind]+=1
                if touched:
                    counters['raw_segments_with_original_nonown_facet_contact']+=1
                    counters['contacted_original_triangle_pairs']+=sum(touched.values())
                    for kind,n in touched.items():counters[f'contact_pairs_{kind}']+=n
        radius_report={str(r):{
            'diagnostic_radius_m':r,'diagnostic_height_m':height,
            'diagnostic_floor_gap_m':floor_gap,
            **{key:outcomes[r][key] for key in (
                'raw_native_face_segments_swept','exact_source_triangle_distance_tests',
                'raw_segments_with_original_nonown_facet_contact',
                'contacted_original_triangle_pairs','contact_pairs_upward_adjacent_floor',
                'contact_pairs_downward_roof','contact_pairs_wall_or_slope')},
            'raw_segments_without_observed_nonown_facet_contact':(
                len(route.face_path)-outcomes[r]['raw_segments_with_original_nonown_facet_contact']),
            'original_static_filter_or_EDF6_actor_validated':False,
        } for r in radii}
        return SourceCapsuleRouteAudit(len(route.face_path),len(set(owned.values())),
                                       len(route.face_path),radius_report)
