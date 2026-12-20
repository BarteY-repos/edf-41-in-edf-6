import math,ctypes as ct
from pathlib import Path
import numpy as np
from functools import lru_cache

@lru_cache(maxsize=1)
def walker(path):
    fun=ct.CDLL(str(Path(path).resolve())).walk
    fun.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_double,ct.c_void_p,ct.c_int]
    fun.restype=ct.c_int
    return fun

def make_walk(ir,path):
    import fresh_navmesh_clearance as clear
    n=len(ir.faces)
    if ir.options.up_axis!='Y' or not n or len(ir.half_edges)!=3*n or any(len(f.vertices)!=3 for f in ir.faces):raise ValueError('Expected Y-up triangles')
    fun=walker(path)
    edges=np.empty((n*3,6),'d')
    adjacent=np.full(n*3,-1,'i4')
    for i,edge in enumerate(ir.half_edges):
        if edge.face!=i//3:raise ValueError('Edge ordering mismatch')
        a,b=clear._edge_points(ir,i)
        x,z=b[0]-a[0],b[1]-a[1]
        m=math.hypot(x,z)
        normal=(-z/m,x/m) if m>clear._EPS else (0.,0.)
        edges[i]=(*a,*b,*normal)
        if edge.twin is not None:adjacent[i]=ir.half_edges[edge.twin].face
    if not np.isfinite(edges).all() or adjacent.max()>=n:raise ValueError('Edge data')
    target=np.empty((128,4),'d')
    def gather(mesh,face_index,max_distance,*,by_face=None):
        nonlocal target
        if mesh is not ir or not 0<=face_index<n or not 0<max_distance<math.inf:raise ValueError('Bad query')
        while True:
            count=fun(n,face_index,edges.ctypes.data,adjacent.ctypes.data,max_distance,target.ctypes.data,len(target))
            if count!=-2:break
            target=np.empty((len(target)*2,4),'d')
        if not 0<=count<=len(target):raise ValueError('Traversal failed')
        return tuple(clear.BoundarySegment((a,b),(c,d)) for a,b,c,d in target[:count].tolist())
    return gather

