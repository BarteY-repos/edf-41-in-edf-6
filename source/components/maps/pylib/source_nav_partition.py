"""Partition a planar NAV triangle by vertical contact with source geometry.

Each clip returns a disjoint cover on the original 3D plane. Coordinates remain
in world space. A label denotes contact only, not ownership or traversal cost.
"""
from dataclasses import dataclass
import math
import numpy as np
from scipy.spatial import ConvexHull


def area(poly):
    if len(poly)<3:
        return 0.
    x,_,z=poly[0]
    return abs(math.fsum((a[0]-x)*(b[2]-z)-(b[0]-x)*(a[2]-z)
                         for a,b in zip(poly[1:],poly[2:])))*.5


def cut(poly, plane, snap=0.):
    """Split by ax+by+cz+d <= 0. Keep a coplanar polygon on one side."""
    a,b,c,d=plane
    values=[a*x+b*y+c*z+d for x,y,z in poly]
    if snap:
        # Translate the cutting plane as a whole; never bend a cut.
        threshold=snap*math.sqrt(a*a+b*b+c*c)
        mn,mx=min(values),max(values)
        if mn<0<mx and min(-mn,mx)<=threshold:
            return (poly,()) if -mn>=mx else ((),poly)
        closest=min(values,key=abs)
        if abs(closest)<=threshold and mn<0<mx:
            values=[v-closest for v in values]
    if max(values)<=1e-10:
        return poly,()
    if min(values)>=-1e-10:
        return (),poly
    inside,outside=[],[]
    for i,(point,h) in enumerate(zip(poly,values)):
        prev=values[i-1]
        if (prev<0<h) or (prev>0>h):
            ratio=prev/(prev-h)
            cross=tuple(x+ratio*(y-x) for x,y in zip(poly[i-1],point))
            inside.append(cross)
            outside.append(cross)
        if h<=0: inside.append(point)
        if h>=0: outside.append(point)
    return tuple(inside),tuple(outside)


def clip(poly, planes, snap=0.):
    """Return contact and convex residual pieces with disjoint interiors."""
    residual=[]
    rest=poly
    for plane in planes:
        rest,piece=cut(rest,plane,snap)
        if not rest or area(rest)<1e-12:
            return (),[poly]
        if piece and area(piece)>=1e-12:
            residual.append(piece)
    return rest,residual


def prism(points,low,high):
    """Half-spaces for positions whose vertical segment meets the convex hull.

    The volume is the Minkowski sum with the reflected height interval.
    Also works on one triangle, including sloping surfaces.
    """
    pts=np.asarray(points,dtype=float)
    if (pts.ndim!=2 or pts.shape[1]!=3 or len(pts)<3 or not np.isfinite(pts).all()
            or not math.isfinite(low) or not math.isfinite(high) or low>=high):
        raise ValueError('Invalid collision envelope')
    cloud=np.concatenate([pts-[0,low,0],pts-[0,high,0]])
    hull=ConvexHull(cloud)
    return tuple(dict.fromkeys(map(tuple,hull.equations.tolist())))


def surface_planes(vertices,low,high):
    """Analytic projected triangle and height interval. Reject zero-area projections."""
    if not math.isfinite(low) or not math.isfinite(high) or low>high:
        raise ValueError('Invalid height interval')
    pts=np.asarray(vertices,dtype=float)
    if pts.shape!=(3,3) or not np.isfinite(pts).all():
        raise ValueError('Invalid triangle')
    n=np.cross(pts[1]-pts[0],pts[2]-pts[0])
    if abs(n[1])<1e-12:
        raise ValueError('No projected area')
    n/=n[1]
    d=float(n@pts[0])
    # low <= surface Y - NAV Y <= high
    planes=[(*n,low-d),(*(-n),d-high)]
    for i in range(3):
        x,_,z=pts[i-1]
        dx,_,dz=pts[i]-pts[i-1]
        a,c=dz,-dx
        if a*(pts[i-2,0]-x)+c*(pts[i-2,2]-z)>0:
            a,c=-a,-c
        norm=math.hypot(a,c)
        planes.append((a/norm,0.,c/norm,(-a*x-c*z)/norm))
    return tuple(tuple(map(float,p)) for p in planes)


@dataclass(frozen=True)
class Patch:
    vertices: tuple
    labels: frozenset


def partition(triangle, contacts, *, snap=0.):
    """Preserve overlaps, gaps and the area of each input face independently."""
    if not math.isfinite(snap) or snap<0:raise ValueError('Invalid snap tolerance')
    points=np.asarray(triangle,dtype=float)
    if points.shape!=(3,3) or not np.isfinite(points).all():
        raise ValueError('Invalid NAV triangle')
    tri=tuple(map(tuple,points.tolist()))
    original=area(tri)
    if original<1e-10:
        raise ValueError('Degenerate NAV projection')
    patches=[Patch(tri,frozenset())]
    for label,planes in contacts:
        if not planes or any(len(p)!=4 or not all(map(math.isfinite,p)) for p in planes):
            raise ValueError('Invalid contact planes')
        updated=[]
        for patch in patches:
            if label in patch.labels:
                updated.append(patch)
                continue
            overlap,rest=clip(patch.vertices,planes,snap)
            if not overlap:
                updated.append(patch)
                continue
            updated.extend(Patch(v,patch.labels) for v in rest)
            updated.append(Patch(overlap,patch.labels|{label}))
        patches=updated
    total=math.fsum(area(p.vertices) for p in patches)
    if not math.isclose(original,total,rel_tol=1e-8,abs_tol=1e-9):
        raise ValueError('Lost or duplicated NAV area')
    return tuple(patches)

