"""Compare simultaneous source support surfaces in the unsnapped contact partition."""
from pathlib import Path
import numpy as np
from source_nav_clip_api import patches
from source_nav_stream import source_blocks,classify
from source_nav_groups import SourceGroups
from source_nav_contacts import vertical_hits
from source_collision_lifecycle import placements
from edf41_source_mad import e41_bodies
from build_raw_edf41_missions import ArchiveSet
from collections import defaultdict,Counter
import json,sys,hashlib
game,base,folder,out=map(Path,sys.argv[1:])
arch=ArchiveSet(game)
contacts=json.loads((base/'NAV_PROFILE_VOLUMES.json').read_bytes())['profiles']
source=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps']
allrows={}
total=Counter()
for level,row in source.items():
    key=level+'_HUMAN'
    cases=contacts[key]['conflicting_sets']
    ids={x-1 for labels in cases for x in labels[:-1] if x>0}
    if not ids:continue
    mac,mad=[arch.read('MAP/'+level+'.'+e) for e in ('MAC','MAD')]
    if [hashlib.sha256(x).hexdigest() for x in (mac,mad)]!=[row[k+'_sha256'] for k in ('mac','mad')]:raise ValueError(level)
    objs=list(placements(mac))
    reader,bodies=e41_bodies(mad)
    resolve=source_blocks(reader,SourceGroups(reader,bodies))
    path=folder/(key+'.patches.npz')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=contacts[key]['sha256'][1]:raise ValueError('Stale patches')
    groups=defaultdict(list)
    for i,a,l,v in patches(np.load(path,allow_pickle=False)['raw']):
        group=tuple(x-1 for x in l if x>0)
        if len(group)>1:groups[group].append((i,a,v.mean(0)))
    if set(groups)!={tuple(x-1 for x in labels[:-1]) for labels in cases if labels[0]>0}:raise ValueError('Overlap set changed')
    records=[]
    for group,rows in groups.items():
        pts=np.array([p for i,a,p in rows])
        heights=np.full((len(group),len(rows)),-np.inf)
        for k,owner in enumerate(group):
            obj=objs[owner]
            t=np.concatenate([t for body,part,t in resolve(obj)])
            t=t[classify(t,obj.position[1],1,'HUMAN')['conditional_support']]
            for pi,ti,dy in vertical_hits(pts,t,.2000001):np.maximum.at(heights[k],pi,pts[pi,1]-dy)
        delta=np.ptp(heights,axis=0)
        if not np.isfinite(heights).all():raise ValueError(('No common support',group))
        for j,(i,a,pt) in enumerate(rows):
            mode='equal' if delta[j]<1.e-7 else 'sub_mm' if delta[j]<.001 else 'distinct'
            total[mode]+=1
            total[mode+'_area']+=a
        records.append(dict(owners=group,area=sum(a for i,a,p in rows),patches=len(rows),
                            delta_max_m=float(delta.max()),upper_ids=sorted({group[max(range(len(group)),key=lambda k:(h[k],group[k]))] for h in heights.T})))
    allrows[key]=records
print(total)
with out.open('x') as f:json.dump(dict(totals=total,profiles=allrows),f,indent=2)
