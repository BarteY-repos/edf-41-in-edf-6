"""Conforming local subdivision of convex contact patches, preserving explicit adjacency."""
from collections import defaultdict
from dataclasses import dataclass
import math
from bisect import bisect_left,bisect_right
from source_nav_partition import Patch,area


@dataclass(frozen=True)
class Child:
    parent: object
    vertices: tuple
    labels: frozenset


def _on_segment(p,a,b,eps):
    delta=tuple(y-x for x,y in zip(a,b))
    j=max(range(3),key=lambda k:abs(delta[k]))
    if abs(delta[j])<=eps:
        raise ValueError('Collapsed edge')
    t=(p[j]-a[j])/delta[j]
    if t<0 or t>1:return None
    if max(abs(x+t*v-y) for x,v,y in zip(a,delta,p))>eps:return None
    return t


def _cross(a,b,c):
    return (b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2])


def _edges(poly):
    for i,a in enumerate(poly):yield a,poly[(i+1)%len(poly)]


def _key(p):
    return tuple(map(float,p))


def refine(faces,patches,twins,eps=1e-8):
    """Propagate cuts only through explicit reversed twins, including tile seams.

    faces maps a face ID to an upward triangle. twins maps (face,local edge)
    to its reciprocal. Only modified faces and neighbours needing cuts return.
    """
    if not math.isfinite(eps) or eps<=0:raise ValueError('Invalid tolerance')
    points=defaultdict(list)
    originals={}
    buckets=defaultdict(dict)
    def insert(f,p):
        cells=buckets[f]
        cells.setdefault(math.floor(p[0]/eps),[]).append((len(points[f]),p))
        points[f].append(p)
    def original(f):
        if f not in originals:
            poly=tuple(map(_key,faces[f]))
            if len(poly)!=3 or _cross(*poly)<=0:raise ValueError('Expected upward triangle')
            originals[f]=poly
            for v in poly:insert(f,v)
        return originals[f]

    def canonical(f,p):
        cells=buckets[f]
        k=math.floor(p[0]/eps)
        hits=[pair for j in (k-1,k,k+1) for pair in cells.get(j,()) if math.dist(p,pair[1])<=eps]
        if hits:return min(hits)[1]
        insert(f,p)
        return p

    local=defaultdict(set)
    for f,parts in patches.items():
        tri=original(f)
        for patch in parts:
            for v in patch.vertices:
                p=canonical(f,_key(v))
                local[f].add(p)
                if p in tri:continue
                for i,(a,b) in enumerate(_edges(tri)):
                    if _on_segment(p,a,b,eps) is None:continue
                    other=twins.get((f,i))
                    if other is None:continue
                    if twins.get(other)!=(f,i):raise ValueError('Nonreciprocal twin')
                    g,k=other
                    adj=original(g)
                    if (adj[k],adj[(k+1)%3])!=(b,a):
                        raise ValueError('Twin endpoints disagree')
                    canonical(g,p)
    result={}
    for f,tri in originals.items():
        parts=patches.get(f,(Patch(tri,frozenset()),))
        children=[]
        local[f].update(tri)
        incoming=set(points[f])-local[f]
        axes=[]
        if len(points[f])>12:
            for j in (0,1,2):
                seq=sorted(points[f],key=lambda p:p[j])
                axes.append(([p[j] for p in seq],seq))
        def ordered(a,b):
            candidates=points[f]
            if axes:
                best=len(candidates)
                for j,(values,seq) in enumerate(axes):
                    margin=2*eps+8*max(math.ulp(a[j]),math.ulp(b[j]))
                    lo=bisect_left(values,min(a[j],b[j])-margin)
                    hi=bisect_right(values,max(a[j],b[j])+margin)
                    if hi-lo<best:
                        candidates=seq[lo:hi]
                        best=hi-lo
            entries=[(t,p) for p in candidates if (t:=_on_segment(p,a,b,eps)) is not None and t<1]
            # A node propagated by a neighbour can split only the common boundary.
            # Reject near-collinear hits on long, almost parallel interior edges.
            if incoming and any(p in incoming for t,p in entries):
                boundary=any(_on_segment(a,x,y,eps) is not None and _on_segment(b,x,y,eps) is not None
                             for x,y in _edges(tri))
                if not boundary:entries=[(t,p) for t,p in entries if p not in incoming]
            return [p for t,p in sorted(entries)]
        for patch in parts:
            corners=[canonical(f,_key(p)) for p in patch.vertices]
            loop=[v for a,b in _edges(corners) if a!=b for v in ordered(a,b)]
            if len(loop)<3 or len(set(loop))!=len(loop):
                raise ValueError('Collapsed patch')
            if len(loop)==3:
                triangles=[tuple(loop)]
            else:
                centre=tuple(math.fsum(col)/len(loop) for col in zip(*loop))
                triangles=[(a,b,centre) for a,b in _edges(loop)]
            for t in triangles:
                if _cross(*t)<=0:raise ValueError('Reversed or degenerate child')
                children.append(Child(f,t,patch.labels))
        if not math.isclose(math.fsum(area(c.vertices) for c in children),area(tri),rel_tol=1e-8,abs_tol=1e-9):
            raise ValueError('Child area mismatch')
        directed=set()
        for c in children:
            for edge in _edges(c.vertices):
                if edge in directed:raise ValueError('Overlapping child edges')
                directed.add(edge)
        boundary={(a,b) for a,b in directed if (b,a) not in directed}
        expected=set(_edges([p for a,b in _edges(tri) for p in ordered(a,b)]))
        if boundary!=expected:raise ValueError('Unmatched interior or boundary edge')
        result[f]=tuple(children)
    return result





