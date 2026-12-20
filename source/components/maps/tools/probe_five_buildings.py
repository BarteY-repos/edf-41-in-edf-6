from pathlib import Path
import numpy as np,sys,json,hashlib
from collections import Counter
from scipy.spatial import cKDTree,ConvexHull
from source_nav_clip_api import patches
from source_nav_layout import plan_slots
from source_nav_pieces import registered_pieces
from source_nav_groups import SourceGroups
from source_collision_lifecycle import placements
from edf41_source_mad import e41_bodies
from build_raw_edf41_missions import ArchiveSet
game,base,old,new,out=map(Path,sys.argv[1:])
level='NW_KOUSOUBLD01'
archive=ArchiveSet(game)
mac,mad=[archive.read('MAP/'+level+'.'+e) for e in ('MAC','MAD')]
layout=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps'][level]
if [hashlib.sha256(x).hexdigest() for x in (mac,mad)]!=[layout[k+'_sha256'] for k in ('mac','mad')]:raise ValueError(level)
objects=list(placements(mac))
def read(folder,profile,sign):
    raw=np.load(folder/(level+'_'+profile+'.patches.npz'),allow_pickle=False)['raw']
    area=Counter()
    conflict=set()
    samples={}
    for i,a,labels,points in patches(raw):
        if len(labels)!=1:
            conflict.update(abs(x)-1 for x in labels)
        elif labels[0]*sign>0:
            owner=abs(labels[0])-1
            area[owner]+=a
            if owner not in samples or samples[owner][0]<a:samples[owner]=(a,points.mean(0))
    return area,conflict,samples
h,hc,_=read(new,'HUMAN',1)
b,bc,probes=read(new,'BIG',-1)
prev,_,_=read(old,'BIG',-1)
eligible=[i for i in sorted(h.keys()&b.keys()) if objects[i].category==1 and objects[i].base_damage_eligible and h[i]>1 and b[i]>100 and not i in hc|bc]
print(len(eligible))
if len(eligible)<5:raise ValueError('Insufficient samples')
xy=np.array([objects[i].position for i in eligible])[:,[0,2]]
d,j=cKDTree(xy).query(xy,k=5)
ids=[eligible[n] for n in j[d[:,-1].argmin()]]
reader,bodies=e41_bodies(mad)
pieces=registered_pieces(reader,SourceGroups(reader,bodies),'registered')
results=[]
extra=[i for i in b if b[i]-prev[i]>100]
for i in ids+extra:
    pt=probes[i][1]
    depth=[]
    for body,solid,vertices in pieces(objects[i]):
        if not solid or np.linalg.matrix_rank(vertices-vertices.mean(0))<3:continue
        eq=ConvexHull(vertices).equations
        depth.append(float(-max(np.max(eq[:,:3]@(pt+[0,dy,0])+eq[:,3]) for dy in (.01,6))))
    results.append(dict(eligible=objects[i].base_damage_eligible,mapb=i,name=objects[i].asset,position=objects[i].position,children=objects[i].collapse_children,
                        human=h[i],big=b[i],old_big=prev[i],sample=pt.tolist(),inside_margin=max(depth,default=None)))
print(results[:5])
print(len(extra),Counter((r['eligible'],(r['inside_margin'] or 0)>0) for r in results[5:]))
profiles={}
for profile,areas in [('HUMAN',h),('BIG',b)]:
    spec=layout['profiles'][profile]
    states=dict(spec['states'])
    links,slots=plan_slots(len(objects),states,spec['reserved_mapb'])
    indices=[links[i] for i in ids]
    if len(set(indices))!=5 or any(states[i]!=1 for i in ids):raise ValueError('Bad owner')
    combos=[]
    for bits in range(32):
        mask=np.array([int(i is not None) for i in slots])
        for k,index in enumerate(indices):
            if bits>>k&1:mask[index]=0
        changed=[i for i in areas if mask[links[i]]==0]
        if sorted(changed)!=sorted(i for k,i in enumerate(ids) if bits>>k&1):raise ValueError('Wrong mask')
        combos.append(sum(areas[i] for i in changed))
    profiles[profile]=dict(b_slots=indices,changed_area=combos)
with out.open('x') as f:json.dump(dict(scope='Single-label contact patches, independent mask events only. No path or collapse simulation.',map=level,buildings=results[:5],large_gains=results[5:],profiles=profiles),f,indent=2)


