"""Where do mission points and routes meet the navigation mesh? Checks a whole bundle, changes nothing.

    python audit_navigation.py <EDF41_Standalone> [--out FILE.json] [--cache DIR] [--jobs 4]

A unit finds a path only inside one connected part of the mesh. EDF 6 takes the nearest place of the mesh for the unit
and for its goal; when the two are on different parts there is no path at all, also no partial one. For each mission
the script reads the routes and spawn points its MISSION.AC gives to ground units and reports:

  split   two neighbouring route points (or the spawn point and the start of every route) are on different parts
  far     the nearest place of the mesh is more than 5 m away sideways: the unit cannot reach the point (5 m is
          the default reach of a route point, without height)
  pocket  a friendly unit is created on a part smaller than 200 m2, so it cannot leave that place by path

Soldiers and vehicles use HUMAN (.NAVMESH_H.HKT); other units are checked on both meshes, and only a finding on both
is reported. Units whose object name says that they fly, and fixed ones, are left out. A route is followed through
all its links, so a finding can lie on a branch that this unit does not take. Static: a finding is a place to look
at, not a proof of how a unit moves in the game.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'pylib'), str(ROOT / 'tools'), str(ROOT.parent / 'maps/pylib'),
                str(ROOT.parent / 'maps/nav_backend'), str(ROOT.parent / 'maps/collision_backend')]
import numpy as np  # noqa: E402
import rmpa_legacy  # noqa: E402

REACH, POCKET = 5.0, 200.0
WORLDS = {'HUMAN': '.NAVMESH_H.HKT', 'BIG': '.NAVMESH.HKT'}
AIR = re.compile(r'ufo|carrier|mother|bee|wasp|dragon|drone|heli|bomber|fighter|plane|transporter|flying|satan|argo|'
                 r'eartheater|laputa|hornet|wyvern|401m|turret|cannon|battery|gate|hole|nest|brute|vehicle50', re.I)
OURS = re.compile(r'aiarmy|aiheavy|aicivil|aiengineer|ai_|_ai\b|civilian|vehicle|caliban|soldier|airanger|aiwing', re.I)


def triangles(path: Path) -> dict:
    """Triangles of all faces, the connected part of each, and the area of each part (largest first)."""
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
    tri, owner, face = [], [], 0
    for row in root['namedVariants']:
        if row['className'] != 'hkaiNavMesh':
            continue
        nav = row['variant']
        points, edges, faces = nav['vertices'], nav['edges'], nav['faces']
        for item in faces if isinstance(faces, list) else [faces]:
            first = item['startEdgeIndex']
            ring = [points[edges[e]['a']][:3] for e in range(first, first + item['numEdges'])]
            for k in range(1, len(ring) - 1):
                tri.append((ring[0], ring[k], ring[k + 1]))
                owner.append(top(face))
            face += 1
    if face != len(links):
        raise ValueError(f'{path.name}: {face} faces, graph has {len(links)}')
    tri = np.array(tri, float)
    size = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    _, part = np.unique(owner, return_inverse=True)
    area = np.bincount(part, size)
    rank = np.argsort(np.argsort(-area, kind='stable'), kind='stable')
    return dict(tri=tri, part=rank[part], area=np.sort(area)[::-1])


def load(path: Path, cache: Path | None) -> dict:
    if cache:
        saved = Path(cache) / f'{hashlib.sha256(path.read_bytes()).hexdigest()}.audit.npz'
        if saved.is_file():
            return dict(np.load(saved))
        mesh = triangles(path)
        saved.parent.mkdir(parents=True, exist_ok=True)
        np.savez(saved, **mesh)
        return mesh
    return triangles(path)


class Mesh:
    def __init__(self, data):
        self.tri, self.part, self.area = data['tri'], data['part'], data['area']
        self.low, self.high = self.tri.min(1), self.tri.max(1)
        self.known = {}

    def near(self, p, part=None):
        """Nearest place in 3D, as the game asks for it: part, distance, sideways distance, place."""
        key = (*p, part)
        if key not in self.known:
            self.known[key] = self.search(np.array(p, float), part)
        return self.known[key]

    def search(self, p, part):
        from test_route_anchors import distance
        gap = np.linalg.norm(np.maximum(np.maximum(self.low - p, p - self.high), 0), axis=1)
        rows = np.arange(len(gap)) if part is None else np.flatnonzero(self.part == part)
        for reach in (8.0, 40.0, 200.0, np.inf):
            k = rows[gap[rows] <= reach]
            if len(k):
                d, flat = distance(p, self.tri[k])
                i = d.argmin()
                if d[i] <= reach:
                    return int(self.part[k[i]]), float(d[i]), float(flat[i])
        raise ValueError('empty mesh')


def place(row):
    return tuple(struct.unpack('>f', v)[0] for v in row['pos'][:3])


def spots(rows):
    """Spawn points; they lie in named groups inside sections."""
    for row in rows:
        if 'pos' in row:
            yield row['name'], place(row)
        else:
            yield from spots(row['items'])


CALL = re.compile(r'(?:([A-Za-z_]\w*)\s*=\s*)?\b(Create\w+|SetAiRoute|SetAiPath|Map)\(([^;]*)\)\s*;')


def orders(script: str):
    """Map file, created units (point, object, call) and the routes each of them gets."""
    level, last, everywhere, units = None, {}, {}, []
    calls = [(m[1], m[2], re.findall(r'"([^"]*)"', m[3]), m[3].split(',')[0].strip())
             for m in CALL.finditer(re.sub(r'/\*.*?\*/', '', script, flags=re.S))]
    routed = []
    for name, call, text, first in calls:
        if call == 'Map' and level is None:
            level = text[0].rsplit('/', 1)[-1].rsplit('.', 1)[0].upper()
        elif call.startswith('Create') and len(text) > 1:
            objects = [t.rsplit('/', 1)[-1].rsplit('.', 1)[0] for t in text if '.sgo' in t.lower()]
            if objects:
                unit = dict(call=call, point=text[0], object=objects[0], routes=[])
                units.append(unit)
                if name:
                    last[name] = unit
                    everywhere.setdefault(name, unit)
        elif call in ('SetAiRoute', 'SetAiPath') and text and text[0].lower() != 'navigationmap':
            routed.append((last.get(first), first, text[0]))
    for unit, name, route in routed:
        unit = unit or everywhere.get(name)
        if unit is not None:
            unit['routes'].append(route)
    return level, units, [r for u, n, r in routed if u is None and n not in everywhere]


def mission(folder: Path, meshes):
    level, units, lost = orders((folder / 'MISSION.AC').read_text('utf-8', 'replace'))
    scene = rmpa_legacy.decode6((folder / 'MISSION.RMPA').read_bytes())[0]
    way = {w['index']: w for r in scene['routes']['list'] for w in r['wps']} if scene.get('routes') else {}
    points = dict(spots((scene.get('points') or {}).get('list', ())))
    out, checked = [], Counter()

    def add(kind, unit, world, **more):
        row = dict(mission=folder.name, map=level, kind=kind, object=unit['object'], point=unit['point'], world=world, **more)
        if row not in out:
            out.append(row)

    for unit in units:
        if AIR.search(unit['object']) or 'Flying' in unit['call'] or 'Transporter' in unit['call']:
            checked['skipped units'] += 1
            continue
        ours = unit['call'].startswith('CreateFriend') or bool(OURS.search(unit['object']))
        found = {}
        for world in ('HUMAN',) if ours else ('HUMAN', 'BIG'):
            mesh, rows = meshes[level, world], []
            near = lambda q: mesh.near(q)  # noqa: E731
            start = points.get(unit['point'])
            here = near(start) if start else None
            if here and ours:
                checked['spawn points'] += 1
                if mesh.area[here[0]] < POCKET:
                    rows.append(('pocket', dict(at=start, part=here[0], area=round(float(mesh.area[here[0]])))))
            starts = []
            for route in unit['routes']:
                first = next((w for w in way.values() if w['name'] == route), None)
                if first is None:
                    checked['routes not found'] += 1
                    continue
                checked['routes'] += 1
                todo, seen, edges = [first['index']], {first['index']}, set()
                while todo:
                    a = todo.pop()
                    for b in way[a]['links']:
                        if b in way:
                            edges.add((min(a, b), max(a, b)))
                            if b not in seen:
                                seen.add(b)
                                todo.append(b)
                spot = {i: near(place(way[i])) for i in seen}
                for i in sorted(seen):
                    if spot[i][2] > REACH:
                        rows.append(('far', dict(route=route, waypoint=i, at=place(way[i]), sideways=round(spot[i][2], 1))))
                links = [(place(way[a]), a, spot[a], b, spot[b]) for a, b in sorted(edges)]
                starts.append((route, first['index'], spot[first['index']]))
                for at, a, pa, b, pb in links:
                    if pa[0] != pb[0]:
                        rows.append(('split', dict(route=route, link=[a, b], at=at, parts=[pa[0], pb[0]],
                                                   areas=[round(float(mesh.area[p[0]])) for p in (pa, pb)],
                                                   other=round(mesh.near(place(way[b]), pa[0])[1], 1))))
            # the script order of the routes is not their order in the game: one start on the part of the unit is enough
            if here and starts and all(s[2][0] != here[0] for s in starts):
                rows.append(('split', dict(route=starts[0][0], link=['spawn', [s[1] for s in starts]], at=start,
                                           parts=[here[0], starts[0][2][0]],
                                           areas=[round(float(mesh.area[k])) for k in (here[0], starts[0][2][0])],
                                           other=round(min(mesh.near(place(way[s[1]]), here[0])[1] for s in starts), 1))))
            found[world] = rows
        if ours:
            for kind, more in found['HUMAN']:
                add(kind, unit, 'HUMAN', **more)
        else:
            key = lambda r: (r[0], str(r[1].get('link', r[1].get('waypoint'))), r[1].get('route'))  # noqa: E731
            both = {key(r) for r in found['HUMAN']} & {key(r) for r in found['BIG']}
            for kind, more in found['HUMAN']:
                if key((kind, more)) in both:
                    add(kind, unit, 'HUMAN+BIG', **more)
    return level, out, checked, len(lost)


def one_map(job):
    """Both meshes of one map and all missions on it."""
    bundle, level, folders, cache = job
    meshes = {(level, w): Mesh(load(bundle / 'override/MAP' / (level + end), cache)) for w, end in WORLDS.items()}
    return {w: mesh.area for (_, w), mesh in meshes.items()}, [mission(f, meshes) for f in folders]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('bundle', type=Path)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--cache', type=Path)
    ap.add_argument('--jobs', type=int, default=4)
    args = ap.parse_args()
    folders = sorted(p.parent for p in args.bundle.glob('*/missions/*/MISSION.AC'))
    maps: dict[str, list[Path]] = {}
    for folder in folders:
        maps.setdefault(orders((folder / 'MISSION.AC').read_text('utf-8', 'replace'))[0], []).append(folder)
    # the largest meshes first, so that no worker is left alone with one of them
    order = sorted(maps, key=lambda m: -(args.bundle / 'override/MAP' / (m + WORLDS['HUMAN'])).stat().st_size)
    with ProcessPoolExecutor(args.jobs) as pool:
        done = dict(zip(order, pool.map(one_map, [(args.bundle, m, maps[m], args.cache) for m in order])))
    print(f'{"map":22}{"world":7}{"parts":>7}{"area m2":>10}{"largest":>9}  next parts, m2')
    rows, total, lost = [], Counter(), 0
    for m in sorted(maps):
        for w, a in done[m][0].items():
            print(f'{m:22}{w:7}{len(a):7}{a.sum():10.0f}{a[0] / a.sum():9.1%}  {" ".join(f"{v:.0f}" for v in a[1:5])}')
        for _, found, checked, missing in done[m][1]:
            rows += found
            total += checked
            lost += missing
    rows.sort(key=lambda r: r['mission'])
    print(f'\nmissions {len(folders)}, {dict(total)}, routes of unknown units {lost}')
    print('findings', dict(Counter(r['kind'] for r in rows)), 'in', len({r['mission'] for r in rows}), 'missions\n')
    for r in rows:
        extra = {k: v for k, v in r.items() if k not in ('mission', 'map', 'kind', 'object', 'point', 'world', 'at')}
        print(r['mission'], r['map'], r['kind'], r['object'], r['world'], tuple(round(v, 1) for v in r['at']), extra)
    if args.out:
        maps_out = {f'{m}/{w}': [round(float(v), 1) for v in a[:20]] for m in maps for w, a in done[m][0].items()}
        args.out.write_text(json.dumps(dict(maps=maps_out, findings=rows), ensure_ascii=False, indent=1), 'utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
