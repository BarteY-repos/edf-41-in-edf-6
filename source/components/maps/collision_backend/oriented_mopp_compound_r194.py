"""R194 research-only MOPP partition into native oriented CMS compound children.

The ordinary source-only build does not call this adapter unless it receives an
explicit SHA-authorized list of original face ordinals. No donor game geometry.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from compact_collision import CompoundChild, serialize_compound_shape, compound_bounds,union_aabb
from compressed_mesh import _f32_outward
from mesh_compound_serializer import serialize_source_mesh
from oriented_source_local_frame import local_frame_face
from shape_metadata import build_aabb_f100
from source_mesh import SourceMesh


@dataclass(frozen=True)
class OrientedCompoundBuild:
    shape_item: int
    f100: object
    child_count: int
    preserved_remainder_faces: int
    moved_original_faces: int


def serialize_oriented_mopp_compound(serializer, mesh: SourceMesh, *, identity: str,
                                    face_ordinals: tuple[int, ...],
                                    preserve_material_tags: bool,
                                    precision_shared_vertices: bool=False,
                                    full_precision_shared_vertices: bool=False,
                                    local_precision_islands: bool=False,
                                    allow_collinear_zero_area=False):
    """Make a source-index-exact remainder CMS plus one local CMS per thin face.

    The parent F100 is in original world coordinates. Child local F100 values
    must not be combined untranslated as if they were world-space properties.
    """
    if (not face_ordinals or tuple(sorted(set(face_ordinals))) != face_ordinals or
            not all(isinstance(i,int) and 0 <= i < len(mesh.triangles) for i in face_ordinals)):
        raise ValueError('oriented source face ordinals must be sorted, unique and in range')
    if len(face_ordinals) >= len(mesh.triangles):
        raise ValueError('oriented partition requires a non-empty source remainder')
    if len(mesh.triangle_materials) != len(mesh.triangles):
        raise ValueError('source face/material cardinality mismatch')
    selected=set(face_ordinals)
    remainder=replace(mesh,
        triangles=tuple(t for i,t in enumerate(mesh.triangles) if i not in selected),
        triangle_materials=tuple(m for i,m in enumerate(mesh.triangle_materials) if i not in selected))
    if len(remainder.triangles)+len(face_ordinals) != len(mesh.triangles):
        raise AssertionError('R194 source face partition changed cardinality')

    main=serialize_source_mesh(serializer,remainder,identity=identity,
        preserve_material_tags=preserve_material_tags,
        precision_shared_vertices=precision_shared_vertices,
        full_precision_shared_vertices=full_precision_shared_vertices,
        local_precision_islands=local_precision_islands,
        research_native_verified_aabb_trees=True)
    children=[CompoundChild(shape_item=main.shape_item,vertices=mesh.vertices)]
    shapes=[main.shape_item]
    for ordinal in face_ordinals:
        source=np.asarray([mesh.vertices[v][:3] for v in mesh.triangles[ordinal]],dtype=np.float64)
        result=local_frame_face(source,allow_collinear_zero_area=allow_collinear_zero_area)
        status=result['local_status']
        if not status['orientation'] or not status['geometry']:
            raise ValueError('R194 oriented source frame did not preserve source face')
        local_vertices=tuple(tuple(float(x) for x in row) for row in result['local_vertices'])
        local=SourceMesh(vertices=local_vertices, triangles=((0,1,2),),
                         triangle_materials=(mesh.triangle_materials[ordinal],),
                         radius=mesh.radius, source_kind=mesh.source_kind)
        built=serialize_source_mesh(serializer,local,identity=identity,
            preserve_material_tags=preserve_material_tags,
            strict_face_winding=True,research_native_verified_aabb_trees=True)
        children.append(CompoundChild(shape_item=built.shape_item,
            vertices=local_vertices,rotation=result['quat'],translation=result['origin']))
        shapes.append(built.shape_item)
    # Native key-space estimate follows the already-maintained mesh-compound
    # code; a child's compressed mesh header holds its own key-bit width.
    estimated=sum(1 << int.from_bytes(
        serializer.data[serializer.obj_off[sh]+4:serializer.obj_off[sh]+8],'little')
        for sh in shapes)
    pf=build_aabb_f100(mesh.aabb)
    # The source points and the *decoded* packed points are different by up
    # to the unchanged R140 0.25m fidelity ceiling. The ordinary compound
    # serializer derives BVH from uncompressed source vertices; its narrow
    # leaf boxes can miss quantized contact faces. Research-only: expand every
    # child box by that maximum plus 1mm and round its wire bounds outward.
    # Independent native readback must still check whether this is sufficient.
    _total,_radius,raw_boxes=compound_bounds(tuple(children))
    padded=[]
    for a in raw_boxes:
        padded.append(tuple(_f32_outward(a[i]-.251,True) for i in range(3))+
                      tuple(_f32_outward(a[i+3]+.251,False) for i in range(3)))
    total=padded[0]
    for box in padded[1:]:
        total=union_aabb(total,box)
    comp=serialize_compound_shape(serializer,tuple(children),identity=identity,
                                  mass_properties_raw=pf.raw,
                                  estimated_num_shape_keys=estimated,
                                  precomputed_child_aabbs=tuple(padded),precomputed_total=total)
    return OrientedCompoundBuild(comp.shape,pf,len(children),len(remainder.triangles),
                                 len(face_ordinals))
