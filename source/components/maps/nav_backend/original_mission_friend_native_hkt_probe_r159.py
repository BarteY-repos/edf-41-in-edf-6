"""R159: real original MISSION.RMPA friend footpoints -> native HKT -> MAD routes.

This is a *private-source consumer* of R131/R157 and R147/R153/R156.
It never substitutes map.rmpa PvP controls, HKT centroids, or invented NPC
destinations for source-owned friendly spawns. All original XYZ stays in
memory; reports are source-safe and NEVER certify the live EDF6 agent.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass,replace
from hashlib import sha256
import math
import struct

import bvm41
import edf41dlc
import friend_spawn_contract_r131
import mission_nav_source_contract_r157 as source_map
import rmpa_legacy
from fresh_navmesh_hkt_core import decode_structural_core
from fresh_navmesh_nvmd import decode_profile
from native_hkt_spatial_anchors import NativeFaceLocator
from native_hkt_portal_width_routes import portal_graph_from_decoded
from native_hkt_source_capsule_corridor import OriginalTriangleGrid
from native_hkt_collision_aware_router import (
    SourceFacetTopology,route_avoiding_source_contacts,
    audit_shortcut_continuous_contacts,CONTACT_WALL,CONTACT_ROOF,
    WALL_ROOF_ALLOWED,STRICT_ALLOWED,
)


SCHEMA='EDF41_R159_ORIGINAL_MISSION_FRIEND_SPAWN_TO_NATIVE_SOURCE_HKT_CONTACT_ROUTE_V1'
MAX_MISSION_POINTS=20000
MAX_FRIEND_ANCHORS=256


class OriginalMissionNativeNavError(ValueError):
    pass


@dataclass(frozen=True)
class PrivateOriginalMissionFriendPoint:
    name:str
    source_id:int
    xyz:tuple[float,float,float]


@dataclass(frozen=True)
class PrivateOriginalMissionSource:
    pack:str
    mission_id:str
    map_name:str
    friends:tuple[PrivateOriginalMissionFriendPoint,...]
    original_point_count:int


def _sha(data:bytes)->str:
    return sha256(data).hexdigest()


def _selected_points(original_rmpa:bytes,required_names:list[str],expected_count:int):
    original,_=rmpa_legacy.decode5(original_rmpa)
    counts=Counter();selected={};total=0
    for section in original['points']['list']:
        for point_set in section.get('sets',[]):
            for point in point_set['items']:
                total+=1
                if total>MAX_MISSION_POINTS:
                    raise OriginalMissionNativeNavError('source mission point count outside bounded decoder')
                name=point['name']
                if name not in required_names:continue
                counts[name]+=1
                wire=point['pos']
                if len(wire)!=4 or any(not isinstance(x,bytes) or len(x)!=4 for x in wire):
                    raise OriginalMissionNativeNavError(f'{name}: original BE float32 point words malformed')
                xyz=tuple(struct.unpack('>f',word)[0] for word in wire[:3])
                if any(not math.isfinite(x) for x in xyz):
                    raise OriginalMissionNativeNavError(f'{name}: original source point XYZ nonfinite')
                selected[name]=PrivateOriginalMissionFriendPoint(name,point['id'],xyz)
    if total!=expected_count:
        raise OriginalMissionNativeNavError('source mission RMPA point count changed from R157')
    if any(counts[name]!=1 for name in required_names):
        raise OriginalMissionNativeNavError('source friend point absent or duplicated in original mission RMPA')
    return tuple(selected[name] for name in required_names)


def reconcile_original_source(row:dict,original_bvm:bytes,original_rmpa:bytes,
                              generated_ac:bytes,*,canonical_map_names):
    """Rebuild R131/R157 from raw source; compare SHA and source reports.

    The caller supplies the *real* mission's original BVM/RMPA and produced
    MISSION.AC, never an unverified published point list or map.rmpa.
    """
    for field,data in (('raw_bvm_sha256',original_bvm),
                       ('raw_rmpa_sha256',original_rmpa),
                       ('ac_sha256',generated_ac)):
        if row.get(field)!=_sha(data):
            raise OriginalMissionNativeNavError(f'{field}: wrong original mission build/source file')
    converted_bvm=bvm41.to_edf5(original_bvm,rewrite=bvm41.edf6_strings(edf41dlc.rewrite))
    converted_rmpa=rmpa_legacy.rmpa_from_legacy(original_rmpa)
    for field,data in (('converted_bvm_sha256',converted_bvm),
                       ('rmpa_sha256',converted_rmpa)):
        if row.get(field)!=_sha(data):
            raise OriginalMissionNativeNavError(f'{field}: current original mission conversion differs')
    friend=friend_spawn_contract_r131.inspect(converted_bvm,original_rmpa,converted_rmpa)
    if friend!=row.get('friend_spawn_contract'):
        raise OriginalMissionNativeNavError('R131 friend stack and original point source report changed')
    contract=source_map.inspect(original_bvm,converted_bvm,original_rmpa,
        generated_ac.decode('utf-8-sig'),friend,canonical_map_names=canonical_map_names)
    if contract!=row.get('mission_nav_source_contract'):
        raise OriginalMissionNativeNavError('R157 raw BVM Map / mission-RMPA provenance report changed')
    if (contract.get('source_map_status')!='STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC'
        or contract.get('source_map_is_one_of_canonical_16_original_families') is not True
        or contract.get('source_mission_map_and_RMPA_ready_for_native_HKT_probe') is not True):
        raise OriginalMissionNativeNavError('original mission has no source-qualified static friend point/HKT map candidate')
    names=contract['source_static_friend_spawns_uniquely_matching_mission_RMPA']
    if not isinstance(names,list) or len(names)>MAX_FRIEND_ANCHORS or len(set(names))!=len(names):
        raise OriginalMissionNativeNavError('original mission friend anchor count/identity invalid')
    points=_selected_points(original_rmpa,names,contract['source_original_mission_RMPA_named_points'])
    return PrivateOriginalMissionSource(row['pack'],row['id'],contract['source_map_name'],
                                        points,contract['source_original_mission_RMPA_named_points'])


def probe_on_native_hkt(source:PrivateOriginalMissionSource,hkt:bytes,nvmd:bytes,
                        grid:OriginalTriangleGrid,topology:SourceFacetTopology,
                        *,profile:str,max_anchor_vertical_delta_m:float,
                        selected_pair:tuple[str,str]|None=None,
                        radius:float|None=None,height:float|None=None,
                        floor_gap:float|None=None,min_width_m:float|None=None,
                        contact_policy='wall_roof_only'):
    """Actually anchor source NPC starts and optionally route an explicit pair.

    HKT/NVMD & original MAD must be verified as belonging to `source.map_name`
    by the caller (R160 locks real Hornetcave source/profile SHA). No NPC
    goal is inferred from mere friend spawn names; a pair must be explicit.
    """
    if profile not in ('LOW','HIGH'):
        raise OriginalMissionNativeNavError('native HKT profile must be LOW/HIGH')
    if (not math.isfinite(max_anchor_vertical_delta_m) or
        not 0<=max_anchor_vertical_delta_m<=.05):
        raise OriginalMissionNativeNavError('explicit original mission Y reprojection bound must be <=5cm')
    if topology.grid is not grid:
        raise OriginalMissionNativeNavError('original MAD source facet topology does not own the supplied geometry')
    root=decode_structural_core(hkt)
    native=decode_profile(nvmd)
    locator=NativeFaceLocator(root)
    widths=portal_graph_from_decoded(root,native)
    anchored={};private_xyz={}
    for point in source.friends:
        try:
            face=locator.unique_support(point.xyz,max_vertical_delta_m=max_anchor_vertical_delta_m)
            owner=grid.native_face_source_owner(locator.faces[face.global_face])
        except ValueError as error:
            raise OriginalMissionNativeNavError(
                f'{point.name}: not supported by unique original-source HKT/MAD surface: {error}') from error
        if owner is None:
            raise OriginalMissionNativeNavError(
                f'{point.name}: native HKT face has no unique original MAD facet owner')
        anchored[point.name]={'source_point_name':point.name,'source_point_id':point.source_id,
            'original_native_HKT_face':face.global_face,'original_native_HKT_tile':face.tile,
            'source_Y_to_native_surface_delta_m':round(face.vertical_delta_m,8),
            'native_face_unique_original_MAD_facet_witness':True}
        private_xyz[point.name]=point.xyz
    result={'schema':SCHEMA,'pack':source.pack,'id':source.mission_id,
        'source_map_name':source.map_name,'native_profile':profile,
        'original_mission_RMPA_point_count':source.original_point_count,
        'source_friend_spawn_point_count':len(source.friends),
        'source_friend_spawn_points_native_HKT_and_original_MAD_anchored':len(anchored),
        'source_friend_spawn_anchors':[anchored[p.name] for p in source.friends],
        'input_original_Y_reprojection_tolerance_m':max_anchor_vertical_delta_m,
        'actual_original_NPC_spawn_coordinates_in_report':False,
        'map_rmpa_PvP_points_used':False,'HKT_centroids_substituted_for_original_NPC_spawns':False,
        'EDF6_live_agent_filter_pose_step_headroom_ground_ray_qualified':False,
        'EDF6_NPC_move_recruit_follow_and_gameplay_tested':False,
        'contact_aware_route':None}
    if selected_pair is None:
        result['status']='ORIGINAL_MISSION_FRIEND_POINTS_ANCHORED__NO_SCRIPTED_ROUTE_INFERRED'
        return result
    if (not isinstance(selected_pair,tuple) or len(selected_pair)!=2 or
        selected_pair[0]==selected_pair[1] or
        any(name not in private_xyz for name in selected_pair)):
        raise OriginalMissionNativeNavError('explicit pair must be two distinct source-confirmed friend spawns')
    if any(v is None for v in (radius,height,floor_gap,min_width_m)):
        raise OriginalMissionNativeNavError('explicit diagnostic radius/height/floor gap/portal width are required')
    solution,metrics=route_avoiding_source_contacts(root,widths,locator,grid,topology,
        private_xyz[selected_pair[0]],private_xyz[selected_pair[1]],
        radius=radius,height=height,floor_gap=floor_gap,min_width_m=min_width_m,
        contact_policy=contact_policy,
        max_anchor_vertical_delta_m=max_anchor_vertical_delta_m)
    route={'original_source_friend_pair_names':list(selected_pair),
        'diagnostic_unqualified_agent_radius_m':radius,
        'diagnostic_unqualified_agent_height_m':height,
        'diagnostic_floor_gap_m':floor_gap,
        'native_portal_min_horizontal_span_m':min_width_m,
        **metrics}
    if solution is not None:
        checked=replace(solution.corridor,simplified_xyz=solution.contact_checked_xyz)
        audit=audit_shortcut_continuous_contacts(checked,locator.faces,grid,topology,radii=(radius,))
        after=audit['by_diagnostic_radius'][str(radius)]
        excluded=frozenset((CONTACT_WALL,CONTACT_ROOF)) if contact_policy=='wall_roof_only' else (
            frozenset((CONTACT_WALL,CONTACT_ROOF))|
            frozenset(kind for kind in after['contact_pairs_by_original_MAD_relation']
                      if kind not in STRICT_ALLOWED))
        if any(after['contact_pairs_by_original_MAD_relation'].get(kind,0) for kind in excluded):
            raise OriginalMissionNativeNavError('R156 independent original MAD final-waypoint contact gate failed')
        route.update({'original_source_contact_aware_HKT_face_hops':len(solution.corridor.face_path)-1,
            'original_source_contact_checked_final_XYZ_waypoints':len(solution.contact_checked_xyz),
            'independently_rechecked_final_source_HKT_face_legs':after['original_HKT_face_legs_continuously_swept'],
            'independently_rechecked_final_original_MAD_wall_or_roof_contacts':0,
            'original_source_contact_checked_route_length_m':round(
                sum(math.dist(a,b) for a,b in zip(solution.contact_checked_xyz,solution.contact_checked_xyz[1:])),4)})
    result['contact_aware_route']=route
    result['status']=('ORIGINAL_MISSION_FRIEND_PAIR_CONTACT_AWARE_HKT_ROUTE_FOUND__GAMEPLAY_UNKNOWN'
                      if solution is not None else 'SOURCE_CONTACT_POLICY_NO_ROUTE__NOT_EDF6_NPC_FAILURE')
    return result
