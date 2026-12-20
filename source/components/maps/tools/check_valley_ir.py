"""Read the corrected Valley final triangle graph. Never call either game file writer."""
from collections import defaultdict, namedtuple
from pathlib import Path
import argparse
import sys
import numpy as np

Face = namedtuple('Face', 'section index')
Tile = namedtuple('Tile', 'number')


class Window:
    def __init__(self, topology, low, high):
        self.tile_of, self.polys = {}, {}
        self.links = defaultdict(set)
        for i, t in enumerate(topology.tiles):
            ir = t.ir
            vertices = np.asarray(ir.vertices)
            xz = vertices[:,[0,2]]
            if (xz.min(0) > high).any() or (xz.max(0) < low).any():
                continue
            if t.uid != i:
                raise ValueError('Unexpected final tile UID')
            tile = Tile(i)
            for j, f in enumerate(ir.faces):
                face = Face(i,j)
                self.tile_of[face] = tile
                self.polys[face] = vertices[list(f.vertices)]
            for edge in ir.half_edges:
                if edge.twin is not None:
                    self.links[Face(i,edge.face)].add(Face(i,ir.half_edges[edge.twin].face))
        for seam in topology.seams:
            for pair in seam.mesh_connections:
                a,b=Face(seam.a_tile,pair.a_face),Face(seam.b_tile,pair.b_face)
                if a in self.polys and b in self.polys:
                    self.links[a].add(b)
                    self.links[b].add(a)

    def near(self, lo, hi):
        for face, polygon in self.polys.items():
            xz = polygon[:,[0,2]]
            if (xz.max(0) >= lo).all() and (xz.min(0) <= hi).all():
                yield face

    def polygon(self, face):
        return self.polys[face]

    def neighbours(self, face):
        return sorted(self.links[face])


def check(nav, variant, profile, bridge, original_mac, *, prepared=None):
    import audit_source_nav_recast_full_sk as generator
    import audit_valley_bridge_nav_support as support
    from native_object_nav import clip, area
    import map_legacy, sk_map, sk_terrain
    from bigmap import Marc
    mac = Marc.parse(map_legacy.mac_from_legacy(original_mac, scene_sgos='edf6'))
    name = sk_map.find_shfb(mac)
    field = sk_terrain.parse(mac.get(name))
    origin = sk_map.field_origin(mac.get('map.mapb'), name)
    tris = bridge.intact_triangles
    query, wreck = [support.ContactIndex(t, np.full(len(t),bridge.placement))
                    for t in (tris, bridge.wreck_triangles)]
    lo, hi = tris.min(axis=(0,1))[[0,2]], tris.max(axis=(0,1))[[0,2]]
    pad = max(field.cell) * 2 + profile['agent_radius']
    from active_nav_multitile import tile_key
    topology, split = generator.plan_topology(nav, 4) if prepared is None else (prepared, None)
    world = Window(topology, lo-pad, hi+pad)
    lost = set()
    bound = profile['cell_height']
    for face in world.near(lo,hi):
        poly = world.polygon(face)
        plane = support.plane_of(poly,area)
        if plane is None or not support.covered_by_bridge(plane, query, clip, area, bound):
            continue
        delta = support.terrain_gap_range(plane, field, origin, clip, area)
        if delta is None or delta[0] <= bound:
            continue
        if next(support.contact_patches(plane, wreck, clip, area, bound), None) is None:
            lost.add(tuple(face))
    if prepared is not None:
        from source_nav_clip_api import Clip,patches
        faces=sorted(lost)
        triangles=np.array([world.polygon(Face(*f)) for f in faces])
        normal=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
        eligible=normal[:,1]>=np.cos(np.deg2rad(50))*np.linalg.norm(normal,axis=1)
        with Clip(prepared.clip_dll,triangles) as c:
            c.add(tris[eligible],1,-bound,bound)
            c.add(tris[(normal[:,1]>0)&~eligible],2,-bound,bound)
            masks=np.zeros((len(faces),4))
            for j,a,l,v in patches(c.export()):masks[j,sum(l)]+=a
        if np.any(masks[:,0]>1.e-10):raise ValueError('Unconfirmed contact')
        lost={f for f,ar in zip(faces,masks,strict=True) if ar[0]+ar[2]<=1.e-10 and ar[1]+ar[3]>0}
        contact=dict(full=len(faces),walkable=len(lost),steep_only_area=float(masks[:,2].sum()),max_uncovered=float(masks[:,0].max()))
    pivot = np.asarray(next(p.position for p in __import__('source_collision_lifecycle').placements(
        original_mac) if p.index == bridge.placement))
    routes = support.compare_bridge_routes(world, field, origin, query, wreck, profile, pivot, lost, clip, area)
    if prepared is not None:
        # A route that avoids every conditional obstruction stays available regardless of threshold.
        blocked={f for f in world.polys if any(x<0 for x in prepared.labels[f.section][f.index])}
        for f in blocked:del world.polys[f]
        standing=support.compare_bridge_routes(world,field,origin,query,wreck,profile,pivot,lost,clip,area)
        lower_key='lower_crossing_existing_edges_clear_of_both_bridge_meshes'
        upper_key='upper_crossing_existing_edges'
        routes['initial_geometric_lengths']=[len(routes[upper_key]),len(routes[lower_key])]
        routes['excluded_obstruction_contacts']=len(blocked)
        routes[upper_key]=standing[upper_key]
        routes[lower_key]=standing[lower_key]
    top, after, bottom = (routes[k] for k in ('upper_crossing_existing_edges',
        'upper_crossing_after_excluding_proven_lost_support',
        'lower_crossing_existing_edges_clear_of_both_bridge_meshes'))
    for path in (top, after, bottom):
        if any(b not in world.links[a] or a not in world.links[b] for a,b in zip(path,path[1:])):
            raise AssertionError('Route uses missing adjacency')
    if prepared is not None:routes['independent_contact']=contact
    routes['lost_support'] = sorted(lost)
    routes['lower_disjoint_from_loss'] = not lost.intersection(bottom)
    routes['pass_geometry'] = bool(top and not after and bottom and not lost.intersection(bottom))
    routes['scope'] = 'FINAL_TILE_IR_AND_STREAMING_GRAPH_ONLY_NO_EXPORT_OR_GAME'
    routes['tile_order'] = [[t.uid,len(t.ir.faces),tile_key(t)] for t in topology.tiles]
    routes['seams'] = len(topology.seams)
    routes['split_vertices'] = split
    routes['lower_protected_from_owner'] = 311
    routes['lost_support_owner'] = 311
    routes['still_unclassified'] = ['other_owners','obstruction','cost','partial_coverage']
    print(variant, 'top before / after / bottom / lost', len(top), len(after), len(bottom), len(lost), flush=True)
    return routes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('project','edf41','suite-tools','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose an unused path')
    p = args.project.resolve()
    u = p / 'upstream_nav_2026_12_10'
    sys.path.extend([str(u),str(p/'source/components/maps/tools'),str(p/'source/components/missions/pylib')])
    import audit_source_nav_recast_full_sk as generator
    generator.ROOT = p
    generator.audit(args.edf41,args.suite_tools,u,args.output,None,1,'SK_VALLEY01',None,
                    p/'sk_full_source_2m_collision',p/'sk_full_source_2m_visuals',inspect_nav=check)







