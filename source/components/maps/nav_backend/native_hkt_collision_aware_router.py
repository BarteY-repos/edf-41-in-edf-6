#!/usr/bin/env python3
"""R151–R153: R149 shortcut swept contacts, source facet seams, and 3D reroutes.

R151 decomposes each R149 surface-certified shortcut back into the *actual*
crossed original HKT faces and continuously sweeps the same R150 capsule.
R152 classifies original MOPP contact triangles using exact shared source
edges, never hiding unrelated upward surfaces behind a generic floor label.
R153 searches a directed-portal state graph where the arrival portal matters:
it rejects wall/roof or stricter original-source contacts *before* choosing a
new real HKT face path and verifies its R149 full raw corridor afterwards.

All dimensions remain explicitly diagnostic; never qualified EDF6 NPC filters,
mission BVM spawn positions, or an installable/generated HKT.
"""
from __future__ import annotations

from collections import Counter,defaultdict
from dataclasses import dataclass
from heapq import heappop,heappush
import math

from native_hkt_corridor_waypoints import (
    NativeCorridorPath,PhysicalPortal,_face_segment_supported,
    _supported_shortcut,_xz_intersection_t,physical_portals_from_hkt,
    corridor_for_native_face_path,
)
from native_hkt_source_capsule_corridor import (
    OriginalTriangleGrid,NativeSourceCapsuleError,HEIGHT_M,FLOOR_GAP_M,
)
from native_hkt_spatial_anchors import NativeFaceLocator
from native_hkt_portal_width_routes import NativePortalWidthGraph

CONTACT_COPLANAR_SEAM='source_coplanar_shared_edge_floor_seam'
CONTACT_INCLINED_SEAM='source_inclined_shared_edge_floor_seam'
CONTACT_OTHER_UP='other_original_upward_facet'
CONTACT_WALL='original_wall_or_steep_slope'
CONTACT_ROOF='original_downward_roof'
STRICT_ALLOWED=frozenset((CONTACT_COPLANAR_SEAM,))
WALL_ROOF_ALLOWED=frozenset((CONTACT_COPLANAR_SEAM,CONTACT_INCLINED_SEAM,CONTACT_OTHER_UP))
MAX_SOURCE_EDGES=120000
MAX_ROUTE_EXPANSIONS=40000
MAX_ROUTE_PROBES=80000
EPS=1.e-8


class CollisionRouteError(NativeSourceCapsuleError):
    pass


class SourceFacetTopology:
    """Exact 3D manifold source-MAD edges, no projected-XZ faux neighbors."""

    def __init__(self,grid:OriginalTriangleGrid):
        self.grid=grid
        by_edge=defaultdict(list)
        for fid,tri in enumerate(grid.triangles):
            for k in range(3):
                key=tuple(sorted((tri[k],tri[(k+1)%3])))
                by_edge[key].append(fid)
                if len(by_edge)>MAX_SOURCE_EDGES:
                    raise CollisionRouteError('original static facet-edge index budget exceeded')
                if len(by_edge[key])>2:
                    raise CollisionRouteError('non-manifold source MOPP facet edge')
        graph=[set() for _ in grid.triangles]
        for shared in by_edge.values():
            if len(shared)==2:
                a,b=shared
                if a==b:raise CollisionRouteError('one original facet duplicated its own edge')
                graph[a].add(b);graph[b].add(a)
        self.adjacent=tuple(frozenset(g) for g in graph)
        self.unique_edges=len(by_edge)
        self.closed_two_owner_edges=sum(len(row)==2 for row in by_edge.values())
        self.boundary_edges=self.unique_edges-self.closed_two_owner_edges
        # Explicit angle, not same XZ/height. Normals are source 3D normals.
        self.normals=tuple(self._normal(tri) for tri in grid.triangles)

    @staticmethod
    def _normal(tri):
        a,b,c=tri
        u=[b[i]-a[i] for i in range(3)]
        v=[c[i]-a[i] for i in range(3)]
        n=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
        m=math.sqrt(sum(x*x for x in n))
        return tuple(x/m for x in n) if m>1.e-12 else (0.,0.,0.)

    def classify_contact(self,support_id:int,other_id:int):
        if not 0<=support_id<len(self.adjacent) or not 0<=other_id<len(self.adjacent):
            raise CollisionRouteError('unknown exact original MOPP triangle identity')
        if support_id==other_id:
            raise CollisionRouteError('own original support facet cannot count as contact')
        ny=self.grid.normals[other_id]
        if ny<=-.70:return CONTACT_ROOF
        if ny<.70:return CONTACT_WALL
        if other_id not in self.adjacent[support_id]:return CONTACT_OTHER_UP
        similarity=sum(a*b for a,b in zip(self.normals[support_id],self.normals[other_id]))
        return CONTACT_COPLANAR_SEAM if similarity>=.99 else CONTACT_INCLINED_SEAM


@dataclass(frozen=True)
class NativeFaceLeg:
    simplified_leg_index: int
    native_face_id: int
    start_xyz: tuple[float,float,float]
    end_xyz: tuple[float,float,float]


@dataclass(frozen=True)
class CollisionAwareRoute:
    corridor: NativeCorridorPath
    contact_checked_xyz: tuple[tuple[float,float,float],...]
    search_expansions: int
    original_triangle_distance_tests: int
    unique_portal_states_discovered: int
    rejected_source_contact_segments: int
    excluded_ambiguous_source_faces: int
    shortcuts_rejected_by_original_MAD_contact: int
    contact_policy: str
    source_contact_free_not_EDF6_clearance: bool=True


def _shortcut_raw_indices(corridor:NativeCorridorPath,faces):
    """Locate R149 shortcut waypoints without guessing through duplicates."""
    raw=corridor.raw_xyz;short=corridor.simplified_xyz
    if (len(raw)!=len(corridor.face_path)+1 or
        len(corridor.portals)+1!=len(corridor.face_path) or
        len(short)<2 or short[0]!=raw[0] or short[-1]!=raw[-1]):
        raise CollisionRouteError('R149 native shortcut route/portal ownership missing')
    used=[0];at=0
    source_faces=tuple(faces[i] for i in corridor.face_path)
    for point in short[1:]:
        choices=[k for k in range(at+1,len(raw)) if raw[k]==point and
                 _supported_shortcut(source_faces,corridor.portals,raw,at,k)]
        if len(choices)!=1:
            raise CollisionRouteError('shortcut waypoint has ambiguous original raw HKT portal witnesses')
        at=choices[0];used.append(at)
    if used[-1]!=len(raw)-1:
        raise CollisionRouteError('R149 shortcut did not cover its complete face path')
    return tuple(used)


def _jump_face_legs(corridor,faces,i,j,simplified_id):
    """Return the true source-owned native face subintervals for one jump."""
    if not 0<=i<j<len(corridor.raw_xyz):
        raise CollisionRouteError('invalid raw native waypoint jump indices')
    legs=[]
    p,q=corridor.raw_xyz[i],corridor.raw_xyz[j]
    times=[0.]
    for k in range(i,j-1):
        t=_xz_intersection_t(p,q,corridor.portals[k])
        if t is None or t<times[-1]-EPS or t>1.+EPS:
            raise CollisionRouteError('R149 shortcut crosses source-native portals out of order')
        times.append(max(0.,min(1.,t)))
    times.append(1.)
    if len(times)-1!=j-i:
        raise CollisionRouteError('R149 shortcut native face partition count drift')
    for offset,(lo,hi) in enumerate(zip(times,times[1:])):
        a=tuple((1-lo)*p[d]+lo*q[d] for d in range(3))
        b=tuple((1-hi)*p[d]+hi*q[d] for d in range(3))
        face_id=corridor.face_path[i+offset]
        if not _face_segment_supported(faces[face_id],p,q,lo,hi):
            raise CollisionRouteError('shortcut partition is outside source-native HKT face XYZ/Y')
        legs.append(NativeFaceLeg(simplified_id,face_id,a,b))
    return tuple(legs)


def source_supported_shortcut_face_legs(corridor:NativeCorridorPath,faces):
    """Partition continuous straight shortcuts at exact ordered HKT portals."""
    indices=_shortcut_raw_indices(corridor,faces)
    legs=[]
    for simplified_id,(i,j) in enumerate(zip(indices,indices[1:])):
        legs.extend(_jump_face_legs(corridor,faces,i,j,simplified_id))
    if len(legs)!=len(corridor.face_path):
        raise CollisionRouteError('real HKT face count lost when splitting R149 shortcut')
    return tuple(legs)


def contact_checked_shortcut_waypoints(corridor:NativeCorridorPath,faces,
        grid:OriginalTriangleGrid,topology:SourceFacetTopology,*,radius:float,
        contact_policy='wall_roof_only',height=HEIGHT_M,floor_gap=FLOOR_GAP_M,
        max_skip_faces=16):
    """Retain only R149 shortcuts whose *whole* original MAD sweep passes.

    Fall back to smaller exact portal jumps, finally to the raw HKT segments.
    Never return a short polyline whose wall/roof original-source contact
    exists just because its endpoints passed the capsule test.
    """
    if contact_policy not in ('wall_roof_only','strict_source_except_coplanar_seam'):
        raise CollisionRouteError('invalid source capsule shortcut policy')
    if not isinstance(max_skip_faces,int) or not 1<=max_skip_faces<=64:
        raise CollisionRouteError('unbounded contact shortcut lookahead')
    from source_nav_cave_capsule_sweep_r89 import capsule_swept_spine_surface
    capsule_swept_spine_surface(corridor.raw_xyz[:2],radius=radius,
                                height=height,floor_gap=floor_gap)
    allowed=WALL_ROOF_ALLOWED if contact_policy=='wall_roof_only' else STRICT_ALLOWED
    original_indices=_shortcut_raw_indices(corridor,faces)
    owners={fid:grid.native_face_source_owner(faces[fid]) for fid in set(corridor.face_path)}
    source_faces=tuple(faces[fid] for fid in corridor.face_path)
    rejected=0;tested=0;distance_checks=0;chosen=[0]
    for lo,hi in zip(original_indices,original_indices[1:]):
        at=lo
        while at<hi:
            accepted=None
            for end in range(min(hi,at+max_skip_faces),at,-1):
                if not _supported_shortcut(source_faces,corridor.portals,
                                           corridor.raw_xyz,at,end):
                    continue
                tested+=1;all_clear=True
                for leg in _jump_face_legs(corridor,faces,at,end,len(chosen)-1):
                    kinds,checks=_contact_kinds(grid,topology,
                        (leg.start_xyz,leg.end_xyz),owners[leg.native_face_id],
                        radius=radius,height=height,floor_gap=floor_gap)
                    distance_checks+=checks
                    if any(n and kind not in allowed for kind,n in kinds.items()):
                        all_clear=False;rejected+=1;break
                if all_clear:
                    accepted=end;break
            if accepted is None:
                raise CollisionRouteError('even the raw native HKT segment collides under source policy')
            chosen.append(accepted);at=accepted
    if chosen[-1]!=len(corridor.raw_xyz)-1:
        raise CollisionRouteError('contact-checked HKT path truncation')
    xyz=tuple(corridor.raw_xyz[k] for k in chosen)
    return xyz,{'source_contact_checked_XYZ_waypoints':len(xyz),
        'R149_surface_only_XYZ_waypoints':len(corridor.simplified_xyz),
        'raw_native_XYZ_waypoints':len(corridor.raw_xyz),
        'original_MAD_shortcut_attempts_checked':tested,
        'shortcut_attempts_rejected_due_to_original_source_contact':rejected,
        'original_MAD_shortcut_triangle_distance_tests':distance_checks,
        'whole_3D_shortcuts_swept_on_each_crossed_original_HKT_face':True,
        'active_EDF6_hknp_agent_filter_clearance_not_qualified':True}


def _contact_kinds(grid:OriginalTriangleGrid,topology:SourceFacetTopology,path,
                   support:int,*,radius:float,height:float,floor_gap:float):
    contacts,checks=grid.probe_source_segment(path,support,radius=radius,
                                              height=height,floor_gap=floor_gap)
    counts=Counter(topology.classify_contact(support,fid) for fid in contacts)
    return counts,checks


def audit_shortcut_continuous_contacts(corridor:NativeCorridorPath,faces,
        grid:OriginalTriangleGrid,topology:SourceFacetTopology,*,radii=(.25,.5,.75),
        height=HEIGHT_M,floor_gap=FLOOR_GAP_M):
    """Real R149 shortcut capsule audit. Public result excludes private XYZ."""
    if not radii or tuple(sorted(set(radii)))!=tuple(radii):
        raise CollisionRouteError('diagnostic radius series must be sorted and unique')
    legs=source_supported_shortcut_face_legs(corridor,faces)
    owners={fid:grid.native_face_source_owner(faces[fid]) for fid in set(corridor.face_path)}
    source_summary={}
    for rad in radii:
        total=Counter();short_contact=set();short_wall=set()
        for leg in legs:
            kinds,checks=_contact_kinds(grid,topology,(leg.start_xyz,leg.end_xyz),
                owners[leg.native_face_id],radius=rad,height=height,floor_gap=floor_gap)
            total['source_exact_triangle_distance_tests']+=checks
            total['original_HKT_face_legs_continuously_swept']+=1
            for kind,n in kinds.items():total[f'contact_pairs_{kind}']+=n
            if kinds:
                total['HKT_face_legs_with_any_source_contact']+=1
                short_contact.add(leg.simplified_leg_index)
            if kinds[CONTACT_WALL] or kinds[CONTACT_ROOF]:
                total['HKT_face_legs_with_wall_or_roof_contact']+=1
                short_wall.add(leg.simplified_leg_index)
        source_summary[str(rad)]={
            'diagnostic_radius_m':rad,'diagnostic_height_m':height,
            'simplified_XYZ_segments_continuously_swept':len(corridor.simplified_xyz)-1,
            'original_HKT_face_legs_continuously_swept':len(legs),
            'simplified_XYZ_segments_with_any_source_contact':len(short_contact),
            'simplified_XYZ_segments_with_wall_or_roof_contact':len(short_wall),
            **{k:total[k] for k in ('HKT_face_legs_with_any_source_contact',
                'HKT_face_legs_with_wall_or_roof_contact','source_exact_triangle_distance_tests')},
            'contact_pairs_by_original_MAD_relation':{
                kind:total[f'contact_pairs_{kind}'] for kind in (
                    CONTACT_COPLANAR_SEAM,CONTACT_INCLINED_SEAM,CONTACT_OTHER_UP,
                    CONTACT_WALL,CONTACT_ROOF)},
            'upward_other_facet_contacts_not_assumed_walkable':True,
            'not_actual_EDF6_agent_dimensions_or_filters':True,
        }
    return {'raw_R149_native_face_segments':len(corridor.face_path),
        'simplified_R149_XYZ_segments':len(corridor.simplified_xyz)-1,
        'R151_simplified_shortcut_portals_partitioned_on_original_HKT':True,
        'original_support_facet_owners_uniquely_resolved':len(owners),
        'by_diagnostic_radius':source_summary,
        'EDF6_NPC_or_gameplay_clearance_proven':False}


def _portal_lookup(root,widths:NativePortalWidthGraph,min_width_m:float):
    if not math.isfinite(min_width_m) or min_width_m<0:
        raise CollisionRouteError('native width gate must be finite nonnegative')
    from_hkt=physical_portals_from_hkt(root,widths)
    return {key:next((p for p in values if p.exact_float32 and
                      p.horizontal_span_m>=min_width_m),None)
            for key,values in from_hkt.items()}


def route_avoiding_source_contacts(root:dict,widths:NativePortalWidthGraph,
        locator:NativeFaceLocator,grid:OriginalTriangleGrid,topology:SourceFacetTopology,
        start_xyz,end_xyz,*,radius:float,min_width_m:float,
        contact_policy:str='wall_roof_only',height:float=HEIGHT_M,
        floor_gap:float=FLOOR_GAP_M,max_anchor_vertical_delta_m:float=.0005,
        max_expansions:int=MAX_ROUTE_EXPANSIONS,
        max_probes:int=MAX_ROUTE_PROBES):
    """A* on directed (arrival-face, current-face) physical HKT portal states.

    Unlike ordinary face BFS, candidate segment depends on *both* incoming
    and outgoing portal centers, so transition contacts are checked before
    accepting the edge. Stops with a separate budget error, never claims no
    route when diagnostics were truncated. No active native agent filters.
    """
    if contact_policy not in ('wall_roof_only','strict_source_except_coplanar_seam'):
        raise CollisionRouteError('explicit R153 original collision contact policy required')
    if not isinstance(max_expansions,int) or not 1<=max_expansions<=MAX_ROUTE_EXPANSIONS:
        raise CollisionRouteError('invalid bounded search expansions')
    if not isinstance(max_probes,int) or not 1<=max_probes<=MAX_ROUTE_PROBES:
        raise CollisionRouteError('invalid bounded exact collision probes')
    if (not math.isfinite(max_anchor_vertical_delta_m) or
        not 0<=max_anchor_vertical_delta_m<=.05):
        raise CollisionRouteError('source map footpoint Y reprojection tolerance must be <= 5cm')
    # Validation shared with the earlier, source-pinned R89 capsule routine.
    from source_nav_cave_capsule_sweep_r89 import capsule_swept_spine_surface
    capsule_swept_spine_surface((start_xyz,end_xyz),radius=radius,height=height,
                                floor_gap=floor_gap)
    if len(locator.faces)!=len(widths.graph.adjacency):
        raise CollisionRouteError('original serialized HKT faces/graph differ')
    anchor_a=locator.unique_support(start_xyz,max_vertical_delta_m=max_anchor_vertical_delta_m)
    anchor_b=locator.unique_support(end_xyz,max_vertical_delta_m=max_anchor_vertical_delta_m)
    first,last=anchor_a.global_face,anchor_b.global_face
    start=(float(start_xyz[0]),anchor_a.surface_y,float(start_xyz[2]))
    goal=(float(end_xyz[0]),anchor_b.surface_y,float(end_xyz[2]))
    allowed=WALL_ROOF_ALLOWED if contact_policy=='wall_roof_only' else STRICT_ALLOWED
    portals=_portal_lookup(root,widths,min_width_m)
    owners={};unqualified=set();rejections=0;probes=0;checks=0;expanded=0

    def owned(fid):
        if fid in unqualified:return None
        if fid not in owners:
            try:owners[fid]=grid.native_face_source_owner(locator.faces[fid])
            except NativeSourceCapsuleError:
                unqualified.add(fid);return None
        return owners[fid]

    if owned(first) is None or owned(last) is None:
        raise CollisionRouteError('original endpoint source facet ownership ambiguous')
    sentinel=(-1,first)
    best={sentinel:0.}
    parent={}
    queue=[(math.dist(start,goal),0.,0,-1,first)]
    terminal=None
    while queue:
        score,distance,hops,prior,current=heappop(queue)
        state=(prior,current)
        if distance>best[state]+1.e-8:continue
        expanded+=1
        if expanded>max_expansions:
            raise CollisionRouteError('source-contact route search expansion budget reached; unknown reachability')
        entry=start if prior==-1 else portals[min(prior,current),max(prior,current)].center
        if current==last:
            exits=((None,goal),)
        else:
            exits=((neighbor,portal.center)
                   for neighbor,width in widths.widest_by_face[current]
                   if width>=min_width_m
                   if (portal:=portals.get((min(current,neighbor),max(current,neighbor)))) is not None
                   if neighbor!=prior)
        support=owned(current)
        if support is None:continue
        for neighbor,exit_point in exits:
            if neighbor is not None and owned(neighbor) is None:continue
            if not _face_segment_supported(locator.faces[current],entry,exit_point):continue
            probes+=1
            if probes>max_probes:
                raise CollisionRouteError('source-contact route exact collision probe budget reached')
            categories,n=_contact_kinds(grid,topology,(entry,exit_point),support,
                radius=radius,height=height,floor_gap=floor_gap)
            checks+=n
            if any(count and kind not in allowed for kind,count in categories.items()):
                rejections+=1;continue
            if neighbor is None:
                terminal=state;break
            nxt=(current,neighbor)
            new_cost=distance+math.dist(entry,exit_point)
            if new_cost<best.get(nxt,math.inf)-1.e-8:
                best[nxt]=new_cost;parent[nxt]=state
                heappush(queue,(new_cost+math.dist(exit_point,goal),new_cost,
                                hops+1,current,neighbor))
        if terminal is not None:break
    if terminal is None:return None,{'expanded_oriented_portal_states':expanded,
        'exact_original_MAD_segment_probes':probes,'original_triangle_distance_tests':checks,
        'rejected_segments_due_to_original_source_contact':rejections,
        'source_faces_with_ambiguous_original_owner_excluded':len(unqualified),
        'search_complete_without_budget_exhaustion':True,'original_source_eligible_route_found':False}
    states=[];state=terminal
    while state!=sentinel:
        states.append(state)
        state=parent[state]
    face_path=tuple([first]+[s[1] for s in reversed(states)])
    corridor=corridor_for_native_face_path(root,widths,locator,face_path,start,goal,
        min_width_m=min_width_m)
    # Independent final audit, including the R149 full portal/XYZ certification.
    for j,fid in enumerate(corridor.face_path):
        support=owned(fid)
        kinds,_=_contact_kinds(grid,topology,corridor.raw_xyz[j:j+2],support,
            radius=radius,height=height,floor_gap=floor_gap)
        if any(n and kind not in allowed for kind,n in kinds.items()):
            raise CollisionRouteError('R153 chosen path lost certified original MAD contact policy')
    safe_xyz,shortcut_metrics=contact_checked_shortcut_waypoints(corridor,locator.faces,
        grid,topology,radius=radius,contact_policy=contact_policy,
        height=height,floor_gap=floor_gap)
    return CollisionAwareRoute(corridor,safe_xyz,expanded,checks,len(best),rejections,
        len(unqualified),shortcut_metrics['shortcut_attempts_rejected_due_to_original_source_contact'],
        contact_policy),{
        'expanded_oriented_portal_states':expanded,'exact_original_MAD_segment_probes':probes,
        'original_triangle_distance_tests':checks,
        'rejected_segments_due_to_original_source_contact':rejections,
        'source_faces_with_ambiguous_original_owner_excluded':len(unqualified),
        'search_complete_without_budget_exhaustion':True,'original_source_eligible_route_found':True,
        'diagnostic_contact_policy':contact_policy,
        **shortcut_metrics,
        'actual_EDF6_agent_clearance_or_runtime_proven':False}
