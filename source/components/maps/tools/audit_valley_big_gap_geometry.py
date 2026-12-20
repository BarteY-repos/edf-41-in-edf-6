"""Audit both remaining BIG deck gaps against the original collision inputs."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

import numpy as np

from audit_valley_bridge_nav_support import ContactIndex, cross_section, cut_half_plane, graph_route


def prism_hits(triangles, owners, axes, pivot, lo, hi):
    projected = (triangles[:, :, [0, 2]] - pivot[[0, 2]]) @ axes
    points = np.concatenate((projected, triangles[:, :, 1:2]), axis=2)
    candidates = np.flatnonzero(np.all(points.min(axis=1) <= hi, axis=1)
                                & np.all(points.max(axis=1) >= lo, axis=1))
    count = Counter()
    for i in candidates:
        polygon = points[i]
        for axis in range(3):
            polygon, _ = cut_half_plane(polygon, polygon[:, axis] - lo[axis])
            polygon, _ = cut_half_plane(polygon, hi[axis] - polygon[:, axis])
            if len(polygon) < 3:
                break
        if len(polygon) >= 3:
            p = polygon - polygon[0]
            vector = np.cross(p, np.roll(p, -1, axis=0)).sum(axis=0)
            if np.linalg.norm(vector) > 1e-10:
                count[int(owners[i])] += 1
    return count


def audit(args):
    p = args.project
    sys.path[:0] = [str(p / 'source/components/missions/tools'), str(p / 'source/components/missions/pylib'),
                    str(p / 'source/components/maps/pylib'), str(p / 'reference_r338/components/maps/backend')]
    from build_raw_edf41_missions import ArchiveSet
    from map_legacy import mac_from_legacy
    from source_collision_lifecycle import placements
    from valley_bridge_nav_input import original_bridge_collision, replace_intact_bridge

    evidence = p / 'source/components/maps/evidence/active_nav_source_2026_12_11'
    bridge_report = json.loads((evidence / 'NVMD_VALLEY_ORIGINAL_BRIDGE_CLEARANCE_READBACK.json').read_bytes())
    registered = json.loads((evidence / 'NVMD_EDF41_MODEL_AND_WRECK_POSE_REPLAY.json').read_bytes())
    source = ArchiveSet(args.edf41)
    original_mac, original_mad = (source.read(f'MAP/SK_VALLEY01.{extension}') for extension in ('MAC', 'MAD'))
    bridge = original_bridge_collision(original_mac, original_mad, registered)
    nav_paths = args.bundle / 'Mods/MissionBundles/EDF41_Standalone/override/MAP'
    converted_mad = (nav_paths / 'SK_VALLEY01.MAD').read_bytes()
    converted_mac = mac_from_legacy(original_mac, scene_sgos='edf6')
    objects = {row.index: row.asset for row in placements(original_mac)}
    sys.path.insert(0, str(args.suite_tools))
    import native_map_collision
    import native_object_nav

    triangles = bridge.intact_triangles
    projected = triangles.reshape(-1, 3)[:, [0, 2]]
    _, basis = np.linalg.eigh(np.cov(projected.T))
    along = basis[:, 1]
    longitudinal = along * np.sign(along[np.argmax(np.abs(along))])
    axes = np.column_stack((longitudinal, (-longitudinal[1], longitudinal[0])))
    pivot = np.array(registered['world_insertion']['placement_translation'][:3])
    bounds = bridge_report['worlds']['BIG']['route_check']['spans_at_source_bridge_projection_m']
    lateral = (bounds[0][1] + bounds[1][1]) / 2
    probe = bridge_report['worlds']['BIG']['route_check']
    radius = probe['existing_bake_agent_radius_m']
    height, quantum = (probe[k] for k in ('existing_bake_agent_height_m', 'quantization_bound_m'))
    profile = json.loads((p / 'sk_full_source_2m_nav/SK_VALLEY01_NAV_READBACK.json').read_bytes())['variants']['BIG']['profile']
    voxel_radius = math.ceil(radius / profile['cell_size']) * profile['cell_size']
    tile = (projected.min(axis=0) - 2 * voxel_radius, projected.max(axis=0) + 2 * voxel_radius)
    old = native_map_collision.world_triangles(converted_mac, converted_mad,
                                               box=(tile[0][0], tile[0][1], tile[1][0], tile[1][1]))
    corrected = replace_intact_bridge(old, bridge)
    query = ContactIndex(triangles, np.full(len(triangles), bridge.placement))
    world = native_object_nav.World(*[(nav_paths / f'SK_VALLEY01.NAVMESH.{ext}').read_bytes() for ext in ('HKT', 'NVMD')])
    polygons = {}
    for face in world.near(*tile):
        polygon = world.polygon(face)
        if polygon[:, 1].min() >= pivot[1] - profile['agent_max_climb'] - quantum:
            polygons[face] = (polygon[:, [0, 2]] - pivot[[0, 2]]) @ axes

    def named(counts):
        return [{'mapb': owner, 'asset': objects[owner], 'triangles': count} for owner, count in sorted(counts.items())]

    def deck_section(polygon, along_position):
        interval = cross_section(polygon[:, ::-1], along_position)
        if interval is None or interval[1] < bounds[0][1] or interval[0] > bounds[1][1]:
            return None
        return interval

    results = []
    for (lo, hi), gap in zip(probe['upper_native_centreline_gaps_m'], probe['upper_gap_clearance_probe'], strict=True):
        if gap['old_debris_collision_triangles']:
            continue
        midpoint = (lo + hi) / 2
        x, z = np.array((midpoint, lateral)) @ axes.T + pivot[[0, 2]]
        _, y = min((abs(delta), pivot[1] + delta)
                   for hits in query.vertical_hits(np.array((x, pivot[1], z))).values()
                   for delta, up in hits if up)
        lateral_cuts = [hit for polygon in polygons.values() if (hit := deck_section(polygon, midpoint)) is not None]
        start, end = lo - profile['cell_size'], hi + profile['cell_size']
        local = {face for face, polygon in polygons.items()
                 if polygon[:, 0].max() >= start and polygon[:, 0].min() <= end
                 and polygon[:, 1].max() >= bounds[0][1] and polygon[:, 1].min() <= bounds[1][1]}
        starts = [face for face in polygons if face in local and deck_section(polygons[face], start) is not None]
        ends = {face for face in polygons if face in local and deck_section(polygons[face], end) is not None}
        path = graph_route(world, local, starts, ends)
        measurements = {}
        for label, amount in [('agent', radius), ('voxel', voxel_radius),
                              ('voxel_cell_envelope', voxel_radius + profile['cell_size'] * math.sqrt(2))]:
            clear_lo = (lo - amount, lateral - amount, y + quantum)
            clear_hi = (hi + amount, lateral + amount, y + height)
            measurements[label] = {'horizontal_margin_m': amount,
                                   'historic': named(prism_hits(old['triangles'], old['owner'], axes, pivot, clear_lo, clear_hi)),
                                   'corrected': named(prism_hits(corrected['triangles'], corrected['owner'], axes,
                                                                pivot, clear_lo, clear_hi))}
        results.append({'range_along_m': [lo, hi], 'center_world': [float(x), float(y), float(z)],
                        'big_hkt_transverse_intervals_at_center_m': lateral_cuts,
                        'big_hkt_local_crossing_bounds_m': [start, end],
                        'big_hkt_local_crossing_path': [[world.tile_of[f].number, f.index] for f in path],
                        'rectangular_collision_intersections': measurements})
    return {'level': 'SK_VALLEY01', 'profile': 'BIG', 'gaps': results, 'nav_written': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf41', 'bundle', 'suite-tools', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    args = parser.parse_args()
    report = audit(args)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(report, file, indent=2)
        file.write('\n')
    print(json.dumps(report, indent=2))
