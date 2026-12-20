"""R185: conservative 2D source-obstacle footprint vs serialized native HKT.

The mask is diagnostic. An original 64m carve triangle is NOT an active
EDF6 collision filter, and blocking an intersecting HKT polygon does NOT
create or validate native NVMD B/C, agent clearance or game pathfinding.
"""
from __future__ import annotations

from collections import deque
import math


class SourceFootprintError(ValueError):
    pass


def _point2(point):
    if len(point) < 2 or not all(math.isfinite(float(v)) for v in point[:2]):
        raise SourceFootprintError('invalid source footprint 2D point')
    return (float(point[0]), float(point[1]))


def _cross2(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def polygon_area2(points):
    pts=tuple(_point2(p) for p in points)
    if len(pts)<3:
        return 0.0
    return math.fsum(a[0]*b[1]-b[0]*a[1] for a,b in zip(pts,pts[1:]+pts[:1]))


def clip_convex_polygon_2d(subject,clip,*,epsilon=1e-9):
    """Sutherland-Hodgman; works for either source CW/CCW orientation."""
    out=[_point2(p) for p in subject]
    mask=[_point2(p) for p in clip]
    if len(out)<3 or len(mask)<3:
        return ()
    orientation=polygon_area2(mask)
    if abs(orientation)<1e-12:
        raise SourceFootprintError('degenerate source obstacle footprint')
    sign=1.0 if orientation>0 else -1.0
    for a,b in zip(mask,mask[1:]+mask[:1]):
        if not out:
            break
        result=[]
        prev=out[-1];dprev=sign*_cross2(a,b,prev)
        for cur in out:
            dcur=sign*_cross2(a,b,cur)
            if dcur>=-epsilon:
                if dprev < -epsilon:
                    t=dprev/(dprev-dcur)
                    result.append((prev[0]+t*(cur[0]-prev[0]),prev[1]+t*(cur[1]-prev[1])))
                result.append(cur)
            elif dprev>=-epsilon:
                t=dprev/(dprev-dcur)
                result.append((prev[0]+t*(cur[0]-prev[0]),prev[1]+t*(cur[1]-prev[1])))
            prev,dprev=cur,dcur
        out=result
    return tuple(out)


class SourceFootprintMask:
    """One original R58 coarse source footprint, reused on authored and HKT faces."""
    def __init__(self,source_obstacle_triangles,*,min_overlap_m2=1e-8):
        if not math.isfinite(min_overlap_m2) or not 0<min_overlap_m2<=1.0:
            raise SourceFootprintError('invalid strict footprint overlap area')
        self.min_overlap_m2=float(min_overlap_m2)
        triangles=[]
        for tri in source_obstacle_triangles:
            if len(tri)!=3 or any(len(v)<3 for v in tri):
                raise SourceFootprintError('obstacle footprint must have original XYZ triangles')
            poly=tuple((float(p[0]),float(p[2])) for p in tri)
            if abs(polygon_area2(poly)) < 1e-9:
                raise SourceFootprintError('source obstacle has degenerate XZ projection')
            box=(min(p[0] for p in poly),max(p[0] for p in poly),
                 min(p[1] for p in poly),max(p[1] for p in poly))
            triangles.append((poly,box))
        if not triangles:
            raise SourceFootprintError('source obstacle footprint list is empty')
        self.triangles=tuple(triangles)

    def overlaps_polygon_xyz(self,polygon):
        if len(polygon)<3 or any(len(p)<3 for p in polygon):
            raise SourceFootprintError('source polygon must have at least three XYZ vertices')
        subject=tuple((float(v[0]),float(v[2])) for v in polygon)
        if abs(polygon_area2(subject))<1e-11:
            return False
        xmin,xmax=min(v[0] for v in subject),max(v[0] for v in subject)
        zmin,zmax=min(v[1] for v in subject),max(v[1] for v in subject)
        for tri,(lo_x,hi_x,lo_z,hi_z) in self.triangles:
            if xmax<lo_x or xmin>hi_x or zmax<lo_z or zmin>hi_z:
                continue
            clipped=clip_convex_polygon_2d(subject,tri)
            if abs(polygon_area2(clipped))/2.0>self.min_overlap_m2:
                return True
        return False


def native_face_footprint_mask(locator,source_obstacle_triangles,*,min_overlap_m2=1e-8):
    """Block native faces with positive-area XZ overlap, not just centroid."""
    mask=SourceFootprintMask(source_obstacle_triangles,min_overlap_m2=min_overlap_m2)
    return frozenset(face.global_face for face in locator.faces
                     if mask.overlaps_polygon_xyz(face.polygon))


def route_hops_excluding_faces(graph,start,goal,blocked):
    """True reciprocal native face graph BFS with an explicit diagnostic mask."""
    count=len(graph.adjacency)
    if not all(isinstance(x,int) and 0<=x<count for x in (start,goal)):
        raise SourceFootprintError('native route endpoint out of range')
    if any(not isinstance(x,int) or not 0<=x<count for x in blocked):
        raise SourceFootprintError('native blocked face ID out of range')
    if start in blocked or goal in blocked:
        return None
    q=deque([start]);parents={start:None}
    while q:
        cur=q.popleft()
        if cur==goal:
            break
        for nxt in graph.adjacency[cur]:
            if nxt not in parents and nxt not in blocked:
                parents[nxt]=cur;q.append(nxt)
    if goal not in parents:
        return None
    path=[];node=goal
    while node is not None:
        path.append(node);node=parents[node]
    return tuple(reversed(path))
