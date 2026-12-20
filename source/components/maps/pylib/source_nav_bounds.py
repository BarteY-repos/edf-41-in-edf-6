"""Spatial broad phase for the two C roles. No overlap is promoted to a positive assignment."""
import math
import numpy as np
from source_nav_groups import rotation, vertical


def phase_boxes(groups,obj):
    """Union of original registered group shapes in world space, in the near phase."""
    rx,ry,rz=map(math.radians,obj.rotation_degrees)
    sx,sy,sz=map(math.sin,(rx,ry,rz))
    cx,cy,cz=map(math.cos,(rx,ry,rz))
    matrix=np.array([[cy*cz, sx*sy*cz-cx*sz, cx*sy*cz+sx*sz],
                     vertical(obj.rotation_degrees),[-sy,sx*cy,cx*cy]])
    from source_model_nav_geometry import resource_key
    for stage,part,resource in groups.requests(obj):
        if stage=='far':continue
        bodies=groups.by_name.get(resource_key(resource),())
        if not bodies:continue
        pose=matrix @ rotation(part.quaternion) if part else matrix
        origin=matrix @ part.offset+obj.position if part else np.asarray(obj.position)
        lower,upper=[],[]
        for body in bodies:
            upper.append([groups.project(body.shape_id,tuple(row)) for row in pose])
            lower.append([-groups.project(body.shape_id,tuple(-row)) for row in pose])
        lo,hi=np.min(lower,0)+origin,np.max(upper,0)+origin
        if not np.all(lo<=hi):
            raise ValueError('Invalid collision envelope')
        yield lo,hi


def role_candidates(polygons,owners,boxes,profile,config):
    """Yield sparse (face,MAPB) pairs. No nearest-centre assignment, including across stacked floors."""
    from scipy.spatial import cKDTree
    lo,hi=polygons.min(1),polygons.max(1)
    centres=(lo+hi)*0.5
    radii=np.max((hi-lo)*0.5,axis=1)
    bins=np.ceil(np.log2(np.maximum(1.,radii))).astype(int)
    pad=config.agent_radius+math.sqrt(2)*config.cell_size
    bottom=config.agent_max_climb+config.cell_height
    # Use both in BIG: native obstacles plus the requested dynamic deck support.
    for role,axis in [('support',1),('obstruction',2 if profile=='HUMAN' else 1)]:
        targets=[(i,l,h) for i,state,_ in owners if state==axis for l,h in boxes[i]]
        if not targets:
            yield role,np.zeros((0,2),dtype=np.int64)
            continue
        indices=np.array([i for i,_,_ in targets])
        ol=np.array([l for _,l,_ in targets])-(pad,bottom if role=='support' else config.agent_height+config.cell_height,pad)
        oh=np.array([h for _,_,h in targets])+(pad,bottom,pad)
        pairs=[]
        for scale in np.unique(bins):
            ids=np.flatnonzero(bins==scale)
            tree=cKDTree(centres[ids])
            near=tree.query_ball_point((ol+oh)*.5,np.max((oh-ol)*.5,axis=1)+2.**scale,p=np.inf)
            a=np.repeat(np.arange(len(near)),[len(q) for q in near])
            if not len(a):continue
            f=ids[np.concatenate(near).astype(int)]
            keep=np.all((hi[f]>=ol[a]) & (lo[f]<=oh[a]),axis=1)
            pairs.append(np.column_stack((f[keep],indices[a[keep]])))
        yield role,np.unique(np.concatenate(pairs),axis=0) if pairs else np.zeros((0,2),dtype=np.int64)

