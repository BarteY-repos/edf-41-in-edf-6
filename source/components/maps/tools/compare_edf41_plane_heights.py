"""Evaluate alternate source heights without changing the registered collision geometry."""
from pathlib import Path
import sys,json
from collections import Counter
from hashlib import sha256
import numpy as np


def run(p,game):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                          'source/components/maps/pylib','reference_r338/components/maps/backend')]
    from build_raw_edf41_missions import ArchiveSet
    from source_collision_lifecycle import placements
    from source_nav_groups import SourceGroups
    from source_nav_planes import outer_vertices
    from edf41_source_mad import e41_bodies
    base=p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_SOURCE_GROUPS_AB_CANDIDATES.json'
    ab=json.loads(base.read_text())
    archives=ArchiveSet(game)
    reports={}
    totals=Counter()
    for name,row in ab['maps'].items():
        mac,mad = [archives.read('MAP/'+name+'.'+ext) for ext in ('MAC','MAD')]
        if sha256(mac).hexdigest()!=row['mac_sha256'] or sha256(mad).hexdigest()!=row['mad_sha256']:
            raise ValueError('Original inputs changed')
        stats=Counter()
        def project(shape,points,radius):
            planes=np.asarray(shape.get('planeEquations') or [],dtype=float)
            try:
                if planes.ndim!=2 or planes.shape[1]!=4:
                    raise ValueError('missing_planes')
                gap=-np.max(points @ planes[:,:3].T + planes[:,3],axis=0)
                if np.max(abs(gap))<1e-4:
                    shift=radius
                    mode='inner'
                elif np.max(abs(gap-radius))<1e-4:
                    shift=0.
                    mode='already_outer'
                else:
                    raise ValueError('mixed_plane_offsets')
                hull=outer_vertices(planes,points,shift)
            except ValueError as exc:
                stats['fallback_'+str(exc)]+=1
                return lambda d: (points @ d).max()+radius
            stats['reconstructed_'+mode]+=1
            return lambda d: (hull @ d).max()
        groups=SourceGroups(*e41_bodies(mad),convex_projection=project)
        objects=list(placements(mac))
        cache={}
        changes={}
        for profile,owners in row['candidate_owners'].items():
            changes[profile]=[]
            for i,state,previous in owners:
                if i not in cache:
                    parts=[v for stage,part,resource,values in groups.resolve(objects[i]) if stage!='far' for v in values]
                    cache[i]=max(v[2] for v in parts)
                current=cache[i]
                if not np.isfinite(current): raise ValueError('Invalid top')
                stats[profile+'_tested']+=1
                if abs(current-previous)>0.001:
                    changes[profile].append([i,state,previous,current])
                    stats[profile+'_changed_gt_mm']+=1
        reports[name]={'counts':dict(stats),'changes':changes}
        totals.update(stats)
        print(name,dict(stats),flush=True)
    return {'scope':'SOURCE_41_PLANE_SENSITIVITY_ONLY','production_ready':False,
            'base_sha256':sha256(base.read_bytes()).hexdigest(),'counts':dict(totals),
            'columns':['MAPB','candidate_state','previous_group_height_m','alternate_group_height_m'],'maps':reports}


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2,allow_nan=False)
    print(data['counts'])
