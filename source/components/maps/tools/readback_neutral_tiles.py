"""Verify the writer's readback gate on existing neutral files without invoking a writer."""
from pathlib import Path
import sys
import json
from types import SimpleNamespace as Record
from hashlib import sha256


def run(p,bundle):
    backend=p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps'
    sys.path[1:1]=[str(backend/'nav_backend'),str(backend/'backend'),str(p/'source/components/maps/pylib')]
    from fresh_navmesh_multitile_bundle import verify_tile,_as_list
    from fresh_navmesh_hkt_core import decode_structural_core
    from fresh_navmesh_nvmd import decode_profile
    from hktag import Tag
    import numpy as np
    result={}
    folder=bundle/'Mods/MissionBundles/EDF41_Standalone/override/MAP'
    for suffix in ('NAVMESH','NAVMESH_H'):
        name='SK_VALLEY01.'+suffix
        hkt=(folder/(name+'.HKT')).read_bytes()
        nd=decode_profile((folder/(name+'.NVMD')).read_bytes())
        root=decode_structural_core(hkt)
        navs=[v['variant'] for v in _as_list(root['namedVariants']) if str(v.get('className','')).rstrip(chr(0))=='hkaiNavMesh']
        tag=Tag(hkt)
        offsets=[tag.item(i)[1] for i in range(1,len(tag.items)) if tag.item(i)[0]=='hkaiNavMesh']
        faces=0
        for nav,at,uid in zip(navs,offsets,nd['D'],strict=True):
            def arr(pos,tp):
                _,a,n=tag.item(tag.u32(at+pos))
                return np.frombuffer(hkt,tp,n,a)
            f,e,v=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f')
            starts=f[:,0].astype(int)+65536*f[:,1].astype(int)
            ir=Record(vertices=v[:,:3],faces=[Record(vertices=e[j:j+n,0]) for j,n in zip(starts,f[:,4])],
                      half_edges=[Record(start=x,end=y) for x,y in e[:,:2]])
            tile=Record(uid=uid,ir=ir,source_c_face_indices=None,cluster_indices=f[:,6])
            faces+=verify_tile(tile,nav,len(nd['C']))
        result[name]={'sha256':sha256(hkt).hexdigest(),'faces':faces,'tiles':len(navs)}
        print(name,faces,len(navs),flush=True)
    return {'scope':'OLD_NEUTRAL_READBACK_ONLY_INDEPENDENT_TAG_READER','profiles':result}


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2)

