"""Exercise active writer binding against exact face and vertex order. No game files."""
from pathlib import Path
import numpy as np,sys,json,hashlib
from types import SimpleNamespace as Record
from ordered_nav_binding import read,ordered_source
from active_nav_multitile import bind_source
from collections import Counter
base,folder,out=map(Path,sys.argv[1:])
def test(name):
    source=ordered_source(base,folder,name)
    tiles=[]
    with np.load(folder/(name+'.npz'),allow_pickle=False) as data:
        for i in range(len(source['tiles'])):
            tiles.append(Record(uid=i,ir=Record(vertices=data['v'+str(i)].tolist(),faces=[Record(vertices=v) for v in data['f'+str(i)].tolist()])))
        pairs=data['mapb']
    level,profile=name.rsplit('_',1)
    plan=bind_source(source,level,'NAVMESH_H' if profile=='HUMAN' else 'NAVMESH',source['placement_count'],tiles)
    index=np.concatenate(plan.indices)
    if len(index)!=len(pairs) or index.min()<=0 or index.max()>=65535:raise ValueError('Face index range')
    mapped=np.asarray(plan.rows)[index]
    expected=np.asarray([*plan.a_links,0])[pairs]
    if not np.array_equal(mapped[:,:2],expected):raise ValueError('Owner mismatch')
    if level=='SK_VALLEY01' and plan.a_links[311]!=312:raise ValueError('Bridge slot')
    costs=np.bincount(mapped[:,2],minlength=3).tolist()
    counts=Counter(tiles=len(tiles),faces=len(index),a=len(plan.a_links),b=len(plan.b_records),c=len(plan.rows),
        active=sum(s!=0 for s,h in plan.b_records),cost0=costs[0],cost1=costs[1],cost2=costs[2])
    print(name,counts,flush=True)
    return dict(counts=counts,ordered_rows_sha256=hashlib.sha256(mapped.astype('<u2').tobytes()).hexdigest())
profiles={name:test(name) for name in sorted(read(base/'NAV_ORDERED_PROFILES.json')['profiles'])}
total=sum((r['counts'] for r in profiles.values()),Counter())
print(total)
with out.open('x') as stream:json.dump(dict(scope='Active source binding dry run, authored costs. No export or runtime.',production_ready=False,totals=total,profiles=profiles),stream,indent=2)

