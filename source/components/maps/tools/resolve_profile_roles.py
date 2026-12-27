"""Apply source MAPB order, top-layer ordering and verified Valley losses to final child IR."""
from pathlib import Path
import numpy as np
from source_nav_clip_api import patches
from source_nav_stream import source_blocks,classify,has_deck,support_reach
from source_nav_groups import SourceGroups
from source_nav_contacts import vertical_hits
from source_collision_lifecycle import placements
from edf41_source_mad import e41_bodies
from build_raw_edf41_missions import ArchiveSet
from active_nav_multitile import validate_live_pair
from collections import defaultdict,Counter
import json,os,sys,hashlib
game,base,graphdir,target,*roots=map(Path,sys.argv[1:])
arch=ArchiveSet(game)
layout=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps']
deck=json.loads((base/'NAV_VALLEY_SPLIT_IR.json').read_bytes())
def rows_for(name):
    g=json.loads((graphdir/(name+'.json')).read_bytes())
    for root in roots:
        f=root/(name+'.json')
        if not f.exists():continue
        row=json.loads(f.read_bytes())
        if row['sha256']!=g['split']:continue
        path=root/(name+'.split.npz')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=g['split']:raise ValueError('Stale split')
        with np.load(path) as data:
            yield row,data['rows'],data['xyz'],data['uniform']
        return
    raise ValueError('Missing split')
def resolve_high(level,groups,coords):
    mac,mad=[arch.read('MAP/'+level+'.'+e) for e in ('MAC','MAD')]
    if [hashlib.sha256(x).hexdigest() for x in (mac,mad)]!=[layout[level][k+'_sha256'] for k in ('mac','mad')]:raise ValueError(level)
    objs=list(placements(mac))
    reader,bodies=e41_bodies(mad)
    resolve=source_blocks(reader,SourceGroups(reader,bodies))
    cache={}
    for pair,indices in groups.items():
        tri=coords[indices].astype(float)
        pts=tri.mean(axis=1)
        heights=np.full((len(pair),len(pts)),-np.inf)
        for k,owner in enumerate(pair):
            if owner not in cache:
                obj=objs[owner]
                t=np.concatenate([t for body,part,t in resolve(obj)])
                cache[owner]=t[classify(t,obj.position[1],1,'HUMAN',level!='SK_VALLEY01' and has_deck(level,obj,'HUMAN'))['conditional_support']]
            for pi,ti,dy in vertical_hits(pts,cache[owner],max(.2000001,support_reach(level,objs[owner],'HUMAN'))):np.maximum.at(heights[k],pi,pts[pi,1]-dy)
        for j,index in enumerate(indices):
            options=[(float(h),o) for h,o in zip(heights[:,j],pair) if np.isfinite(h)]
            if not options:
                from source_nav_partition import surface_planes,clip,area
                for owner in pair:
                    reach=support_reach(level,objs[owner],'HUMAN')
                    for t in cache[owner]:
                        poly,_=clip(tuple(map(tuple,tri[j])),surface_planes(t,-reach,reach))
                        if not poly or area(poly)<1.e-12:continue
                        normal=np.cross(t[1]-t[0],t[2]-t[0])
                        p=np.mean(poly,axis=0)
                        height=float(p[1]-normal@(p-t[0])/normal[1])
                        options.append((height,owner))
                print('Partial centre outside',pair,index,tri[j].tolist(),options[:5],flush=True)
            yield index,max(options)[1] if options else None,len(options)
for file in sorted(graphdir.glob('*.json')):
    name=file.stem
    if os.environ.get('EDF_NAV_PROFILE',name)!=name:continue
    if (target/file.name).exists():continue
    level,profile=name.rsplit('_',1)
    split,rows,coords,uniform=next(rows_for(name))
    counts=Counter()
    states=dict(layout[level]['profiles'][profile]['states'])
    choices=[]
    for labels in split['labelsets']:
        support=tuple(sorted(x-1 for x in labels if x>0 and not(level=='SK_VALLEY01' and x==312)))
        obstacles=tuple(sorted(-x-1 for x in labels if x<0))
        choices.append((support,obstacles))
    groups=defaultdict(list)
    result=[]
    for j,(s,o) in enumerate(choices):
        if len(s)>1:
            if np.any(uniform[:,1]==j):raise ValueError('Uniform competing support needs geometry')
            groups[s].extend(np.flatnonzero(rows[:,1]==j).tolist())
        if len(o)>1:counts['multiple_obstacles']+=int((rows[:,1]==j).sum()+(uniform[:,1]==j).sum())
        # Counter.most_common(1) from native_nav_rebuild, one vote per owner in MAPB order.
        result.append([s[0] if len(s)==1 else None,o[0] if o else None])
    overrides=[]
    if groups:
        for index,owner,n in resolve_high(level,groups,coords):
            counts['support_candidates_'+str(n)]+=1
            overrides.append([index,owner])
    for s,o in result:validate_live_pair(profile,(states.get(s,0),states.get(o,0)))
    for i,owner in overrides:
        if owner is not None and owner not in choices[rows[i,1]][0]:raise ValueError('Owner not in source')
    print(name,counts,flush=True)
    data=dict(scope='Per-label roles on split IR before ordered tile permutation. Apply Valley evidence separately.',production_ready=False,
        split=split['sha256'],counts=counts,assignments=result,support_overrides=overrides)
    with (target/file.name).open('x') as out:json.dump(data,out)



