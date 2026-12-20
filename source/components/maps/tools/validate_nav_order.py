"""Compare source body and part selection hypotheses to reference heights (offline only)."""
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
        @lru_cache(None)
        def parts(i):
            kind,pos,_=tag.item(i)
            if kind=='hknpCompressedMeshShape':
                return [(hkcms.Cms(tag,buf,i).triangles().reshape(-1,3),0.,None)]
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
                    for pts,radius,outer in parts(child):
                        if radius and max(abs(sc-1))>1e-5:raise ValueError('scaled radius')
                        r.append(((pts*sc)@q.T+shift,radius,None if outer is None else (outer*sc)@q.T+shift))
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
                return [(pts,rad,outer)]
            raise ValueError(kind)
        @lru_cache(None)
        def size(idx):
            boxes=[]
            for pts,rad,outer in parts(idx):
                lo,hi=(pts.min(0)-rad,pts.max(0)+rad) if outer is None else (outer.min(0),outer.max(0))
                boxes.append((lo,hi))
            extent=np.max([v for _,v in boxes],axis=0)-np.min([v for v,_ in boxes],axis=0)
            return np.prod(extent),np.linalg.norm(extent),extent[1]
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
                    for pts,r,outer in parts(idx):
                        base=(pts @ direction).max()+r
                        alt=base if outer is None else (outer @ direction).max()
                        values.append((base,alt))
                    out.append(np.max(values,axis=0)+d @ offset)
                if not out: return []
                metrics=np.asarray([size(idx) for idx in names[stem]])
                best=[out[k][1] for k in metrics.argmax(0)]
                return [np.array([max(x[1] for x in out),out[0][1],out[-1][1],min(x[1] for x in out),len(out),*best])]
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
                prediction.append(estimate(i,name) if state_pair(cat,fence,True)[0] else [])
            except (ValueError,KeyError,IndexError) as err:
                prediction.append([])
        for col,profile in enumerate(('NAVMESH_H','NAVMESH')):
            raw=game.read(level+'.'+profile+'.NVMD')
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            b=[struct.unpack_from('<If',raw,u[6]+8*i) for i in range(u[5])]
            counts, failures = Counter(), Counter()
            for i,pair in enumerate(prediction):
                state=0 if i>=len(a) or a[i]==65535 else b[a[i]][0]
                if not state: continue
                height=b[a[i]][1]
                kind=features[i][0].split('.')[-1]+('_multi' if len(pair)>1 else '_one')
                if not pair:
                    counts['unsupported']+=1
                    continue
                if sum(x[4] for x in pair)<2: continue
                category=profile+'_'+features[i][0].split('.')[-1]+'_'+('many_groups' if len(pair)>1 else 'single_group')
                tops=np.max(pair,axis=0)
                baseline=abs(tops[0]-height)<=0.001
                for rule,estimate_y in zip(('first_body','last_body','lowest_body','first_part','last_part','largest_volume','largest_diagonal','tallest_local'),[*tops[1:4],pair[0][0],pair[-1][0],*tops[5:]]):
                    ok=abs(estimate_y-height)<=0.001
                    label=('kept' if baseline else 'fixed') if ok else ('regressed' if baseline else 'missed')
                    counts[category+'_'+rule+'_'+label]+=1
            result[level+'.'+profile]=dict(counts)
            totals.update(counts)
        print(level,flush=True)
    return {'scope':'MULTIPLE_BODIES_PER_GROUP_OR_PART_PAIRED_1MM','totals':dict(totals),'profiles':result}

if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['totals'])
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2)

