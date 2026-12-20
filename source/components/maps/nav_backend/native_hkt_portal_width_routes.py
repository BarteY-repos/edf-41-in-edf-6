#!/usr/bin/env python3
"""R148: width-gated shortest face routes from *serialized* native HKT edges.

All portals are reconstructed from validated real HKT half-edges, including
the original reciprocal streaming records.  The gate uses the XZ projection
of the narrower endpoint span, not an assumed EDF6 NPC radius or a corridor
clearance measurement.  This is geometry-sensitive source routing only.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from heapq import heappop, heappush
import math
import struct

from native_hkt_face_routes import (
    NativeFaceGraph, NativeFaceRouteError, SENTINEL, _items, graph_from_decoded,
)


@dataclass(frozen=True)
class PortalSpan:
    face_a: int
    face_b: int
    xz_width_m: float
    spatial_edge_length_m: float
    kind: str  # native internal edge or reciprocal native streaming seam
    exact_reversed_float32: bool


@dataclass(frozen=True)
class NativePortalWidthGraph:
    graph: NativeFaceGraph
    portals: tuple[PortalSpan, ...]
    # Sorted (adjacent face, maximum qualifying width), in exact HKT face order.
    widest_by_face: tuple[tuple[tuple[int, float], ...], ...]

    def fingerprint(self) -> str:
        h = sha256()
        h.update(bytes.fromhex(self.graph.fingerprint()))
        for p in self.portals:
            h.update(struct.pack('<IIdd?',p.face_a,p.face_b,p.xz_width_m,
                                 p.spatial_edge_length_m,p.exact_reversed_float32))
            h.update(p.kind.encode('ascii')+b'\0')
        return h.hexdigest()


def _span(p, q):
    if len(p)<3 or len(q)<3 or any(not math.isfinite(float(v)) for v in (*p[:3], *q[:3])):
        raise NativeFaceRouteError('nonfinite serialized HKT portal endpoint')
    dx,dy,dz=(float(q[i])-float(p[i]) for i in range(3))
    xz=math.hypot(dx,dz)
    xyz=math.sqrt(dx*dx+dy*dy+dz*dz)
    if not math.isfinite(xyz) or xz<=0 or not math.isfinite(xz):
        raise NativeFaceRouteError('degenerate or nonfinite native HKT portal span')
    return xz,xyz


def _create_span(a,b,p,q,r,s,kind):
    aw,al=_span(p,q);bw,bl=_span(r,s)
    # Under nonexact internal step twinning the short side limits both axes.
    exact=(tuple(struct.pack('<f',float(x)) for x in p[:3]) ==
           tuple(struct.pack('<f',float(x)) for x in s[:3]) and
           tuple(struct.pack('<f',float(x)) for x in q[:3]) ==
           tuple(struct.pack('<f',float(x)) for x in r[:3]))
    if kind=='STREAMING' and not exact:
        raise NativeFaceRouteError('nonexact native streaming portal reached width solver')
    if a==b:
        raise NativeFaceRouteError('self-linked native portal cannot be used by width solver')
    return PortalSpan(min(a,b),max(a,b),min(aw,bw),min(al,bl),kind,exact)


def portal_graph_from_decoded(root:dict,nvmd:dict|None=None)->NativePortalWidthGraph:
    """Reconstruct widths only after R146 has validated ALL reciprocal links."""
    graph=graph_from_decoded(root,nvmd)
    navs=[row['variant'] for row in _items(root.get('namedVariants'))
          if row.get('className')=='hkaiNavMesh']
    portals=[]
    for ti,nav in enumerate(navs):
        faces=_items(nav['faces']);edges=_items(nav['edges']);vertices=_items(nav['vertices'])
        owners=[None]*len(edges)
        for fi,face in enumerate(faces):
            for ei in range(face['startEdgeIndex'],face['startEdgeIndex']+face['numEdges']):
                owners[ei]=graph.tile_offsets[ti]+fi
        for ei,e in enumerate(edges):
            oi=e['oppositeEdge']
            if oi==SENTINEL or ei>=oi:
                continue
            other=edges[oi]
            portals.append(_create_span(owners[ei],owners[oi],
                vertices[e['a']],vertices[e['b']],
                vertices[other['a']],vertices[other['b']],'INTERNAL'))
    seen=set()
    for ti,nav in enumerate(navs):
        for annotated in _items(nav.get('streamingSets')):
            if annotated['side']!=0:
                continue  # the opposite native annotation was checked by R146
            ss=annotated['streamingSet'];a=ss['aSectionUid'];b=ss['bSectionUid']
            an,bn=navs[a],navs[b]
            for row in _items(ss['meshConnections']):
                ends=[]
                for tile,source,key in ((a,an,'aFaceEdgeIndex'),(b,bn,'bFaceEdgeIndex')):
                    ref=row[key];fi,ei=ref['faceIndex'],ref['edgeIndex']
                    e=_items(source['edges'])[ei];v=_items(source['vertices'])
                    ends.append((graph.tile_offsets[tile]+fi,v[e['a']],v[e['b']],ei))
                left,right=ends
                token=(a,left[3],b,right[3])
                if token in seen:
                    raise NativeFaceRouteError('duplicate native streaming portal width')
                seen.add(token)
                portals.append(_create_span(left[0],right[0],left[1],left[2],
                                             right[1],right[2],'STREAMING'))
    expected=graph.exact_internal_manifold_pairs+graph.nonexact_internal_step_pairs+graph.streaming_links
    if len(portals)!=expected or len(seen)!=graph.streaming_links:
        raise NativeFaceRouteError('native portal width count differs from full HKT topology')
    widest=[{} for _ in graph.adjacency]
    for p in portals:
        for u,v in ((p.face_a,p.face_b),(p.face_b,p.face_a)):
            if v not in graph.adjacency[u]:
                raise NativeFaceRouteError('native portal width absent from reciprocal graph')
            widest[u][v]=max(widest[u].get(v,0.),p.xz_width_m)
    for fi,neighbors in enumerate(graph.adjacency):
        if set(neighbors)!=set(widest[fi]):
            raise NativeFaceRouteError('native graph has face link without a measured portal')
    return NativePortalWidthGraph(graph,tuple(portals),
        tuple(tuple(sorted(r.items())) for r in widest))


def route_with_min_portal_width(portal_graph:NativePortalWidthGraph,start:int,destination:int,
                                *,min_width_m:float)->tuple[int,...]|None:
    """BFS among links whose actual native XZ span >= explicit meter threshold."""
    if not math.isfinite(min_width_m) or not 0<=min_width_m<=100000.:
        raise NativeFaceRouteError('explicit finite nonnegative native portal width required')
    n=len(portal_graph.widest_by_face)
    if not 0<=start<n or not 0<=destination<n:
        raise NativeFaceRouteError('portal route endpoint outside native face graph')
    parent={start:-1};queue=deque([start])
    while queue:
        face=queue.popleft()
        if face==destination:
            break
        for nxt,width in portal_graph.widest_by_face[face]:
            if width>=min_width_m and nxt not in parent:
                parent[nxt]=face;queue.append(nxt)
    if destination not in parent:
        return None
    path=[];u=destination
    while u!=-1:
        path.append(u);u=parent[u]
    return tuple(reversed(path))


def widest_native_portal_route(portal_graph:NativePortalWidthGraph,start:int,destination:int):
    """Find maximin XZ portal edge width; break width ties by fewest face hops.

    A 1.8m result means only that every *selected serialized portal edge*
    spans at least 1.8m horizontally. It is NOT a 1.8m NPC corridor.
    Returns (path, bottleneck_width_m); unreachable -> (None,None).
    """
    n=len(portal_graph.widest_by_face)
    if not 0<=start<n or not 0<=destination<n:
        raise NativeFaceRouteError('widest route endpoint outside native face graph')
    if start==destination:
        return (start,),None
    best={start:(math.inf,0)};parent={start:-1}
    frontier=[(-math.inf,0,start)]
    while frontier:
        neg_width,hops,u=heappop(frontier)
        width=-neg_width
        if (width,hops)!=best[u]:continue
        if u==destination:break
        for v,edge_width in portal_graph.widest_by_face[u]:
            cap=min(width,edge_width);distance=hops+1
            previous=best.get(v)
            if previous is None or cap>previous[0] or (cap==previous[0] and distance<previous[1]):
                best[v]=(cap,distance);parent[v]=u
                heappush(frontier,(-cap,distance,v))
    if destination not in best:return None,None
    path=[];u=destination
    while u!=-1:
        path.append(u);u=parent[u]
    return tuple(reversed(path)),best[destination][0]


def route_positions_with_min_portal_width(portal_graph:NativePortalWidthGraph,locator,
        start_xyz,end_xyz,*,max_vertical_delta_m:float,min_width_m:float):
    """Join R147 actual HKT XYZ anchoring to the R148 width-constrained route."""
    if len(portal_graph.graph.adjacency)!=len(locator.faces):
        raise NativeFaceRouteError('native locator/portal graph face count mismatch')
    start=locator.unique_support(start_xyz,max_vertical_delta_m=max_vertical_delta_m)
    end=locator.unique_support(end_xyz,max_vertical_delta_m=max_vertical_delta_m)
    path=route_with_min_portal_width(portal_graph,start.global_face,end.global_face,
                                     min_width_m=min_width_m)
    return {'start':start,'end':end,'native_face_path':path,
            'native_edge_width_gate_m':min_width_m,
            'geometry_reachable':path is not None,
            'agent_clearance_or_gameplay_pass':False}


def _component_sizes(portal_graph:NativePortalWidthGraph,threshold:float):
    seen=set();sizes=[];rows=portal_graph.widest_by_face
    for i in range(len(rows)):
        if i in seen:continue
        seen.add(i);queue=deque([i]);count=0
        while queue:
            u=queue.popleft();count+=1
            for v,width in rows[u]:
                if v not in seen and width>=threshold:
                    seen.add(v);queue.append(v)
        sizes.append(count)
    return sorted(sizes,reverse=True)


def portal_width_report(portal_graph:NativePortalWidthGraph,reference_route,
                        *,thresholds=(0.,.5,1.,2.,4.)):
    """Public-safe topology and route sensitivity, NO private coordinates."""
    if not reference_route or len(reference_route)<2:
        raise NativeFaceRouteError('two native faces required for route witness')
    if tuple(sorted(set(thresholds)))!=tuple(thresholds) or not all(
        math.isfinite(t) and 0<=t<=100000. for t in thresholds):
        raise NativeFaceRouteError('invalid or duplicate native width sensitivity thresholds')
    a,b=reference_route[0],reference_route[-1]
    by_pair={}
    for u,row in enumerate(portal_graph.widest_by_face):
        for v,width in row:
            if u<v:by_pair[u,v]=width
    if not all((min(u,v),max(u,v)) in by_pair for u,v in zip(reference_route,reference_route[1:])):
        raise NativeFaceRouteError('reference native route contains nonexistent portal transition')
    widest_route,bottleneck=widest_native_portal_route(portal_graph,a,b)
    if widest_route is None or bottleneck is None:
        raise NativeFaceRouteError('connected native reference route lacks widest-path witness')
    if route_with_min_portal_width(portal_graph,a,b,min_width_m=bottleneck) is None:
        raise NativeFaceRouteError('widest native edge threshold does not retain selected route')
    if route_with_min_portal_width(portal_graph,a,b,min_width_m=math.nextafter(bottleneck,math.inf)) is not None:
        raise NativeFaceRouteError('widest native portal bottleneck is not a maximal constraint')
    reference_bottleneck=min(by_pair[min(u,v),max(u,v)]
                             for u,v in zip(reference_route,reference_route[1:]))
    widths=sorted(p.xz_width_m for p in portal_graph.portals)
    count=len(widths)
    if not count:
        raise NativeFaceRouteError('native HKT graph has no physical portals')
    sensitivities=[]
    for threshold in thresholds:
        sizes=_component_sizes(portal_graph,threshold)
        routed=route_with_min_portal_width(portal_graph,a,b,min_width_m=threshold)
        crossed=sum(portal_graph.graph.locate(u)[0]!=portal_graph.graph.locate(v)[0]
                    for u,v in zip(routed,routed[1:])) if routed else None
        sensitivities.append({'min_native_portal_XZ_edge_span_m':threshold,
            'physical_portal_spans_retained':sum(w>=threshold for w in widths),
            'unique_face_neighbor_links_retained':sum(w>=threshold for w in by_pair.values()),
            'face_components':len(sizes),'largest_face_component':sizes[0],
            'original_route_transitions_below_threshold':sum(
                by_pair[min(u,v),max(u,v)]<threshold for u,v in zip(reference_route,reference_route[1:])),
            'same_native_route_endpoints_reachable':routed is not None,
            'replacement_shortest_face_hops':len(routed)-1 if routed else None,
            'replacement_streaming_tile_crossings':crossed,
            'replacement_route_ordinal_sha256':sha256(b''.join(struct.pack('<I',u) for u in routed)).hexdigest() if routed else None})
    return {'native_portal_span_count':count,
        'exact_internal_span_count':sum(p.kind=='INTERNAL' and p.exact_reversed_float32 for p in portal_graph.portals),
        'nonexact_internal_step_span_count':sum(p.kind=='INTERNAL' and not p.exact_reversed_float32 for p in portal_graph.portals),
        'native_streaming_span_count':sum(p.kind=='STREAMING' for p in portal_graph.portals),
        'unique_face_neighbor_links':len(by_pair),
        'native_XZ_portal_width_min_m':round(widths[0],6),
        'native_XZ_portal_width_median_m':round(widths[count//2],6),
        'native_XZ_portal_width_max_m':round(widths[-1],6),
        'original_shortest_route_min_native_XZ_portal_edge_span_m':round(reference_bottleneck,6),
        'maximin_route_min_native_XZ_portal_edge_span_m':round(bottleneck,6),
        'maximin_route_face_hops':len(widest_route)-1,
        'maximin_route_tile_crossings':sum(
            portal_graph.graph.locate(u)[0]!=portal_graph.graph.locate(v)[0]
            for u,v in zip(widest_route,widest_route[1:])),
        'maximin_route_ordinal_sha256':sha256(b''.join(struct.pack('<I',u) for u in widest_route)).hexdigest(),
        'no_path_at_next_float_above_maximin_bottleneck':True,
        'native_width_graph_sha256':portal_graph.fingerprint(),
        'native_width_threshold_sensitivity':sensitivities,
        'private_native_coordinates_exported':False,
        'native_radius_headroom_filter_gameplay_qualified':False}
