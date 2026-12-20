"""Bounded rounding of split vertices. No index, incidence, parent or label changes."""
import numpy as np
from source_nav_refine import Child


def winding(v):
    a,b,c=np.moveaxis(v,-2,0)
    return (b[...,2]-a[...,2])*(c[...,0]-a[...,0])-(b[...,0]-a[...,0])*(c[...,2]-a[...,2])


def fit(faces,refined,tolerance=.001):
    if not np.isfinite(tolerance) or tolerance<=0:raise ValueError('Invalid tolerance')
    points=np.array([c.vertices for rows in refined.values() for c in rows],float)
    if not len(points):return {},{}
    if not np.isfinite(points).all() or np.any(winding(points)<=0):raise ValueError('Bad geometry')
    xy=points.astype(np.float32).astype(float)
    floor=2.e-8
    bad=np.flatnonzero(winding(xy)<floor)
    initial=len(bad)
    def bucket(q):return tuple(round(float(x)/1e-5) for x in q)
    if not np.isfinite(xy).all():raise ValueError('Outside float32 range')
    occupied={}
    clashes=set()
    for p in {p for rows in refined.values() for c in rows for p in c.vertices}:
        key=bucket(np.float32(p))
        if key in occupied:clashes.update((p,occupied[key]))
        occupied[key]=p
    active=clashes|{tuple(p) for t in points[bad] for p in t}
    fixed={tuple(p) for f in refined for p in faces[f]}
    if not np.isfinite(xy).all() or any(tuple(map(float,np.float32(p)))!=p for p in fixed):
        raise ValueError('Expected finite float32 parent geometry')
    ids={p:j for j,p in enumerate(sorted(active-fixed))}
    xyz=np.array(list(ids),float).reshape(-1,3)
    current=xyz.astype(np.float32).astype(float)
    refs=[[] for p in ids]
    for j,t in enumerate(c for rows in refined.values() for c in rows):
        for k,p in enumerate(t.vertices):
            if p in ids:refs[ids[p]].append((j,k))
    def options(i,n):
        base=xyz[i]
        step=np.maximum(abs(np.spacing(base.astype(np.float32))).astype(float),tolerance/128)
        candidates=np.broadcast_to(current[i],((2*n+1)**2,3)).copy()
        candidates[:,[0,2]]=base[[0,2]]+np.mgrid[-n:n+1,-n:n+1].reshape(2,-1).T*step[[0,2]]
        candidates=candidates.astype(np.float32).astype(float)
        d=np.linalg.norm(candidates-base,axis=1)
        return candidates[np.argsort(d,kind="stable")][:np.count_nonzero(d<=tolerance)]
    # A vertex in a duplicated bucket must move unless it is the fixed representative.
    occupied.clear()
    for rows in refined.values():
        for c in rows:
            for p in c.vertices:
                if p not in ids:occupied[p]=1
    counts={}
    for p in occupied:
        k=bucket(np.float32(p))
        counts[k]=counts.get(k,0)+1
    for p in current:
        k=bucket(p)
        counts[k]=counts.get(k,0)+1
    del occupied
    initial_clashes=sum(v-1 for v in counts.values())
    for radius in (1,2,4,8,16):
        for iteration in range(6):
            moves=0
            for i,v in enumerate(current):
                key=bucket(v)
                clash=counts[key]>1
                rows,cols=np.array(refs[i]).T
                old=winding(xy[rows])
                if not clash and np.all(old>=floor):continue
                samples=options(i,radius)
                samples=np.array([p for p in samples if not counts.get(bucket(p))])
                if not len(samples):continue
                trials=np.broadcast_to(xy[rows],(len(samples),len(rows),3,3)).copy()
                trials[:,np.arange(len(rows)),cols]=samples[:,None]
                signs=winding(trials)
                scores=np.sum(signs<floor,axis=1)
                scores[np.any((old>=floor)&(signs<floor),axis=1)]=len(rows)+1
                j=np.argmin(scores)
                if scores[j]>np.count_nonzero(old<floor)-int(not clash):continue
                counts[key]-=1
                counts[bucket(samples[j])]=1
                current[i]=samples[j]
                xy[rows,cols]=current[i]
                moves+=1
            bad=bad[winding(xy[bad])<floor]
            if not moves:break
        if not len(bad) and max(counts.values())==1:break
    if len(bad):raise ValueError(f'Cannot round {len(bad)} triangles within tolerance')
    offsets=np.linalg.norm(xy-points,axis=2)
    if np.max(offsets)>tolerance:raise ValueError('Displacement limit exceeded')
    before=winding(points)*.5
    after=winding(xy)*.5
    single=winding(xy.astype(np.float32))
    if not np.isfinite(single).all() or np.any(single<=0):
        raise ValueError(f'Unstable float32 area {np.sum(single<=0)}')
    if not np.all(after>=floor*.5):raise ValueError('Invalid rounded geometry')
    # No two distinct split positions may collapse, even across a tile seam.
    seen={}
    mapped={}
    result={}
    cursor=0
    areas={}
    for f,rows in refined.items():
        updated=[]
        for c in rows:
            vertices=tuple(map(tuple,xy[cursor].tolist()))
            for p,q in zip(c.vertices,vertices):
                if mapped.setdefault(p,q)!=q:raise ValueError('Cracked vertex')
                if seen.setdefault(q,p)!=p:raise ValueError('Coincident rounded vertices')
            if c.parent!=f:raise ValueError('Wrong parent')
            updated.append(Child(f,vertices,c.labels))
            key=(f,c.labels)
            areas[key]=areas.get(key,0.)+after[cursor]-before[cursor]
            cursor+=1
        result[f]=tuple(updated)
    buckets={tuple(round(x/1e-5) for x in q) for q in seen}
    if len(buckets)!=len(seen):raise ValueError(f'IR welding would merge {len(seen)-len(buckets)} distinct points')
    return result,dict(initial_weld_collisions=initial_clashes,weld_buckets=len(buckets),corrected_vertices=int(np.any(current!=xyz.astype(np.float32),axis=1).sum()),
        initial_invalid=initial,max_displacement_m=float(offsets.max()),
        max_abs_parent_label_delta_m2=float(max(map(abs,areas.values()))),
        sum_abs_parent_label_delta_m2=float(sum(map(abs,areas.values()))),
        signed_area_delta_m2=float(sum(areas.values())),min_area_m2=float(after.min()),
        final_invalid=0)


def check_links(faces,refined,rounded,twins,eps):
    """Check all modified parent links by endpoint sequence, including streaming."""
    from source_nav_refine import _on_segment
    from collections import Counter
    if refined.keys()!=rounded.keys():raise ValueError('Parent set changed')
    chains={}
    for f,rows in refined.items():
        new=rounded[f]
        if len(rows)!=len(new):raise ValueError('Face count changed')
        edges=Counter()
        remap={}
        for src,dst in zip(rows,new):
            if (src.parent,src.labels)!=(dst.parent,dst.labels):raise ValueError('Label changed')
            for p,q in zip(src.vertices,dst.vertices):
                if remap.setdefault(p,q)!=q:raise ValueError('Local crack')
            a,b,c=src.vertices
            edges.update(((a,b),(b,c),(c,a)))
        boundary=[(p,q) for p,q in edges if (q,p) not in edges]
        for i in range(3):
            a,b=tuple(faces[f][i]),tuple(faces[f][(i+1)%3])
            if remap.get(a)!=a or remap.get(b)!=b:raise ValueError('Parent moved')
            cuts=[]
            for p,q in boundary:
                t=_on_segment(p,a,b,eps)
                if t is not None and _on_segment(q,a,b,eps) is not None:
                    cuts.append((t,remap[p],remap[q]))
            if len(cuts)<=1:continue
            cuts.sort()
            if cuts[0][1]!=a or cuts[-1][2]!=b or any(x[2]!=y[1] for x,y in zip(cuts,cuts[1:])):
                raise ValueError('Open chain')
            chains[f,i]=tuple(x[1] for x in cuts)+(b,)
    checked=set()
    for edge,chain in chains.items():
        other=twins.get(edge)
        if other is None:continue
        if twins.get(other)!=edge or chains.get(other)!=chain[::-1]:raise ValueError('Broken split link')
        checked.add(frozenset((edge,other)))
    return checked

