"""Merge equal-label regions on one source triangle in barycentric integer coordinates."""
from collections import defaultdict, Counter
import numpy as np
import shapely as g
from source_nav_partition import Patch,area

def compact(face,parts,precision=1.e-6):
    v=np.asarray(face,dtype=float)
    axes=(v[1:]-v[0]).T
    inv=np.linalg.inv(axes[[0,2]])
    size=int(np.ceil(np.max(np.linalg.norm(v-np.roll(v,1,axis=0),axis=1))/precision))
    if size<=0 or size>2**40:raise ValueError('Grid')
    groups=defaultdict(list)
    orig=Counter()
    for a,l,points in parts:
        orig[l]+=a
        groups[l].append(points)
    if len(groups)==1:return (Patch(tuple(map(tuple,v)),frozenset(next(iter(groups)))),)
    domain=g.set_precision(g.Polygon([(0,0),(size,0),(0,size)]),1.)
    cells=[]
    # Node the rounded boundaries together and check every original label after triangulation.
    for l in sorted(groups,key=lambda l:(-len(l),l)):
        if not l:continue
        polys=groups[l]
        positions=np.concatenate(polys)
        uv=np.rint((positions[:,[0,2]]-v[0,[0,2]])@inv.T*size)
        outer=uv[:,0]+uv[:,1]>=size-1
        uv[outer,1]=size-uv[outer,0]
        rings=g.linearrings(uv,indices=np.repeat(np.arange(len(polys)),list(map(len,polys))))
        pieces=g.set_precision(g.polygons(rings),1.,mode='pointwise')
        if not g.is_valid(pieces).all():
            pieces=g.make_valid(pieces,method='structure',keep_collapsed=False)
        zone=g.union_all(pieces,grid_size=1.)
        cells.append((l,zone))
    zones=[g.set_precision(z,0.) for _,z in cells]
    linework=g.union_all([g.boundary(g.set_precision(domain,0.))]+[g.boundary(z) for z in zones])
    loops=g.get_parts(g.polygonize(g.get_parts(linework)))
    pts=g.point_on_surface(loops)
    labels=np.full(len(pts),-1)
    for k,z in reversed(list(enumerate(zones))):
        labels[g.contains(z,pts)]=k
    cells=[(cells[k][0] if k>=0 else (),g.coverage_union_all(loops[labels==k])) for k in sorted(set(labels))]
    slim=g.coverage_simplify([z for l,z in cells],.00025/precision,simplify_boundary=True)
    if g.coverage_is_valid(slim) and np.all(g.area(slim)>0) and g.equals(g.coverage_union_all(slim),domain):
        cells=[(l,z) for (l,_),z in zip(cells,slim)]
    output=[]
    res=Counter()
    for l,zone in cells:
        if zone.area==0:continue
        geom=g.simplify(zone,0.)
        if not g.is_valid(geom):raise ValueError("Invalid zone")
        triangles=g.get_parts(g.constrained_delaunay_triangles(geom))
        if not len(triangles):raise ValueError('Triangulation failed')
        uv=g.get_coordinates(triangles).reshape(-1,4,2)[:,:3]
        coords=uv/size@axes.T+v[0]
        for tri in coords:
            if np.cross(tri[1]-tri[0],tri[2]-tri[0])[1]<0:tri=tri[::-1]
            corners=tuple(map(tuple,tri))
            output.append(Patch(corners,frozenset(l)))
            res[l]+=area(corners)
    # Keep sub-resolution labels separately. Do not silently drop active contacts.
    for l,a in orig.items():
        if l not in res and a>=1.e-8:raise ValueError('Lost label')
    if set(res)-set(orig):raise ValueError('New label')
    if abs(sum(res.values())-sum(orig.values()))>max(1.e-9,1.e-10*sum(orig.values())):raise ValueError('Cover')
    if max(abs(orig[k]-res[k]) for k in orig)>max(precision,.00025)*(1+sum(g.length(z) for _,z in cells)*precision)*4:
        raise ValueError('Area change')
    return tuple(output)










