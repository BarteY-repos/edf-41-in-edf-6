"""Read-only contact partition. Positive labels are support MAPB+1, negative obstruction -(MAPB+1)."""
import ctypes as c
import numpy as np


def array(t):
    t=np.ascontiguousarray(t,dtype='<f8')
    if t.ndim!=3 or t.shape[1:]!=(3,3) or not np.isfinite(t).all() or len(t)>2**30:
        raise ValueError('Expected finite triangles')
    return t


class Clip:
    def __init__(self,path,triangles):
        self.lib=lib=c.CDLL(str(path))
        v,i,d=c.c_void_p,c.c_int,c.c_double
        for name,result,args in [('make_mesh',v,[v,i]),('apply_mesh',i,[v,v,i,i,d,d]),
                                 ('apply_solid',i,[v,v,v,i,i]),('read_mesh',i,[v,v,i]),('drop_mesh',None,[v])]:
            fn=getattr(lib,name)
            fn.restype=result
            fn.argtypes=args
        t=array(triangles)
        self.area=np.abs(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])[:,1])*.5
        if not len(t) or np.any(self.area<=0):raise ValueError('Flat or absent projection')
        self.obj=lib.make_mesh(t.ctypes.data,len(t))
        if not self.obj:raise MemoryError()
    def __enter__(self):return self
    def __exit__(self,*args):
        self.lib.drop_mesh(self.obj)
        self.obj=None
    def add(self,tris,label,lo,hi):
        if not self.obj or not 0<abs(label)<=65535 or not np.isfinite([lo,hi]).all() or lo>hi:
            raise ValueError('Invalid contact')
        t=array(tris)
        if self.lib.apply_mesh(self.obj,t.ctypes.data,len(t),label,lo,hi):raise ValueError('Clipping failed')
    def solid(self,points,label,lo,hi):
        """Intersect the NAV plane with the convex sum of the obstacle and [-hi,-lo] along Y."""
        from scipy.spatial import ConvexHull
        pts=np.asarray(points,dtype=float)
        if (not self.obj or not -65535<=label<0 or pts.ndim!=2 or pts.shape[1]!=3 or len(pts)<3
                or not np.isfinite(pts).all() or not np.isfinite([lo,hi]).all() or lo>=hi):
            raise ValueError('Invalid solid')
        sweep=np.concatenate([pts-[0,lo,0],pts-[0,hi,0]])
        origin=sweep.mean(axis=0)
        local=sweep-origin
        if np.linalg.matrix_rank(local,tol=1.e-10)<3:return False
        from scipy.spatial import QhullError
        try:eq=ConvexHull(local).equations
        except QhullError:
            try:eq=ConvexHull(local,qhull_options='Q12 Pp').equations
            except QhullError:eq=np.full((1,4),np.nan)
            if (not np.isfinite(eq).all() or np.max(local@eq[:,:3].T+eq[:,3])>1.e-9):
                eq=ConvexHull(local,qhull_options='QJ0.0000000001 Pp').equations
                if not np.isfinite(eq).all() or np.max(local@eq[:,:3].T+eq[:,3])>1.e-9:
                    raise ValueError('Hull precision loss')
        eq[:,3]-=eq[:,:3]@origin
        eq=np.ascontiguousarray(eq[np.unique(eq.round(11),axis=0,return_index=True)[1]])
        box=np.array([sweep.min(axis=0),sweep.max(axis=0)])
        if self.lib.apply_solid(self.obj,box.ctypes.data,eq.ctypes.data,len(eq),label):
            raise ValueError('Solid clipping failed')
        return True
    def export(self):
        if not self.obj:raise ValueError('Closed')
        n=self.lib.read_mesh(self.obj,None,0)
        if n<1:raise ValueError('Empty')
        raw=np.empty(n,float)
        if self.lib.read_mesh(self.obj,raw.ctypes.data,n)!=n:raise ValueError('Unexpected size')
        areas=np.zeros(len(self.area))
        for i,a,labels,points in patches(raw):
            areas[i]+=a
        if not np.allclose(areas,self.area,atol=1.e-8,rtol=1.e-8):raise ValueError('Coverage error')
        return raw


def patches(raw):
    j=0
    while j<len(raw):
        i,a,n,v=raw[j:j+4]
        j+=4
        labels=tuple(map(int,raw[j:j+int(n)]))
        j+=int(n)
        points=raw[j:j+int(v)*3].reshape(-1,3)
        j+=int(v)*3
        yield int(i),a,labels,points
    if j!=len(raw):raise ValueError('Truncated patch')









