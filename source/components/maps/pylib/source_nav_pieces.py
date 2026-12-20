"""Source collision pieces in registered poses for NAV contact diagnostics."""
from functools import lru_cache
import math
import numpy as np
from source_nav_groups import rotation,vertical
from source_model_nav_geometry import resource_key


def placement_rotation(obj):
    rx,ry,rz=map(math.radians,obj.rotation_degrees)
    sx,sy,sz=map(math.sin,(rx,ry,rz))
    cx,cy,cz=map(math.cos,(rx,ry,rz))
    return np.array([[cy*cz, sx*sy*cz-cx*sz, cx*sy*cz+sx*sz],
                     vertical(obj.rotation_degrees),[-sy,sx*cy,cx*cy]])


def pieces(shape,outer=False):
    """Emit triangle surfaces or convex solid point clouds. No silent fallback."""
    from edf41_source_mad import _convex_child,_flatten_rotated_vertices
    from source_mesh import extract_storage_extended_mesh
    from source_nav_planes import outer_vertices
    from scipy.spatial import ConvexHull
    kind=shape['$class']
    r=float(shape.get('radius',0.)) if outer else 0.
    if outer not in (True,False,'stored','registered'):
        raise ValueError('Unknown hull mode')
    if kind=='hkpMoppBvTreeShape':
        yield from pieces(shape['child']['childShape'],outer)
    elif kind=='hkpListShape':
        for item in shape['childInfo']:
            yield from pieces(item['shape'],outer)
    elif kind in ('hkpConvexTranslateShape','hkpConvexTransformShape'):
        tr=shape.get('transform',shape)
        if not np.allclose(tr.get('scale',(1,1,1))[:3],1,rtol=0,atol=1e-6):
            raise ValueError('Scaled compact shape')
        matrix=rotation(tr.get('rotation'))
        offset=np.asarray(tr['translation'][:3])
        for solid,pts in pieces(_convex_child(shape),outer):
            yield solid,pts@matrix.T+offset
    elif kind=='hkpStorageExtendedMeshShape':
        mesh=extract_storage_extended_mesh(shape)
        yield False,np.asarray(mesh.vertices)[np.asarray(mesh.triangles)]
    elif kind=='hkpBoxShape':
        half=np.abs(shape['halfExtents'][:3])+r
        if outer=='registered' and np.count_nonzero(half==0)==1:
            # Thin source sheet. Keep both sides at exactly the same position.
            u,v=np.eye(3)[half>0]*half
            quad=np.array([-u-v,u-v,u+v,-u+v])
            yield False,quad[[[0,1,2],[0,2,3],[2,1,0],[3,2,0]]]
            return
        if min(half)<=0:raise ValueError('Flat box')
        yield True,(np.indices((2,2,2)).reshape(3,-1).T*2.-1)*half
    elif kind=='hkpConvexVerticesShape':
        points=np.asarray(_flatten_rotated_vertices(shape,int(shape['numVertices'])))
        if outer in ('stored','registered'):
            planes=np.asarray(shape['planeEquations'],dtype=float)
            gaps=-np.max(points@planes[:,:3].T+planes[:,3],axis=0)
            # Clipped corners can have redundant bevels farther from the core.
            if outer=='registered' and (not len(gaps) or abs(gaps.min()-r)>1e-4
                    or np.max(planes[:,:3]@points.mean(0)+planes[:,3])>=-1e-9):
                if r:points=outer_vertices(ConvexHull(points).equations,points,r)
            else:
                if outer=='stored' and np.max(abs(gaps-r))>1e-4:
                    raise ValueError('Stored planes not at convex radius')
                points=outer_vertices(planes,points,0.)
        elif r:
            points=outer_vertices(ConvexHull(points).equations,points,r)
        yield True,points
    elif kind=='hkpSphereShape' and outer=='registered':
        if not math.isfinite(r) or r<=0:raise ValueError('Invalid sphere')
        # Circumscribed angular lattice. Limit radial excess to 1 mm.
        n=max(8,math.ceil(math.pi/math.acos(r/(r+.001))))
        theta,phi=np.meshgrid(np.arange(n*2)*math.pi/n,np.arange(1,n)*math.pi/n)
        points=np.stack((np.sin(phi)*np.cos(theta),np.cos(phi),np.sin(phi)*np.sin(theta)),axis=-1)
        unit=np.vstack((points.reshape(-1,3),[0,1,0],[0,-1,0]))
        scale=r/np.min(-ConvexHull(unit).equations[:,3])
        if scale>r+.001:raise ValueError('Sphere tolerance exceeded')
        yield True,unit*scale
    elif kind=='hkpCylinderShape':
        a,b=[np.array(shape[k][:3]) for k in ('vertexA','vertexB')]
        axis=b-a
        if np.linalg.norm(axis)==0:raise ValueError('Zero cylinder axis')
        axis/=np.linalg.norm(axis)
        u=np.cross(axis,np.eye(3)[np.argmin(np.abs(axis))])
        u/=np.linalg.norm(u)
        v=np.cross(axis,u)
        theta=np.arange(32)*math.tau/32
        radius=(float(shape['cylRadius'])+r)/(math.cos(math.pi/32) if outer else 1.)
        ring=radius*(np.cos(theta[:,None])*u+np.sin(theta[:,None])*v)
        yield True,np.concatenate([a-r*axis+ring,b+r*axis+ring])
    else:
        raise ValueError('Unsupported contact geometry '+kind)


def registered_pieces(reader,groups,outer=False):
    from edf41_source_mad import resolved_object
    @lru_cache(None)
    def local(index):
        return list(pieces(resolved_object(reader,index),outer))

    def resolve(obj):
        matrix=placement_rotation(obj)
        for stage,part,resource in groups.requests(obj):
            if stage=='far':continue
            pose=matrix@rotation(part.quaternion) if part else matrix
            origin=matrix@part.offset+obj.position if part else np.asarray(obj.position)
            for body in groups.by_name.get(resource_key(resource),()):
                for solid,pts in local(body.shape_id):
                    yield body.body_id,solid,pts@pose.T+origin
    return resolve



