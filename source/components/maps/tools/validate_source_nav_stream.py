from pathlib import Path
import sys,json,hashlib
from collections import Counter
import numpy as np
p,game,output=map(Path,sys.argv[1:4])
sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib','reference_r338/components/maps/backend')]
from build_raw_edf41_missions import ArchiveSet
from source_nav_groups import SourceGroups
from source_collision_lifecycle import placements
from source_nav_stream import source_blocks,classify
from edf41_source_mad import e41_bodies
archive=ArchiveSet(game)
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
ref=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
result={}
for level in sys.argv[4:] or sorted(ref):
    row=ref[level]
    mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
    if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
    reader,bodies=e41_bodies(mad)
    objects=list(placements(mac))
    resolve=source_blocks(reader,SourceGroups(reader,bodies))
    stats={}
    profiles={k:{i:state for i,state,_ in v} for k,v in row['candidate_owners'].items()}

    errors=Counter()
    for profile,states in profiles.items():
        counts=Counter()
        for i,state in states.items():
            obj=objects[i]
            deck=level=='SK_VALLEY01' and i==311
            try:
                blocks=list(resolve(obj))
                tris=np.concatenate([t for _,_,t in blocks])
                masks=classify(tris,obj.position[1],state,profile,deck)
                if not np.all(sum(m.astype(int) for m in masks.values())==1):raise ValueError('coverage')
                counts.update({k:int(m.sum()) for k,m in masks.items()})
                counts['owners']+=1
                counts['triangles']+=len(tris)
                if deck:counts['deck_triangles']=len(tris)
            except ValueError as ex:
                errors[str(ex)]+=1
        stats[profile]=dict(counts)
    result[level]=dict(stats=stats,errors=dict(errors))
    print(level,stats,errors,flush=True)
if len(result)!=16 or any(v['errors'] for v in result.values()):raise ValueError('Incomplete coverage')
with output.open('x') as out:json.dump(result,out,indent=2)

