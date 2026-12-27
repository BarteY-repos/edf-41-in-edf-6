"""Registered source geometry for active NAV. Keep owner and phase through classification."""
from functools import lru_cache
import numpy as np
from scipy.spatial import ConvexHull
from source_nav_pieces import pieces,placement_rotation
from source_nav_groups import rotation
from source_model_nav_geometry import resource_key


def surfaces(pts,solid):
    if not solid:return pts
    centred=pts-pts.mean(0)
    if np.linalg.matrix_rank(centred)==2:
        basis=np.linalg.svd(centred,full_matrices=False)[2][:2]
        ring=pts[ConvexHull(centred@basis.T).vertices]
        fan=np.array([[ring[0],a,b] for a,b in zip(ring[1:],ring[2:])])
        return np.concatenate([fan,fan[:,::-1]])
    hull=ConvexHull(pts)
    tris=pts[hull.simplices].copy()
    norm=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    flip=np.sum(norm*hull.equations[:,:3],axis=1)<0
    tris[flip]=tris[flip,::-1]
    return tris


def source_blocks(reader,groups):
    from edf41_source_mad import resolved_object
    @lru_cache(None)
    def local(index):
        shape=resolved_object(reader,index)
        return np.concatenate([surfaces(pts,solid) for solid,pts in pieces(shape,'registered')])
    def resolve(obj):
        basis=placement_rotation(obj)
        for stage,part,resource in groups.requests(obj):
            if stage=='far':continue
            # EDF41 127E60/119200 uses the quaternion and translation only.
            pose=basis@rotation(part.quaternion) if part else basis
            origin=basis@part.offset+obj.position if part else np.asarray(obj.position)
            for body in groups.by_name.get(resource_key(resource),()):
                yield body.body_id,part,local(body.shape_id)@pose.T+origin
    return resolve


# Bridges whose road carries people, by the start of the model name. A destructible object is walkable only up to 2.5 m
# above its base, which keeps roofs out but also every raised road; EDF 6 has faces on the decks of its own bridges, tied
# to the bridge. HUMAN only: BIG has no conditional support in EDF 6.
DECKS={'NW_KASENJIKI01':'nw_sat_largebridge'}
# Height in metres between a face and the object it stands on. The mesh lies 0.3 m above a road and up to 1.1 m at its
# edge. A face of a deck without its bridge would stay open in the air when the bridge falls.
REACH,DECK_REACH=.2,1.1


def has_deck(level,obj,profile):
    if level=='SK_VALLEY01':return obj.index==311
    name=DECKS.get(level)
    return bool(name) and profile=='HUMAN' and obj.asset.casefold().startswith(name)


def support_reach(level,obj,profile):
    return DECK_REACH if level in DECKS and has_deck(level,obj,profile) else REACH


def classify(tris,origin_y,state,profile,deck=False):
    """Authoring Suite source classes plus separate conditional obstruction stream."""
    if profile not in ('HUMAN','BIG') or state not in ((0,1,2) if profile=='HUMAN' else (0,1)):
        raise ValueError('Invalid profile or state')
    if deck and state!=1:raise ValueError('Invalid bridge owner')
    if tris.ndim!=3 or tris.shape[1:]!=(3,3) or not np.isfinite(tris).all():raise ValueError('Invalid geometry')
    n=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    length=np.linalg.norm(n,axis=1)
    valid=length>1e-12
    up=valid & (n[:,1]>=np.cos(np.deg2rad(50))*length)
    tall=state==1 and (profile=='HUMAN' or deck)
    support=up & tall & ((tris[:,:,1].max(1)<=origin_y+2.5)|deck)
    permanent=valid & (state==0)
    return dict(plain_surface=permanent&up,plain_wall=permanent&~up,
                conditional_support=support,standing_wall=valid&tall&~support,
                conditional_obstruction=valid&bool(state and not tall),degenerate=~valid)

