"""Moved route points (pylib/route_anchors.py) must be reachable on the navigation mesh of their map.

    python test_route_anchors.py <EDF41_Standalone>

Reads a built bundle, changes nothing. For each moved point and its neighbours on the route: the nearest place of
the mesh, in 3D as the game asks for it, must belong to the main mesh, and the moved point must stand on it. The same
check must fail for the old positions, or it proves nothing; the points moved for the broken bridge of MP001
have checks of their own. HUMAN is the mesh of soldiers and vehicles; the vehicle
of M133 is also checked on BIG. Moved spawn points must stand on the main BIG mesh, and nothing else in the file may
change. Static: it does not show how the game moves a unit.
"""
from __future__ import annotations

import hashlib
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'pylib'), str(ROOT.parent / 'maps/pylib'), str(ROOT.parent / 'maps/nav_backend'),
                str(ROOT.parent / 'maps/collision_backend')]
import numpy as np  # noqa: E402
import rmpa_legacy  # noqa: E402
from route_anchors import (ANCHORS, SPAWNS, SPREAD, correct_route_anchors, correct_spawn_points, position,
                           spawn_points, spread_groups)  # noqa: E402

OFF_RAMP = {('MP001', i) for i in (19, 20, 36, 37)}   # reachable before, but up on the bridge or its ramp
EASTWARD = {('MP001', 35)}   # reachable before, but on the side of the long way round
JOBS = (('M133', 'NW_KASENJIKI01', '.NAVMESH_H.HKT'), ('M133', 'NW_KASENJIKI01', '.NAVMESH.HKT'),
        ('MP001', 'NW_KASENJIKI01', '.NAVMESH_H.HKT'), ('M210', 'NW_SINSUIKOUEN', '.NAVMESH_H.HKT'))


def distance(p, tri):
    """Distance from p to each triangle (n, 3, 3), and the horizontal part of it."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    n = np.cross(b - a, c - a)
    nn = np.maximum((n * n).sum(1), 1e-12)
    foot = p - n * (((p - a) * n).sum(1) / nn)[:, None]
    inside = np.ones(len(tri), bool)
    best, near = np.full(len(tri), np.inf), np.zeros((len(tri), 3))
    for u, v in ((a, b), (b, c), (c, a)):
        inside &= (np.cross(v - u, foot - u) * n).sum(1) >= 0
        e = v - u
        t = np.clip(((p - u) * e).sum(1) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
        q = u + e * t[:, None]
        d = np.linalg.norm(p - q, axis=1)
        near[d < best] = q[d < best]
        best = np.minimum(best, d)
    inside &= nn > 1e-10
    near[inside] = foot[inside]
    return np.linalg.norm(p - near, axis=1), np.hypot(p[0] - near[:, 0], p[2] - near[:, 2])


def load_mesh(path: Path):
    """Triangles of the mesh, and for each whether it belongs to the largest connected part."""
    from fresh_navmesh_hkt_core import decode_structural_core
    from native_hkt_portal_width_routes import graph_from_decoded
    root = decode_structural_core(path.read_bytes())
    links = graph_from_decoded(root, None).adjacency
    parent = list(range(len(links)))

    def top(i):
        while parent[i] != i:
            parent[i] = i = parent[parent[i]]
        return i
    for a, row in enumerate(links):
        for b in row:
            parent[top(a)] = top(b)
    part = np.array([top(i) for i in range(len(links))])
    main = np.bincount(part).argmax()
    tri, owner = [], []
    face = 0
    for row in root['namedVariants']:
        if row['className'] != 'hkaiNavMesh':
            continue
        nav = row['variant']
        for f in nav['faces']:
            first = f['startEdgeIndex']
            loop = [nav['vertices'][nav['edges'][e]['a']][:3] for e in range(first, first + f['numEdges'])]
            for k in range(1, len(loop) - 1):
                tri.append((loop[0], loop[k], loop[k + 1]))
                owner.append(part[face] == main)
            face += 1
    if face != len(links):
        raise ValueError(f'{path.name}: {face} faces, {len(links)} in the graph')
    return np.array(tri, float), np.array(owner)


def check(bundle: Path, mid: str, map_name: str, suffix: str) -> tuple[list[str], list[str]]:
    data = (bundle / f'campaign/missions/{mid}/MISSION.RMPA').read_bytes()
    want, moves = ANCHORS[mid]
    if hashlib.sha256(data).hexdigest() == want:   # a bundle from before this change
        data = correct_route_anchors(mid, data)
    waypoints = rmpa_legacy.decode6(data)[0]['routes']['list'][0]['wps']
    tri, on_main = load_mesh(bundle / f'override/MAP/{map_name}{suffix}')
    human = suffix.startswith('.NAVMESH_H')

    def reach(p):
        d, flat = distance(np.array(p, float), tri)
        i = d.argmin()
        return bool(on_main[i]), float(d[i]), float(flat[i])

    lines, bad = [], []
    for index, (old, new) in moves.items():
        got = position(waypoints[index])
        if math.dist(got, new) > 1e-3:
            bad.append(f'{mid} point {index} is at {got}, expected {new}')
        for i in (index, *waypoints[index]['links']):
            main, d, flat = reach(position(waypoints[i]))
            ok = main and (i != index or flat < 0.1)
            lines.append(f'{mid}{suffix} point {i}: main mesh {main}, {d:.2f} m ({flat:.2f} m flat)')
            if not ok:
                bad.append('NOT REACHABLE ' + lines[-1])
        if (mid, index) in OFF_RAMP:
            up = [p[1] + math.sqrt(max(d * d - flat * flat, 0)) for p, (_, d, flat) in ((old, reach(old)), (new, reach(new)))]
            if up[0] < 0.7 or up[1] > 0.4:
                bad.append(f'{mid} point {index} does not move from the ramp to the street: {up}')
        elif (mid, index) in EASTWARD:
            if new[0] < 143:
                bad.append(f'{mid} point {index} is still on the western side')
        elif human and reach(old)[0]:
            bad.append(f'{mid} point {index}: the old position passes too, so this check proves nothing')
    return lines, bad


def check_spawns(bundle: Path) -> tuple[list[str], list[str]]:
    mid, map_name = 'M124', 'NW_UNDERGROUND01'
    want, moves = SPAWNS[mid]
    data = (bundle / f'campaign/missions/{mid}/MISSION.RMPA').read_bytes()
    source = hashlib.sha256(data).hexdigest() == want   # a bundle from before this change
    after = rmpa_legacy.decode6(correct_spawn_points(mid, data) if source else data)[0]
    tri, on_main = load_mesh(bundle / f'override/MAP/{map_name}.NAVMESH.HKT')
    lines, bad = [], []
    for index, (name, _, new) in moves.items():
        got = position(spawn_points(after)[index])
        d, _ = distance(np.array(got), tri)
        i = d.argmin()
        lines.append(f'{mid} spawn {index} {name}: main mesh {bool(on_main[i])}, {d[i]:.2f} m')
        if math.dist(got, new) > 1e-3 or not on_main[i] or d[i] > 1.5:
            bad.append('WRONG SPAWN ' + lines[-1])
    if source:
        before = rmpa_legacy.decode6(data)[0]
        other = [k for k, p in spawn_points(before).items() if p != spawn_points(after)[k]]
        if sorted(other) != sorted(moves) or any(before[k] != after[k] for k in ('routes', 'shapes', 'cameras')):
            bad.append(f'{mid}: something else changed: {other}')
    return lines, bad


def check_spread(bundle: Path) -> list[str]:
    bad = []
    for mid, groups in SPREAD.items():
        script = (bundle / f'campaign/missions/{mid}/MISSION.AC').read_text('utf-8')
        for (point, creature, count), radius in groups.items():
            if script.count(f'CreateEnemyGroupUG("{point}", {radius:.1f}f, "app:/object/{creature}.sgo", {count}, ') != 1:
                bad.append(f'{mid}: {point} is not created within {radius} m')
        try:
            spread_groups(mid, script.replace('CreateEnemyGroupUG', 'Other'))
            bad.append(f'{mid}: a script without the calls was accepted')
        except ValueError:
            pass
    return bad


def unchanged_sources() -> list[str]:
    """A source that is not the known one is never touched."""
    return [f'{mid} changed an unknown source' for mid in (*ANCHORS, *SPAWNS, 'M001')
            if correct_spawn_points(mid, correct_route_anchors(mid, b'other')) != b'other']


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    bad = unchanged_sources() + check_spread(Path(sys.argv[1]))
    with ProcessPoolExecutor(2) as pool:
        spawns = pool.submit(check_spawns, Path(sys.argv[1]))
        for lines, wrong in pool.map(check, [Path(sys.argv[1])] * len(JOBS), *zip(*JOBS)):
            print(*lines, sep='\n')
            bad += wrong
        lines, wrong = spawns.result()
        print(*lines, sep='\n')
        bad += wrong
    print(*bad, 'FAIL' if bad else 'PASS', sep='\n')
    return bool(bad)


if __name__ == '__main__':
    raise SystemExit(main())
