"""Projected support of converted collision. Derived from validate_nav_role_heights."""
from functools import lru_cache
import numpy as np
from source_nav_groups import rotation, vertical
from source_nav_planes import outer_vertices
from collections import defaultdict
import struct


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

def height_reader(mac,buf,*,outer_planes=True):
    import bigmap,hktag,hkcms,map_legacy
    from source_model_nav_geometry import resource_key as key
    mb=bigmap.MapB(mac.get('map.mapb'))
    mo=mac.get('map.mapo')
    tag=hktag.Tag(buf)
    names=defaultdict(list)
    for n,i,f,m,pos,q in body_info(tag,buf):
        names[n.partition('.')[0].casefold()].append((i,f,n))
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
            if outer_planes and rad>0 and tag.u32(pos+28):
                typ,a,n=tag.item(tag.u32(pos+28))
                if typ=='hkVector4':
                    try:
                        outer=outer_vertices(np.frombuffer(buf,dtype='<4f',count=n,offset=a),pts,rad)
                    except ValueError:
                        raise
            return [(pts,rad,outer)]
        raise ValueError(kind)
    strings=dict(map_legacy.pool_strings(mo))
    def off(at):
        return struct.unpack_from('<i',mo,at)[0]
    def estimate(i,name):
        d=vertical(struct.unpack_from('<3f',mb.record(i),16))
        def group(stem,q,offset):
            direction=d @ q
            out=[]
            for idx,f,n in names.get(stem,()):
                values=[]
                for pts,r,outer in parts(idx):
                    base=(pts @ direction).max()+r
                    alt=base if outer is None else (outer @ direction).max()
                    values.append((base,alt))
                out.append((float(np.max(values,axis=0)[1]+d @ offset),f,n))
            return out
        if name.endswith('.mdx'):
            return [(v,f,n,0,0) for v,f,n in group(key(name),np.eye(3),np.zeros(3))]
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
                result.extend((v,f,n,mo[slot],off(slot+56)) for v,f,n in group(key(strings[slot+ref]),q,move))
        return result
    return estimate





