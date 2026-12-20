#!/usr/bin/env python3
"""R149: source-HKT face path -> checked, ordered 3D portal waypoints.

The raw polyline visits exact serialized half-edge midpoints. Each segment is
supported by its OWN convex native polygon, never an XZ-only floor guess.
Optional shortcut removal checks every crossed real portal in order and every
traversed face's Y surface; it is not an agent capsule/headroom/LOS test.
No proprietary XYZ data is written to the source-safe replay report.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import struct

from native_hkt_face_routes import SENTINEL, NativeFaceRouteError, _items
from native_hkt_spatial_anchors import NativeFaceLocator, _barycentric_y
from native_hkt_portal_width_routes import (
    NativePortalWidthGraph, _span, route_with_min_portal_width,
)


class NativeCorridorError(ValueError):
    pass


@dataclass(frozen=True)
class PhysicalPortal:
    face_a: int
    face_b: int
    point_a: tuple[float,float,float]
    point_b: tuple[float,float,float]
    horizontal_span_m: float
    kind: str
    exact_float32: bool

    @property
    def center(self):
        return tuple((u+v)*.5 for u,v in zip(self.point_a,self.point_b))


@dataclass(frozen=True)
class NativeCorridorPath:
    face_path: tuple[int,...]
    portals: tuple[PhysicalPortal,...]
    raw_xyz: tuple[tuple[float,float,float],...]
    simplified_xyz: tuple[tuple[float,float,float],...]
    raw_length_m: float
    simplified_length_m: float
    validated_surface_segments: int
    qualified_npc_capsule_or_runtime: bool=False


def _wire(point):
    return tuple(struct.pack('<f',float(x)) for x in point[:3])


def _portal(a,b,p,q,r,s,kind):
    left=tuple(float(x) for x in p[:3]);right=tuple(float(x) for x in q[:3])
    w,_=_span(left,right);w2,_=_span(r,s)
    exact=_wire(p)==_wire(s) and _wire(q)==_wire(r)
    if kind=='STREAMING' and not exact:
        raise NativeCorridorError('invalid native streaming exact geometry')
    return PhysicalPortal(min(a,b),max(a,b),left,right,min(w,w2),kind,exact)


def physical_portals_from_hkt(root:dict,validated:NativePortalWidthGraph):
    """Index native endpoints, and reject any mismatch in R148 portal widths."""
    navs=[row['variant'] for row in _items(root.get('namedVariants'))
          if row.get('className')=='hkaiNavMesh']
    if len(navs)!=len(validated.graph.tile_offsets):
        raise NativeCorridorError('HKT section roster differs from native graph')
    by_pair=defaultdict(list);all_portals=[]
    for ti,nav in enumerate(navs):
        edges=_items(nav['edges']);verts=_items(nav['vertices']);faces=_items(nav['faces'])
        owners=[None]*len(edges)
        for fi,f in enumerate(faces):
            for ei in range(f['startEdgeIndex'],f['startEdgeIndex']+f['numEdges']):
                owners[ei]=validated.graph.tile_offsets[ti]+fi
        for ei,e in enumerate(edges):
            oe=e['oppositeEdge']
            if oe==SENTINEL or ei>=oe:continue
            other=edges[oe]
            all_portals.append(_portal(owners[ei],owners[oe],
                verts[e['a']],verts[e['b']],verts[other['a']],verts[other['b']],'INTERNAL'))
    for nav in navs:
        for ann in _items(nav.get('streamingSets')):
            if ann['side']!=0:continue
            ss=ann['streamingSet'];ends=[]
            for ti,key in ((ss['aSectionUid'],'aFaceEdgeIndex'),
                           (ss['bSectionUid'],'bFaceEdgeIndex')):
                ref=_items(ss['meshConnections'])
                # Process each connection below, with source tile/face pairing.
                ends.append((ti,key,ref))
            a,akey,connections=ends[0];b,bkey,_=ends[1]
            for conn in connections:
                p=[]
                for tile,key in ((a,akey),(b,bkey)):
                    row=conn[key];e=_items(navs[tile]['edges'])[row['edgeIndex']]
                    verts=_items(navs[tile]['vertices'])
                    p.append((validated.graph.tile_offsets[tile]+row['faceIndex'],
                              verts[e['a']],verts[e['b']]))
                all_portals.append(_portal(p[0][0],p[1][0],p[0][1],p[0][2],
                                            p[1][1],p[1][2],'STREAMING'))
    def signature(portals):
        return Counter((p.face_a,p.face_b,p.kind,struct.pack('<d',p.horizontal_span_m))
                       for p in portals)
    got=signature(all_portals)
    expected=signature(tuple(PhysicalPortal(p.face_a,p.face_b,(0.,0.,0.),(0.,0.,0.),
                                            p.xz_width_m,p.kind,p.exact_reversed_float32)
                              for p in validated.portals))
    if got!=expected or len(all_portals)!=len(validated.portals):
        raise NativeCorridorError('source-native portal endpoints disagree with validated R148 widths')
    for p in all_portals:
        by_pair[p.face_a,p.face_b].append(p)
    for key in by_pair:
        by_pair[key].sort(key=lambda p:(-p.horizontal_span_m,p.kind,p.point_a,p.point_b))
    return {key:tuple(rows) for key,rows in by_pair.items()}


def _support_y(face,x:float,z:float):
    polygon=face.polygon;origin=polygon[0]
    for j in range(1,len(polygon)-1):
        y=_barycentric_y((origin,polygon[j],polygon[j+1]),x,z,1.e-5)
        if y is not None:return y
    return None


def _require_convex_native_xz_face(face):
    """Require convex XZ shape; native float32 polygon may be mildly warped."""
    polygon=face.polygon
    signs=set()
    for i in range(len(polygon)):
        a,b,c=(polygon[(i+j)%len(polygon)] for j in range(3))
        side=(b[0]-a[0])*(c[2]-b[2])-(b[2]-a[2])*(c[0]-b[0])
        if side>1.e-9:signs.add(1)
        elif side< -1.e-9:signs.add(-1)
    if len(signs)!=1:
        raise NativeCorridorError('nonconvex or degenerate native HKT polygon cannot certify XYZ corridor')


def audit_all_native_corridor_faces(locator:NativeFaceLocator):
    """Full-map convexity and float32 fan-warp census; no XYZ export."""
    max_error=0.;warped=0
    for face in locator.faces:
        _require_convex_native_xz_face(face)
        polygon=face.polygon
        if len(polygon)==3:continue
        a,b,c=polygon[:3]
        abx,abz=b[0]-a[0],b[2]-a[2]
        acx,acz=c[0]-a[0],c[2]-a[2]
        denom=abx*acz-abz*acx
        if abs(denom)<1.e-10:
            raise NativeCorridorError('native HKT polygon reference fan triangle degenerate')
        error=0.
        for p in polygon:
            dx,dz=p[0]-a[0],p[2]-a[2]
            u=(dx*acz-dz*acx)/denom
            v=(abx*dz-abz*dx)/denom
            error=max(error,abs(a[1]+u*(b[1]-a[1])+v*(c[1]-a[1])-p[1]))
        max_error=max(max_error,error)
        warped+=int(error>.0005)
    return {'all_native_HKT_faces_convex_validated':len(locator.faces),
            'native_HKT_faces_over_0p5mm_off_first_triangle_plane':warped,
            'max_original_native_float32_polygon_plane_error_m':round(max_error,7),
            'nonplanar_native_faces_handled_as_piecewise_triangle_fans':True,
            'source_original_polygon_XYZ_exported':False}


def _face_segment_supported(face,a,b,lo=0.,hi=1.,*,y_epsilon_m=.0005):
    # An HKT polygon may be a slightly warped float32 fan: it is NOT safe to
    # assume one global plane. Split at every internal fan diagonal; within
    # each convex triangle both the HKT surface Y and segment Y are affine,
    # hence endpoint checks bound the full continuous interval analytically.
    if hi<lo:return False
    if hi-lo<=1.e-10:
        xyz=tuple((1.-lo)*a[k]+lo*b[k] for k in range(3))
        y=_support_y(face,xyz[0],xyz[2])
        return y is not None and abs(y-xyz[1])<=y_epsilon_m
    times=[lo,hi]
    for j in range(2,len(face.polygon)-1):
        t=_xz_intersection_points_t(a,b,face.polygon[0],face.polygon[j])
        if t is not None and lo<t<hi:times.append(t)
    times.sort()
    for begin,end in zip(times,times[1:]):
        if end-begin<1.e-10:continue
        for t in (begin,(begin+end)*.5,end):
            xyz=tuple((1.-t)*a[k]+t*b[k] for k in range(3))
            y=_support_y(face,xyz[0],xyz[2])
            if y is None or abs(y-xyz[1])>y_epsilon_m:return False
    return True


def _xz_intersection_points_t(a,b,c,d):
    """Cross an actual XZ edge segment; reject ambiguous collinearity."""
    dx,dz=b[0]-a[0],b[2]-a[2]
    ex,ez=d[0]-c[0],d[2]-c[2]
    cross=dx*ez-dz*ex
    if abs(cross)<1.e-10:return None
    wx,wz=c[0]-a[0],c[2]-a[2]
    t=(wx*ez-wz*ex)/cross
    s=(wx*dz-wz*dx)/cross
    if not -1.e-8<=t<=1.+1.e-8 or not -1.e-8<=s<=1.+1.e-8:
        return None
    return max(0.,min(1.,t))


def _xz_intersection_t(a,b,portal):
    return _xz_intersection_points_t(a,b,portal.point_a,portal.point_b)


def _supported_shortcut(faces,portals,waypoints,i,j):
    """Can one 3D segment replace waypoints[i+1:j] without leaving faces?"""
    a,b=waypoints[i],waypoints[j]
    times=[0.]
    for k in range(i,j-1):
        t=_xz_intersection_t(a,b,portals[k])
        if t is None or t<times[-1]-1.e-8:return False
        times.append(t)
    times.append(1.)
    if len(times)-1!=j-i:raise NativeCorridorError('native shortcut face/portal count mismatch')
    return all(_face_segment_supported(faces[i+k],a,b,times[k],times[k+1])
               for k in range(j-i))


def _length(points):
    return math.fsum(math.dist(a,b) for a,b in zip(points,points[1:]))


def _check_locator_binary_geometry_identity(root,locator):
    """No identical-width but shifted HKT can reuse a different XYZ locator."""
    navs=[row['variant'] for row in _items(root.get('namedVariants'))
          if row.get('className')=='hkaiNavMesh']
    global_face=0
    for tile,nav in enumerate(navs):
        verts=_items(nav['vertices']);edges=_items(nav['edges'])
        for face in _items(nav['faces']):
            start=face['startEdgeIndex'];end=start+face['numEdges']
            polygon=tuple(tuple(float(x) for x in verts[edges[i]['a']][:3])
                          for i in range(start,end))
            if global_face>=len(locator.faces) or locator.faces[global_face].tile!=tile or polygon!=locator.faces[global_face].polygon:
                raise NativeCorridorError('native HKT polygon/XYZ locator geometry drift')
            global_face+=1
    if global_face!=len(locator.faces):
        raise NativeCorridorError('native HKT polygon/XYZ locator face count drift')


def corridor_for_native_face_path(root:dict,widths:NativePortalWidthGraph,locator:NativeFaceLocator,
        face_path,start_xyz,end_xyz,*,min_width_m:float,
        max_vertical_delta_m:float=.0005,max_skip_faces:int=16):
    """Certify per-face physical XYZ movement path for one R148 face route."""
    if not isinstance(max_skip_faces,int) or not 1<=max_skip_faces<=64:
        raise NativeCorridorError('bounded shortcut lookahead required')
    if len(widths.graph.adjacency)!=len(locator.faces):
        raise NativeCorridorError('native HKT face locator count mismatch')
    _check_locator_binary_geometry_identity(root,locator)
    start=locator.unique_support(start_xyz,max_vertical_delta_m=max_vertical_delta_m)
    goal=locator.unique_support(end_xyz,max_vertical_delta_m=max_vertical_delta_m)
    path=tuple(face_path)
    if not path or path[0]!=start.global_face or path[-1]!=goal.global_face:
        raise NativeCorridorError('source HKT endpoint faces differ from routed faces')
    if any(not 0<=u<len(locator.faces) for u in path):
        raise NativeCorridorError('nonexistent native face in corridor')
    # Explicitly project Y to the certified native face (maximum allowed snap
    # was checked by unique_support above).
    a=tuple(map(float,(start_xyz[0],start.surface_y,start_xyz[2])))
    b=tuple(map(float,(end_xyz[0],goal.surface_y,end_xyz[2])))
    physical=physical_portals_from_hkt(root,widths)
    portals=[]
    for u,v in zip(path,path[1:]):
        options=physical.get((min(u,v),max(u,v)),())
        portal=next((p for p in options if p.exact_float32 and
                     p.horizontal_span_m>=min_width_m),None)
        if portal is None:
            raise NativeCorridorError('real exact HKT corridor portal is absent or too narrow')
        portals.append(portal)
    if len(path)>len(widths.graph.adjacency):
        raise NativeCorridorError('native route exceeded face budget')
    waypoints=tuple([a]+[p.center for p in portals]+[b])
    faces=tuple(locator.faces[u] for u in path)
    for face in faces:_require_convex_native_xz_face(face)
    for index in range(len(path)):
        if not _face_segment_supported(faces[index],waypoints[index],waypoints[index+1]):
            raise NativeCorridorError('raw native face corridor leaves supporting XYZ/Y surface')
    chosen=[0];at=0
    while at<len(waypoints)-1:
        stop=min(len(waypoints)-1,at+max_skip_faces)
        for j in range(stop,at,-1):
            if _supported_shortcut(faces,portals,waypoints,at,j):
                chosen.append(j);at=j;break
        else:
            raise NativeCorridorError('even the raw native portal segment lost surface support')
    simplified=tuple(waypoints[i] for i in chosen)
    raw_length=_length(waypoints);short_length=_length(simplified)
    if short_length>raw_length+1.e-6:
        raise NativeCorridorError('geometric HKT shortcut made the physical path longer')
    return NativeCorridorPath(path,tuple(portals),waypoints,simplified,
        raw_length,short_length,len(path))


def native_corridor_between_xyz(root:dict,widths:NativePortalWidthGraph,locator:NativeFaceLocator,
        start_xyz,end_xyz,*,min_width_m:float,max_vertical_delta_m:float=.0005,
        max_skip_faces:int=16):
    """Full R147 XYZ -> R148 width route -> R149 certified 3D waypoints."""
    start=locator.unique_support(start_xyz,max_vertical_delta_m=max_vertical_delta_m)
    end=locator.unique_support(end_xyz,max_vertical_delta_m=max_vertical_delta_m)
    path=route_with_min_portal_width(widths,start.global_face,end.global_face,
                                     min_width_m=min_width_m)
    if path is None:return None
    return corridor_for_native_face_path(root,widths,locator,path,start_xyz,end_xyz,
        min_width_m=min_width_m,max_vertical_delta_m=max_vertical_delta_m,
        max_skip_faces=max_skip_faces)
