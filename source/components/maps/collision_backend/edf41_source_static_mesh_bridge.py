"""Exact source collision triangles for a narrow EDF4.1 SK Heigen pilot.

Unlike the legacy RAB visual-mesh collision reconstruction, these triangles
come from the original hkpRigidBody shapes and their local motionState.  The
MAPB actor placement remains the game loader's responsibility. This bridge
does not establish runtime collision filters, NPC clearance, or NAV readiness.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import struct

import numpy as np

from bigmap import MapB, MapO
from edf41_source_mad import e41_bodies, resolved_object
from build_hillycity_functional_nav import _local_tris, _xform
from source_nav_world_coverage_r67 import _motion_state
from hkcms_build import Body


HEIGEN_SOURCE_HKT_SHA256 = "e961415b634772e01d60ff84622e31d1d4e3aac911138bfddee12830c9fcd0d5"
HEIGEN_STATIC_TRIANGLES = {
    "sk_knoll01.sk_knoll01": 577,
    "sk_rockm01.sk_rockm01": 172,
    "sk_rockm02.sk_rockm02": 96,
}

# Extracted from the actual SK_HEIGEN02.MAC (not inferred from model meshes).
# The fourth MAPB definition is the one original SHFB ground placement.
HEIGEN_SOURCE_PLACEMENT_COUNTS = {
    'sk_knoll01': 22,
    'sk_rockm01': 77,
    'sk_rockm02': 166,
}


def verify_heigen_static_placement_owners(mapb: bytes, mapo: bytes,
                                         originals: dict[str, Body], *,
                                         original_converted_mapb: bytes | None = None,
                                         original_converted_mapo: bytes | None = None) -> dict:
    """Fail closed if the converted map loses an original collider owner.

    MAPB supplies instance placement; MAD supplies a model-local shape. With
    the optional pre-FMEP source buffers, require byte identity for *every*
    obstacle instance record and MAPO entry (pose, GUID, unknown fields and
    collider binding). Only the single terrain SHFB -> FMEP record may change.
    This proves converter preservation, not native game actor-matrix parity.
    """
    mb, mo = MapB(mapb), MapO(mapo)
    if mb.rec_n != mo.ent_n:
        raise ValueError('Heigen MAPB/MAPO placement roster mismatch')
    source_models = {name.split('.', 1)[0] for name in originals}
    if source_models != set(HEIGEN_SOURCE_PLACEMENT_COUNTS):
        raise ValueError('Heigen exact source collider model roster mismatch')
    counts = Counter()
    ground = 0
    for i in range(mb.rec_n):
        model = mb.def_name(mb.def_index(i)).split('.', 1)[0].lower()
        if model == 'sk_heigen02_fld2mgrid':
            ground += 1
        elif model in source_models:
            counts[model] += 1
        else:
            raise ValueError(f'Heigen MAPB record {i}: unowned collider model {model}')
        if mo.ent_str(i, 0x14):
            raise ValueError(f'Heigen MAPO record {i}: unexpected explicit collision binding')
    if ground != 1 or dict(counts) != HEIGEN_SOURCE_PLACEMENT_COUNTS:
        raise ValueError('Heigen original 265 MAPB collider placements changed')
    preserved = False
    original_digest = None
    if (original_converted_mapb is None) != (original_converted_mapo is None):
        raise ValueError('Heigen original placement snapshot is incomplete')
    if original_converted_mapb is not None:
        source_b, source_o = MapB(original_converted_mapb), MapO(original_converted_mapo)
        if source_b.rec_n != mb.rec_n or source_o.ent_n != mo.ent_n:
            raise ValueError('Heigen source/converted MAPB/MAPO instance count drift')
        # The EDF4.1->EDF6 structural MAPB/MAPO conversion has already
        # happened for BOTH snapshots. FMEP edits must not reinterpret a
        # position, Euler angle, GUID, flags, MAPO binding or unknown field.
        # The record-level byte identity also checks them if we do not yet
        # know the runtime meaning of every field.
        digest = sha256()
        matched = 0
        for i in range(mb.rec_n):
            before_model = source_b.def_name(source_b.def_index(i)).split('.', 1)[0].lower()
            after_model = mb.def_name(mb.def_index(i)).split('.', 1)[0].lower()
            if before_model == 'sk_heigen02_fld2mgrid':
                if after_model != 'sk_heigen02_fld2mgrid' or i != 0:
                    raise ValueError('Heigen FMEP ground record/owner identity drift')
                continue
            if before_model != after_model or before_model not in HEIGEN_SOURCE_PLACEMENT_COUNTS:
                raise ValueError(f'Heigen source collider placement {i}: model binding drift')
            prior, actual = source_b.record(i), mb.record(i)
            if prior != actual:
                raise ValueError(f'Heigen source collider placement {i}: MAPB pose/GUID/flags drift')
            prior_o, actual_o = source_o.ent(i), mo.ent(i)
            if prior_o != actual_o:
                raise ValueError(f'Heigen source collider placement {i}: MAPO resource/owner drift')
            # The serialized fields are not released (retail source private).
            digest.update(struct.pack('<I', i))
            digest.update(prior)
            digest.update(prior_o)
            matched += 1
        if matched != 265:
            raise ValueError('Heigen original static placement preservation incomplete')
        preserved = True
        original_digest = digest.hexdigest()
    triangles_by_model = {name.split('.', 1)[0]: len(body.triangles)
                          for name, body in originals.items()}
    instanced_faces = sum(counts[name] * triangles_by_model[name] for name in counts)
    return {
        'source_mapb_placement_records': mb.rec_n,
        'ground_records': ground,
        'source_static_object_placements': sum(counts.values()),
        'source_model_placement_counts': dict(sorted(counts.items())),
        'source_collider_triangles_across_placed_instances': instanced_faces,
        'all_placed_object_models_have_exact_source_mad_colliders': True,
        'exact_source_MAPB_MAPO_static_placement_bytes_preserved': preserved,
        'source_static_placement_record_digest_sha256': original_digest,
        'active_runtime_collision_filter_qualified': False,
        'per_instance_world_transforms_qualified': False,
        'navmesh_agent_qualified': False,
    }


def heigen_exact_source_static_bodies(original_hkt: bytes) -> dict[str, Body]:
    """Return the three R80/R98 source-qualified static body templates.

    The return value contains no placement guesses; local MAD motionState is
    applied once, as in R98. Unknown/changed original HKT fails closed.
    """
    if sha256(original_hkt).hexdigest() != HEIGEN_SOURCE_HKT_SHA256:
        raise ValueError("Heigen original collision.hkt identity changed")
    reader, original = e41_bodies(original_hkt)
    if len(original) != 8:
        raise ValueError("Heigen original eight-body inventory changed")
    selected = {}
    for source in original:
        if source.name not in HEIGEN_STATIC_TRIANGLES:
            continue
        if source.name in selected:
            raise ValueError("duplicate source static collider name")
        motion, matrix, issue = _motion_state(reader, source, resolved_object)
        if issue is not None or motion != 5 or matrix is None:
            raise ValueError(f"{source.name}: original static motionState unresolved")
        triangles = _local_tris(reader, source)
        if len(triangles) != HEIGEN_STATIC_TRIANGLES[source.name]:
            raise ValueError(f"{source.name}: original collision triangles changed")
        placed = np.asarray([[_xform(point, matrix) for point in tri]
                             for tri in triangles], dtype=np.float64)
        if placed.shape != (len(triangles), 3, 3) or not np.isfinite(placed).all():
            raise ValueError(f"{source.name}: invalid original collider vertices")
        selected[source.name] = Body(source.name, placed)
    if set(selected) != set(HEIGEN_STATIC_TRIANGLES):
        raise ValueError("Heigen source collision body selection incomplete")
    if sum(len(body.triangles) for body in selected.values()) != 845:
        raise ValueError("Heigen R98 source collision triangle total mismatch")
    return selected
