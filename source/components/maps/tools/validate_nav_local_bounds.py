"""Check source group support vs actual B parameters independently of the 4.1 planner."""
from functools import lru_cache
import numpy as np
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pylib'))
from source_nav_groups import rotation, vertical
from source_nav_planes import outer_vertices
from collections import defaultdict
from collections import Counter
import json
from pathlib import Path
import struct
import sys
from source_nav_state import state_pair


def run(p,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap, map_legacy, sgo, hkcms, hktag
    from source_model_nav_geometry import resource_key as key
    game=ArchiveSet(edf6)
    result, totals = {}, Counter()
    for file in sorted(game.entries):
        if not file.endswith('.NAVMESH_H.NVMD'):
            continue
        level=file.split('.')[0]
        mac=bigmap.Marc.parse(game.read(level+'.MAC'))
        mb=bigmap.MapB(mac.get('map.mapb'))
        mo=mac.get('map.mapo')
        buf=bigmap.Marc.parse(game.read(level+'.MAD')).get('collision.hkt')
        tag=hktag.Tag(buf)
        names=defaultdict(list)
        for n,i in hkcms.bodies(tag).items():
            names[n.partition('.')[0].casefold()].append(i)
        corners=np.indices((2,2,2)).reshape(3,-1).T
        def leaf(pts,rad,outer):
            cloud=pts if outer is None else outer
            margin=rad if outer is None else 0
            bounds=cloud.min(0)-margin+corners*(np.ptp(cloud,axis=0)+2*margin)
            return pts,rad,outer,bounds
        @lru_cache(None)
        def parts(i):
            kind,pos,_=tag.item(i)
            if kind=='hknpCompressedMeshShape':
                return [leaf(hkcms.Cms(tag,buf,i).triangles().reshape(-1,3),0.,None)]
            if kind=='hknpCompoundShape':
                _,o,c=tag.item(tag.u32(pos+28))
                r=[]
                for k in range(c):
                    loc=o+64*k
                    child=tag.u32(loc+48)
                    if not child: continue
                    q=rotation(struct.unpack_from('<4f',buf,loc))
                    shift=np.array(struct.unpack_from('<3f',buf,loc+16))
                    sc=np.array(struct.unpack_from('<3f',buf,loc+32))
                    for pts,radius,outer,bounds in parts(child):
                        if radius and max(abs(sc-1))>1e-5:raise ValueError('scaled radius')
                        r.append(((pts*sc)@q.T+shift,radius,None if outer is None else (outer*sc)@q.T+shift,(bounds*sc)@q.T+shift))
                return r
            if kind in ('hknpBoxShape','hknpConvexShape','hknpConvexPolytopeShape','hknpCylinderShape','hknpSphereShape','hknpCapsuleShape'):
                _,o,c=tag.item(tag.u32(pos+24))
                pts=np.frombuffer(buf,dtype='<f4',count=3*c,offset=o).reshape(-1,3)
                rad=struct.unpack_from('<f',buf,pos+8)[0]
                outer=None
                if rad>0 and tag.u32(pos+28):
                    typ,a,n=tag.item(tag.u32(pos+28))
                    if typ=='hkVector4':
                        try:
                            outer=outer_vertices(np.frombuffer(buf,dtype='<4f',count=n,offset=a),pts,rad)
                        except ValueError:
                            pass
                return [leaf(pts,rad,outer)]
            raise ValueError(kind)
        strings=dict(map_legacy.pool_strings(mo))
        def off(at):
            return struct.unpack_from('<i',mo,at)[0]
        def estimate(i,name):
            d=vertical(struct.unpack_from('<3f',mb.record(i),16))
            def group(stem,q,offset):
                direction=d @ q
                out=[]
                for idx in names.get(stem,()):
                    values=[]
                    for pts,r,outer,bounds in parts(idx):
                        base=(pts @ direction).max()+r
                        alt=base if outer is None else (outer @ direction).max()
                        values.append((base,alt,(bounds @ direction).max(),bounds.min(0),bounds.max(0)))
                    lo=np.min([v[3] for v in values],axis=0)
                    hi=np.max([v[4] for v in values],axis=0)
                    body=np.maximum(lo*direction,hi*direction).sum()
                    top=np.max([v[:3] for v in values],axis=0)
                    out.append(np.array([*top,body])+d @ offset)
                return out
            if name.endswith('.mdx'):
                return group(key(name),np.eye(3),np.zeros(3))
            if not name.endswith('.mosb'):
                return []
            entry=off(8)+i*28
            result=[]
            for j in range(off(entry+8)):
                loc=entry+off(entry+4)+j*4
                slot=loc+off(loc)
                ref=off(slot+4) or off(slot+32)
                if ref:
                    q=rotation(struct.unpack_from('<4f',mo,slot+off(slot+8))) if off(slot+8) else np.eye(3)
                    move=struct.unpack_from('<3f',mo,slot+off(slot+12)) if off(slot+12) else np.zeros(3)
                    result.extend(group(key(strings[slot+ref]),q,move))
            return result
        defs={}
        for i in range(mb.def_n):
            at=mb.def_off+i*bigmap.DEF
            ptr=struct.unpack_from('<i',mb.raw,at+4)[0]
            st=at+4+ptr
            d=sgo.load(data=mb.raw[st:map_legacy.sgo_extent(mb.raw,st)]) if ptr else {}
            defs[i]=mb.def_name(i).lower(),mb.def_type(i),d.get('FenceType',-1)
        features=[defs[mb.def_index(i)] for i in range(mb.rec_n)]
        prediction=[]
        for i,(name,cat,fence) in enumerate(features):
            try:
                prediction.append(estimate(i,name) if name.endswith(".mosb") and state_pair(cat,fence,True)[0] else [])
            except (ValueError,KeyError,IndexError) as err:
                prediction.append([])
        for col,profile in enumerate(('NAVMESH_H','NAVMESH')):
            raw=game.read(level+'.'+profile+'.NVMD')
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            b=[struct.unpack_from('<If',raw,u[6]+8*i) for i in range(u[5])]
            counts, failures = Counter(), {}
            for i,pair in enumerate(prediction):
                state=0 if i>=len(a) or a[i]==65535 else b[a[i]][0]
                if not state or not features[i][0].endswith('.mosb'): continue
                height=b[a[i]][1]
                kind=features[i][0].split('.')[-1]+('_multi' if len(pair)>1 else '_one')
                if not pair:
                    counts['unsupported']+=1
                    continue
                tops=np.max(pair,axis=0)
                for k,rule in [(2,'leaf'),(3,'body')]:
                    old,new=np.abs(tops[[1,k]]-height)<=0.001
                    label=('kept' if old else 'fixed') if new else ('regressed' if old else 'missed')
                    counts[profile+'_'+rule+'_'+label]+=1
                if abs(tops[1]-height)>.001:
                    failures.setdefault(features[i][0], [height,tops.tolist(),struct.unpack_from('<3f',mb.record(i),16)])
            result[level+'.'+profile]={'counts':dict(counts),'examples':failures}
            totals.update(counts)
        print(level,flush=True)
    return {'scope':'MOSB_LOCAL_BOUNDS_1MM','totals':dict(totals),'profiles':result}

if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['totals'])
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2)

