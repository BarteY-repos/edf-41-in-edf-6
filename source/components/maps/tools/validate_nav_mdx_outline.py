"""Test whether a field1 footprint identifies the body that supplies B.float."""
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


def body_info(tag,buf):
    B='hknpPhysicsSystemData::bodyCinfoWithAttachment'
    scene=tag.root_variant('hknpPhysicsSceneData')
    _,sat,ns=tag.item(tag.u32(scene+tag.offset('hknpPhysicsSceneData','systemDatas')))
    offsets=[tag.offset(B,k) for k in ('name','shape','collisionFilterInfo','materialId','position','orientation')]
    for k in range(ns):
        _,sys_at,_=tag.item(tag.u32(sat+4*k))
        bi=tag.u32(sys_at+tag.offset('hknpPhysicsSystemData','bodyCinfos'))
        if not bi: continue
        _,bat,nb=tag.item(bi)
        for j in range(nb):
            n,shape,f,m,pos,q=[bat+j*tag.size(B)+o for o in offsets]
            yield (tag.cstr(tag.u32(n)),tag.u32(shape),tag.u32(f),tag.u32(m)&65535,
                   struct.unpack_from('<3f',buf,pos),struct.unpack_from('<4f',buf,q))

def run(p,edf6,suite):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap, map_legacy, sgo, hkcms, hktag
    from source_model_nav_geometry import resource_key as key
    sys.path.append(str(suite))
    from native_object_nav import matrix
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
        for n,i,f,m,pos,q in body_info(tag,buf):
            names[n.partition('.')[0].casefold()].append((i,f,n))
        @lru_cache(None)
        def parts(i):
            kind,pos,_=tag.item(i)
            if kind=='hknpCompressedMeshShape':
                cms=hkcms.Cms(tag,buf,i)
                try:pts=cms.triangles().reshape(-1,3)
                except IndexError:
                    from source_nav_cloud import projection_cloud
                    pts,padding=projection_cloud(cms)
                    if not padding:raise
                    print(level,'padding',padding,flush=True)
                return [(pts,0.,None)]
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
        for profile in ('NAVMESH_H','NAVMESH'):
            raw=game.read(level+'.'+profile+'.NVMD')
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            nav=game.read(level+'.'+profile+'.HKT')
            mesh=hktag.Tag(nav)
            c=np.frombuffer(raw,'<3H',u[7],u[8])
            under=defaultdict(list)
            for k in range(1,len(mesh.items)):
                kind,at,count=mesh.item(k)
                if kind!='hkaiNavMesh':continue
                def arr(pos,tp):
                    _,o,num=mesh.item(mesh.u32(at+pos))
                    return np.frombuffer(nav,tp,num,o)
                f,e,v=arr(0,'<8H'),arr(4,'<5I'),arr(8,'<4f')
                owners=c[arr(16,'<I'),1]
                for j in np.flatnonzero((owners>0)&(owners<65535)):
                    start=int(f[j,0])+65536*int(f[j,1])
                    under[owners[j]].append(v[e[start:start+int(f[j,4]),0],:3])
            stats=Counter()
            cases={}
            for i,b in enumerate(a):
                if b not in under:continue
                name=mb.def_name(mb.def_index(i)).lower()
                if not name.endswith('.mdx'):continue
                items=names.get(key(name),())
                if not items:continue
                pos=np.array(struct.unpack_from('<3f',mb.record(i),4))
                mat=matrix(struct.unpack_from('<3f',mb.record(i),16))
                if mat[1,1]<.99999: continue
                vertices=(np.vstack(under[b])-pos) @ mat
                def box(v):
                    return np.r_[v[:,[0,2]].min(0),v[:,[0,2]].max(0)]
                goal=box(vertices)
                state,y=struct.unpack_from('<If',raw,u[6]+8*b)
                data=[]
                for idx,filt,n in items:
                    try:pieces=parts(idx)
                    except (IndexError,ValueError,KeyError):
                        stats['unreadable']+=1
                        data=[]
                        break
                    bounds=[]
                    highs=[]
                    for pts,r,outer in pieces:
                        bounds.append(box(outer) if outer is not None else box(pts)+np.array([-r,-r,r,r]))
                        highs.append(float((outer@mat[1]).max() if outer is not None else (pts@mat[1]).max()+r))
                    if not highs:continue
                    bb=np.r_[np.min(bounds,0)[:2],np.max(bounds,0)[2:]]
                    data.append([n,filt,max(highs),float(np.abs(goal-bb).max())])
                if not data:continue
                if 'rackd1.' in name:cases[name]=[i,y,data]
                label='multi' if len(data)>1 else 'single'
                best=min(x[3] for x in data)
                top=max(x[2] for x in data)
                status='off' if abs(top-y)>.001 else 'ok'
                matches=[x for x in data if x[3]<=.03]
                kind='absent' if not matches else 'unique' if len(matches)==1 else 'ambiguous'
                stats[label+'_'+status+'_'+kind]+=1
                if status=='off' and matches:
                    if abs(max(x[2] for x in matches)-y)<=.001:stats['recovered']+=1
                if status=='ok' and matches and abs(max(x[2] for x in matches)-y)>.001:stats['regressed']+=1
                if status=='off' and name not in cases:cases[name]=[i,y,data]
            result[level+'.'+profile]=dict(stats=dict(stats),off_examples=cases)
            totals.update(stats)
        print(level,dict(totals),flush=True)
    return dict(scope='EDF6_MDX_upright_field1_local_XZ_bounds_3cm',totals=dict(totals),profiles=result)

if __name__=='__main__':
    data=run(*(Path(x) for x in sys.argv[1:4]))
    with Path(sys.argv[4]).open('x') as out:json.dump(data,out,indent=2,allow_nan=False)

