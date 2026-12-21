#!/usr/bin/env python3
"""Research-grade EDF4.1 Havok-2014 -> EDF6 MAD builder.

This is a source-only bridge layered on the maintained EDF5->EDF6 target
serializer.  It reads EDF4.1 Binary Tagfile input through the independent
``edf41_binary_tagfile`` decoder and emits EDF6 Havok-2020 TAG0/MARC output.

Status: offline research candidate only.  No Havok SDK code/runtime dependency.
Unknown shape/material/body semantics fail closed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Sequence

HERE = Path(__file__).resolve().parent
# Local research adapter first, maintained target backend second.
for p in (HERE, HERE.parent / 'mad', HERE.parent / 'pylib', HERE / 'edf_tools_current'):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from edf41_source_mad import (
    Edf41Body,
    e41_bodies,
    extract_mesh_body,
    normalize_compact_body,
    compatibility_obb_primitive,
    normalize_primitive_shape,
    resolved_object,
    resolved_shape,
)
from compact_collision import CompoundChild, serialize_compound_shape, serialize_convex_shape
from compressed_mesh import (
    COMPRESSED_MESH_POLICY_VERSION,
    FLAT_CONVEX_POLICY,
    TRIANGLE_INTERIOR_POLICY,
)
from edf6_type_writer import build_type_section
from havok2020_serializer import Ser, build_marc, build_payload2
from material_palette import palette_spec_from_storage, serialize_material_palette
from mesh_compound_serializer import serialize_source_mesh
from oriented_mopp_compound_r194 import serialize_oriented_mopp_compound
from scene_serializer import (
    allocate_scene_scaffold,
    bind_material_palettes,
    build_system_material,
    finalize_scene,
    serializer_type_overrides,
)
from shape_metadata import body_identity, build_compound_f100, build_f100, child_identity


_SCHEMA_CANDIDATES = (
    HERE / 'EDF6_HAVOK_2020_COLLISION_SCHEMA.json',
    HERE.parent / 'mad' / 'EDF6_HAVOK_2020_COLLISION_SCHEMA.json',
    HERE / 'edf_tools_current' / 'EDF6_HAVOK_2020_COLLISION_SCHEMA.json',
)
DEFAULT_SCHEMA = next((p for p in _SCHEMA_CANDIDATES if p.exists()), _SCHEMA_CANDIDATES[0])
COMPACT_TOP = {
    'hkpBoxShape',
    'hkpCylinderShape',
    'hkpConvexVerticesShape',
    'hkpConvexTranslateShape',
    'hkpConvexTransformShape',
}


@dataclass(frozen=True)
class CompactBuild:
    shape_item: int
    f100: Any
    child_count: int
    route: str


def serializer_from_schema(schema: dict[str, Any]):
    rows = {int(x['id']): x for x in schema['types']}
    types = {x['name']: int(x['id']) for x in schema['types']}
    cache: dict[int, int] = {}

    def physical_align(tid: int) -> int:
        tid = int(tid)
        if tid in cache:
            return cache[tid]
        row = rows[tid]
        raw = int(row.get('alignment') or 0)
        local = raw & 0xFFF
        if local:
            a = local
        else:
            pid = int(row.get('parent_id') or 0)
            a = physical_align(pid) if pid else 1
        cache[tid] = a
        return a

    aligns = {x['name']: physical_align(int(x['id'])) for x in schema['types']}
    aligns['hkFreeListArrayElement'] = max(16, aligns.get('hkFreeListArrayElement', 1))
    return Ser(types, type_overrides=serializer_type_overrides(), type_alignments=aligns), types


def _storage_material_defs(shape: dict[str, Any]) -> list[dict[str, Any]]:
    ms = shape.get('meshstorage') or []
    if isinstance(ms, dict):
        ms = [ms]
    if not isinstance(ms, (list, tuple)) or not ms:
        raise ValueError('missing EDF4.1 meshstorage records')
    combined = []
    for row in ms:
        if not isinstance(row, dict):
            raise ValueError('malformed EDF4.1 meshstorage record')
        mats = row.get('materials') or []
        if isinstance(mats, dict):
            mats = [mats]
        if not isinstance(mats, (list, tuple)) or any(not isinstance(x, dict) for x in mats):
            raise ValueError('malformed EDF4.1 storage material table')
        combined.extend(mats)
    return combined


def _rebase_storage_pool_materials(mesh, child_shape: dict[str, Any]):
    """Rebase each source pool's *local* material indices into one native palette.

    The geometry frontend already concatenates independently indexed pools.
    Without the offset, their local material index 0 aliases pool 0 even when
    their source userData have different collision/traversal meaning.
    """
    pools = child_shape.get('meshstorage') or []
    if isinstance(pools, dict):
        pools = [pools]
    if len(pools) <= 1:
        return mesh
    rebuilt = []
    offset = consumed = 0
    for pool in pools:
        if not isinstance(pool, dict):
            raise ValueError('malformed source meshstorage pool')
        indices = pool.get('indices32') or pool.get('indices16') or pool.get('indices8') or []
        if len(indices) % 4:
            raise ValueError('source meshstorage indices not triangle-stride-aligned')
        count = len(indices)//4
        mats = pool.get('materials') or []
        if isinstance(mats, dict):
            mats = [mats]
        for idx in mesh.triangle_materials[consumed:consumed+count]:
            if idx == 65535:
                rebuilt.append(idx)
            elif idx < 0 or idx >= len(mats):
                raise ValueError('source meshstorage material index outside pool-local palette')
            else:
                rebuilt.append(idx + offset)
        consumed += count
        offset += len(mats)
    if consumed != len(mesh.triangles) or len(rebuilt) != consumed:
        raise ValueError('source pool material span does not cover source triangles')
    return replace(mesh, triangle_materials=tuple(rebuilt))


def _mopp_child(shape: dict[str, Any]) -> dict[str, Any] | None:
    child = shape.get('child')
    if isinstance(child, dict):
        child = child.get('childShape')
    return child if isinstance(child, dict) else None


def palette_spec_for_body(reader, body: Edf41Body):
    if body.shape_class != 'hkpMoppBvTreeShape':
        return None
    shape = resolved_shape(reader, body)
    child = _mopp_child(shape)
    if not child or child.get('$class') != 'hkpStorageExtendedMeshShape':
        return None
    return palette_spec_from_storage(body.name, _storage_material_defs(child))


def _bp_semantics(d: dict[str, Any]) -> dict[str, int]:
    bp = ((d.get('collidable') or {}).get('broadPhaseHandle') or {})
    # Binary Tagfile v5 omits zero-valued members. Across the current EDF4.1
    # corpus collisionFilterInfo is omitted for every body; both native EDF5
    # HEIGEN507 and NW_EUROPE01 oracles serialize the consumed value as zero.
    return {
        'objectQualityType': int(bp.get('objectQualityType') or 0),
        'collisionFilterInfo': int(bp.get('collisionFilterInfo') or 0),
    }


def target_body_dict(reader, body: Edf41Body) -> dict[str, Any]:
    """Map EDF4.1 body semantics to the maintained target-scene input contract.

    The maintained EDF5 reader exposes the damping field consumed by the target
    profile builder under ``motionState.linearDamping``.  Cross-generation body
    matching (58/58 same-state dynamic matches) shows that this consumed EDF5
    value equals EDF4.1 ``motionState.angularDamping``.  Preserve that empirical
    bridge explicitly instead of assuming omitted EDF4.1 linearDamping is the
    intended target-profile discriminator.
    """
    d = resolved_object(reader, body.body_id)
    material = d.get('material') or {}
    motion = d.get('motion') or {}
    ms = motion.get('motionState') or {}
    mt = int(motion.get('type') or 0)
    if mt not in (2, 3, 5):
        raise ValueError(f'{body.name}: unresolved EDF4.1 hkpMotion type={mt}')
    if int(material.get('responseType') or 0) != 1:
        raise ValueError(f"{body.name}: unresolved material responseType={material.get('responseType')}")
    transform = ms.get('transform')
    if not isinstance(transform, (list, tuple)) or len(transform) != 16:
        raise ValueError(f'{body.name}: missing 4x4 motionState transform')
    if mt in (2, 3):
        iam = motion.get('inertiaAndMassInv')
        swept = ms.get('sweptTransform')
        if not isinstance(iam, (list, tuple)) or len(iam) < 4 or float(iam[3]) <= 0:
            raise ValueError(f'{body.name}: dynamic body missing inverse mass/inertia')
        if not isinstance(swept, (list, tuple)) or not swept:
            raise ValueError(f'{body.name}: dynamic body missing sweptTransform')

    # Copy only fields actually consumed by scene_serializer.py.
    motion_out = {
        'type': mt,
        'inertiaAndMassInv': tuple(motion.get('inertiaAndMassInv') or (0, 0, 0, 0)),
        'linearVelocity': tuple(motion.get('linearVelocity') or (0, 0, 0, 0)),
        'angularVelocity': tuple(motion.get('angularVelocity') or (0, 0, 0, 0)),
        'motionState': {
            'transform': tuple(transform),
            'sweptTransform': ms.get('sweptTransform') or (),
            # Deliberate compatibility mapping; see docstring above.
            'linearDamping': float(ms.get('angularDamping') or 0.0),
        },
    }
    return {
        'userData': int(d.get('userData') or 0),
        'name': body.name,
        'material': {
            'friction': float(material.get('friction') or 0.0),
            'restitution': float(material.get('restitution') or 0.0),
            'responseType': int(material.get('responseType') or 0),
        },
        'motion': motion_out,
        'collidable': {'broadPhaseHandle': _bp_semantics(d)},
    }


def material_table_from_bodies(body_dicts: Sequence[dict[str, Any]]):
    records: list[bytes] = []
    ids: list[int] = []
    for b in body_dicts:
        m = b.get('material') or {}
        rec = build_system_material(
            float(m.get('friction') or 0),
            float(m.get('restitution') or 0),
            int(m.get('responseType') or 0),
        )
        try:
            mid = records.index(rec)
        except ValueError:
            mid = len(records)
            records.append(rec)
        ids.append(mid)
    return records, ids


def serialize_normalized_primitives(serializer, primitives, *, body_name: str, body_ordinal: int,
                                    single_if_one: bool = False) -> CompactBuild:
    primitives = tuple(primitives)
    if not primitives:
        raise ValueError(f'{body_name}: no compact primitives')
    child_refs = []
    f100s = []
    for n in primitives:
        f100 = build_f100(n.hull, n.convex_radius)
        f201 = child_identity(body_name, body_ordinal, n.source_user_data).text
        refs = serialize_convex_shape(
            serializer,
            n.hull,
            convex_radius=n.convex_radius,
            identity=f201,
            mass_properties_raw=f100.raw,
        )
        child_refs.append((refs, n))
        f100s.append(f100)

    if single_if_one and len(child_refs) == 1:
        return CompactBuild(child_refs[0][0].shape, f100s[0], 1, 'primitive->convex')

    parent_f100 = build_compound_f100(tuple(f100s))
    children = tuple(
        CompoundChild(shape_item=refs.shape, vertices=n.hull.vertices, convex_radius=n.convex_radius)
        for refs, n in child_refs
    )
    compound = serialize_compound_shape(
        serializer,
        children,
        identity=body_identity(body_name, body_ordinal),
        mass_properties_raw=parent_f100.raw,
    )
    return CompactBuild(compound.shape, parent_f100, len(children), 'compact-list->compound')


def _shape_route(serializer, reader, body: Edf41Body, *, ordinal: int, palette_spec,
                 strict_face_winding=False, precision_shared_mesh_names=frozenset(),
                 full_precision_shared_mesh_names=frozenset(),
                 island_shared_mesh_names=frozenset(),
                 research_oriented_mopp_faces=None,
                 research_r195_native_bvh_all_direct_mopp=False,
                 research_r218_kousou=False):
    from source_soccer_sphere import COMPOUND_NAME, ROOT_NAME, source_sphere

    if body.name in (ROOT_NAME, COMPOUND_NAME):
        shape, f100, route = source_sphere(
            serializer, body.name, ordinal, resolved_shape(reader, body),
        )
        return CompactBuild(shape, f100, 1, route)

    typ = body.shape_class
    if typ in COMPACT_TOP:
        n = normalize_primitive_shape(resolved_shape(reader, body))
        return serialize_normalized_primitives(
            serializer, (n,), body_name=body.name, body_ordinal=ordinal, single_if_one=True
        )

    if typ == 'hkpListShape':
        compat = compatibility_obb_primitive(reader, body)
        if compat is not None:
            out = serialize_normalized_primitives(
                serializer, (compat,), body_name=body.name, body_ordinal=ordinal, single_if_one=True
            )
            return CompactBuild(out.shape_item, out.f100, 1, 'edf41-exact-family-obb->convex')
        ps = normalize_compact_body(reader, body)
        return serialize_normalized_primitives(
            serializer, ps, body_name=body.name, body_ordinal=ordinal, single_if_one=False
        )

    if typ == 'hkpMoppBvTreeShape':
        shape = resolved_shape(reader, body)
        child = _mopp_child(shape)
        if child and child.get('$class') == 'hkpListShape':
            ps = normalize_compact_body(reader, body)
            out = serialize_normalized_primitives(
                serializer, ps, body_name=body.name, body_ordinal=ordinal, single_if_one=False
            )
            return CompactBuild(out.shape_item, out.f100, out.child_count, 'mopp-list->compound')
        if child and child.get('$class') == 'hkpStorageExtendedMeshShape':
            mesh = extract_mesh_body(reader, body)
            mesh = _rebase_storage_pool_materials(mesh, child)
            preserve = palette_spec is not None
            if preserve:
                mx = max(mesh.triangle_materials, default=0)
                if mx >= len(palette_spec.configs):
                    raise ValueError(
                        f'{body.name}: triangle material {mx} exceeds palette {len(palette_spec.configs)}'
                    )
            if research_oriented_mopp_faces is not None:
                if strict_face_winding:
                    raise ValueError('R194 research compound cannot mix global strict winding')
                oriented = serialize_oriented_mopp_compound(
                    serializer, mesh, identity=body_identity(body.name, ordinal),
                    face_ordinals=research_oriented_mopp_faces,
                    preserve_material_tags=preserve,
                    precision_shared_vertices=body.name in precision_shared_mesh_names,
                    full_precision_shared_vertices=body.name in full_precision_shared_mesh_names,
                    local_precision_islands=body.name in island_shared_mesh_names,
                    allow_collinear_zero_area=research_r218_kousou)
                return CompactBuild(oriented.shape_item,oriented.f100,
                                    oriented.child_count,'R194_RESEARCH_ONLY_mopp->oriented-compound')
            mb = serialize_source_mesh(
                serializer,
                mesh,
                identity=body_identity(body.name, ordinal),
                preserve_material_tags=preserve,
                strict_face_winding=strict_face_winding,
                precision_shared_vertices=body.name in precision_shared_mesh_names,
                full_precision_shared_vertices=body.name in full_precision_shared_mesh_names,
                local_precision_islands=body.name in island_shared_mesh_names,
                research_native_verified_aabb_trees=research_r195_native_bvh_all_direct_mopp,
            )
            return CompactBuild(mb.shape_item, mb.f100, 1, 'mopp->compressed-mesh')
        raise ValueError(f'{body.name}: unsupported MOPP child {child.get("$class") if child else None}')

    raise ValueError(f'{body.name}: unsupported EDF4.1 top shape {typ}')


def load_verified_mopp_precision_profile(source: Path, profile_path: Path):
    """Exact-source-authorized offline MOPP codec options, never a native donor.

    A profile qualifies only the original SHA and already checked target SHA.
    Its entries are source shape names, not transplanted game geometry. Any
    mismatch makes the requested opt-in source build fail before writing MAD.
    """
    profile = json.loads(profile_path.read_text(encoding='utf8'))
    if profile.get('schema') != 'EDF41_R142_VERIFIED_MOPP_PRECISION_PROFILES_V1':
        raise ValueError('unrecognized original-MOPP precision profile schema')
    maps = profile.get('maps')
    if not isinstance(maps,dict) or source.stem not in maps:
        raise ValueError('precision profile not qualified for this exact original MAD name')
    row = maps[source.stem]
    if not isinstance(row,dict) or row.get('original_MAD_sha256') != hashlib.sha256(source.read_bytes()).hexdigest():
        raise ValueError('precision profile original MAD SHA mismatch')
    for field in ('expected_native_MAD_sha256','original_MAD_sha256'):
        value = row.get(field)
        if not isinstance(value,str) or len(value)!=64 or any(x not in '0123456789abcdef' for x in value):
            raise ValueError(f'precision profile contains malformed {field}')
    selection = {}
    for field in ('precision_shared_mesh_names', 'full_precision_shared_mesh_names',
                  'island_shared_mesh_names'):
        values = row.get(field)
        if (not isinstance(values,list) or any(not isinstance(v,str) or not v or '\x00' in v
                                                  for v in values) or
                sorted(set(values)) != values):
            raise ValueError(f'precision profile has invalid {field}')
        selection[field] = frozenset(values)
    if (selection['full_precision_shared_mesh_names']-
            selection['precision_shared_mesh_names'] or
            selection['island_shared_mesh_names']-
            selection['full_precision_shared_mesh_names']):
        raise ValueError('precision profile has inconsistent upgrade stages')
    if (not isinstance(row.get('expected_native_body_count'),int) or
            row['expected_native_body_count'] <= 0 or
            not isinstance(row.get('original_direct_storage_MOPP_bodies'),int) or
            row['original_direct_storage_MOPP_bodies'] <= 0 or
            not isinstance(row.get('original_MOPP_faces_verified'),int) or
            row['original_MOPP_faces_verified'] <= 0):
        raise ValueError('precision profile missing positive native source counts')
    return selection, row


R194_R143_SHA = '8dd57d4f8f5ca373d3d8cd0b7d6d87ffedc9c764a59611b8713d8a938125f6c1'
R194_ORIGINAL_SHA = 'be7e575f6e672d9b7745d61e0f9d8072ef9b4ecb57e15ae74c3d8d0e5648f3a5'


def load_r194_source_locked_faces(source: Path, report_path: Path):
    """Allow only the exact two original HillyCity R143 source witnesses."""
    if source.name != 'NW_HILLYCITY_LIGHT.MAD' or hashlib.sha256(source.read_bytes()).hexdigest() != R194_ORIGINAL_SHA:
        raise ValueError('R194 research adapter requires exact original EDF4.1 HillyCity MAD')
    raw=report_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != R194_R143_SHA:
        raise ValueError('R194 R143 source diagnostics SHA mismatch')
    report=json.loads(raw)
    if (report.get('schema')!='EDF41_R143_ORIGINAL_NONSK_MOPP_NO_CANDIDATE_DIAGNOSTICS_V1' or
            report.get('map')!='NW_HILLYCITY_LIGHT' or
            report.get('original_MAD_sha256')!=R194_ORIGINAL_SHA or
            len(report.get('bodies',()))!=2):
        raise ValueError('R194 original report identity/count mismatch')
    expected={'nw_hct_field.polymsh':32,'nw_hct_ikekouenfld.polymsh_detached':3}
    selected={}
    for row in report['bodies']:
        name=row['body_name']
        if name not in expected or name in selected:
            raise ValueError('R194 report contains unknown/duplicate body')
        ordinals=tuple(sorted(w['source_face_ordinal'] for w in row['no_candidate_witnesses']))
        if (len(ordinals)!=expected[name] or len(set(ordinals))!=len(ordinals) or
                row['r140_12_nearest_no_candidate_faces']!=expected[name] or
                any(not isinstance(i,int) or i<0 or i>=row['source_faces'] for i in ordinals)):
            raise ValueError('R194 report changed original face ordinals')
        selected[name]=ordinals
    if set(selected)!=set(expected):
        raise ValueError('R194 original face body selection incomplete')
    return selected


R218_KOUSOU_SOURCE_SHA = '249a518483ac7db99ba634b482dbd84026218578896c2554de711929349f74c3'
R218_KOUSOU_R142_SHA = 'efa351554ce8e453ec9109f047e3e6fff6f806736fca34d2ce3242b8a0da19d5'
R218_KOUSOU_R143_SHA = 'b0628c2181fa478fe3d07de1f8eab61f6a1e8689ec705d78987e4b5632882266'
R218_KOUSOU_RESIDUAL_PILOT_SHA = '7df3f96919f9b6a2b8f363c456a8853a6a8b08a83c64871799e983c20e1ab4d4'


def load_r218_kousou_source_locked_research(source: Path, r142_path: Path,
                                             r143_path: Path):
    """Reconsume two *previously produced* original-source reports, not new tuning.

    R142 qualifies 239/248 direct MOPPs and selects exact source-local precision
    profiles; R143 independently identifies 27 tiny original faces in the other
    nine bodies. The R194 compound and R195b native BVH code already exist.
    """
    if (source.name != 'NW_KOUSOUBLD01.MAD' or
            hashlib.sha256(source.read_bytes()).hexdigest() != R218_KOUSOU_SOURCE_SHA):
        raise ValueError('R218 only accepts authentic original Kousou MAD SHA')
    b142=r142_path.read_bytes()
    b143=r143_path.read_bytes()
    if (hashlib.sha256(b142).hexdigest()!=R218_KOUSOU_R142_SHA or
            hashlib.sha256(b143).hexdigest()!=R218_KOUSOU_R143_SHA):
        raise ValueError('R218 historical R142/R143 source report SHA mismatch')
    r142=json.loads(b142)
    r143=json.loads(b143)
    if (r142.get('schema')!='EDF41_R142_NONSK_ORIGINAL_MOPP_PER_BODY_PRECISION_V1' or
            r142.get('map')!='NW_KOUSOUBLD01' or
            r142.get('original_MAD_sha256')!=R218_KOUSOU_SOURCE_SHA or
            r142.get('original_direct_storage_MOPP_bodies')!=248 or
            r142.get('full_source_face_body_pass')!=239 or
            r142.get('full_source_face_body_blocked')!=9 or
            r143.get('schema')!='EDF41_R143_ORIGINAL_NONSK_MOPP_NO_CANDIDATE_DIAGNOSTICS_V1' or
            r143.get('map')!='NW_KOUSOUBLD01' or
            r143.get('original_MAD_sha256')!=R218_KOUSOU_SOURCE_SHA or
            len(r143.get('bodies',()))!=9):
        raise ValueError('R218 original-source R142/R143 report identity/count mismatch')
    names={}
    for label,field in (('precision_shared_mesh_names','precision_shared_source_bodies'),
                        ('full_precision_shared_mesh_names','full_precision_shared_source_bodies'),
                        ('island_shared_mesh_names','island_precision_shared_source_bodies')):
        values=r142.get(field)
        if not isinstance(values,list) or len(values)!=len(set(values)) or any(
                not isinstance(v,str) or not v for v in values):
            raise ValueError(f'R218 invalid historical R142 {field}')
        names[label]=frozenset(values)
    if (names['full_precision_shared_mesh_names']-names['precision_shared_mesh_names'] or
            names['island_shared_mesh_names']-names['full_precision_shared_mesh_names']):
        raise ValueError('R218 historical source precision selection is inconsistent')
    expected={'nw_kou_deck01.polymsh_detached':2,
              'nw_kou_deck07.polymsh_detached':1,
              'sk_kou_flda001.fld10':4,
              'sk_kou_flda001.fld12':3,
              'sk_kou_flda001.fld13':2,
              'sk_kou_flda001.fld3':4,
              'sk_kou_flda001.fld5':2,
              'sk_kou_flda001.fld7':5,
              'sk_kou_flda001.fld9':4}
    blocked={r['body_name'] for r in r142['blocked_source_bodies']}
    if blocked!=set(expected):
        raise ValueError('R218 expected nine historical source-blocked MOPP bodies')
    faces={}
    for row in r143['bodies']:
        body=row['body_name']
        if body not in expected or body in faces:
            raise ValueError('R218 unexpected/duplicate original source face body')
        ordinals=tuple(sorted(w['source_face_ordinal'] for w in row['no_candidate_witnesses']))
        if (len(ordinals)!=expected[body] or len(set(ordinals))!=len(ordinals) or
                row['r140_12_nearest_no_candidate_faces']!=expected[body] or
                any(not isinstance(i,int) or i<0 or i>=row['source_faces'] for i in ordinals)):
            raise ValueError('R218 historical source-face ordinal mismatch')
        faces[body]=ordinals
    if set(faces)!=set(expected) or sum(map(len,faces.values()))!=27:
        raise ValueError('R218 original 27 source faces not fully recovered')
    return names,faces


def load_r218_source_locked_seven_residuals(report_path: Path):
    """The R143 seven-face residual after actual R218 pilot, source SHA locked."""
    raw=report_path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=R218_KOUSOU_RESIDUAL_PILOT_SHA:
        raise ValueError('R218 actual pilot source-face residual SHA mismatch')
    row=json.loads(raw)
    if (row.get('schema')!='EDF41_EDF6_R218_B05_KOUSOU_SHA_PINNED_PILOT_R143_NO_CANDIDATE_V1' or
            row.get('map')!='NW_KOUSOUBLD01' or
            row.get('original_source_MAD_sha256')!=R218_KOUSOU_SOURCE_SHA or
            row.get('prior_r218_pilot_native_MAD_sha256_NOT_EXPORTED')!=
            '018071e26dd9ac888930f1928f4bfe498eeeb17127de47996ca2d14b7af2257c' or
            row.get('pilot_source_mopp_bodies')!=248 or
            row.get('pilot_source_native_oriented_and_material_pass_bodies')!=243 or
            row.get('residual_original_source_face_count')!=7):
        raise ValueError('R218 pilot R143 residual source/native identity mismatch')
    expected={'nw_kou_deck06.polymsh_detached':(626,627),
              'nw_kou_deck07.polymsh_detached':(364,),
              'sk_kou_flda001.fld3':(15652,16318),
              'sk_kou_flda001.fld7':(8916,),
              'sk_kou_flda001.fld9':(2141,)}
    found={}
    for entry in row['source_only_diagnostics']:
        name=entry['body_name']
        if name not in expected or name in found:
            raise ValueError('R218 unexpected pilot source residual body')
        ordinals=tuple(entry['source_face_ordinals'])
        if ordinals!=expected[name]:
            raise ValueError('R218 new original source face ordinals differ from audited pilot')
        found[name]=ordinals
    if found!=expected:
        raise ValueError('R218 seven pilot source residuals incomplete')
    return found


def build(source: Path, schema_path: Path, output: Path, report_path: Path, *,
          body_limit: int | None = None, strict_face_winding=False,
          precision_shared_mesh_names=frozenset(),
          full_precision_shared_mesh_names=frozenset(),
          island_shared_mesh_names=frozenset(),
          precision_profile_path: Path | None = None,
          research_r194_r143_path: Path | None = None,
          research_r194_additional_hall_face: int | None = None,
          research_r194_additional_field_faces: tuple[int,...] = (),
          research_r195_native_bvh_all_direct_mopp: bool = False,
          research_r195_additional_source_faces: dict[str,tuple[int,...]] | None = None,
          research_r216_sha_locked_nonsk_bvh: bool = False,
          research_r216_wreck_field_five_oriented_faces: bool = False,
          research_r218_kousou_r142_path: Path | None = None,
          research_r218_kousou_r143_path: Path | None = None,
          research_r218_kousou_extra_path: Path | None = None,
          direct_oriented_faces: dict[str, tuple[int, ...]] | None = None,
          direct_native_bvh: bool = False):
    research_faces=(load_r194_source_locked_faces(source,research_r194_r143_path)
                    if research_r194_r143_path is not None else {})
    if direct_oriented_faces:
        for _name, _ords in direct_oriented_faces.items():
            research_faces[_name] = tuple(sorted(set((*research_faces.get(_name, ()), *_ords))))
    if research_r194_additional_hall_face is not None or research_r194_additional_field_faces:
        additional=(((research_r194_additional_hall_face,)
                     if research_r194_additional_hall_face is not None else ())+
                    tuple(research_r194_additional_field_faces))
        if not research_faces or any(not isinstance(i,int) for i in additional):
            raise ValueError('R194 extra field faces require SHA-locked original diagnostics')
        name='nw_hct_field.polymsh'
        if (len(set(additional))!=len(additional) or
                any(i in research_faces[name] or i<0 for i in additional)):
            raise ValueError('R194 extra faces must be new unique nonnegative source ordinals')
        research_faces[name]=tuple(sorted((*research_faces[name],*additional)))
    if research_faces and (body_limit is not None or strict_face_winding or precision_profile_path is not None):
        raise ValueError('R194 research compound cannot mix limited, strict or verified profile build')
    if research_r195_native_bvh_all_direct_mopp:
        if (not research_faces or source.name!='NW_HILLYCITY_LIGHT.MAD' or
                hashlib.sha256(source.read_bytes()).hexdigest()!=
                'be7e575f6e672d9b7745d61e0f9d8072ef9b4ecb57e15ae74c3d8d0e5648f3a5' or
                body_limit is not None):
            raise ValueError('R195 all-direct-MOPP tree research requires the SHA-locked full original R194 HillyCity')
    if research_r216_sha_locked_nonsk_bvh:
        # Apply ONLY the previously R195b-qualified native Aabb4/Aabb5 writer
        # to authentic, individually SHA-pinned original non-SK MADs.
        # This mode gives no face/material parity or runtime certification.
        allowed={
            'NW_KASENJIKI01.MAD':'53f76e0fea08cc63fb87a5f98a4f88e2cf67454c43f8a123cd329278b55d67a6',
            'NW_SINSUIKOUEN.MAD':'9a0f55c2484a52409e406ec450afa8452efb7a5119811b6ddc7b259e9b1de0ba',
            'NW_SOUKOGAI01.MAD':'d25d273c0f62dd1293e1eb8a4f77ec1a3a8e9b9e9ad9ca1712eb7283345ee83b',
            'IG_HORNETCAVE01.MAD':'a05c51792a7185abf90bd7dbf3ef0fa8d09d86d6114b579bef9188ad32414c25',
            'IG_WRECKTOWN01.MAD':'605f42aec84c851e4558b8ca19201c3644c7233e472f900cfac9b5dc408d7ae5',
            'IG_CAVE01.MAD':'968e3507c6442bc4dbc5be6c87a3734fe8afae000f5b8bffc3bf0dd4813bcec3',
            'NW_UNDERGROUND01.MAD':'25f9630d07ba717880c5513d35ae7d469901e0f515853a17898a8cf0ef8689f4',
        }
        if (allowed.get(source.name)!=hashlib.sha256(source.read_bytes()).hexdigest() or
                body_limit is not None or strict_face_winding or research_faces or
                research_r195_native_bvh_all_direct_mopp or
                ((precision_shared_mesh_names or full_precision_shared_mesh_names or island_shared_mesh_names)
                 and (source.stem not in {'NW_KASENJIKI01', 'NW_SINSUIKOUEN', 'NW_SOUKOGAI01'}
                      or not (precision_shared_mesh_names == full_precision_shared_mesh_names
                              == island_shared_mesh_names)))):
            raise ValueError('Unsupported source map or precision recipe for the SHA-locked research BVH writer')
    if research_r195_additional_source_faces:
        if not research_r195_native_bvh_all_direct_mopp:
            raise ValueError('R195 extra source face partitions require the exact R195 native-tree profile')
        for name,ordinals in research_r195_additional_source_faces.items():
            if (name in research_faces or not isinstance(name,str) or not ordinals or
                    not all(isinstance(i,int) and i>=0 for i in ordinals) or
                    tuple(sorted(set(ordinals)))!=tuple(ordinals)):
                raise ValueError('R195 additional original source bodies/faces ambiguous or duplicate')
            research_faces[name]=tuple(ordinals)
    if research_r216_wreck_field_five_oriented_faces:
        if (not research_r216_sha_locked_nonsk_bvh or
                source.name!='IG_WRECKTOWN01.MAD' or
                precision_profile_path is None or research_faces or
                hashlib.sha256(source.read_bytes()).hexdigest()!=
                '605f42aec84c851e4558b8ca19201c3644c7233e472f900cfac9b5dc408d7ae5'):
            raise ValueError('R216 source-planar five faces require the authentic Wrecktown and R142 precision profile with R195b BVH')
        # These are the five original face ordinals independently recovered
        # by unchanged R143.explain_faces on the first R216 R142+R195 output.
        # They each collapsed to zero-area after shared-domain quantization;
        # all five still existed in the source, no extra faces are created.
        research_faces['nw_hai_haikyofield01.polymsh']=(29906,30190,31829,32105,32381)
    research_r218_kousou=(research_r218_kousou_r142_path is not None or
                           research_r218_kousou_r143_path is not None)
    if research_r218_kousou:
        if (research_r218_kousou_r142_path is None or
                research_r218_kousou_r143_path is None or
                body_limit is not None or strict_face_winding or
                research_faces or research_r216_sha_locked_nonsk_bvh or
                research_r195_native_bvh_all_direct_mopp or
                precision_profile_path is not None or
                precision_shared_mesh_names or full_precision_shared_mesh_names or
                island_shared_mesh_names):
            raise ValueError('R218 research requires only two exact R142/R143 original reports and complete Kousou source MAD')
        old_names,research_faces=load_r218_kousou_source_locked_research(
            source,research_r218_kousou_r142_path,research_r218_kousou_r143_path)
        precision_shared_mesh_names=old_names['precision_shared_mesh_names']
        full_precision_shared_mesh_names=old_names['full_precision_shared_mesh_names']
        island_shared_mesh_names=old_names['island_shared_mesh_names']
        if research_r218_kousou_extra_path is not None:
            extra=load_r218_source_locked_seven_residuals(research_r218_kousou_extra_path)
            for name,ordinals in extra.items():
                research_faces[name]=tuple(sorted((*research_faces.get(name,()),*ordinals)))
    elif research_r218_kousou_extra_path is not None:
        raise ValueError('R218 pilot residual source faces require both historical R142/R143 original reports')
    if research_faces or research_r195_native_bvh_all_direct_mopp or research_r216_sha_locked_nonsk_bvh or research_r218_kousou:
        if (output.exists() or output.is_symlink() or
                any(p.lower() in ('mods','missionbundles') for p in output.parts)):
            raise ValueError('R194 research compound cannot overwrite or target a live install path')
    selected_profile = None
    if precision_profile_path is not None:
        if (body_limit is not None or strict_face_winding or precision_shared_mesh_names or
                full_precision_shared_mesh_names or island_shared_mesh_names):
            raise ValueError('verified precision profile cannot be mixed with manual or limited build')
        names, selected_profile = load_verified_mopp_precision_profile(
            source, precision_profile_path)
        precision_shared_mesh_names = names['precision_shared_mesh_names']
        full_precision_shared_mesh_names = names['full_precision_shared_mesh_names']
        island_shared_mesh_names = names['island_shared_mesh_names']
    schema = json.loads(schema_path.read_text(encoding='utf-8'))
    type_branch = build_type_section(schema)
    reader, bodies = e41_bodies(source)
    ordered = sorted(bodies, key=lambda b: b.name.casefold())
    if body_limit is not None:
        ordered = ordered[: int(body_limit)]
    if not ordered:
        raise ValueError('EDF4.1 source contains no rigid bodies')
    unknown_precision = (set(precision_shared_mesh_names) | set(full_precision_shared_mesh_names) |
                         set(island_shared_mesh_names)) - {b.name for b in ordered}
    if unknown_precision:
        raise ValueError('unknown precision-shared source body name(s): ' +
                         ', '.join(sorted(unknown_precision)))
    non_mopp_precision = (set(precision_shared_mesh_names) | set(full_precision_shared_mesh_names) |
                          set(island_shared_mesh_names)) - {
        b.name for b in ordered if b.shape_class == 'hkpMoppBvTreeShape'}
    if non_mopp_precision:
        raise ValueError('precision-shared selection contains non-MOPP body name(s): '+
                         ', '.join(sorted(non_mopp_precision)))
    if set(island_shared_mesh_names) - set(full_precision_shared_mesh_names):
        raise ValueError('local source island selection requires the same full-precision MOPP body')
    if set(research_faces) - {b.name for b in ordered if b.shape_class=='hkpMoppBvTreeShape'}:
        raise ValueError('R194 research source bodies are missing from original MAD')

    palettes = {}
    for body in ordered:
        spec = palette_spec_for_body(reader, body)
        if spec is not None:
            palettes[body.name] = spec
    palette_names = [b.name for b in ordered if b.name in palettes]

    serializer, _types = serializer_from_schema(schema)
    scaffold = allocate_scene_scaffold(serializer, palette_names)
    palette_builds = [serialize_material_palette(serializer, palettes[n]) for n in palette_names]
    bind_material_palettes(serializer, scaffold, [x.palette_item for x in palette_builds])

    body_dicts = []
    shape_items = []
    shape_f100s = []
    routes = []
    route_counts: dict[str, int] = {}

    for ordinal, body in enumerate(ordered):
        body_dicts.append(target_body_dict(reader, body))
        try:
            built = _shape_route(
                serializer,
                reader,
                body,
                ordinal=ordinal,
                palette_spec=palettes.get(body.name),
                strict_face_winding=strict_face_winding,
                precision_shared_mesh_names=precision_shared_mesh_names,
                full_precision_shared_mesh_names=full_precision_shared_mesh_names,
                island_shared_mesh_names=island_shared_mesh_names,
                research_oriented_mopp_faces=research_faces.get(body.name),
                research_r195_native_bvh_all_direct_mopp=(research_r195_native_bvh_all_direct_mopp or research_r216_sha_locked_nonsk_bvh or research_r218_kousou or direct_native_bvh),
                research_r218_kousou=(research_r218_kousou or (direct_native_bvh and source.stem == 'NW_KOUSOUBLD01')),
            )
        except Exception as exc:
            raise ValueError(
                f'EDF4.1 body[{ordinal}] {body.name!r} ({body.shape_class}) conversion failed: {exc}'
            ) from exc
        shape_items.append(built.shape_item)
        shape_f100s.append(built.f100)
        route_counts[built.route] = route_counts.get(built.route, 0) + 1
        routes.append({
            'ordinal': ordinal,
            'name': body.name,
            'source_type': body.shape_class,
            'route': built.route,
            'child_count': built.child_count,
            'target_item': built.shape_item,
            'volume': float(built.f100.volume),
        })

    mats, mat_ids = material_table_from_bodies(body_dicts)
    finalize_scene(serializer, scaffold, body_dicts, shape_items, shape_f100s, mats, mat_ids)
    payload = build_payload2(bytes(serializer.data), type_branch, serializer.items)
    mad = build_marc(payload)
    mad_hash = hashlib.sha256(mad).hexdigest()
    if selected_profile is not None:
        if len(ordered) != selected_profile['expected_native_body_count']:
            raise ValueError('verified MOPP precision profile original body-count changed')
        if (not research_r216_sha_locked_nonsk_bvh and
                mad_hash != selected_profile['expected_native_MAD_sha256']):
            raise ValueError('verified MOPP precision profile native MAD SHA changed')
        # R216 intentionally changes the native BVH bytes, invalidating R142's
        # final MAD hash. Its *source and per-body precision selection* is
        # reused; R140 faces and R195b trees require fresh independent gates.
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(mad)

    report = {
        'source': str(source),
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'output': str(output),
        'output_sha256': mad_hash,
        'source_size': source.stat().st_size,
        'output_size': len(mad),
        'payload_size': len(payload),
        'data_size': len(serializer.data),
        'type_size': len(type_branch),
        'item_count': len(serializer.items) - 1,
        'body_count': len(ordered),
        'palette_count': len(palette_names),
        'palette_names': palette_names,
        'system_material_count': len(mats),
        'route_counts': route_counts,
        'routes': routes,
        'body_limit': body_limit,
        'strict_source_face_winding_quantization':bool(strict_face_winding),
        'precision_shared_source_mesh_names':sorted(precision_shared_mesh_names),
        'full_precision_shared_source_mesh_names':sorted(full_precision_shared_mesh_names),
        'island_precision_shared_source_mesh_names':sorted(island_shared_mesh_names),
        'verified_mopp_precision_profile':(
            str(precision_profile_path) if selected_profile is not None else None),
        'R216_prior_R142_native_sha_replaced_requires_full_requalification':(
            selected_profile['expected_native_MAD_sha256']
            if selected_profile is not None and research_r216_sha_locked_nonsk_bvh else None),
        'R194_RESEARCH_ONLY_source_locked_R143_report':(
            str(research_r194_r143_path) if research_r194_r143_path is not None else None),
        'R194_RESEARCH_ONLY_oriented_source_face_count':sum(map(len,research_faces.values())),
        'R194_RESEARCH_ONLY_additional_Hall_face':research_r194_additional_hall_face,
        'R194_RESEARCH_ONLY_additional_other_field_faces':len(research_r194_additional_field_faces),
        'R194_RESEARCH_ONLY_not_installable':bool(research_faces),
        'R195_RESEARCH_ONLY_all_direct_MOPP_native_verified_Aabb4_Aabb5':research_r195_native_bvh_all_direct_mopp,
        'R216_RESEARCH_ONLY_sha_locked_original_non_sk_native_bvh':research_r216_sha_locked_nonsk_bvh,
        'R216_RESEARCH_ONLY_WRECK_source_local_oriented_five_original_faces':(
            5 if research_r216_wreck_field_five_oriented_faces else 0),
        'R218_RESEARCH_ONLY_KOUSOU_exact_R142_R143_source_report_SHA':(
            [R218_KOUSOU_R142_SHA,R218_KOUSOU_R143_SHA] if research_r218_kousou else None),
        'R218_RESEARCH_ONLY_KOUSOU_27_original_faces_in_nine_oriented_MOPP_compounds':(
            27 if research_r218_kousou else 0),
        'R218_RESEARCH_ONLY_KOUSOU_pilot_seven_extra_faces':(
            7 if research_r218_kousou_extra_path is not None else 0),
        'R218_RESEARCH_ONLY_KOUSOU_native_R195b_Aabb4_Aabb5_SIMD_requires_independent_validation':research_r218_kousou,
        'R195_RESEARCH_ONLY_additional_source_bodies':len(research_r195_additional_source_faces or {}),
        'R195_RESEARCH_ONLY_additional_source_faces':sum(map(len,(research_r195_additional_source_faces or {}).values())),
        'provenance': 'SOURCE_ONLY_EDF41_BINARY_TAGFILE_TO_INDEPENDENT_EDF6_SERIALIZER',
        'runtime_status': 'NOT_TESTED',
        'source_frontend': 'Havok 2014.1.0-r1 Binary Tagfile v5',
        'target_backend': 'maintained EDF5->EDF6 symbolic Havok-2020 serializer',
        'dynamic_damping_bridge': 'EDF41 motionState.angularDamping -> existing target-profile input linearDamping',
        'dynamic_damping_bridge_evidence': '58/58 matched same-state dynamic EDF4.1/EDF5 body names',
        'collision_filter_default': 0,
        'collision_filter_evidence': 'omitted in current EDF4.1 corpus; 2210/2210 native EDF5 HEIGEN507+NW_EUROPE01 oracle bodies consume 0',
        'oversized_convex_policy': 'two exact TESTLIGHT-lineage body names retain source-derived OBB/paired radius profile; other oversized convexes reduce using only original source extreme points under unchanged support/AABB/volume budgets or fail closed',
        'compressed_mesh_policy_version': COMPRESSED_MESH_POLICY_VERSION,
        'flat_convex_policy': FLAT_CONVEX_POLICY,
        'triangle_is_interior_policy': TRIANGLE_INTERIOR_POLICY,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description='Research EDF4.1 Havok-2014 -> EDF6 MAD source-only builder')
    ap.add_argument('--source', type=Path, required=True)
    ap.add_argument('--schema', type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--report', type=Path, required=True)
    ap.add_argument('--body-limit', type=int)
    ap.add_argument('--strict-source-face-winding', action='store_true',
                    help='opt-in resection quantized MOPP meshes that reverse an original contact normal')
    ap.add_argument('--precision-shared-source-mesh', action='append', default=[], metavar='EXACT_BODY_NAME',
                    help='diagnostic only: encode this named MOPP mesh with native 21/21/22-bit shared vertices')
    ap.add_argument('--full-precision-shared-source-mesh', action='append', default=[], metavar='EXACT_BODY_NAME',
                    help='experimental: unused four-point native seed, all referenced MOPP vertices in shared codec')
    ap.add_argument('--island-precision-shared-source-mesh', action='append', default=[], metavar='EXACT_BODY_NAME',
                    help='experimental: source-derived local codec islands for full-shared narrow faces')
    ap.add_argument('--verified-mopp-precision-profile',type=Path,
                    help='source-SHA-pinned original MOPP geometry pass profile; not runtime NAV approval')
    ap.add_argument('--research-r194-r143-report',type=Path,
                    help='SHA-locked R143 witnesses; R194 compound pilot only, never production')
    ap.add_argument('--research-r194-additional-hall-face',type=int,
                    help='private diagnostic original field face ordinal, only with exact R143 report')
    ap.add_argument('--research-r194-additional-field-face',type=int,action='append',default=[],
                    help='private extra source face damaged by experimental shared-domain rebake')
    ap.add_argument('--research-r195-all-direct-mopp-native-bvh',action='store_true',
                    help='original HillyCity SHA-locked R194 fullworld opt-in: verified Aabb4/Aabb5 for all direct MOPPs, never install')
    ap.add_argument('--research-r216-sha-locked-nonsk-native-bvh',action='store_true',
                    help='exact original Cave/Hornetcave/Wrecktown/Underground SHA research: reuse verified R195b native BVH writer, never install')
    ap.add_argument('--research-r216-wreck-field-five-oriented-faces',action='store_true',
                    help='Wrecktown R142+R195 research only: preserve five source ordinal tiny faces in R194 local frames')
    ap.add_argument('--research-r218-kousou-r142-island-report',type=Path,
                    help='Kousou research-only: SHA-locked historical R142 239/248 source MOPP profile')
    ap.add_argument('--research-r218-kousou-r143-face-report',type=Path,
                    help='Kousou research-only: SHA-locked historical 27 original faces in 9 bodies')
    ap.add_argument('--research-r218-kousou-seven-pilot-residual-report',type=Path,
                    help='Kousou research-only: SHA-locked R143 seven extra source faces from actual native pilot')
    a = ap.parse_args()
    rep = build(a.source, a.schema, a.output, a.report, body_limit=a.body_limit,
                strict_face_winding=a.strict_source_face_winding,
                precision_shared_mesh_names=frozenset(a.precision_shared_source_mesh),
                full_precision_shared_mesh_names=frozenset(a.full_precision_shared_source_mesh),
                island_shared_mesh_names=frozenset(a.island_precision_shared_source_mesh),
                precision_profile_path=a.verified_mopp_precision_profile,
                research_r194_r143_path=a.research_r194_r143_report,
                research_r194_additional_hall_face=a.research_r194_additional_hall_face,
                research_r194_additional_field_faces=tuple(a.research_r194_additional_field_face),
                research_r195_native_bvh_all_direct_mopp=a.research_r195_all_direct_mopp_native_bvh,
                research_r216_sha_locked_nonsk_bvh=a.research_r216_sha_locked_nonsk_native_bvh,
                research_r216_wreck_field_five_oriented_faces=a.research_r216_wreck_field_five_oriented_faces,
                research_r218_kousou_r142_path=a.research_r218_kousou_r142_island_report,
                research_r218_kousou_r143_path=a.research_r218_kousou_r143_face_report,
                research_r218_kousou_extra_path=a.research_r218_kousou_seven_pilot_residual_report)
    print(json.dumps({k: v for k, v in rep.items() if k != 'routes'}, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
