"""Compare stock face costs to distance from NavigationMap segments without exporting positions."""
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
import struct,sys,json
p=Path(sys.argv[1])
sys.path[:0]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
from build_raw_edf41_missions import ArchiveSet
from hktag import Tag
import rmpa_legacy,bigmap
game=ArchiveSet(Path(sys.argv[2]))
result={}
for file in sorted(game.entries):
    if not file.endswith('.NAVMESH_H.NVMD'):continue
    level=file.split('.')[0]
    mac=bigmap.Marc.parse(game.read(level+'.MAC'))
    sections=rmpa_legacy.decode6(mac.get('map.rmpa'))[0]['routes']['list']
    segments=[]
    for sec in sections:
        pts=[np.array(struct.unpack('>3f',b''.join(x['pos'][:3])))[[0,2]] for x in sec['wps']]
        for route in sec['routes']:
            if route['name'].casefold()!='navigationmap':continue
            ids=set(route['idx'])
            for i in ids:
                for j in sec['wps'][i]['links']:
                    if j not in ids or i==j: continue
                    a,b=pts[i],pts[j]
                    segments.append(np.linspace(a,b,1+int(np.ceil(np.linalg.norm(b-a)*4))))
    tree=cKDTree(np.concatenate(segments)) if segments else None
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
            centres=np.add.reduceat(v[e[:,0]][:,[0,2]].astype(float),starts,axis=0)/lens[:,None]
            blocks.append(np.column_stack((c[fd],centres)))
        faces=np.concatenate(blocks)
        dist=tree.query(faces[:,3:])[0] if tree else None
        report={'directed_segments':len(segments)}
        for k in sorted(set(faces[:,2])):
            mask=faces[:,2]==k
            report[str(int(k))]=dict(count=int(mask.sum()),distance_xz_p0_10_50_90_100=np.percentile(dist[mask],[0,10,50,90,100]).round(3).tolist() if tree else None)
        result[name]=report
        print(name,report,flush=True)
with Path(sys.argv[3]).open('x') as out:json.dump(result,out,indent=2)
