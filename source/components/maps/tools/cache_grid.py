from pathlib import Path
import numpy as np,sys,json
from collections import Counter
from itertools import groupby
from source_nav_clip_api import patches
from shapely.errors import GEOSException
from nav_compact_grid import compact
from source_nav_refine import refine
cache,folder=map(Path,sys.argv[1:3])
base,target=map(Path,sys.argv[3:5])
import hashlib
cert=json.loads((base/'NAV_PROFILE_VOLUMES.json').read_bytes())['profiles']
for key in sys.argv[5:]:
    if [hashlib.sha256(f.read_bytes()).hexdigest() for f in (cache/(key+'.npz'),folder/(key+'.patches.npz'))]!=cert[key]['sha256']:raise ValueError('Stale input')
    uniform={}
    with np.load(cache/(key+'.npz')) as f:
        offsets=f['offsets']
        twins={}
        def pair(a,b):
            if a in twins or b in twins:raise ValueError('Repeated edge')
            twins[a]=b
            twins[b]=a
        for uid,start in enumerate(offsets[:-1]):
            seen={}
            for face,verts in enumerate(f['f'+str(uid)].tolist()):
                for j,u in enumerate(verts):
                    v=verts[(j+1)%3]
                    entry=(int(start)+face,j)
                    if (v,u) in seen:pair(entry,seen.pop((v,u)))
                    elif (u,v) in seen:raise ValueError('Duplicate edge')
                    else:seen[u,v]=entry
        for a,b,c,d,e,h in f['links'].tolist():
            pair((int(offsets[a])+b,c),(int(offsets[d])+e,h))
        tris=np.concatenate([f['v'+str(i)][f['f'+str(i)]] for i in range(len(f['offsets'])-1)])
    with np.load(folder/(key+'.patches.npz')) as f:raw=f['raw']
    precision_hints={}
    if key=='NW_HILLYCITY_LIGHT_HUMAN':
        # These split indices refer only to the SHA-checked source archive above.
        narrow={120252}
        for _ in range(2):narrow.update([q for (i,k),(q,h) in twins.items() if i in narrow])
        precision_hints={i:1.e-7 for i in narrow}
        precision_hints.update({84548:5.e-7,47163:.0002})
    stats=Counter()
    regions={}
    for i,parts in groupby(patches(raw),lambda p:p[0]):
        cells=[(a,l,pts) for _,a,l,pts in parts]
        if len(set(l for a,l,p in cells))<2:
            if cells[0][1]:uniform[i]=cells[0][1]
            continue
        stats['partial']+=1
        stats['before']+=len(cells)
        try:
            for precision in ((precision_hints[i],) if i in precision_hints else ())+ (5.e-4,1.e-4,1.e-5,1.e-6,1.e-7,1.e-8,1.e-9,5.e-5):
                try:
                    out=compact(tris[i],cells,precision)
                    result=refine(tris,{i:out},{},eps=1.e-11)
                    stats[str(precision)]+=1
                    break
                except (ValueError,GEOSException) as err:
                    if precision==5.e-5:raise
            regions[i]=out
            stats['after']+=len(result[i])
            stats['ok']+=1
        except (ValueError,GEOSException) as err:
            stats[str(err)]+=1
            if stats[str(err)]<3:print(i,len(cells),err,set(l for a,l,p in cells))
    print(key,stats,flush=True)
    if stats['partial']!=stats['ok']:raise ValueError('Unresolved partials')
    from nav_round_grid import fit,check_links
    whole=refine(tris,regions,twins,eps=1.e-11)
    print('Joined',len(whole),sum(map(len,whole.values())),flush=True)
    rounded,diagnostic=fit(tris,whole,tile_offsets=offsets)
    checked=check_links(tris,whole,rounded,twins,1.e-11)
    print(diagnostic,len(checked),flush=True)
    labelsets=sorted({tuple(sorted(c.labels)) for rows in rounded.values() for c in rows}|set(uniform.values())|{()})
    labels={l:j for j,l in enumerate(labelsets)}
    from source_nav_partition import area
    origin=Counter()
    for i,a,l,pts in patches(raw):
        if l:origin[i,tuple(sorted(l))]+=a
    after=Counter()
    keys=[]
    coordinates=[]
    for i in sorted(rounded):
        for c in rounded[i]:
            l=tuple(sorted(c.labels)) if i in regions else tuple(sorted(uniform.get(i,())))
            if l:after[i,l]+=area(c.vertices)
            keys.append([i,labels[l]])
            coordinates.append(c.vertices)
    for i,l in uniform.items():
        if i not in rounded:
            after[i,tuple(sorted(l))]+=area(tris[i])
    residual=[[i,l,origin[i,l]] for i,l in sorted(set(origin)-set(after))]
    if set(after)-set(origin) or any(row[-1]>=1.e-8 for row in residual):raise ValueError('Coverage labels lost or gained')
    if {x for _,l in after for x in l}!={x for _,l in origin for x in l}:raise ValueError('Owner disappeared')
    delta=[abs(after[k]-a) for k,a in origin.items()]
    info=dict(subresolution=residual,precision_counts=stats,rounding=diagnostic,checked_links=len(checked),parents=len(rounded),
        children=len(keys),total_faces=len(tris)-len(rounded)+len(keys),labelsets=labelsets,
        max_area_change_m2=max(delta,default=0),sum_abs_area_change_m2=sum(delta),inputs=cert[key]['sha256'])
    dest=target/(key+'.split.npz')
    with dest.open('xb') as f:np.savez_compressed(f,xyz=np.array(coordinates,'<f4').reshape(-1,3,3),
        rows=np.array(keys,'<i4').reshape(-1,2),uniform=np.array([[i,labels[l]] for i,l in uniform.items() if i not in rounded],'<i4').reshape(-1,2))
    info['sha256']=hashlib.sha256(dest.read_bytes()).hexdigest()
    with (target/(key+'.json')).open('x') as f:json.dump(info,f,indent=2)
























