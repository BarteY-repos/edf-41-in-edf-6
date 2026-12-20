"""Bounded rounding of split vertices. No index, incidence, parent or label changes."""
import numpy as np
from source_nav_refine import Child


def winding(v):
    a,b,c=np.moveaxis(v,-2,0)
    return (b[...,2]-a[...,2])*(c[...,0]-a[...,0])-(b[...,0]-a[...,0])*(c[...,2]-a[...,2])


class SplitPrecisionError(ValueError):
    def __init__(self, parents):
        self.parents=set(parents)
        super().__init__(f'Cannot round {len(parents)} triangles in {len(self.parents)} parents within tolerance')


def fit(faces,refined,tolerance=.001,*,tile_offsets=None):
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
        if n>16:
            step=np.maximum(step,tolerance*n/2048)
            n=16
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
    for radius in (1,2,4,8,16,32,64,128):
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
    if len(bad):
        # Include free neighbouring vertices to untangle a sub-grid patch.
        seeds={tuple(p) for face in points[bad] for p in face}
        for j,t in enumerate(points):
            if not any(tuple(p) in seeds for p in t):continue
            for p in t:
                key=tuple(p)
                if key not in fixed and key not in ids:ids[key]=len(ids)
        if len(ids)>len(refs):
            first=len(refs)
            xyz=np.array(list(ids),float)
            current=np.vstack([current,xyz[first:].astype(np.float32).astype(float)])
            refs.extend([] for _ in range(len(ids)-first))
            for j,t in enumerate(points):
                for k,v in enumerate(t):
                    i=ids.get(tuple(v),-1)
                    if i>=first:refs[i].append((j,k))
        # With one axis fixed, signed areas are linear in the other axis.
        # Solve a local integer lattice program for a strip too narrow for greedy moves.
        from scipy.optimize import milp,Bounds,LinearConstraint
        from scipy.sparse import hstack,vstack,csr_matrix,eye
        for axis in (0,2):
            for seed in list(bad):
                if winding(xy[seed])>=floor:continue
                vertices={ids[tuple(p)] for p in points[seed] if tuple(p) in ids}
                for i in list(vertices):
                    vertices.update(ids[tuple(p)] for j,_ in refs[i] for p in points[j] if tuple(p) in ids)
                order=sorted(vertices)
                n=len(order)
                if not n or n>100:continue
                rows=sorted({r for i in order for r,_ in refs[i]})
                pos={r:j for j,r in enumerate(rows)}
                base=xy[rows].copy()
                original=winding(base)
                step=np.maximum(abs(np.spacing(current[order,axis].astype(np.float32))).astype(float),2.**-18)
                jac=np.zeros((len(rows),n))
                for k,i in enumerate(order):
                    for j,col in refs[i]:
                        t=xy[j]
                        q=t[(col+2)%3,2-axis]-t[(col+1)%3,2-axis]
                        jac[pos[j],k]=(q if axis==0 else -q)*step[k]
                # dx of (bz-az)*(cx-ax)-(bx-ax)*(cz-az) is cz-bz at a.
                lim=tolerance**2-np.sum((current[order]-xyz[order])[:,[2-axis,1]]**2,axis=1)
                room=np.sqrt(np.maximum(lim,0.))
                off=xyz[order,axis]-current[order,axis]
                low=np.ceil((off-room)/step)
                high=np.floor((off+room)/step)
                Id=eye(n)
                A=vstack([hstack([csr_matrix(jac/floor),csr_matrix((len(rows),n))]),hstack([Id,Id]),hstack([-Id,Id])])
                rhs=np.r_[(np.minimum(original,floor*2).clip(min=floor)-original)/floor,np.zeros(2*n)]
                sol=milp(np.r_[np.zeros(n),step/step.min()],integrality=np.r_[np.ones(n),np.zeros(n)],
                    bounds=Bounds(np.r_[low,np.zeros(n)],np.r_[high,np.full(n,np.inf)]),
                    constraints=LinearConstraint(A,rhs,np.inf),options={'time_limit':1.})
                if sol.x is None:continue
                trial=current[order].copy()
                trial[:,axis]=(trial[:,axis]+step*np.rint(sol.x[:n])).astype(np.float32)
                if np.any(np.linalg.norm(trial-xyz[order],axis=1)>tolerance):continue
                for k,i in enumerate(order):
                    for j,col in refs[i]:base[pos[j],col]=trial[k]
                if np.any(winding(base)<floor) or np.any(winding(base.astype(np.float32))<=0):continue
                keys=counts.copy()
                for v in current[order]:keys[bucket(v)]-=1
                if any(keys.get(bucket(v)) for v in trial) or len({bucket(v) for v in trial})<n:continue
                for v in trial:keys[bucket(v)]=1
                counts=keys
                current[order]=trial
                xy[rows]=base
            bad=bad[winding(xy[bad])<floor]
            if not len(bad):break
    if len(bad):
        # If both axes collapse together, jointly optimize local XZ displacements,
        # then accept only a checked float32 embedding.
        from scipy.optimize import minimize
        for seed in list(bad):
            if winding(xy[seed])>=floor:continue
            vertices={ids[tuple(p)] for p in points[seed] if tuple(p) in ids}
            for i in list(vertices):
                vertices.update(ids[tuple(p)] for j,_ in refs[i] for p in points[j] if tuple(p) in ids)
            order=sorted(vertices)
            if not order or len(order)>60:continue
            rows=sorted({r for i in order for r,_ in refs[i]})
            pos={r:j for j,r in enumerate(rows)}
            index=np.array([(pos[j],col,k) for k,i in enumerate(order) for j,col in refs[i]])
            rr,cc,kk=index.T
            src=xyz[order]
            base=xy[rows].copy()
            scale=np.maximum(1.e-4,np.linalg.norm(np.ptp(base[:,:,[0,2]],axis=1),axis=1))*tolerance
            initial_pos=((current[order]-src)[:,[0,2]]/tolerance).ravel()
            def embed(x):
                cand=src.copy()
                cand[:,[0,2]]+=x.reshape(-1,2)*tolerance
                base[rr,cc]=cand[kk]
                return cand
            def constraint(x):
                embed(x)
                return (winding(base)-target)/scale
            def grad(x):
                embed(x)
                ans=np.zeros((len(rows),len(x)))
                diff=base[rr,(cc+2)%3]-base[rr,(cc+1)%3]
                ans[rr,2*kk]=diff[:,2]
                ans[rr,2*kk+1]=-diff[:,0]
                return ans*(tolerance/scale[:,None])
            start=winding(base)
            for margin in (1.5,4.,10.,2.):
                target=np.minimum(start*.9,floor*margin).clip(min=floor*1.05)
                target[pos[seed]]=floor*margin
                sol=minimize(lambda x:x@x,initial_pos,jac=lambda x:2*x,method='SLSQP',
                    bounds=[(-.65,.65)]*len(initial_pos),constraints={'type':'ineq','fun':constraint,'jac':grad},
                    options={'maxiter':80,'ftol':1.e-12})
                trial=embed(sol.x).astype(np.float32).astype(float)
                base[rr,cc]=trial[kk]
                if np.any(winding(base)<floor) or np.any(winding(base.astype(np.float32))<=0):
                    # Search the neighbouring lattice points of the continuous optimum.
                    rng=np.random.default_rng(4116)
                    step=np.maximum(abs(np.spacing(trial.astype(np.float32))).astype(float),2.**-17)
                    step[:,1]=0.
                    best=trial
                    score=lambda t:np.sum(np.maximum(0.,1.-winding(t)/floor),axis=-1)
                    value=score(base)
                    for it in range(24):
                        batch=np.broadcast_to(best,(256,len(order),3)).copy()
                        perturb=rng.integers(-1,2,size=batch.shape)
                        perturb[rng.random(size=perturb.shape)>.35]=0
                        batch+=perturb*step
                        batch=batch.astype(np.float32).astype(float)
                        grid=np.broadcast_to(base,(256,*base.shape)).copy()
                        grid[:,rr,cc]=batch[:,kk]
                        costs=score(grid)
                        costs[np.any(np.linalg.norm(batch-src,axis=2)>tolerance,axis=1)]=np.inf
                        winner=np.argmin(costs)
                        if costs[winner]<value:
                            best=batch[winner].copy()
                            value=costs[winner]
                        if value==0:break
                    trial=best
                    base[rr,cc]=trial[kk]
                if not np.all(np.isfinite(trial)) or np.any(np.linalg.norm(trial-src,axis=1)>tolerance):continue
                if np.any(winding(base)<floor) or np.any(winding(base.astype(np.float32))<=0):continue
                keys=counts.copy()
                for v in current[order]:keys[bucket(v)]-=1
                if any(keys.get(bucket(v)) for v in trial) or len({bucket(v) for v in trial})<len(order):continue
                for v in trial:keys[bucket(v)]=1
                counts=keys
                current[order]=trial
                xy[rows]=base
                break
        bad=bad[winding(xy[bad])<floor]
    if len(bad):
        parents=[f for f,rows in refined.items() for c in rows]
        raise SplitPrecisionError([parents[j] for j in bad])
    # XZ winding cannot distinguish vertices sharing a weld bucket but on distinct
    # height samples. Only split points may move, with a 32 micrometre Y cap.
    separated=0
    if max(counts.values())>1:
        for i,v in enumerate(current):
            old_key=bucket(v)
            if counts[old_key]<2:continue
            for delta in (1.e-5,-1.e-5,2.e-5,-2.e-5,3.2e-5,-3.2e-5):
                candidate=v.copy()
                candidate[1]=float(np.float32(v[1]+delta))
                if (counts.get(bucket(candidate),0) or abs(candidate[1]-v[1])>32.e-6
                    or np.linalg.norm(candidate-xyz[i])>tolerance):continue
                counts[old_key]-=1
                counts[bucket(candidate)]=1
                current[i]=candidate
                for j,k in refs[i]:xy[j,k]=candidate
                separated+=1
                break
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
    if len(buckets)!=len(seen):
        if tile_offsets is None:raise ValueError('Tile boundaries required for coincident buckets')
        used={}
        for q,p in seen.items():
            key=bucket(q)
            if key in used and (p not in fixed or used[key] not in fixed):
                raise ValueError('Split point in repeated bucket')
            used[key]=p
        # Original vertices on opposite sides of a streaming seam have independent IDs.
        local={}
        for f,rows in result.items():
            uid=int(np.searchsorted(tile_offsets,f,side='right'))-1
            if not 0<=uid<len(tile_offsets)-1:raise ValueError('Bad tile offset')
            for c in rows:
                for q in c.vertices:
                    if local.setdefault((uid,bucket(q)),q)!=q:raise ValueError('Intra-tile weld collision')
    return result,dict(cross_tile_fixed_aliases=len(seen)-len(buckets),height_separations=separated,initial_weld_collisions=initial_clashes,weld_buckets=len(buckets),corrected_vertices=int(np.any(current!=xyz.astype(np.float32),axis=1).sum()),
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

















