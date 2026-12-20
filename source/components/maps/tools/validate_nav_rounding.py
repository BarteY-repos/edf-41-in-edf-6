"""Whole-face classification experiment on source groups with ambiguous B projection."""
from pathlib import Path
import json
from hashlib import sha256
import sys
import numpy as np


def run(p,edf41,bundle,groups_path):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
        'source/components/maps/pylib','reference_r338/components/maps/backend')]
    sys.path.append(str(p/'upstream_nav_2026_12_10/pylib'))
    from build_raw_edf41_missions import ArchiveSet
    from source_nav_groups import SourceGroups
    from source_collision_lifecycle import placements
    from source_nav_bounds import phase_boxes,role_candidates
    from active_nav_multitile import plan_owners
    from source_nav_layout import source_slots
    from edf41_source_mad import e41_bodies
    from hktag import Tag
    from import_navmesh import BakeConfig
    archive=ArchiveSet(edf41)
    source=json.loads(groups_path.read_text())
    folder=bundle/'Mods/MissionBundles/EDF41_Standalone/override/MAP'
    manifest=json.loads((bundle/'BUILD_REPORT.json').read_text())
    result={}
    for level,record in source['maps'].items():
        if not any(record['choice_sensitive'].values()):continue
        mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
        if sha256(mac).hexdigest()!=record['mac_sha256'] or sha256(mad).hexdigest()!=record['mad_sha256']:
            raise ValueError('Changed original inputs')
        objects=list(placements(mac))
        reader,bodies=e41_bodies(mad)
        groups=SourceGroups(reader,bodies)
        layout=source_slots(objects,groups)
        boxes={}
        for i,_,expected in record['candidate_owners']['HUMAN']:
            if i not in {x[0] for x in record['choice_sensitive']['HUMAN']}:continue
            boxes[i]=list(phase_boxes(groups,objects[i]))
            if abs(max(hi[1] for _,hi in boxes[i])-objects[i].position[1]-expected)>1e-5:
                raise ValueError('Support and world bounds disagree')
        for profile,suffix in [('HUMAN','NAVMESH_H'),('BIG','NAVMESH')]:
            owners=record['candidate_owners'][profile]
            issues={i:(lo,hi) for i,lo,hi in record['choice_sensitive'][profile]}
            if not issues:continue
            links,b_records=plan_owners(len(objects),owners,layout[profile]['reserved_mapb'])
            name=level+'.'+suffix+'.HKT'
            raw=(folder/name).read_bytes()
            digest=sha256(raw).hexdigest()
            if digest != manifest['files_sha256']['override/MAP/'+name]:
                raise ValueError('Unrecognized offline candidate')
            tag=Tag(raw)
            import struct
            ndname=name[:-3]+'NVMD'
            nd=(folder/ndname).read_bytes()
            if sha256(nd).hexdigest()!=manifest['files_sha256']['override/MAP/'+ndname]:
                raise ValueError('Stale reference D table')
            do,dn=struct.unpack_from('<II',nd,36)
            uids=struct.unpack_from('<%dI'%dn,nd,do)
            chunks=[]
            base={}
            boundaries={}
            source_edges=[]
            cursor=0
            for j in range(1,len(tag.items)):
                kind,at,_=tag.item(j)
                if kind!='hkaiNavMesh':continue
                def arr(pos,tp):
                    _,a,n=tag.item(tag.u32(at+pos))
                    return np.frombuffer(raw,tp,n,a)
                f,e,v=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f')
                if not (f[:,4]==3).all():raise ValueError('Expected triangulated source output')
                uid=uids[len(chunks)]
                base[uid]=cursor
                if not np.all(f[:,0].astype(int)+65536*f[:,1].astype(int)==3*np.arange(len(f))):
                    raise ValueError('Unordered triangles')
                source_edges.append((cursor,e))
                cursor+=len(f)
                chunks.append(v[e[:,0],:3].reshape(-1,3,3))
            if len(chunks)!=len(uids) or len(base)!=len(uids):raise ValueError('Tile count mismatch')
            for j in range(1,len(tag.items)):
                kind,at,_=tag.item(j)
                if kind!='hkaiStreamingSet' or not tag.u32(at+8):continue
                a,b=struct.unpack_from('<II',raw,at)
                _,o,count=tag.item(tag.u32(at+8))
                for fa,ea,fb,eb in np.frombuffer(raw,'<4I',count,o).tolist():
                    if ea//3!=fa or eb//3!=fb:raise ValueError('Mismatched streaming edges')
                    x,y=(base[a]+fa,ea%3),(base[b]+fb,eb%3)
                    for left,right in ((x,y),(y,x)):
                        if left in boundaries and boundaries[left]!=right:raise ValueError('Nonunique seam')
                        boundaries[left]=right
            polys=np.concatenate(chunks).astype(float)
            cfg=BakeConfig(large=profile=='BIG').resolved(3001.)
            report={'reference_hkt':digest,'faces':len(polys),'tiles':len(chunks),
                    'candidate_active_B':len(owners),'placement_count':len(objects),'a_count':len(links),'b_count':len(b_records)}
            owners=[x for x in owners if x[0] in issues]
            from source_nav_pieces import registered_pieces
            from source_nav_partition import partition,prism,area,surface_planes
            from scipy.spatial import ConvexHull
            from collections import Counter,defaultdict
            for role,pairs in role_candidates(polys,owners,boxes,profile,cfg):
                if not len(pairs) or (profile=='BIG' and role=='support'):continue
                windows=defaultdict(list)
                for f,i in pairs.tolist():windows[i].append(f)
                report[role]={}
                for outer in ('stored',):
                    resolve=registered_pieces(reader,groups,outer)
                    by_face=defaultdict(list)
                    metric=Counter()
                    lo,hi=(-.2,.2) if role=='support' else (.2,cfg.agent_height)
                    for i,_,_ in owners:
                        ids=np.asarray(windows[i],dtype=int)
                        if not len(ids):continue
                        lower=polys[ids].min(1)+[0,lo,0]
                        upper=polys[ids].max(1)+[0,hi,0]
                        def select(pts):
                            return ids[np.all((lower<=pts.max(0))&(upper>=pts.min(0)),axis=1)]
                        for body,solid,pts in resolve(objects[i]):
                            if solid:
                                candidates=select(pts)
                                if not len(candidates):continue
                                if role=='obstruction':
                                    planes=prism(pts,lo,hi)
                                    for face in candidates:by_face[int(face)].append((i,planes))
                                    continue
                                hull=ConvexHull(pts)
                                pts=pts[hull.simplices[hull.equations[:,1]>=2**-.5-1e-7]]
                            for tri in pts:
                                candidates=select(tri)
                                if not len(candidates):continue
                                x,y,z=np.cross(tri[1]-tri[0],tri[2]-tri[0])
                                if abs(y)<1e-12:
                                    metric['zero_projected_area_facets']+=1
                                    continue
                                if role=='support' and y*y<x*x+z*z-1e-10:continue
                                planes=surface_planes(tri,lo,hi)
                                for face in candidates:by_face[int(face)].append((i,planes))
                    per_owner=Counter()
                    touched=set()
                    splits={}
                    for face,contacts in by_face.items():
                        patches=partition(polys[face],contacts,snap=.001)
                        labels=set().union(*(p.labels for p in patches))
                        if not labels:continue
                        touched.add(face)
                        if len({p.labels for p in patches})>1:splits[face]=patches
                        per_owner.update(labels)
                        metric['covered_area_m2']+=sum(area(p.vertices) for p in patches if p.labels)
                        metric['overlapping_owners']+=int(any(len(p.labels)>1 for p in patches))
                        metric['different_label_sets']+=int(len({p.labels for p in patches})>1)
                        metric['some_uncovered' if any(not p.labels for p in patches) else 'fully_covered']+=1
                    metric['faces']=len(touched)
                    metric['owners']=len(per_owner)
                    from source_nav_refine import refine
                    twins=dict(boundaries)
                    for start,edges in source_edges:
                        for f in splits:
                            j=f-start
                            if j<0 or j>=len(edges)//3: continue
                            for k,(_,_,opp,adj,_) in enumerate(edges[j*3:j*3+3].tolist()):
                                if opp==0xffffffff:continue
                                if opp//3!=adj or edges[opp,2]!=j*3+k:raise ValueError('Bad internal twin')
                                x,y=(f,k),(start+adj,opp%3)
                                if x in boundaries:raise ValueError('Seam duplicates internal edge')
                                twins[x],twins[y]=y,x
                    for eps in (1e-8,1e-11):
                        try:
                            refined=refine(polys,splits,twins,eps=eps)
                            break
                        except ValueError:
                            if eps==1e-11:raise
                    metric['topology_tolerance_m']=eps
                    if refined:
                        vertices=np.asarray([c.vertices for rows in refined.values() for c in rows])
                        wire=vertices.astype(np.float32).astype(float)
                        projected=np.cross(wire[:,1]-wire[:,0],wire[:,2]-wire[:,0])[:,1]
                        metric['float32_zero_area']=int((projected==0).sum())
                        metric['float32_reversed']=int((projected<0).sum())
                        from source_nav_round import fit,check_links
                        rounded,stats=fit(polys,refined)
                        verified=check_links(polys,refined,rounded,twins,eps)
                        stats['links_checked']=len(verified)
                        stats['streaming_pairs_checked']=sum(all(edge in boundaries for edge in pair) for pair in verified)
                        sys.path.insert(0,str(p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'))
                        from fresh_navmesh_ir import build_fresh_navmesh_ir,BakeOptions
                        opts=BakeOptions()
                        if (opts.weld_tolerance,opts.min_triangle_area)!=(1e-5,1e-8):raise ValueError('IR options changed')
                        stats['ir_faces']=stats['ir_tiles']=0
                        for start,edges in source_edges:
                            ids={}
                            tris=[]
                            for f,children in rounded.items():
                                if start<=f<start+len(edges)//3:
                                    for child in children:
                                        tris.append(tuple(ids.setdefault(pnt,len(ids)) for pnt in child.vertices))
                            if not tris:continue
                            ir=build_fresh_navmesh_ir(list(ids),tris,options=opts)
                            if len(ir.faces)!=len(tris) or len(ir.vertices)!=len(ids):
                                raise ValueError('IR changed face or vertex count')
                            stats['ir_faces']+=len(tris)
                            stats['ir_tiles']+=1
                            del ir
                        if stats['ir_faces']!=sum(map(len,rounded.values())):raise ValueError('Lost triangle')
                        metric['rounding']=stats
                        del rounded
                    metric['refined_parents']=len(refined)
                    metric['refined_children']=sum(map(len,refined.values()))
                    metric['seam_edges_split']=sum(1 for (f,i),(g,k) in boundaries.items() if f<g and f in refined
                        and not any(any(a==tuple(polys[f,i]) and b==tuple(polys[f,(i+1)%3]) for a,b in zip(c.vertices,c.vertices[1:]+c.vertices[:1])) for c in refined[f]))
                    if refined and metric['seam_edges_split']!=stats['streaming_pairs_checked']:
                        raise ValueError('Seam count disagreement')
                    label='stored'
                    report[role][label]={'counts':dict(metric),'touching_faces_per_mapb':dict(per_owner)}
                    print(name,role,label,dict(metric),flush=True)
            result[name]=report
    return {'scope':'ROUNDING_EXPERIMENT_NOT_FINAL_C','snap_m':.001,'production_ready':False,
            'obstruction_vertical_interval_m':[.2,2.,5.],'support_tolerance_m':.2,
            'profiles':result}

if __name__=='__main__':
    data=run(*(Path(arg) for arg in sys.argv[1:5]))
    with Path(sys.argv[5]).open('x') as out:json.dump(data,out,indent=2,allow_nan=False)
