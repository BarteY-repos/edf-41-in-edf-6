"""Read the vertex cloud for a projection without inventing triangles for padding."""
import numpy as np


def projection_cloud(cms):
    shared=cms.shared_positions()
    used=set()
    clouds=[]
    padding=[]
    for section in cms.sections:
        packed=cms.packed_positions(section)
        begin=section.first_prim
        rows=cms.prims[begin:begin+section.num_prims]
        if len(rows)!=section.num_prims or len(packed)!=section.num_packed:
            raise ValueError('Truncated section')
        marker=(rows==[222,173,222,173]).all(1)
        padding.extend((begin+np.flatnonzero(marker)).tolist())
        indices=set(map(int,rows[~marker].ravel()))
        if not set(range(len(packed)))<=indices:
            raise ValueError('Unused packed vertices')
        for idx in indices:
            if idx<len(packed):continue
            ref=section.first_shared+idx-len(packed)
            if ref>=len(cms.svi):raise ValueError('Invalid shared pointer')
            used.add(int(cms.svi[ref]))
        clouds.append(packed)
    if used!=set(range(len(shared))):raise ValueError('Unexpected shared vertices')
    return np.vstack([shared,*clouds]),padding

