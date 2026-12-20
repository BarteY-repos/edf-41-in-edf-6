"""Contrast role frequencies for building families without transferring any stock faces."""
import sys,json,struct
from pathlib import Path
import numpy as np
from hktag import Tag
from build_raw_edf41_missions import ArchiveSet
import bigmap
game=ArchiveSet(Path(sys.argv[1]))
out={}
for level in ['MAP/NW_KOUSOUBLD601','MAP/NW_DANTI01','MAP/NW_JYOUSUICITY']:
    mb=bigmap.MapB(bigmap.Marc.parse(game.read(level+'.MAC')).get('map.mapb'))
    names=[mb.def_name(mb.def_index(i)).casefold() for i in range(mb.rec_n)]
    families=sorted({s for s in names if '_map_bd' in s})
    print(level,len(families),families[:6])
    for suffix in ['.NAVMESH_H','.NAVMESH']:
        raw=game.read(level+suffix+'.NVMD')
        u=struct.unpack_from('<11I',raw)
        a=np.frombuffer(raw,'<H',u[2],u[4])
        c=np.frombuffer(raw,'<3H',u[7],u[8])
        states=np.frombuffer(raw,'<2I',u[5],u[6])[:,0]
        data=game.read(level+suffix+'.HKT')
        tag=Tag(data)
        areas=np.zeros((len(states),2))
        for i in range(1,len(tag.items)):
            kind,at,count=tag.item(i)
            if kind!='hkaiNavMesh':continue
            def arr(pos,tp):
                _,start,n=tag.item(tag.u32(at+pos))
                return np.frombuffer(data,tp,n,start)
            f,e,v,fd=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f'),arr(16,'<I')
            p,q=v[e[:,0],:3].astype(float),v[e[:,1],:3].astype(float)
            starts=f[:,0].astype(int)+65536*f[:,1].astype(int)
            area=abs(np.add.reduceat(p[:,0]*q[:,2]-q[:,0]*p[:,2],starts))*.5
            for j in range(2):np.add.at(areas[:,j],c[fd,j],area)
        result={}
        for name in families:
            slots=[a[i] for i,s in enumerate(names) if s==name and i<len(a) and a[i]!=65535]
            if not slots:continue
            t=areas[slots]
            result[name]=dict(n=len(slots),support=int((t[:,0]>0).sum()),obstruction=int((t[:,1]>0).sum()),mean_m2=t.mean(0).round(2).tolist(),states=np.unique(states[slots]).tolist())
        out[level+suffix]=result
        print(suffix,sum(v['n'] for v in result.values()),sum(v['support'] for v in result.values()),sum(v['obstruction'] for v in result.values()),list(result.items())[:2])
with Path(sys.argv[2]).open('x') as stream:json.dump(out,stream,indent=2)



