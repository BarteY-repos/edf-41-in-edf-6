#!/usr/bin/env python3
"""Integrated EDF6 Map Tools fresh-navmesh product pipeline.

This module closes the source-integration gap that existed after V21/V22 while
historical V12 downstream sources were temporarily unavailable.  It composes:

  V20 polygonization -> V19 clustering -> recovered V12 graph costs ->
  recovered V12 active clearance -> recovered V12 HKT -> neutral NVMD

for the single-tile path, and exposes the recovered V12 automatic multi-tile
bundle path (which now automatically uses the retained V19 clustering module).

Mapper intent stays explicit.  An optional source-classified single-tile
active B/C path requires complete external face/owner evidence and exact
Havok geometry.  The pipeline never guesses C membership or general gap+step.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any, Hashable, Sequence

from fresh_navmesh_ir import BakeOptions
from fresh_navmesh_cluster import ClusterSettings
from fresh_navmesh_forward_pipeline import ForwardNavMeshResult, build_forward_navmesh
from fresh_navmesh_diagnostics import DiagnosticPolicy, analyze_forward_navmesh
from fresh_navmesh_graph_cost import generate_internal_hierarchy_graph_costs
from fresh_navmesh_clearance import build_clearance_seed_data
from fresh_navmesh_hkt_core import build_structural_core, validate_roundtrip
from fresh_navmesh_nvmd import (
    build_no_active_modifier_nvmd, build_explicit_modifier_nvmd,
    report as nvmd_report, decode_profile as decode_nvmd_profile,
)
from active_nvmd_c_face_links import (
    native_c_from_active_and_prefix, classify_source_faces_to_c_indices,
    check_structural_pair_hkt_c_indices,
)
from fresh_navmesh_autotile import build_autotiled_bundle

SCHEMA = "EDF6_FRESH_NAVMESH_PRODUCT_PIPELINE_V1"


@dataclass(frozen=True)
class SingleTileProductResult:
    forward: ForwardNavMeshResult
    hkt: bytes
    nvmd: bytes
    report: dict


@dataclass(frozen=True)
class SourceClassifiedActiveNAV:
    """Explicit source evidence to produce active one-tile HKT+NVMD.

    Native Havok B.float is generated from source physics only for exactly
    one body per MAPB owner. B state, C-prefix membership and per-face roles
    must be independently source-qualified; these fields are not inferred.
    """
    physics_hkt: bytes
    mapb: Any
    a_links: Sequence[int]
    b_states: Sequence[int]
    c_prefix_b: Sequence[int]
    face_owners: Sequence[tuple[str, int] | None]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_single_tile_product_bundle(
    vertices: Sequence[Sequence[float]],
    triangles: Sequence[Sequence[int]],
    *,
    placement_count: int,
    merge_groups: Sequence[Hashable] | None = None,
    bake_options: BakeOptions | None = None,
    cluster_settings: ClusterSettings | None = None,
    diagnostic_policy: DiagnosticPolicy | None = None,
    unsupported_transitions: Sequence[dict] = (),
    schema_path: Path | None = None,
    navmesh_variant: str | None = None,
    active_nav: SourceClassifiedActiveNAV | None = None,
    native_neutral_c: bool = False,
) -> SingleTileProductResult:
    """Build a fresh HKT+NVMD pair; active C is opt-in and source-classified.

    The returned HKT contains the V19 hierarchy partition, recovered V12
    internal hierarchy graph costs, and recovered V12 active clearance seed.
    V20 conservation and V22 mapper diagnostics are part of the same gate.
    """
    if placement_count < 0:
        raise ValueError("placement_count must be >= 0")
    if native_neutral_c and active_nav is not None:
        raise ValueError('native neutral C and explicitly active C are mutually exclusive')
    forward = build_forward_navmesh(
        vertices,
        triangles,
        merge_groups=merge_groups,
        bake_options=bake_options,
        cluster_settings=cluster_settings,
    )
    graph = generate_internal_hierarchy_graph_costs(forward.ir, forward.clusters)
    clearance = build_clearance_seed_data(forward.ir)
    explicit_face_data = None
    b_records = None
    c_rows = None
    if active_nav is not None:
        # Preserve the original neutral product path without loading optional
        # Havok shape decoders until source-owned active geometry is requested.
        from active_nvmd_b_from_physics import plan_unambiguous_b_heights
        a = tuple(active_nav.a_links)
        states = tuple(active_nav.b_states)
        if len(a) != placement_count or not states or len(active_nav.face_owners) != len(forward.ir.faces):
            raise ValueError("source active NAV owner/face count mismatch")
        active_owners = [i for i, v in enumerate(a) if v != 65535]
        if not active_owners:
            raise ValueError("empty active NAV owner set: use neutral profile")
        heights, _blocked = plan_unambiguous_b_heights(
            active_nav.physics_hkt, active_nav.mapb, active_owners,
            fail_on_blocked=True,
        )
        b_records = [(state, 0.) for state in states]
        for owner in active_owners:
            bi = a[owner]
            if not isinstance(bi, int) or not 0 < bi < len(states) or states[bi] not in (1, 2):
                raise ValueError("active A→B state/index not source-qualified")
            b_records[bi] = (states[bi], heights[owner])
        c_rows = native_c_from_active_and_prefix(
            [a[owner] for owner in active_owners], active_nav.c_prefix_b)
        explicit_face_data = classify_source_faces_to_c_indices(
            a_links=a, b_records=b_records, c_rows=c_rows,
            face_owners=active_nav.face_owners,
        )
    hkt, hkt_report = build_structural_core(
        forward.ir,
        schema_path,
        clusters=forward.clusters,
        clearance_seed=clearance,
        graph_costs=graph,
        navmesh_variant=navmesh_variant,
        source_c_face_indices=explicit_face_data,
    )
    roundtrip = validate_roundtrip(
        forward.ir,
        hkt,
        clusters=forward.clusters,
        clearance_seed=clearance,
        graph_costs=graph,
        source_c_face_indices=explicit_face_data,
    )
    if active_nav is None:
        if native_neutral_c:
            # The retained V12 2-row compatibility NVMD has C[1]=(0,0,0),
            # whereas the freshly authored HKT faceData is 1. R139's native
            # 3-row neutral profile supplies C[1]=(0,0,1) without guessing
            # any active owner, B state or source face semantic classification.
            nvmd = build_explicit_modifier_nvmd(
                a_links=(65535,) * placement_count,
                b_records=((0, 0.),),
                c_rows=native_c_from_active_and_prefix((), ()),
                tile_uids=(0,),
            )
            pair_gate = check_structural_pair_hkt_c_indices(hkt, nvmd)
            nav_report = nvmd_report(nvmd)
            nav_report['native_neutral_C_face_linkage'] = pair_gate
            nav_report['status'] = 'NATIVE_THREE_ROW_NEUTRAL_C_STRUCTURAL_ONLY'
        else:
            nvmd = build_no_active_modifier_nvmd(placement_count=placement_count, tile_count=1)
            nav_report = nvmd_report(nvmd)
    else:
        nvmd = build_explicit_modifier_nvmd(
            a_links=tuple(active_nav.a_links), b_records=b_records,
            c_rows=c_rows, tile_uids=(0,),
        )
        pair_gate = check_structural_pair_hkt_c_indices(hkt, nvmd)
        dec = decode_nvmd_profile(nvmd)
        nav_report = {
            'status': 'EXPLICIT_SOURCE_CLASSIFIED_ACTIVE_BC__STRUCTURAL_NOT_RUNTIME_QUALIFIED',
            'bytes': len(nvmd), 'sha256': _sha(nvmd),
            'counts': {k: len(dec[k]) for k in ('A', 'B', 'C', 'D')},
            'source_Havok_single_body_B_generated': len(active_owners),
            'HKT_C_face_linkage': pair_gate,
            'C_prefix_membership_and_face_labels_provided_by_source': True,
            'automated_C_classification_proven': False,
            'NPC_EDF6_runtime_qualified': False,
        }
    diagnostics = analyze_forward_navmesh(
        forward,
        source_merge_groups=merge_groups,
        policy=diagnostic_policy,
        unsupported_transitions=unsupported_transitions,
    )
    status = "PASS" if diagnostics["pass"] else "POLICY_FAIL"
    report = {
        "schema": SCHEMA,
        "status": status,
        "pipeline": [
            "V20_CHECKED_POLYGONIZATION",
            "FRESH_NAVMESH_IR_V2",
            "V19_NATIVE_LIKE_CLUSTERING",
            "V12_INTERNAL_HIERARCHY_GRAPH_COST",
            "V12_ACTIVE_CLEARANCE_SEED",
            "V12_HKT_STRUCTURAL_CORE",
            "R138_R139_SOURCE_CLASSIFIED_ACTIVE_NVMD" if active_nav is not None
            else "R144_NATIVE_NEUTRAL_C_NVMD" if native_neutral_c else "V12_NEUTRAL_NVMD",
            "V22_MAPPER_DIAGNOSTICS",
        ],
        "single_tile": True,
        "placement_count": int(placement_count),
        "forward": forward.to_dict(),
        "diagnostics": diagnostics,
        "graph": {
            "clusters": int(graph.cluster_count),
            "directed_edges": len(graph.edges),
        },
        "clearance": {
            "face_offsets": len(clearance.face_offsets),
            "serialized_data_bytes": (
                len(clearance.edge_pair_clearances)
                + 2 * len(clearance.mcp_data)
                + len(clearance.vertex_clearances)
            ),
            "pair_bytes": len(clearance.edge_pair_clearances),
            "mcp_entries": len(clearance.mcp_data),
            "vertex_bytes": len(clearance.vertex_clearances),
        },
        "hkt": {
            "bytes": len(hkt),
            "sha256": _sha(hkt),
            "roundtrip": roundtrip,
            "writer": hkt_report,
        },
        "nvmd": nav_report,
        "runtime_qualification": {
            "v12_v16_basic_authored_navigation": "RUNTIME_PASS_ON_PRIOR_FORWARD_TOPOLOGY",
            "v19_v20_plus_v12_combined_bytes": "OFFLINE_INTEGRATED__DIRECT_RUNTIME_PENDING",
            "terrain_physical_profile": "V16_RUNTIME_PASS_TERRAIN_WALKABLE_V1",
            "explicit_active_NAV": (
                "OFFLINE_STRUCTURAL_ONLY__NO_EDF6_NPC_RUNTIME_QUALIFICATION"
                if active_nav is not None else "NOT_ENABLED"
            ),
            "native_neutral_C": (
                'OFFLINE_STRUCTURAL_ONLY__NO_NPC_RUNTIME_QUALIFICATION'
                if native_neutral_c else 'NOT_ENABLED'
            ),
        },
        "fail_closed": {
            "active_nvmd_modifiers": active_nav is None,
            "automatic_C_face_classification": True,
            "general_gap_step_combined": True,
            "geometry_role_inference": True,
        },
    }
    return SingleTileProductResult(forward, hkt, nvmd, report)


def build_multitile_product_bundle(
    vertices: Sequence[Sequence[float]],
    triangles: Sequence[Sequence[int]],
    *,
    placement_count: int,
    bake_options: BakeOptions | None = None,
    partition_settings=None,
    bounds=None,
    schema_path: Path | None = None,
    navmesh_variant: str | None = None,
):
    """Expose the recovered V12 authored-geometry -> multi-tile HKT/NVMD path.

    The V19 cluster module is resolved dynamically by the recovered V12 streaming
    stage, so this wrapper upgrades clustering without duplicating tiling logic.
    """
    hkt, nvmd, downstream = build_autotiled_bundle(
        vertices,
        triangles,
        placement_count=placement_count,
        bake_options=bake_options,
        partition_settings=partition_settings,
        bounds=bounds,
        schema_path=schema_path,
        navmesh_variant=navmesh_variant,
    )
    return hkt, nvmd, {
        "schema": SCHEMA,
        "status": "PASS",
        "single_tile": False,
        "pipeline": [
            "V12_AUTO_PARTITION_AND_CLIP",
            "FRESH_NAVMESH_POLYGON_IR",
            "V19_NATIVE_LIKE_CLUSTERING",
            "V12_INTERNAL_GRAPH_AND_ACTIVE_CLEARANCE",
            "V12_AUTO_STREAMING_SEAMS",
            "V12_MULTITILE_HKT_AND_NEUTRAL_NVMD",
        ],
        "downstream": downstream,
        "hkt": {"bytes": len(hkt), "sha256": _sha(hkt)},
        "nvmd": {"bytes": len(nvmd), "sha256": _sha(nvmd)},
        "runtime_qualification": "OFFLINE_INTEGRATED__MULTITILE_DIRECT_RUNTIME_PENDING",
    }


__all__ = [
    "SCHEMA",
    "SingleTileProductResult",
    "SourceClassifiedActiveNAV",
    "build_single_tile_product_bundle",
    "build_multitile_product_bundle",
]
