#!/usr/bin/env python3
"""R146: independently reconstruct face-to-face routes from serialized HKT.

This is an exact *topology* check over Havok 2020 NavMesh face/edge records
and reciprocal streaming annotations. It does not imply NPC agent clearance,
live collision filters, correct actor pose or successful gameplay pathfinding.
No authored source geometry is accepted as a substitute for HKT readback.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from hashlib import sha256
import math
import struct

SENTINEL = 0xffffffff
MAX_FACES = 1_000_000
MAX_STREAMING_LINKS = 1_000_000


class NativeFaceRouteError(ValueError):
    pass


def _items(value):
    return [] if value is None else value if isinstance(value, list) else [value]


def _wire(point):
    if len(point) < 3 or any(not math.isfinite(float(x)) for x in point[:3]):
        raise NativeFaceRouteError('invalid HKT edge endpoint')
    return tuple(struct.pack('<f', float(value)) for value in point[:3])


def _boundary_aabb(a, b, box):
    for axis in range(3):
        lo = min(a[axis], b[axis]); hi = max(a[axis], b[axis])
        if _wire((lo, 0., 0.))[0] != _wire((box['min'][axis], 0., 0.))[0]:
            raise NativeFaceRouteError('streaming AABB min does not equal source edge')
        if _wire((hi, 0., 0.))[0] != _wire((box['max'][axis], 0., 0.))[0]:
            raise NativeFaceRouteError('streaming AABB max does not equal source edge')


@dataclass(frozen=True)
class NativeFaceGraph:
    adjacency: tuple[tuple[int, ...], ...]
    tile_offsets: tuple[int, ...]
    internal_directed_edges: int
    exact_internal_manifold_pairs: int
    nonexact_internal_step_pairs: int
    streaming_pairs: int
    streaming_links: int
    streaming_face_edges: frozenset[tuple[int, int]]
    face_data_count: int

    def locate(self, global_face: int) -> tuple[int, int]:
        if not 0 <= global_face < len(self.adjacency):
            raise NativeFaceRouteError('face index outside native navmesh graph')
        from bisect import bisect_right
        tile = bisect_right(self.tile_offsets, global_face) - 1
        return tile, global_face - self.tile_offsets[tile]

    def fingerprint(self) -> str:
        digest = sha256()
        digest.update(struct.pack('<II', len(self.tile_offsets), len(self.adjacency)))
        for i, adj in enumerate(self.adjacency):
            digest.update(struct.pack('<II', i, len(adj)))
            for j in adj:
                digest.update(struct.pack('<I', j))
        return digest.hexdigest()


def graph_from_decoded(root: dict, nvmd: dict | None = None) -> NativeFaceGraph:
    """Reject broken reciprocal face/streaming references before routing."""
    named = _items(root.get('namedVariants'))
    navs = [row['variant'] for row in named if row.get('className') == 'hkaiNavMesh']
    if not navs or len(navs) > 10000:
        raise NativeFaceRouteError('native NavMesh section roster empty or excessive')
    expected_names = [f'NavMesh{i}' for i in range(len(navs))]
    actual_names = [row['name'].rstrip('\0') for row in named
                    if row.get('className') == 'hkaiNavMesh']
    if actual_names != expected_names:
        raise NativeFaceRouteError('NavMesh section names are not ordinal contiguous')

    faces = [_items(n['faces']) for n in navs]
    edges = [_items(n['edges']) for n in navs]
    vertices = [_items(n['vertices']) for n in navs]
    offsets = []
    count = 0
    for rows in faces:
        if not rows:
            raise NativeFaceRouteError('native section has zero faces')
        offsets.append(count)
        count += len(rows)
        if count > MAX_FACES:
            raise NativeFaceRouteError('native face graph budget exceeded')
    adj = [set() for _ in range(count)]
    internal_directed = exact_pairs = step_pairs = 0
    face_data_total = 0
    for tile, nav in enumerate(navs):
        if len(_items(nav['faceData'])) != len(faces[tile]):
            raise NativeFaceRouteError('native per-face C link count mismatch')
        if len(_items(nav['edgeData'])) != len(edges[tile]):
            raise NativeFaceRouteError('native per-edge C link count mismatch')
        face_data_total += len(faces[tile])
        if nvmd is not None:
            c = nvmd['C']
            if not c or c[0] != (65535, 65535, 65535):
                raise NativeFaceRouteError('NVMD C opening sentinel absent')
            if any(not 0 <= idx < len(c) or c[idx][2] != 1
                   for idx in _items(nav['faceData'])):
                raise NativeFaceRouteError('native HKT faceData references invalid NVMD C row')
            if any(idx != 0 for idx in _items(nav['edgeData'])):
                raise NativeFaceRouteError('native HKT edgeData is not sentinel-zero')
        edge_owner = [-1] * len(edges[tile])
        for fi, face in enumerate(faces[tile]):
            start = face['startEdgeIndex']; amount = face['numEdges']
            if not isinstance(start, int) or not isinstance(amount, int) or amount < 3 or start < 0 or start + amount > len(edge_owner):
                raise NativeFaceRouteError('native face edge range invalid')
            for ei in range(start, start + amount):
                if edge_owner[ei] >= 0:
                    raise NativeFaceRouteError('native edge belongs to multiple faces')
                edge_owner[ei] = fi
        if any(fi < 0 for fi in edge_owner):
            raise NativeFaceRouteError('orphan native HKT edge')
        for ei, edge in enumerate(edges[tile]):
            a = edge['a']; b = edge['b']
            if not (isinstance(a,int) and isinstance(b,int) and
                    0 <= a < len(vertices[tile]) and 0 <= b < len(vertices[tile]) and a != b):
                raise NativeFaceRouteError('invalid native vertex edge indices')
            oe = edge['oppositeEdge']; of = edge['oppositeFace']
            if (oe == SENTINEL) != (of == SENTINEL):
                raise NativeFaceRouteError('native opposite edge/face sentinel mismatch')
            if oe == SENTINEL:
                continue
            if not (0 <= oe < len(edges[tile]) and 0 <= of < len(faces[tile])):
                raise NativeFaceRouteError('native opposite edge/face index out of bounds')
            opposite = edges[tile][oe]
            if (edge_owner[oe] != of or opposite['oppositeEdge'] != ei or
                    opposite['oppositeFace'] != edge_owner[ei]):
                raise NativeFaceRouteError('non-reciprocal native internal face edges')
            u = offsets[tile] + edge_owner[ei]; v = offsets[tile] + of
            adj[u].add(v)
            internal_directed += 1
            if ei < oe:
                direct = (_wire(vertices[tile][a]), _wire(vertices[tile][b]))
                reverse = (_wire(vertices[tile][opposite['b']]),
                           _wire(vertices[tile][opposite['a']]))
                if direct == reverse:
                    exact_pairs += 1
                else:
                    # R145 permits explicit profile-bounded step twinning;
                    # preserve that distinction rather than calling it manifold.
                    step_pairs += 1

    observations = {}
    for tile, nav in enumerate(navs):
        for annotated in _items(nav.get('streamingSets')):
            ss = annotated['streamingSet']
            a, b = ss['aSectionUid'], ss['bSectionUid']
            side = annotated['side']
            if (not isinstance(a,int) or not isinstance(b,int) or
                    a == b or not 0 <= a < len(navs) or not 0 <= b < len(navs)
                    or side not in (0,1) or tile != (a if side == 0 else b)):
                raise NativeFaceRouteError('invalid streaming section UID/side')
            key = (a, b)
            observations.setdefault(key, []).append((side, ss))
    streaming_edges = set()
    streamed_boundary_edges = set()
    streaming_face_edges = set()
    links = 0
    for (a, b), observed in sorted(observations.items()):
        if len(observed) != 2 or {side for side, _ in observed} != {0, 1}:
            raise NativeFaceRouteError('missing or duplicate reciprocal streaming annotation')
        first, second = sorted(observed, key=lambda s:s[0])
        if first[1] != second[1]:
            raise NativeFaceRouteError('native streaming pair two sides disagree')
        ss = first[1]
        connections = _items(ss['meshConnections'])
        aabb_a = _items(ss['aConnectionAabbs'])
        aabb_b = _items(ss['bConnectionAabbs'])
        if not connections or len(connections) != len(aabb_a) or len(connections) != len(aabb_b):
            raise NativeFaceRouteError('native streaming edge/AABB cardinality mismatch')
        for ordinal, row in enumerate(connections):
            ends = []
            for tile, key, box in ((a, 'aFaceEdgeIndex', aabb_a[ordinal]),
                                   (b, 'bFaceEdgeIndex', aabb_b[ordinal])):
                side_edge = row[key]
                fi, ei = side_edge['faceIndex'], side_edge['edgeIndex']
                if not (isinstance(fi,int) and isinstance(ei,int) and
                        0 <= fi < len(faces[tile]) and 0 <= ei < len(edges[tile])):
                    raise NativeFaceRouteError('streaming face/edge out of range')
                f = faces[tile][fi]
                if not f['startEdgeIndex'] <= ei < f['startEdgeIndex'] + f['numEdges']:
                    raise NativeFaceRouteError('streaming edge is not part of selected face')
                edge = edges[tile][ei]
                if edge['oppositeFace'] != SENTINEL or edge['oppositeEdge'] != SENTINEL:
                    raise NativeFaceRouteError('streaming portal is not a boundary edge')
                p, q = vertices[tile][edge['a']], vertices[tile][edge['b']]
                _boundary_aabb(p, q, box)
                ends.append((offsets[tile] + fi, _wire(p), _wire(q), ei))
            left, right = ends
            if (left[1],left[2]) != (right[2],right[1]):
                raise NativeFaceRouteError('streaming seam is not exact reversed float32 edge')
            ident = (a,left[3],b,right[3])
            if ident in streaming_edges:
                raise NativeFaceRouteError('duplicate native streaming mesh link')
            if (a,left[3]) in streamed_boundary_edges or (b,right[3]) in streamed_boundary_edges:
                raise NativeFaceRouteError('one native boundary half-edge reused by multiple streaming links')
            streaming_edges.add(ident)
            streamed_boundary_edges.add((a,left[3]));streamed_boundary_edges.add((b,right[3]))
            streaming_face_edges.add((left[0],right[0]))
            adj[left[0]].add(right[0]); adj[right[0]].add(left[0]); links += 1
            if links > MAX_STREAMING_LINKS:
                raise NativeFaceRouteError('native streaming edge count budget exceeded')
    if nvmd is not None and nvmd['D'] != list(range(len(navs))):
        raise NativeFaceRouteError('HKT section UIDs and NVMD D ordinal identity mismatch')
    return NativeFaceGraph(
        tuple(tuple(sorted(row)) for row in adj),tuple(offsets),
        internal_directed,exact_pairs,step_pairs,len(observations),links,
        frozenset(streaming_face_edges),
        face_data_total)


def route_hops(graph: NativeFaceGraph, start: int, destination: int) -> tuple[int, ...] | None:
    """Shortest face-transition path; None means no HKT topological route."""
    size = len(graph.adjacency)
    if not 0 <= start < size or not 0 <= destination < size:
        raise NativeFaceRouteError('route endpoint is outside native face graph')
    predecessor = {start: -1}
    queue = deque([start])
    while queue:
        face = queue.popleft()
        if face == destination:
            break
        for nxt in graph.adjacency[face]:
            if nxt not in predecessor:
                predecessor[nxt] = face
                queue.append(nxt)
    if destination not in predecessor:
        return None
    path=[];cur=destination
    while cur != -1:
        path.append(cur);cur=predecessor[cur]
    path.reverse()
    return tuple(path)


def _farthest(graph:NativeFaceGraph, start:int):
    distances = {start:0};queue=deque([start]); farthest=start
    while queue:
        u=queue.popleft()
        if (distances[u],-u) > (distances[farthest],-farthest):
            farthest=u
        for v in graph.adjacency[u]:
            if v not in distances:
                distances[v]=distances[u]+1;queue.append(v)
    return farthest,distances


def route_report(graph:NativeFaceGraph) -> dict:
    remaining=set(range(len(graph.adjacency)));components=[]
    while remaining:
        start=min(remaining)
        _,distances=_farthest(graph,start)
        component=set(distances)
        remaining.difference_update(component)
        components.append(component)
    components.sort(key=lambda c:(-len(c),min(c)))
    largest=components[0]
    a,_=_farthest(graph,min(largest))
    b,_=_farthest(graph,a)
    route=route_hops(graph,a,b)
    if route is None or not route or any(u not in largest for u in route):
        raise NativeFaceRouteError('largest native component route witness failed')
    visited=[graph.locate(fi)[0] for fi in route]
    checksum=sha256(b''.join(struct.pack('<I',fi) for fi in route)).hexdigest()
    counts=[len(c) for c in components]
    return {
        'tiles':len(graph.tile_offsets),'native_HKT_faces':len(graph.adjacency),
        'native_faceData_checked':graph.face_data_count,
        'internal_reciprocal_directed_edges':graph.internal_directed_edges,
        'exact_internal_manifold_pairs':graph.exact_internal_manifold_pairs,
        'nonexact_step_candidate_pairs':graph.nonexact_internal_step_pairs,
        'native_streaming_tile_pairs':graph.streaming_pairs,
        'native_streaming_mesh_links':graph.streaming_links,
        'face_components':len(components),
        'largest_face_component':counts[0],
        'largest_face_component_fraction':round(counts[0]/len(graph.adjacency),6),
        'faces_outside_largest_component':len(graph.adjacency)-counts[0],
        'singleton_face_components':sum(n==1 for n in counts),
        'largest_10_component_sizes':counts[:10],
        'shortest_hop_route_witness':{
            'hops':len(route)-1,'tiles_visited':len(set(visited)),
            'streaming_tile_crossings':sum(x!=y for x,y in zip(visited,visited[1:])),
            'path_ordinal_sha256':checksum,
            'selection':'DETERMINISTIC_DOUBLE_BFS__NOT_EXACT_GRAPH_DIAMETER',
            'source_coordinates_in_report':False,
        },
        'topology_sha256':graph.fingerprint(),
        'npc_agent_clearance_or_runtime_qualified':False,
    }


def read_native_hkt_face_graph(hkt: bytes, nvmd: bytes):
    from fresh_navmesh_hkt_core import decode_structural_core
    from fresh_navmesh_nvmd import decode_profile
    return graph_from_decoded(decode_structural_core(hkt), decode_profile(nvmd))
