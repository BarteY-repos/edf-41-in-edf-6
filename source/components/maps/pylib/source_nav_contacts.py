"""Indexed vertical contacts on actual source triangles. Retain all overlapping layers."""
import numpy as np
from scipy.spatial import cKDTree


def vertical_hits(points, triangles, tolerance):
    points=np.asarray(points,dtype=float)
    triangles=np.asarray(triangles,dtype=float)
    if (points.ndim!=2 or points.shape[1]!=3 or triangles.ndim!=3 or triangles.shape[1:]!=(3,3)
            or not np.isfinite(points).all() or not np.isfinite(triangles).all()
            or not np.isfinite(tolerance) or tolerance<0):
        raise ValueError('invalid vertical contact input')
    if not len(points) or not len(triangles): return
    tree=cKDTree(points[:,[0,2]])
    coords=triangles[:,:,[0,2]]
    lo,hi=coords.min(1),coords.max(1)
    centres=(lo+hi)*.5
    radii=np.max(hi-lo,axis=1)*.5
    bins=np.ceil(np.log2(np.maximum(1.,radii))).astype(int)
    for k in np.unique(bins):
        selected=np.flatnonzero(bins==k)
        batch=max(8,int(1024/(2.**max(k-4,0))))
        for start in range(0,len(selected),batch):
            idx=selected[start:start+batch]
            lists=tree.query_ball_point(centres[idx],radii[idx]+1e-8,p=np.inf)
            ids=np.repeat(idx,[len(v) for v in lists])
            if not len(ids): continue
            hits=np.concatenate(lists).astype(np.intp)
            a,b,c=coords[ids].transpose(1,0,2)
            d=points[hits][:,[0,2]]-a
            u,v=b-a,c-a
            def det(x,y): return x[:,0]*y[:,1]-x[:,1]*y[:,0]
            div=det(u,v)
            div[abs(div)<1e-12]=np.nan
            r,s=det(d,v)/div,det(u,d)/div
            keep=(r>=-1e-8)&(s>=-1e-8)&(r+s<=1+1e-8)
            h=triangles[ids,:,1]
            dy=points[hits,1]-(h[:,0]*(1-r-s)+h[:,1]*r+h[:,2]*s)
            keep &= abs(dy)<=tolerance
            if keep.any(): yield hits[keep],ids[keep],dy[keep]
