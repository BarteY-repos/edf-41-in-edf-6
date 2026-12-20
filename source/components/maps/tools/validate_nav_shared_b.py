from pathlib import Path
import struct,json,sys
def run(p,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap
    game=ArchiveSet(edf6)
    result=[]
    count=0
    grouped=[]
    for file in sorted(game.entries):
        if not file.endswith('.NAVMESH_H.NVMD'):continue
        level=file.split('.')[0]
        mac=bigmap.Marc.parse(game.read(level+'.MAC'))
        mb=bigmap.MapB(mac.get('map.mapb'))
        def read(name):
            raw=game.read(name)
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            return {i:(v,*struct.unpack_from('<If',raw,u[6]+8*v)) for i,v in enumerate(a) if 0<v<u[5]}
        h,b=read(file),read(level+'.NAVMESH.NVMD')
        for profile,table in [('HUMAN',h),('BIG',b)]:
            for mode in ('rotation','vertical'):
                groups={}
                for i,(_,state,y) in table.items():
                    k=mb.def_index(i)
                    name=mb.def_name(k).lower()
                    if not name.endswith('.mdx'):continue
                    rx,ry,rz=struct.unpack_from('<3f',mb.record(i),16)
                    angles=(rx,ry,rz) if mode=='rotation' else (rx,0. if rz==0 else ry,rz)
                    groups.setdefault((k,state,angles),[]).append((i,y))
                for (k,state,angles),values in groups.items():
                    ys=[v for i,v in values]
                    if max(ys)-min(ys)>.002:
                        grouped.append([level,profile,mode,k,mb.def_name(k),angles,len(ys),min(ys),max(ys)])
        for i in sorted(h.keys()&b.keys()):
            count+=1
            if h[i][1:]!=b[i][1:]:
                result.append([level,i,mb.def_name(mb.def_index(i)),h[i],b[i],h[i][2]-b[i][2]])
    return dict(within_definition=grouped,shared=count,unequal=len(result),over_mm=sum(abs(row[-1])>.001 for row in result),cases=result)
if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['shared'],data['unequal'],data['over_mm'])
    print(len(data['within_definition']),data['within_definition'][:5])
    with Path(sys.argv[3]).open('x') as out:json.dump(data,out,indent=2,allow_nan=False)

