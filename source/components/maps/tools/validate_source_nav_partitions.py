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
            links,b=plan_owners(len(objects),owners,layout[profile]['reserved_mapb'])
            name=level+'.'+suffix+'.HKT'
            raw=(folder/name).read_bytes()
            digest=sha256(raw).hexdigest()
            if digest != manifest['files_sha256']['override/MAP/'+name]:
                raise ValueError('Unrecognized offline candidate')
            tag=Tag(raw)
            chunks=[]
            for j in range(1,len(tag.items)):
                kind,at,_=tag.item(j)
                if kind!='hkaiNavMesh':continue
                def arr(pos,tp):
                    _,a,n=tag.item(tag.u32(at+pos))
                    return np.frombuffer(raw,tp,n,a)
                f,e,v=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f')
                if not (f[:,4]==3).all():raise ValueError('Expected triangulated source output')
                chunks.append(v[e[:,0],:3].reshape(-1,3,3))
            polys=np.concatenate(chunks).astype(float)
            cfg=BakeConfig(large=profile=='BIG').resolved(3001.)
            report={'reference_hkt':digest,'faces':len(polys),'tiles':len(chunks),
                    'candidate_active_B':len(owners),'placement_count':len(objects),'a_count':len(links),'b_count':len(b)}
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
                for outer in (False,True):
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
                    for face,contacts in by_face.items():
                        patches=partition(polys[face],contacts)
                        labels=set().union(*(p.labels for p in patches))
                        if not labels:continue
                        touched.add(face)
                        per_owner.update(labels)
                        metric['covered_area_m2']+=sum(area(p.vertices) for p in patches if p.labels)
                        metric['overlapping_owners']+=int(any(len(p.labels)>1 for p in patches))
                        metric['different_label_sets']+=int(len({p.labels for p in patches})>1)
                        metric['some_uncovered' if any(not p.labels for p in patches) else 'fully_covered']+=1
                    metric['faces']=len(touched)
                    metric['owners']=len(per_owner)
                    label='outer' if outer else 'core'
                    report[role][label]={'counts':dict(metric),'touching_faces_per_mapb':dict(per_owner)}
                    if not outer:core=touched
                    else:
                        report[role]['outer_only_faces']=len(touched-core)
                        report[role]['core_only_faces']=len(core-touched)
                    print(name,role,label,dict(metric),flush=True)
            result[name]=report
    return {'scope':'SOURCE_CONTACTS_ON_PRIOR_NEUTRAL_GEOMETRY_NOT_FINAL_C',
            'obstruction_vertical_interval_m':[.2,2.,5.],'support_tolerance_m':.2,
            'profiles':result}

if __name__=='__main__':
    data=run(*(Path(arg) for arg in sys.argv[1:5]))
    with Path(sys.argv[5]).open('x') as out:json.dump(data,out,indent=2,allow_nan=False)
