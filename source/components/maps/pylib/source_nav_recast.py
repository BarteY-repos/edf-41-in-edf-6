"""Prepare profile-specific Recast input preserving solid walls but excluding walkability."""
import numpy as np

# Highest ledge in metres a HUMAN path may cross. Every other map and all BIG meshes keep the default (0.6 / 1.0).
# Without it the street and the tunnel, or the two banks of the canal, are separate pieces and soldiers get no path.
# A soldier jumps up to 1.7 m (7.2 m/s against a gravity of 14.7), so these ledges work in both directions.
HUMAN_CLIMB={'NW_UNDERGROUND01':1.4,'NW_SOUKOGAI01':.8}


def climb(level,profile):
    """Ledge for BakeConfig.agent_max_climb. None is the default of the profile."""
    return HUMAN_CLIMB.get(level) if profile=='HUMAN' else None


def oriented(block):
    mask=block.masks
    keep=~(mask['conditional_obstruction']|mask['degenerate'])
    tris=block.triangles[keep].astype(np.float32)
    forbidden=(mask['standing_wall']|mask['plain_wall'])[keep]
    if not np.isfinite(tris).all():raise ValueError('Nonfinite input after float conversion')
    normal=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    # rcMarkWalkableTriangles tests positive Y. rcRasterizeTriangles consumes both windings.
    flip=forbidden & (normal[:,1]>0)
    tris[flip]=tris[flip,::-1]
    valid=np.any(normal!=0,axis=1)
    if not valid.all():
        lost=block.triangles[keep][~valid]
        edges=lost-np.roll(lost,1,axis=1)
        widest=np.linalg.norm(edges,axis=2).max(1)
        altitude=np.linalg.norm(np.cross(edges[:,0],edges[:,1]),axis=1)/widest
        if not np.all(altitude<=.00025):raise ValueError('Lost source surface wider than 0.25 mm')
    return tris[valid],int(flip.sum()),int((~valid).sum())


def inputs(blocks):
    parts={'HUMAN':[],'BIG':[]}
    counts={k:dict(reversed_wall=0,collapsed_input=0) for k in parts}
    for batch in blocks:
        for profile in parts:
            t,flip,flat=oriented(batch[profile])
            if len(t):parts[profile].append(t)
            counts[profile]['reversed_wall']+=flip
            counts[profile]['collapsed_input']+=flat
    for profile in list(parts):
        verts=np.concatenate(parts.pop(profile)).reshape(-1,3)
        idx=np.arange(len(verts),dtype=np.int32).reshape(-1,3)
        yield profile,verts,idx,counts[profile]

