"""Separate bridge collision from the original terrain under existing Valley faces."""
import argparse
from collections import deque
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import sys

import numpy as np

from audit_nvmd_source_contact_roles import ContactIndex


def ground_height(point, field, origin):
    gx = (point[0] - origin[0]) / field.cell[0]
    gz = (point[2] - origin[2]) / field.cell[1]
    ix, iz = int(np.floor(gx)), int(np.floor(gz))
    if not (0 <= ix < field.width - 1 and 0 <= iz < field.height - 1):
        return None
    dx, dz = gx - ix, gz - iz
    a, b = field.heights[iz, ix:ix + 2]
    c, d = field.heights[iz + 1, ix:ix + 2]
    if dx + dz <= 1:
        return float(a + dx * (b - a) + dz * (c - a) + origin[1])
    return float(d + (1 - dx) * (c - d) + (1 - dz) * (b - d) + origin[1])


def cut_half_plane(polygon, values):
    inside, outside = [], []
    for a, b, va, vb in zip(polygon, np.roll(polygon, -1, axis=0), values, np.roll(values, -1), strict=True):
        if va >= 0:
            inside.append(a)
        if va <= 0:
            outside.append(a)
        if (va > 0 > vb) or (va < 0 < vb):
            intersection = a + (b - a) * (va / (va - vb))
            inside.append(intersection)
            outside.append(intersection)
    width = polygon.shape[1]
    return np.asarray(inside).reshape(-1, width), np.asarray(outside).reshape(-1, width)


def plane_of(poly, area):
    xz = poly[:, [0, 2]]
    if area(xz) < 0:
        xz, poly = xz[::-1], poly[::-1]
    centre = xz.mean(axis=0)
    normal = np.column_stack((xz - centre, np.ones(len(xz))))
    coefficients, _, rank, _ = np.linalg.lstsq(normal, poly[:, 1], rcond=None)
    if rank != 3 or max(abs(normal @ coefficients - poly[:, 1])) > 1e-5:
        return None
    return xz, centre, coefficients


def contact_patches(face_plane, query, clip, area, bound):
    xz, centre, coefficients = face_plane
    for i in sorted(query.candidates(xz)):
        if query.det[i] >= 0:
            continue
        triangle = query.triangles[i]
        triangle_xz = query.xz[i]
        dy = triangle[:, 1] - ((triangle_xz - centre) @ coefficients[:2] + coefficients[2])
        supported, _ = cut_half_plane(np.column_stack((triangle_xz, dy)), bound - dy)
        # cut_half_plane is also used on the extra interpolated difference
        # coordinate, so both faces share the correct height along each cut.
        if len(supported) < 3:
            continue
        supported, _ = cut_half_plane(supported, bound + supported[:, 2])
        supported = supported[:, :2][::-1]
        if len(supported) < 3 or area(clip(xz, supported)) <= 1e-10:
            continue
        yield supported


def covered_by_bridge(face_plane, query, clip, area, bound):
    # Work in the plane of the existing NAV polygon. Clip support to its
    # height interval, then subtract the contacted patches from the face.
    pieces = [face_plane[0]]
    for supported in contact_patches(face_plane, query, clip, area, bound):
        survivors = []
        for piece in pieces:
            remaining = piece
            for a, b in zip(supported, np.roll(supported, -1, axis=0), strict=True):
                normal2 = np.array((a[1] - b[1], b[0] - a[0]))
                remaining, outside = cut_half_plane(remaining, (remaining - a) @ normal2)
                if len(outside) >= 3 and area(outside) > 1e-10:
                    survivors.append(outside)
                if len(remaining) < 3:
                    break
        pieces = survivors
        if not pieces:
            return True
    return False


def terrain_gap_range(face_plane, field, origin, clip, area):
    polygon, centre, coefficients = face_plane
    cell = np.asarray(field.cell)
    base = np.asarray(origin)[[0, 2]]
    lo, hi = np.floor((np.stack((polygon.min(axis=0), polygon.max(axis=0))) - base) / cell).astype(int)
    if (lo < 0).any() or hi[0] >= field.width - 1 or hi[1] >= field.height - 1:
        return None
    elevations = []
    for iz in range(lo[1], hi[1] + 1):
        for ix in range(lo[0], hi[0] + 1):
            corner = base + np.array((ix, iz)) * cell
            a, b = corner, corner + np.array((cell[0], 0))
            c, d = corner + np.array((0, cell[1])), corner + cell
            for lattice_triangle in (np.array((a, b, c)), np.array((b, d, c))):
                overlap = clip(polygon, lattice_triangle)
                if len(overlap) >= 3 and area(overlap) > 1e-10:
                    face_y = (overlap - centre) @ coefficients[:2] + coefficients[2]
                    source_y = [ground_height((x, 0, z), field, origin) for x, z in overlap]
                    if any(y is None for y in source_y):
                        return None
                    elevations.extend(face_y - source_y)
    return (float(min(elevations)), float(max(elevations))) if elevations else None


def terrain_delta(poly, field, origin, clip, area):
    # A Recast n-gon may have different heights on its vertices. Use its
    # triangle fan for this readback rather than discarding a sloped face.
    ranges = []
    for i in range(1, len(poly) - 1):
        triangle = poly[[0, i, i + 1]]
        if abs(area(triangle[:, [0, 2]])) <= 1e-10:
            continue
        plane = plane_of(triangle, area)
        gap = None if plane is None else terrain_gap_range(plane, field, origin, clip, area)
        if gap is None:
            return None
        ranges.append(gap)
    if ranges:
        return min(gap[0] for gap in ranges), max(gap[1] for gap in ranges)
    return None


def graph_route(world, eligible, starts, ends):
    seen = {face: None for face in starts if face in eligible}
    frontier = deque(seen)
    while frontier:
        face = frontier.popleft()
        if face in ends:
            path = []
            while face is not None:
                path.append(face)
                face = seen[face]
            return path[::-1]
        for neighbour in world.neighbours(face):
            if neighbour in eligible and neighbour not in seen:
                seen[neighbour] = face
                frontier.append(neighbour)
    return []


def interval_gaps(intervals, left, right, tolerance=1e-6):
    gaps = []
    current = left
    for lo, hi in sorted(intervals):
        if hi <= current + tolerance:
            continue
        if lo >= right:
            break
        if lo > current + tolerance:
            gaps.append((float(current), float(lo)))
        current = max(current, hi)
    if current < right - tolerance:
        gaps.append((float(current), float(right)))
    return gaps


def cross_section(poly, lateral):
    """Return all intersections of a convex polygon with a fixed lateral coordinate."""
    crossings = []
    for a, b in zip(poly, np.roll(poly, -1, axis=0), strict=True):
        if a[1] == lateral:
            crossings.append(a[0])
        elif min(a[1], b[1]) < lateral < max(a[1], b[1]):
            crossings.append(a[0] + (b[0] - a[0]) * ((lateral - a[1]) / (b[1] - a[1])))
    if crossings:
        return min(crossings), max(crossings)
    return None


def clearance_contacts(triangles, axes, pivot, lo, hi):
    projected = (triangles[:, :, [0, 2]] - pivot[[0, 2]]) @ axes
    points = np.concatenate((projected, triangles[:, :, 1:2]), axis=2)
    candidates = np.all(points.min(axis=1) <= hi, axis=1) & np.all(points.max(axis=1) >= lo, axis=1)
    count = 0
    for triangle in points[candidates]:
        for axis in range(3):
            triangle, _ = cut_half_plane(triangle, triangle[:, axis] - lo[axis])
            triangle, _ = cut_half_plane(triangle, hi[axis] - triangle[:, axis])
            if len(triangle) < 3:
                break
        if len(triangle) >= 3:
            centred = triangle - triangle[0]
            vector = np.cross(centred, np.roll(centred, -1, axis=0)).sum(axis=0)
            count += np.linalg.norm(vector) > 1e-10
    return int(count)


def compare_bridge_routes(world, field, origin, intact, wreck, profile, pivot, supported, clip, area,
                          legacy_bridge=None):
    intact_xz = intact.triangles.reshape(-1, 3)[:, [0, 2]]
    _, basis = np.linalg.eigh(np.cov(intact_xz.T))
    # Project onto the model's long axis and onto the crossing below it.
    # Use a fixed sign so face IDs remain deterministic.
    along = basis[:, 1]
    longitudinal = along * np.sign(along[np.argmax(np.abs(along))])
    axes = np.column_stack((longitudinal, (-longitudinal[1], longitudinal[0])))
    bridge_outline = (intact_xz - pivot[[0, 2]]) @ axes
    bounds = np.stack((bridge_outline.min(axis=0), bridge_outline.max(axis=0)))
    pad = max(field.cell) * 2 + profile['agent_radius']
    objects = np.concatenate((intact.triangles, wreck.triangles))
    tri_low, tri_high = objects.min(axis=1), objects.max(axis=1)
    height, radius, quantum = (profile[key] for key in ('agent_height', 'agent_radius', 'cell_height'))
    layer_bound = profile['agent_max_climb'] + quantum
    upper_min_y = pivot[1] - layer_bound
    centreline = bounds[:, 1].mean()
    centreline_native = []
    upper, lower = {}, {}
    lower_in_projection = 0
    for face in world.near(intact_xz.min(axis=0) - pad, intact_xz.max(axis=0) + pad):
        polygon = world.polygon(face)
        projected = (polygon[:, [0, 2]] - pivot[[0, 2]]) @ axes
        span = np.stack((projected.min(axis=0), projected.max(axis=0)))
        # Restrict the deck probe to the bridge and its immediate approaches,
        # so a route around the wider valley cannot satisfy the crossing.
        if (polygon[:, 1].min() >= upper_min_y
                and span[1, 1] >= bounds[0, 1] and span[0, 1] <= bounds[1, 1]):
            upper[face] = span
            hit = cross_section(projected, centreline)
            if hit is not None:
                centreline_native.append(hit)
        if abs(projected[:, 0].mean() - bounds[:, 0].mean()) > (bounds[1, 0] - bounds[0, 0]) / 4:
            continue
        delta = terrain_delta(polygon, field, origin, clip, area)
        if delta is None or max(abs(delta[0]), abs(delta[1])) > layer_bound:
            continue
        sweep_min = polygon.min(axis=0) - (radius, max(quantum, delta[1]), radius)
        sweep_max = polygon.max(axis=0) + (radius, height + max(quantum, -delta[0]), radius)
        # Reject any possible contact. An empty bounding-box intersection is
        # sufficient to certify this candidate against both bridge meshes.
        if np.any(np.all((tri_low <= sweep_max) & (tri_high >= sweep_min), axis=1)):
            continue
        lower[face] = span
        lower_in_projection += bool(intact.footprint_owners(polygon, clip, area))

    def crossing(faces, axis, excluded=()):
        starts = [face for face, span in faces.items() if span[0, axis] <= bounds[0, axis]]
        ends = {face for face, span in faces.items() if span[1, axis] >= bounds[1, axis]}
        return graph_route(world, faces.keys() - set(excluded), starts, ends), (len(starts), len(ends))

    def largest_component(faces, axis):
        todo = set(faces)
        spans = []
        while todo:
            first = todo.pop()
            frontier = [first]
            lo, hi = faces[first][:, axis]
            for face in frontier:
                for neighbour in world.neighbours(face):
                    if neighbour in todo:
                        todo.remove(neighbour)
                        frontier.append(neighbour)
                        edge_lo, edge_hi = faces[neighbour][:, axis]
                        lo, hi = min(lo, edge_lo), max(hi, edge_hi)
            spans.append((len(frontier), float(lo), float(hi)))
        return max(spans, default=None)

    def identifiers(path):
        return [(world.tile_of[face].number, face.index) for face in path]

    removed = {face for face in upper if (world.tile_of[face].number, face.index) in supported}
    above_before, upper_terminals = crossing(upper, 0)
    above_after, _ = crossing(upper, 0, removed)
    below, lower_terminals = crossing(lower, 1)
    centreline_source = []
    for triangle in intact.triangles[intact.det < 0]:
        clipped, _ = cut_half_plane(triangle, triangle[:, 1] - upper_min_y)
        if len(clipped) < 3:
            continue
        hit = cross_section((clipped[:, [0, 2]] - pivot[[0, 2]]) @ axes, centreline)
        if hit is not None:
            centreline_source.append(hit)
    native_gaps_on_source_support = [
        gap for lo, hi in centreline_source
        for gap in interval_gaps(centreline_native, lo, hi)
    ]
    widest = max((hi - lo for lo, hi in native_gaps_on_source_support), default=0.0)
    native_gaps = interval_gaps(centreline_native, *bounds[:, 0])
    result = {
        'quantization_bound_m': quantum, 'existing_bake_agent_radius_m': radius,
        'existing_bake_agent_height_m': height, 'lower_terrain_height_bound_m': layer_bound,
        'spans_at_source_bridge_projection_m': bounds.tolist(),
        'upper_local_faces': len(upper), 'upper_faces_excluded_without_fixed_wreck_support': len(removed),
        'upper_terminals': upper_terminals, 'upper_largest_component': largest_component(upper, 0),
        'upper_source_centreline_gaps_m': interval_gaps(centreline_source, *bounds[:, 0]),
        'upper_native_centreline_gaps_m': native_gaps,
        'widest_native_centreline_gap_on_single_source_triangle_m': widest,
        'upper_crossing_existing_edges': identifiers(above_before),
        'upper_crossing_after_excluding_proven_lost_support': identifiers(above_after),
        'lower_terrain_faces_clear_of_both_bridge_meshes': len(lower),
        'lower_terrain_faces_within_bridge_projection': lower_in_projection,
        'lower_terminals': lower_terminals, 'lower_largest_component': largest_component(lower, 1),
        'lower_crossing_existing_edges_clear_of_both_bridge_meshes': identifiers(below),
    }
    if legacy_bridge is not None:
        old_model, old_fragments = legacy_bridge
        gap_contacts = []
        for lo, hi in native_gaps:
            x, z = np.array(((lo + hi) / 2, centreline)) @ axes.T + pivot[[0, 2]]
            _, deck_height = min((abs(delta), pivot[1] + delta)
                                 for hits in intact.vertical_hits(np.array((x, pivot[1], z))).values()
                                 for delta, up in hits if up)
            sweep_min = (lo, centreline - radius, deck_height + quantum)
            sweep_max = (hi, centreline + radius, deck_height + height)
            gap_contacts.append({
                'gap_length_m': hi - lo, 'source_deck_sample_y_m': deck_height,
                'old_ordinary_collision_triangles': clearance_contacts(old_model, axes, pivot, sweep_min, sweep_max),
                'old_debris_collision_triangles': clearance_contacts(old_fragments, axes, pivot, sweep_min, sweep_max),
                'corrected_intact_collision_triangles': clearance_contacts(
                    intact.triangles, axes, pivot, sweep_min, sweep_max),
            })
        result['upper_gap_clearance_probe'] = gap_contacts
    return result


def audit(args):
    sys.path[:0] = [str(args.project / 'source/components/missions/tools'),
                    str(args.project / 'source/components/missions/pylib'),
                    str(args.project / 'source/components/maps/pylib'),
                    str(args.project / 'reference_r338/components/maps/backend')]
    from build_raw_edf41_missions import ArchiveSet
    from source_model_nav_geometry import broken_model, resource_key
    from valley_bridge_nav_input import original_bridge_collision, replace_intact_bridge
    from bigmap import DEF, MapB, Marc
    import map_legacy
    import sk_map
    import sk_terrain

    level = 'SK_VALLEY01'
    owner = 311
    game = ArchiveSet(args.edf41)
    original_mac = game.read(f'MAP/{level}.MAC')
    original_mad = game.read(f'MAP/{level}.MAD')
    pose_proof = json.loads(args.pose_replay.read_text(encoding='utf-8'))
    bridge = original_bridge_collision(original_mac, original_mad, pose_proof)
    phases = bridge.phases
    src_mac = map_legacy.mac_from_legacy(original_mac, scene_sgos='edf6')
    packed_mac = Marc.parse(src_mac)
    mapb = MapB(packed_mac.get('map.mapb'))
    damaged_model = broken_model(mapb, owner, DEF)
    name = sk_map.find_shfb(packed_mac)
    field = sk_terrain.parse(packed_mac.get(name))
    origin = sk_map.field_origin(packed_mac.get('map.mapb'), name)
    override = args.bundle / 'Mods/MissionBundles/EDF41_Standalone/override/MAP'
    mad = (override / f'{level}.MAD').read_bytes()
    ordinary = PureWindowsPath(phases.intact_resource).stem
    explicit = PureWindowsPath(phases.wreck_resource).stem
    if resource_key(damaged_model) != explicit:
        raise ValueError('The MAPB destroyed model has changed independently of the MAPO collider')
    live, broken = phases.intact_model, phases.fixed_wreck
    registered = pose_proof['world_insertion']
    registered_wreck = pose_proof['fixed_wreck_insertion']
    if len(live.local_faces) != 2738 or len(broken.local_faces) != 980:
        raise ValueError('Unexpected original Valley full-model or explicit MAPO collider')
    sys.path.insert(0, str(args.suite_tools))
    import native_map_collision
    import native_object_nav

    physics = native_map_collision.MapCollision(mad)
    definitions = {key: [physics.shape(item) for item in physics.bodies[key]]
                   for key in (ordinary, explicit, ordinary + '_hk')}
    only = {owner, *bridge.collapse_children} if args.route_check else {owner}
    previous = native_map_collision.world_triangles(src_mac, mad, only=only, collision=physics)
    previous_bridge = previous['owner'] == owner
    previous_count = int(np.count_nonzero(previous_bridge))
    part_counts = {k: sum(map(len, shapes)) for k, shapes in definitions.items()}
    if previous_count != part_counts[ordinary] + part_counts[ordinary + '_hk']:
        raise ValueError('Previous source navigation input no longer matches its audited role mix')
    legacy_bridge = None
    if args.clearance_check:
        original_object_tables = native_map_collision.nfm.DonorMap(*native_map_collision.nfm.mac_tables(src_mac))
        old_parts = native_map_collision.placement_parts(original_object_tables,
                                                          native_map_collision.fork._placements(src_mac))
        (names, turn, move), = old_parts[owner]
        if sorted(names) != [ordinary, ordinary + '_hk']:
            raise ValueError('Historical input did not combine the ordinary bridge and debris in a single part')
        # This is the order and transform used by the authoring collision reader.
        legacy_bridge = tuple(np.concatenate(definitions[key]) @ turn.T + move + registered['placement_translation'][:3]
                              for key in sorted(names))
        if not np.array_equal(np.concatenate(legacy_bridge), previous['triangles'][previous_bridge]):
            raise ValueError('Historical input differs from the individually identified bridge resources')
    tris, collapsed = bridge.intact_triangles, bridge.wreck_triangles
    query = ContactIndex(tris, np.full(len(tris), owner, dtype=int))
    broken_query = ContactIndex(collapsed, np.full(len(collapsed), owner, dtype=int))
    lo, hi = tris.min(axis=(0, 1))[[0, 2]], tris.max(axis=(0, 1))[[0, 2]]
    native_report = json.loads((args.project / 'sk_full_source_2m_nav/SK_VALLEY01_NAV_READBACK.json').read_text())
    worlds = {}
    for mode, suffix in [('HUMAN', 'NAVMESH_H'), ('BIG', 'NAVMESH')]:
        hkt = (override / f'{level}.{suffix}.HKT').read_bytes()
        nvmd = (override / f'{level}.{suffix}.NVMD').read_bytes()
        world = native_object_nav.World(hkt, nvmd)
        quantization_bound = native_report['variants'][mode]['profile']['cell_height']
        faces = []
        intersecting = 0
        ambiguous = 0
        missing_plane_coverage = 0
        for face in world.near(lo, hi):
            poly = world.polygon(face)
            samples = [*poly, poly.mean(axis=0)]
            if owner not in query.footprint_owners(poly, native_object_nav.clip, native_object_nav.area):
                continue
            intersecting += 1
            contact = []
            ground = []
            for p in samples:
                supported = [abs(d) for d, up in query.vertical_hits(p).get(owner, ()) if up]
                height = ground_height(p, field, origin)
                if supported and height is not None:
                    contact.append(min(supported))
                    ground.append(float(p[1] - height))
            if (len(contact) != len(samples) or max(contact) > quantization_bound
                    or min(ground) <= quantization_bound):
                ambiguous += 1
                continue
            face_plane = plane_of(poly, native_object_nav.area)
            delta = None if face_plane is None else terrain_gap_range(
                face_plane, field, origin, native_object_nav.clip, native_object_nav.area)
            gap = None if delta is None else delta[0]
            if (gap is None or gap <= quantization_bound
                    or not covered_by_bridge(face_plane, query, native_object_nav.clip,
                                             native_object_nav.area, quantization_bound)):
                missing_plane_coverage += 1
                continue
            faces.append({'section': world.tile_of[face].number, 'face': face.index,
                          'max_sample_bridge_height_delta_m': max(contact), 'min_terrain_below_m': gap,
                          'damaged_mesh_support_at_same_height': next(contact_patches(
                              face_plane, broken_query, native_object_nav.clip,
                              native_object_nav.area, quantization_bound), None) is not None})
        worlds[mode] = {'hkt_sha256': sha256(hkt).hexdigest(),
                        'draft_bridge_support_faces': faces, 'faces_touching_bridge_projection': intersecting,
                        'not_unambiguously_bridged_at_samples': ambiguous,
                        'faces_rejected_in_complete_polygon_check': missing_plane_coverage,
                        'bake_cell_height_m': quantization_bound}
        if args.route_check:
            lost_support = {(row['section'], row['face']) for row in faces
                            if not row['damaged_mesh_support_at_same_height']}
            worlds[mode]['route_check'] = compare_bridge_routes(
                world, field, origin, query, broken_query, native_report['variants'][mode]['profile'],
                np.asarray(registered['placement_translation'][:3]), lost_support,
                native_object_nav.clip, native_object_nav.area, legacy_bridge)
        print(mode, 'distinct bridge support', len(faces), 'ambiguous', ambiguous, flush=True)
    report = {'level': level, 'source_mac_sha256': sha256(original_mac).hexdigest(),
            'source_mad_sha256': sha256(original_mad).hexdigest(),
            'converted_mad_sha256': sha256(mad).hexdigest(), 'placement': owner,
            'collision_triangles_ordinary_model': len(tris), 'collision_triangles_by_resource': part_counts,
            'prior_authoring_world_triangles': previous_count,
            'prior_authoring_data_includes_explicit_mapo': False,
            'prior_authoring_data_includes_break_pieces': True,
            'mapb_destroyed_model': damaged_model,
            'ordinary_world_insertion': registered,
            'fixed_wreck_insertion': registered_wreck,
            'phase_pose_replay_sha256': sha256(args.pose_replay.read_bytes()).hexdigest(),
            'source_shapes': {state: {'body': shape.name, 'body_id': shape.body_id, 'shape_id': shape.shape_id,
                                      'body_translation_m': shape.body_matrix[3, :3].tolist()}
                              for state, shape in (('ordinary', live), ('damaged', broken))},
            'sources': [phases.intact_resource, phases.wreck_resource], 'worlds': worlds,
            'scope': 'COMPLETE_SOURCE_SUPPORT_FOOTPRINT_AND_TERRAIN_SEPARATION__NO_ROLE_WRITTEN'}
    if args.route_check:
        corrected = replace_intact_bridge(previous, bridge)
        corrected_bridge = corrected['owner'] == owner
        if (not np.array_equal(corrected['triangles'][corrected_bridge], tris)
                or not np.array_equal(corrected['triangles'][~corrected_bridge], previous['triangles'][~previous_bridge])
                or not np.array_equal(corrected['owner'][~corrected_bridge], previous['owner'][~previous_bridge])):
            raise ValueError('Valley input repair altered geometry outside the original bridge')
        report['collision_input_recheck'] = {
            'previous_bridge_triangles': previous_count,
            'intact_bridge_triangles': len(tris),
            'separate_fixed_wreck_triangles': len(collapsed),
            'other_mapb_placements_preserved': len(np.unique(corrected['owner'][~corrected_bridge])),
            'other_triangles_preserved': int(np.count_nonzero(~corrected_bridge)),
        }
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf41', 'bundle', 'suite-tools', 'pose-replay', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    parser.add_argument('--route-check', action='store_true')
    parser.add_argument('--clearance-check', action='store_true')
    args = parser.parse_args()
    if args.clearance_check and not args.route_check:
        parser.error('--clearance-check requires --route-check')
    report = audit(args)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(report, file, indent=2)
        file.write('\n')
