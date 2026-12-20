"""Separate source exposure to dynamic objects from numeric uncertainty in B."""
from pathlib import Path
import json,sys

def risk(folder):
    groups=json.loads((folder/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
    bounds=json.loads((folder/'NAV_SOURCE_ROLE_BOUNDS_32.json').read_bytes())['profiles']
    out={}
    for level,g in groups.items():
        out[level]={}
        for profile,suffix in [('HUMAN','NAVMESH_H'),('BIG','NAVMESH')]:
            info=bounds[level+'.'+suffix+'.HKT']
            owners=g['candidate_owners'][profile]
            sensitive={i for i,*_ in g['choice_sensitive'][profile]}
            assert len(owners)==info['candidate_active_B']
            state={i:s for i,s,y in owners}
            out[level][profile]=dict(b_count=len(owners),state1=sum(x==1 for x in state.values()),
                state2=sum(x==2 for x in state.values()),sensitive=len(sensitive),
                sensitive_native_obstruction=sum(state[i]==(2 if profile=='HUMAN' else 1) for i in sensitive),
                nearby_faces=info['faces']-info['outside_both'],total_faces=info['faces'])
    assert len(out)==16 and len(bounds)==32
    return dict(scope='Source candidates only. Nearby is broad phase on prior neutral mesh. Not a path failure rate.',maps=out)

if __name__=='__main__':
    data=risk(Path(sys.argv[1]))
    for k,worlds in data['maps'].items():
        print(k,*[(v['b_count'],v['sensitive'],v['sensitive_native_obstruction'],v['nearby_faces']) for v in worlds.values()])
    with Path(sys.argv[2]).open('x') as out:json.dump(data,out,indent=2)

