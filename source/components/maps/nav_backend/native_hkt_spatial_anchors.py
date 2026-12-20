#!/usr/bin/env python3
"""R147: source-coordinate position -> exact serialized HKT surface/face.

The locator uses native HKT geometry, never the pre-serialization authoring
mesh. XZ may cover several floors; caller MUST provide world Y and an explicit
vertical tolerance. Ambiguity fails closed. No agent radius, snap distance or
character height is inferred from an arbitrary gameplay class.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math

from native_hkt_face_routes import NativeFaceGraph, NativeFaceRouteError, route_hops

GRID_M=64.
MAX_BINS_PER_FACE=32


class NativeAnchorError(ValueError):
    pass


@dataclass(frozen=True)
class ProjectedFace:
    global_face: int
    tile: int
    polygon: tuple[tuple[float,float,float],...]
    bounds: tuple[float,float,float,float]
    centroid: tuple[float,float,float]


@dataclass(frozen=True)
class FaceAnchor:
    global_face: int
    tile: int
    surface_y: float
    vertical_delta_m: float


def _barycentric_y(tri, x:float, z:float, epsilon:float):
    a,b,c=tri
    abx,abz=b[0]-a[0],b[2]-a[2]
    acx,acz=c[0]-a[0],c[2]-a[2]
    denom=abx*acz-abz*acx
    if abs(denom)<1.e-10:
        return None
    dx,dz=x-a[0],z-a[2]
    u=(dx*acz-dz*acx)/denom
    v=(abx*dz-abz*dx)/denom
    if u < -epsilon or v < -epsilon or u+v > 1.+epsilon:
        return None
    return a[1]+u*(b[1]-a[1])+v*(c[1]-a[1])


class NativeFaceLocator:
    def __init__(self,root:dict,*,grid_m=GRID_M,min_up_normal=0.69999):
        if not math.isfinite(grid_m) or grid_m<=0:
            raise NativeAnchorError('invalid native XZ face grid')
        if not math.isfinite(min_up_normal) or not 0.5 <= min_up_normal <= 1.0:
            raise NativeAnchorError('experimental source face slope threshold outside bounded range')
        named=root.get('namedVariants') or []
        navs=[v['variant'] for v in named if v['className']=='hkaiNavMesh']
        if not navs:
            raise NativeAnchorError('source-binary HKT contains no navmesh faces')
        self.grid_m=float(grid_m)
        polygons=[];bins=defaultdict(list);global_face=0
        for tile,nav in enumerate(navs):
            faces=nav['faces'] if isinstance(nav['faces'],list) else [nav['faces']]
            edges=nav['edges'] if isinstance(nav['edges'],list) else [nav['edges']]
            verts=nav['vertices'] if isinstance(nav['vertices'],list) else [nav['vertices']]
            for face in faces:
                start=face['startEdgeIndex'];stop=start+face['numEdges']
                if start<0 or stop>len(edges) or stop-start<3:
                    raise NativeAnchorError('invalid serialized native face loop')
                if any(edges[i]['b']!=edges[start if i+1==stop else i+1]['a']
                       for i in range(start,stop)):
                    raise NativeAnchorError('broken directed native polygon edge cycle')
                ids=[edges[i]['a'] for i in range(start,stop)]
                loop=tuple(tuple(float(v) for v in verts[i][:3]) for i in ids)
                if not all(math.isfinite(v) for pt in loop for v in pt):
                    raise NativeAnchorError('nonfinite source-binary face coordinates')
                # Source HKT has upward normals and planar convex polygons.
                # A generic navmesh can have concave or nonplanar faces; these
                # are intentionally not accepted by this bounded locator.
                ab=[loop[1][k]-loop[0][k] for k in range(3)]
                ac=[loop[2][k]-loop[0][k] for k in range(3)]
                ny=ab[2]*ac[0]-ab[0]*ac[2]
                magnitude=math.sqrt(sum(v*v for v in (
                    ab[1]*ac[2]-ab[2]*ac[1],ny,ab[0]*ac[1]-ab[1]*ac[0])))
                if magnitude<=1.e-10 or ny/magnitude < min_up_normal:
                    raise NativeAnchorError('HKT face is not source-qualified positive-up')
                xmin,xmax=min(p[0] for p in loop),max(p[0] for p in loop)
                zmin,zmax=min(p[2] for p in loop),max(p[2] for p in loop)
                centroid=tuple(math.fsum(p[k] for p in loop)/len(loop) for k in range(3))
                polygon=ProjectedFace(global_face,tile,loop,(xmin,xmax,zmin,zmax),centroid)
                polygons.append(polygon)
                min_tx,max_tx=math.floor(xmin/grid_m),math.floor(xmax/grid_m)
                min_tz,max_tz=math.floor(zmin/grid_m),math.floor(zmax/grid_m)
                if (max_tx-min_tx+1)*(max_tz-min_tz+1)>MAX_BINS_PER_FACE:
                    raise NativeAnchorError('one source HKT face spans too many XZ index cells')
                for tx in range(min_tx,max_tx+1):
                    for tz in range(min_tz,max_tz+1):
                        bins[(tx,tz)].append(global_face)
                global_face+=1
        self.faces=tuple(polygons)
        self.bins={key:tuple(sorted(set(value))) for key,value in bins.items()}

    def candidates(self,point,*,xz_epsilon_m=1.e-4):
        if len(point)!=3 or any(not math.isfinite(float(x)) for x in point):
            raise NativeAnchorError('native foot position must be finite XYZ')
        if not math.isfinite(xz_epsilon_m) or not 0 <= xz_epsilon_m <= .01:
            raise NativeAnchorError('XZ geometric epsilon outside bounded precision budget')
        x,y,z=map(float,point)
        tx,tz=math.floor(x/self.grid_m),math.floor(z/self.grid_m)
        ids=set()
        for bx in (tx-1,tx,tx+1):
            for bz in (tz-1,tz,tz+1):
                ids.update(self.bins.get((bx,bz),()))
        hits=[]
        for fi in sorted(ids):
            face=self.faces[fi]
            xmin,xmax,zmin,zmax=face.bounds
            if not xmin-xz_epsilon_m<=x<=xmax+xz_epsilon_m or not zmin-xz_epsilon_m<=z<=zmax+xz_epsilon_m:
                continue
            root=face.polygon[0]
            height=None
            for k in range(1,len(face.polygon)-1):
                val=_barycentric_y((root,face.polygon[k],face.polygon[k+1]),x,z,1.e-5)
                if val is not None:
                    height=val
                    break
            if height is not None:
                hits.append(FaceAnchor(fi,face.tile,height,abs(y-height)))
        return tuple(sorted(hits,key=lambda p:(p.vertical_delta_m,p.global_face)))

    def unique_support(self,point,*,max_vertical_delta_m:float,
                       separation_m:float=1.e-4):
        if (not math.isfinite(max_vertical_delta_m) or max_vertical_delta_m<0 or
            max_vertical_delta_m>1000):
            raise NativeAnchorError('explicit source footpoint Y tolerance required')
        if not math.isfinite(separation_m) or not 0<separation_m<=.01:
            raise NativeAnchorError('invalid nearest-surface uniqueness tolerance')
        candidates=[c for c in self.candidates(point)
                    if c.vertical_delta_m<=max_vertical_delta_m]
        if not candidates:
            raise NativeAnchorError('no serialized native face supports this source XYZ/Y')
        first=candidates[0]
        if len(candidates)>1 and abs(candidates[1].vertical_delta_m-first.vertical_delta_m)<=separation_m:
            raise NativeAnchorError('ambiguous overlapping source nav faces at footpoint')
        return first


def route_positions(graph:NativeFaceGraph,locator:NativeFaceLocator,
                    start_xyz,end_xyz,*,max_vertical_delta_m:float):
    """Real HKT face BFS from two *explicit* source/world foot positions."""
    if len(graph.adjacency)!=len(locator.faces):
        raise NativeAnchorError('locator and route graph have mismatched face counts')
    start=locator.unique_support(start_xyz,max_vertical_delta_m=max_vertical_delta_m)
    end=locator.unique_support(end_xyz,max_vertical_delta_m=max_vertical_delta_m)
    path=route_hops(graph,start.global_face,end.global_face)
    return {'start':start,'end':end,'native_face_path':path,
            'topology_reachable':path is not None,
            'agent_clearance_or_runtime_pass':False}


def native_centroid_reprojection_audit(locator:NativeFaceLocator):
    """Source-safe metrics only; all private positions are discarded."""
    matched=stacked=unique=ambiguous=0
    max_y_error=0.
    for face in locator.faces:
        hits=locator.candidates(face.centroid)
        own=next((h for h in hits if h.global_face==face.global_face),None)
        if own is None or own.vertical_delta_m>5.e-4:
            raise NativeAnchorError('native face centroid does not reproject to its own surface')
        matched+=1;max_y_error=max(max_y_error,own.vertical_delta_m)
        if any(abs(h.surface_y-own.surface_y)>.5 for h in hits):stacked+=1
        nearby=[h for h in hits if h.vertical_delta_m<=5.e-4]
        if len(nearby)==1:unique+=1
        else:ambiguous+=1
    return {'serialized_faces_reprojected':matched,
            'native_centroids_uniquely_locatable_with_0p5mm':unique,
            'native_centroids_ambiguous_at_same_Y':ambiguous,
            'native_centroids_with_other_XZ_floor_more_than_0p5m_away':stacked,
            'max_self_reprojection_Y_error_m':max_y_error,
            'original_coordinates_exported':False,
            'agent_radius_or_height_assumed':False}
