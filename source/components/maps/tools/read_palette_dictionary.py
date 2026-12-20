"""Compare stock face vertex means to explicit material fields on identity-placed static CMS meshes."""
from pathlib import Path
import numpy as np
import re
import struct,sys,json
p=Path(sys.argv[1])
sys.path[:0]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
from build_raw_edf41_missions import ArchiveSet
from hktag import Tag
import bigmap,hkcms
from source_nav_contacts import vertical_hits
game=ArchiveSet(Path(sys.argv[2]))

def palette_mesh(t,buf,shape,palette):
    _,at,n=t.item(t.u32(t.item(palette)[1]))
    costs=[]
    cfgs=[]
    for j in range(n):
        mat=t.u32(at+12*j+4)
        if not mat: return None
        name=t.u32(t.item(mat)[1])
        cfg=t.cstr(name) if name else ''
        cfgs.append(cfg)
        match=re.search(r'ai_cost\s*=\s*(\d+)',cfg)
        costs.append(int(match[1]) if match else 0)

    if not any(costs):return None
    cms=hkcms.Cms(t,buf,shape)
    runs=t.u32(cms.data_at+t.offset('hknpCompressedMeshShapeTree','primitiveDataRuns'))
    if not runs:return None
    _,off,num=t.item(runs)
    tags=[]
    for sec in cms.sections:
        first=t.u32(sec.at+84)
        count=buf[sec.at+90]
        labels=np.full(sec.num_prims,-1)
        if first+count>num: raise ValueError('run index')
        for k in range(first,first+count):
            value,i,length=struct.unpack_from('<HBB',buf,off+4*k)
            if value>=len(costs) or i+length>len(labels) or np.any(labels[i:i+length]>=0):
                raise ValueError('invalid palette run')
            labels[i:i+length]=value
        if (labels<0).any(): raise ValueError('incomplete runs')
        pr=cms.prims[sec.first_prim:sec.first_prim+sec.num_prims]
        tags.extend(np.repeat(labels,1+(pr[:,2]!=pr[:,3])))
    tri=cms.triangles()
    if len(tri)!=len(tags):raise ValueError('count mismatch')
    norms=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    area=np.maximum(norms[:,1],0)*.5
    return [(cfg,float(area[np.array(tags)==i].sum())) for i,cfg in enumerate(cfgs)]

result={}
from collections import defaultdict,Counter
stats=defaultdict(Counter)
for level in sorted({s.split('.')[0] for s in json.loads((p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_MATERIAL_CONTACTS.json').read_bytes())}):
    mac=bigmap.Marc.parse(game.read(level+'.MAC'))
    mb=bigmap.MapB(mac.get('map.mapb'))
    buf=bigmap.Marc.parse(game.read(level+'.MAD')).get('collision.hkt')
    t=Tag(buf)
    _,o,k=t.item(2)
    variants={t.cstr(t.u32(o+j*12)):t.u32(o+j*12+8) for j in range(k)}
    resources={mb.def_name(mb.def_index(i)).lower()[:-4] for i in range(mb.rec_n)
               if mb.def_type(mb.def_index(i))==3 and mb.pos(i)==(0,0,0)
               and struct.unpack_from('<3f',mb.record(i),16)==(0,0,0)}
    pairs=[]
    for body,shape in hkcms.bodies(t).items():
        if body.partition('.')[0].lower() not in resources or body not in variants:continue
        if t.item(shape)[0]!='hknpCompressedMeshShape':continue
        entry=palette_mesh(t,buf,shape,variants[body])
        if entry:pairs.append((body,entry))
    if not pairs:continue
    for body,entries in pairs:
        for cfg,a in entries:
            if not cfg or a<=0:continue
            val=re.search(r'ai_cost\s*=\s*(\d+)',cfg)
            name=re.search(r'"name"\s*:\s*"([^"]+)"',cfg)
            if name:
                key=name[1].casefold().removesuffix('_mtl_dx')
                stats[key][val[1] if val else 'absent']+=1
    print(level,len(stats),flush=True)
with Path(sys.argv[3]).open('x') as out:json.dump(dict(sorted(stats.items())),out,indent=2)









