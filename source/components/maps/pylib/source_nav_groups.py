"""EDF4.1 collision groups and directional support before any NAV profile filtering."""
from collections import defaultdict
from functools import lru_cache
import math
from pathlib import PureWindowsPath
import numpy as np
from source_model_nav_geometry import resource_key


def rotation(q):
    if q is None:
        return np.eye(3)
    x,y,z,w = q
    if not math.isclose(sum(v*v for v in q),1.,abs_tol=1e-4):
        raise ValueError('Non-unit part rotation')
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])


def vertical(degrees):
    x,y,z = map(math.radians,degrees)
    sx,sy,sz = map(math.sin,(x,y,z))
    cx,cy,cz = map(math.cos,(x,y,z))
    return np.array((sz*cy,sz*sy*sx+cz*cx,sz*sy*cx-cz*sx))


def support(shape, convex_projection=None):
    """Return a directional support function, retaining convex radii and all hull points."""
    from edf41_source_mad import _convex_child, _flatten_rotated_vertices
    from source_mesh import extract_storage_extended_mesh
    kind = shape['$class']
    radius = float(shape.get('radius',0.))
    if radius < 0 or not math.isfinite(radius):
        raise ValueError('Invalid shape radius')
    if kind == 'hkpMoppBvTreeShape':
        return support(shape['child']['childShape'],convex_projection)
    if kind == 'hkpListShape':
        children = [support(item['shape'],convex_projection) for item in shape['childInfo']]
        return lambda d: max(child(d) for child in children)
    if kind == 'hkpStorageExtendedMeshShape':
        mesh = extract_storage_extended_mesh(shape)
        vertices = np.asarray(mesh.vertices)[np.unique(mesh.triangles)]
        return lambda d: (vertices @ d).max()
    if kind == 'hkpSphereShape':
        return lambda d: radius
    if kind == 'hkpBoxShape':
        half = np.abs(shape['halfExtents'][:3])
        return lambda d: half @ np.abs(d) + radius
    if kind == 'hkpCylinderShape':
        ends = np.array([shape[k][:3] for k in ('vertexA','vertexB')])
        axis = ends[1]-ends[0]
        if np.linalg.norm(axis) == 0:
            raise ValueError('Zero cylinder axis')
        axis /= np.linalg.norm(axis)
        r = float(shape['cylRadius'])
        return lambda d: (ends @ d).max() + r*np.linalg.norm(np.cross(axis,d)) + radius
    if kind == 'hkpConvexVerticesShape':
        count = int(shape['numVertices'])
        points = np.asarray(_flatten_rotated_vertices(shape,count))
        if points.shape != (count,3) or not count:
            raise ValueError('Convex vertex array incomplete')
        if convex_projection is not None and radius:
            return convex_projection(shape,points,radius)
        return lambda d: (points @ d).max() + radius
    if kind in ('hkpConvexTranslateShape','hkpConvexTransformShape'):
        child = support(_convex_child(shape),convex_projection)
        tr = shape.get('transform',shape)
        if not np.allclose(tr.get('scale',(1,1,1))[:3],1,rtol=0,atol=1e-6):
            raise ValueError('Scaled compact shape')
        matrix = rotation(tr.get('rotation'))
        offset = np.asarray(tr['translation'][:3])
        return lambda d: child(d @ matrix) + offset @ d
    raise ValueError('Unsupported ' + kind)


class SourceGroups:
    def __init__(self,reader,bodies,*,convex_projection=None):
        self.by_name = defaultdict(list)
        for body in bodies:
            self.by_name[body.name.partition('.')[0].casefold()].append(body)

        @lru_cache(None)
        def shape_fn(index):
            from edf41_source_mad import resolved_object
            return support(resolved_object(reader,index),convex_projection)

        @lru_cache(None)
        def project(index,d):
            value = float(shape_fn(index)(np.asarray(d)))
            if not math.isfinite(value):
                raise ValueError('Nonfinite support')
            return value
        self.project = project

    def requests(self,placement):
        # 114380 and 127E60: shapes are read from +8 at stride 0x100.
        # Neither the source template translation nor its orientation is added.
        if placement.model_hkt_request and placement.category != 10:
            yield 'model',None,placement.model_hkt_request
        elif placement.animated_hkt_request and placement.category != 10:
            yield 'animated',None,placement.animated_hkt_request
        elif placement.asset.casefold().endswith('.mosb'):
            for stage,parts in (('near',placement.near_parts),('far',placement.far_parts)):
                for part in parts:
                    if not part.model:
                        continue
                    resource = dict(part.resources).get(4)
                    if resource is None:
                        resource = str(PureWindowsPath(part.model).with_suffix('.hkt'))
                    yield stage,part,resource

    def resolve(self,placement):
        axis = vertical(placement.rotation_degrees)
        for stage,part,resource in self.requests(placement):
            matches = self.by_name.get(resource_key(resource),())
            if part is not None and part.offset is None:
                raise ValueError('MAPO collision part missing position')
            direction = tuple(axis @ rotation(part.quaternion)) if part else tuple(axis)
            offset = float(axis @ part.offset) if part else 0.
            values = [(b.body_id,b.shape_id,self.project(b.shape_id,direction)+offset) for b in matches]
            yield stage,part,resource,values

