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
    for j in range(n):
        mat=t.u32(at+12*j+4)
        if not mat: return None
        name=t.u32(t.item(mat)[1])
        cfg=t.cstr(name) if name else ''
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
            labels[i:i+length]=costs[value]
        if (labels<0).any(): raise ValueError('incomplete runs')
        pr=cms.prims[sec.first_prim:sec.first_prim+sec.num_prims]
        tags.extend(np.repeat(labels,1+(pr[:,2]!=pr[:,3])))
    tri=cms.triangles()
    if len(tri)!=len(tags):raise ValueError('count mismatch')
    return tri,np.array(tags)

result={}
for level in sys.argv[4:]:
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
        if entry:pairs.append(entry)
    if not pairs:continue
    tris,costs=[np.concatenate(x) for x in zip(*pairs)]
    for suffix in ('.NAVMESH_H','.NAVMESH'):
        name=level+suffix
        raw=game.read(name+'.NVMD')
        u=struct.unpack_from('<11I',raw)
        c=np.frombuffer(raw,'<3H',u[7],u[8])
        data=game.read(name+'.HKT')
        tag=Tag(data)
        blocks=[]
        for i in range(1,len(tag.items)):
            kind,at,count=tag.item(i)
            if kind!='hkaiNavMesh':continue
            def arr(pos,tp):
                _,a,n=tag.item(tag.u32(at+pos))
                return np.frombuffer(data,tp,n,a)
            f,e,v,fd=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f'),arr(16,'<I')
            starts=f[:,0].astype(int)+65536*f[:,1].astype(int)
            lens=np.diff(np.append(starts,len(e)))
            centres=np.add.reduceat(v[e[:,0],:3].astype(float),starts,axis=0)/lens[:,None]
            blocks.append(np.column_stack((c[fd],centres)))
        faces=np.concatenate(blocks)
        report={'triangles':len(tris),'faces':len(faces)}
        for tol in (0.05,0.2,0.5):
            labels=np.zeros(len(faces),np.int32)
            for fi,ti,dy in vertical_hits(faces[:,3:],tris,tol):
                np.bitwise_or.at(labels,fi,1<<costs[ti])
            table=np.zeros((8,3),dtype=int)
            np.add.at(table,(labels,faces[:,2].astype(int)),1)
            report[str(tol)]=table.tolist()
        result[name]=report
        print(name,report['0.2'],flush=True)
with Path(sys.argv[3]).open('x') as out:json.dump(result,out,indent=2)
