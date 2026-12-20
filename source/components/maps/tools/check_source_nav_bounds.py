"""Check source role candidate sets on the existing neutral reference. No file generation except JSON."""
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
        mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
        if sha256(mac).hexdigest()!=record['mac_sha256'] or sha256(mad).hexdigest()!=record['mad_sha256']:
            raise ValueError('Changed original inputs')
        objects=list(placements(mac))
        groups=SourceGroups(*e41_bodies(mad))
        layout=source_slots(objects,groups)
        boxes={}
        for i,_,expected in record['candidate_owners']['HUMAN']:
            boxes[i]=list(phase_boxes(groups,objects[i]))
            if abs(max(hi[1] for _,hi in boxes[i])-objects[i].position[1]-expected)>1e-5:
                raise ValueError('Support and world bounds disagree')
        for profile,suffix in [('HUMAN','NAVMESH_H'),('BIG','NAVMESH')]:
            owners=record['candidate_owners'][profile]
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
            counts=[]
            for role,pairs in role_candidates(polys,owners,boxes,profile,cfg):
                count=np.bincount(pairs[:,0],minlength=len(polys))
                counts.append(count)
                report[role]={'outside':int(sum(count==0)),'one_candidate':int(sum(count==1)),
                    'overlapping_candidates':int(sum(count>1)),'owners_in_reach':len(np.unique(pairs[:,1]))}
            report['outside_both']=int(((counts[0]==0)&(counts[1]==0)).sum())
            result[name]=report
            print(name,len(polys),report['outside_both'],flush=True)
    return {'scope':'OLD_NEUTRAL_FACE_TRIANGLES_VS_NEAR_SOURCE_GROUPS_ONLY_NOT_ASSIGNMENTS',
            'padding':'max supported cell size plus agent radius. No claim of native dilation.',
            'profiles':result}


if __name__=='__main__':
    data=run(*(Path(arg) for arg in sys.argv[1:5]))
    with Path(sys.argv[5]).open('x') as out:
        json.dump(data,out,indent=2)


