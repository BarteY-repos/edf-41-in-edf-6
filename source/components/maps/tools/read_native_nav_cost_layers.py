"""Read native cost class distributions against polygon Y and layers, without reserialization."""
from pathlib import Path
import numpy as np
import struct,sys,json
p=Path(sys.argv[1])
sys.path[:0]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
from build_raw_edf41_missions import ArchiveSet
from hktag import Tag
game=ArchiveSet(Path(sys.argv[2]))
result={}
for file in sorted(game.entries):
    if not file.endswith('.NVMD'):continue
    raw=game.read(file)
    u=struct.unpack_from('<11I',raw)
    c=np.frombuffer(raw,'<3H',u[7],u[8])
    states=np.frombuffer(raw,'<2I',u[5],u[6])[:,0]
    data=game.read(file[:-4]+'HKT')
    tag=Tag(data)
    blocks=[]
    for i in range(1,len(tag.items)):
        kind,at,count=tag.item(i)
        if kind!='hkaiNavMesh':continue
        def arr(pos,tp):
            _,a,n=tag.item(tag.u32(at+pos))
            return np.frombuffer(data,tp,n,a)
        f,e,v,fd=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f'),arr(16,'<I')
        pt=v[e[:,0],:3]
        starts=f[:,0].astype(int)+65536*f[:,1].astype(int)
        y=pt[:,1]
        lo,hi=np.minimum.reduceat(y,starts),np.maximum.reduceat(y,starts)
        blocks.append(np.column_stack((c[fd],lo,hi)))
    faces=np.concatenate(blocks)
    report={}
    roles=states[faces[:,:2].astype(int)]
    pairs,counts=np.unique(roles,axis=0,return_counts=True)
    report['state_pairs']={f'{a},{b}':int(n) for (a,b),n in zip(pairs,counts)}
    for k in sorted(set(faces[:,2])):
        rows=faces[faces[:,2]==k]
        y=rows[:,3:].mean(1)
        report[int(k)]=dict(count=len(y),y=np.percentile(y,[0,10,50,90,100]).round(3).tolist(),
            flat=int((np.ptp(rows[:,3:],axis=1)<0.01).sum()),support=int((rows[:,0]>0).sum()),obstruction=int((rows[:,1]>0).sum()))
    result[file]=report
    print(file,report['state_pairs'],flush=True)
with Path(sys.argv[3]).open('x') as out:json.dump(result,out,indent=2)
