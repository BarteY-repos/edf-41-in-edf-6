"""Original EDF4.1 seven-SK MAD static shapes plus *actual* MAPO HKT owners.

This is an opt-in functional MissionPack collision input, not a source NAV,
agent clearance model or a runtime-qualified filter.  The original R80 set
is evidence for 70 uniquely named static templates, but many MAPB visual
models have a different explicit MAPO collision owner (e.g. *_gr.hkt).
Always resolve the latter first; never replace it with the visual model.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from bigmap import MapB, MapO
from edf41_source_mad import e41_bodies, resolved_object
from build_hillycity_functional_nav import _local_tris, _xform
from source_nav_world_coverage_r67 import _motion_state
from hkcms_build import Body

R80_REPORT = Path(__file__).resolve().parents[3]/'R80_REAL_SEVEN_SK_ORIGINAL_MAD_SHFB_CONTACTS_2026-11-18.json'
R80_SCHEMA = 'EDF41_R80_SEVEN_ORIGINAL_SK_MAD_PLACED_SOURCE_SHFB_CONTACT_SAMPLING_V1'
# R120 native positional surface readback now includes both long-span water
# hulls. The Havok2020 compressed-mesh writer changes their triangulation but
# an independent bidirectional filled-surface check confirms the geometry.
NATIVE_STATIC_CANDIDATE_EXCLUSIONS = frozenset()


def _source_model(value: str) -> str:
    return value.rsplit('.', 1)[0].lower()


def _collision_owner(mb: MapB, mo: MapO, i: int) -> tuple[str, bool]:
    explicit = mo.ent_str(i, 0x14)
    if explicit:
        if not explicit.lower().endswith('.hkt') or '/' in explicit or '\\' in explicit:
            raise ValueError(f'MAPO record {i} has unsupported explicit collision owner {explicit}')
        return _source_model(explicit), True
    return _source_model(mb.def_name(mb.def_index(i))), False


def authority(map_name: str) -> dict:
    report = json.loads(R80_REPORT.read_text(encoding='utf-8'))
    if (report.get('schema') != R80_SCHEMA or
        report.get('original_70_static_templates_recovered_all') is not True or
        report.get('original_name_matched_MAD_body_ids_reviewed') != 70):
        raise ValueError('R80 original seven-map static-body authority changed')
    rows = [row for row in report['map_reports'] if row['map'] == map_name]
    if len(rows) != 1 or len(report['map_reports']) != 7:
        raise ValueError('unsupported or duplicated original seven-SK source map')
    return rows[0]


def source_static_bodies(map_name: str, original_hkt41: bytes, *,
                         original_mad_sha256: str,
                         for_native_candidate: bool = False) -> dict[str, Body]:
    """Extract exact *original* hkp rigid bodies with R80 names, not visual MDBs."""
    r80 = authority(map_name)
    if original_mad_sha256 != r80['original_MAD_sha256']:
        raise ValueError(f'{map_name}: original EDF4.1 MAD identity drift')
    reader, all_bodies = e41_bodies(original_hkt41)
    if len(all_bodies) != r80['original_MAD_body_count']:
        raise ValueError(f'{map_name}: original MAD body inventory drift')
    by_name = {b.name: b for b in all_bodies}
    if len(by_name) != len(all_bodies):
        raise ValueError(f'{map_name}: duplicate original MAD body names')
    selected: dict[str, Body] = {}
    for sample in r80['original_name_matched_source_samples']:
        name = sample['source_MAD_body_name']
        model = sample['source_model_name']
        if _source_model(name) != model or name not in by_name or name in selected:
            raise ValueError(f'{map_name}: R80 original body/model identity mismatch: {name}')
        body = by_name[name]
        if str(body.body_id) != sample['source_MAD_body_id']:
            raise ValueError(f'{map_name}: R80 original body ID drift: {name}')
        motion, matrix, issue = _motion_state(reader, body, resolved_object)
        if motion != 5 or issue is not None or matrix is None:
            raise ValueError(f'{map_name}: source body is not a qualified static shape: {name}')
        tris = _local_tris(reader, body)
        if len(tris) != sample['source_template_facets_observed']:
            raise ValueError(f'{map_name}: source body face count drift: {name}')
        vertices = np.asarray([[_xform(point, matrix) for point in tri]
                               for tri in tris], dtype=np.float64)
        if vertices.shape != (len(tris), 3, 3) or not np.isfinite(vertices).all():
            raise ValueError(f'{map_name}: original static collider is non-finite: {name}')
        selected[name] = Body(name, vertices)
    if len(selected) != r80['source_name_matched_static_body_count']:
        raise ValueError(f'{map_name}: R80 source static body selection incomplete')
    if for_native_candidate:
        for name in NATIVE_STATIC_CANDIDATE_EXCLUSIONS:
            if name not in selected:
                raise ValueError(f'{map_name}: known non-parity water source body changed')
            del selected[name]
    return selected


def verify_owner_placement_preservation(map_name: str, prior_mapb: bytes, prior_mapo: bytes,
                                        actual_mapb: bytes, actual_mapo: bytes,
                                        originals: dict[str, Body]) -> dict:
    """Match every selected MAPO HKT source owner after source-MAC terrain conversion.

    Only the records with a qualified source static body are asserted.  Other
    records may be ground/water/uncertain and must not be called "preserved".
    """
    r80 = authority(map_name)
    before, before_o = MapB(prior_mapb), MapO(prior_mapo)
    after, after_o = MapB(actual_mapb), MapO(actual_mapo)
    if (before.rec_n != r80['original_MAPB_record_count'] or
        before.rec_n != before_o.ent_n or before.rec_n != after.rec_n or
        after.rec_n != after_o.ent_n):
        raise ValueError(f'{map_name}: original placement count changed')
    model_names = {_source_model(name) for name in originals}
    groups = Counter(); total = 0; explicit = 0; digest = sha256()
    missing_names = set(model_names)
    for i in range(before.rec_n):
        name, source_explicit = _collision_owner(before, before_o, i)
        if name not in model_names:
            continue
        new_name, after_explicit = _collision_owner(after, after_o, i)
        if new_name != name or after_explicit != source_explicit:
            raise ValueError(f'{map_name}: MAPO collider route changed at source record {i}')
        prior = before.record(i); actual = after.record(i)
        prior_o = before_o.ent(i); actual_o = after_o.ent(i)
        if prior != actual or prior_o != actual_o:
            raise ValueError(f'{map_name}: source static MAPB/MAPO placement changed at {i}')
        digest.update(i.to_bytes(4, 'little')); digest.update(prior); digest.update(prior_o)
        groups[name] += 1; total += 1; explicit += source_explicit
        missing_names.discard(name)
    # Some R80 name-matched base rock meshes have *zero* effective owners:
    # all visual instances select their alternate *_gr.hkt in MAPO.  Retain
    # these source templates for fidelity, but never claim they are active.
    return {
        'map': map_name,
        'original_MAPB_MAPO_records': before.rec_n,
        'exact_source_static_collision_owner_records': total,
        'explicit_MAPO_HKT_variant_owner_records': explicit,
        'fallback_MAPB_model_owner_records': total-explicit,
        'exact_source_static_collision_models': len(groups),
        'original_static_MAD_shapes': len(originals),
        'original_static_templates_without_effective_MAPO_MAPB_owner': len(missing_names),
        'original_static_templates_with_effective_owners': len(originals)-len(missing_names),
        'original_static_shape_faces': sum(len(b.triangles) for b in originals.values()),
        'source_faces_at_resolved_owners': sum(groups[_source_model(name)] * len(body.triangles)
                                                for name,body in originals.items()),
        'source_owner_record_sha256': digest.hexdigest(),
        'source_owner_routes_and_raw_poses_preserved': True,
        'full_scene_or_active_filters_qualified': False,
        'agent_navigation_qualified': False,
        'EDF6_runtime_tested': False,
    }
