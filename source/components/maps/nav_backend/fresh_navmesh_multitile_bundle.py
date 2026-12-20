"""Structural HKT/NVMD writer for neutral and explicitly classified multi-tile input."""
from __future__ import annotations
from dataclasses import replace
import struct
import hashlib
from pathlib import Path
from typing import Sequence

from fresh_navmesh_multitile import TileSpec, SeamSpec, build_multitile_structural
from fresh_navmesh_nvmd import (
    build_no_active_modifier_nvmd, build_explicit_modifier_nvmd,
    decode_profile, report as nvmd_report,
)
from fresh_navmesh_hkt_core import decode_structural_core
from active_nvmd_c_face_links import native_c_from_active_and_prefix

SCHEMA="EDF6_FRESH_NAVMESH_MULTITILE_STRUCTURAL_BUNDLE_V1"


def _as_list(x):
    if x is None: return []
    if isinstance(x,list): return x
    if isinstance(x,dict): return [x]
    return [x]


def prepare_tiles(tiles, placement_count, active, native_neutral_c):
    if any(t.source_c_face_indices is not None for t in tiles):
        raise ValueError('Provide a single explicit source plan, not loose face indices')
    if active is None:
        return tiles
    from active_nav_multitile import BoundSource, tile_key
    if (native_neutral_c or not isinstance(active, BoundSource) or
            active.placement_count != placement_count or not 1 <= len(active.a_links) <= placement_count or active.tile_keys != tuple(map(tile_key, tiles))):
        raise ValueError('Active plan does not match final tile order or placement table')
    result = []
    for tile, indices in zip(tiles, active.indices, strict=True):
        if any(type(x) is not int or not 0 < x < len(active.rows) for x in indices):
            raise ValueError('Out of range C face index')
        bound = replace(tile, source_c_face_indices=indices)
        bound.validate()
        result.append(bound)
    return tuple(result)


def verify_tile(tile, nav, count):
    ir = tile.ir
    fd = _as_list(nav.get('faceData'))
    expected = tile.source_c_face_indices
    if expected is None:
        expected = (1,)*len(ir.faces)
    if tuple(fd) != expected or any(not 0 < x < count for x in fd):
        raise AssertionError('HKT faceData / final tile C indices mismatch')
    vertices = nav['vertices']
    if vertices and isinstance(vertices[0], (float,int)):
        vertices = [vertices]
    for v, ref in zip(vertices,ir.vertices,strict=True):
        if struct.pack('<3f',*v[:3]) != struct.pack('<3f',*ref):
            raise AssertionError('HKT tile vertices reordered')
    cursor = 0
    for got, face, cluster in zip(_as_list(nav['faces']),ir.faces,tile.cluster_indices,strict=True):
        if (got['startEdgeIndex'],got['numEdges'],got['clusterIndex']) != (cursor,len(face.vertices),cluster):
            raise AssertionError('HKT face order changed')
        cursor += len(face.vertices)
    for edge, ref in zip(_as_list(nav['edges']),ir.half_edges,strict=True):
        if (edge['a'],edge['b']) != (ref.start,ref.end):
            raise AssertionError('HKT face vertex cycle changed')
    if cursor != len(ir.half_edges) or _as_list(nav['edgeData']) != [0]*cursor:
        raise AssertionError('HKT edge sentinel mismatch')
    return len(fd)


def build_multitile_bundle(
    tiles:Sequence[TileSpec],
    seams:Sequence[SeamSpec],
    *,
    placement_count:int,
    schema_path:Path|None=None,
    navmesh_variant:str|None=None,
    native_neutral_c:bool=False,
    active=None,
):
    tiles = prepare_tiles(tiles, placement_count, active, native_neutral_c)
    hkt,hrep=build_multitile_structural(tiles,seams,schema_path,navmesh_variant=navmesh_variant)
    uids=tuple(int(t.uid) for t in tiles)
    nvmd=(
        build_explicit_modifier_nvmd(a_links=active.a_links, b_records=active.b_records,
                                     c_rows=active.rows, tile_uids=uids)
        if active is not None else
        build_explicit_modifier_nvmd(
            a_links=(65535,)*placement_count, b_records=((0,0.),),
            c_rows=native_c_from_active_and_prefix((),()),tile_uids=uids)
        if native_neutral_c else
        build_no_active_modifier_nvmd(placement_count=placement_count,tile_uids=uids)
    )
    nd=decode_profile(nvmd)
    if nd['D']!=list(uids):
        raise AssertionError('NVMD Section D / HKT tile UID order mismatch')
    target_c=(0,0,1) if native_neutral_c else (0,0,0)
    if active is not None:
        if (tuple(nd['A']),tuple(nd['B']),tuple(nd['C'])) != (active.a_links,active.b_records,active.rows):
            raise AssertionError('Active A/B/C readback mismatch')
    elif len(nd['C'])<=1 or tuple(nd['C'][1])!=target_c:
        raise AssertionError('neutral NVMD Section C row 1 contract missing')
    if native_neutral_c and nd['C']!=[(65535,65535,65535),(0,0,1),(0,0,0)]:
        raise AssertionError('native neutral NVMD must have exact three C rows')

    root=decode_structural_core(hkt)
    navs=[v['variant'] for v in _as_list(root.get('namedVariants')) if str(v.get('className','')).rstrip('\0')=='hkaiNavMesh']
    if len(navs)!=len(tiles):
        raise AssertionError('HKT navmesh variant count / tile count mismatch')
    fd_count = sum(verify_tile(t,nav,len(nd['C'])) for t,nav in zip(tiles,navs,strict=True))
    summary = nvmd_report(nvmd)
    if active is not None:
        summary.update(status='EXPLICIT_ACTIVE_STRUCTURAL_ONLY', sections={
            'A':'MAPB ordinal to B', 'B':'Explicit state and height',
            'C':'Support, obstruction, cost', 'D':'Streaming UIDs'},
            remaining_semantic_gap='Source classification and gameplay qualification')
    elif native_neutral_c:
        summary['sections']['C'] = 'Three native neutral rows'
    rep={
        'schema':SCHEMA,
        'status':'OFFLINE_STRUCTURAL_MULTITILE_PAIR_PASS__NOT_RUNTIME_CANDIDATE',
        'hkt':{
            'bytes':len(hkt),
            'sha256':hashlib.sha256(hkt).hexdigest(),
            'profile':hrep,
        },
        'nvmd':summary,
        'cross_file_invariants':{
            'hkt_navmesh_variants':len(navs),
            'nvmd_section_d':nd['D'],
            'ordered_tile_uids':list(uids),
            'variant_count_matches_section_d':len(navs)==len(nd['D']),
            'section_d_matches_streaming_uids_in_variant_order':nd['D']==list(uids),
            'active_source':active is not None,
            'neutral_face_data_index':None if active else 1,
            'neutral_section_c_row_1':None if active else list(nd['C'][1]),
            'native_three_row_neutral_C_opt_in':bool(native_neutral_c),
            'face_data_entries_checked':fd_count,
            'face_data_all_valid':True,
        },
        'runtime_blockers':{
            'automatic_tile_partition':'SOURCE_OWNED_OUTDOOR_PARTITION_AND_AUTOTILE_PIPELINE_AVAILABLE__THIS_LOW_LEVEL_API_ACCEPTS_FINAL_TILES',
            'cluster_partition':'CLOSED_OFFLINE_FORWARD__HIGHER_LEVEL_AUTO_LAYER_AVAILABLE',
            'representative_face_exact_selection':'CLOSED_OFFLINE_FORWARD__NATIVE_REVERSE_NUMERIC_RESIDUALS',
            'internal_graph_cost_generation':'CLOSED_OFFLINE_HIGHER_LEVEL__EXPLICIT_AT_MULTITILE_WIRE_API',
            'seam_graph_cost_generation':'CLOSED_OFFLINE_HIGHER_LEVEL__EUCLIDEAN_NODE_DISTANCE_AUTO_LAYER__EXPLICIT_AT_THIS_LOW_LEVEL_API',
            'native_walkability_surface_classification':'CLOSED_OFFLINE_UPWARD_ONLY_NO_GLOBAL_SLOPE_CUTOFF__STEP_GAP_SUBSETS_AVAILABLE',
            'active_nvmd_modifier_bake':'EXPLICIT_SOURCE_PLAN' if active else 'NEUTRAL',
            'fresh_edf6_ai_runtime':'NOT_TESTED',
        },
        'source_or_native_payload_bytes_copied':False,
    }
    return hkt,nvmd,rep

__all__=['build_multitile_bundle']

