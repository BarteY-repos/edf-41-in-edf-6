"""Measure whether live-object collision contacts explain native C roles.

The target role is read only after collecting the exact projected intersections
of independently selected MAPB placements. No HKT/NVMD is emitted.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys

import numpy as np


class ContactIndex:
    def __init__(self, triangles, owners):
        xz = triangles[:, :, [0, 2]]
        self.xz = xz
        self.triangles = triangles
        self.owners = owners
        self.base = xz[:, 0, :]
        self.u = xz[:, 1, :] - self.base
        self.v = xz[:, 2, :] - self.base
        self.det = self.u[:, 0] * self.v[:, 1] - self.u[:, 1] * self.v[:, 0]
        self.triangles_by_owner = defaultdict(list)
        for i, owner in enumerate(owners):
            self.triangles_by_owner[int(owner)].append(i)
        self.cell = 8.0
        # AABB here indexes candidates only. Each hit has to pass actual triangle
        # intersection in projected coordinates.
        lo = np.floor(xz.min(axis=1) / self.cell).astype(int)
        hi = np.floor(xz.max(axis=1) / self.cell).astype(int)
        self.bins = defaultdict(list)
        for i in np.flatnonzero(abs(self.det) > 1e-12):
            for x in range(lo[i, 0], hi[i, 0] + 1):
                for z in range(lo[i, 1], hi[i, 1] + 1):
                    self.bins[x, z].append(i)

    def vertical_hits(self, p):
        indices = self.bins.get((math.floor(p[0] / self.cell), math.floor(p[2] / self.cell)))
        if not indices:
            return {}
        q = p[[0, 2]] - self.base[indices]
        u, v, det = self.u[indices], self.v[indices], self.det[indices]
        a = (q[:, 0] * v[:, 1] - q[:, 1] * v[:, 0]) / det
        b = (u[:, 0] * q[:, 1] - u[:, 1] * q[:, 0]) / det
        hit = (a >= -1e-8) & (b >= -1e-8) & (a + b <= 1 + 1e-8)
        ids = np.asarray(indices)[hit]
        y = self.triangles[ids, :, 1]
        d = y[:, 0] + a[hit] * (y[:, 1] - y[:, 0]) + b[hit] * (y[:, 2] - y[:, 0]) - p[1]
        result = defaultdict(list)
        for owner, value, det in zip(self.owners[ids], d, self.det[ids], strict=True):
            result[int(owner)].append((float(value), det < 0))
        return result

    def candidates(self, xz):
        lo = np.floor(xz.min(axis=0) / self.cell).astype(int)
        hi = np.floor(xz.max(axis=0) / self.cell).astype(int)
        return {i for x in range(lo[0], hi[0] + 1) for z in range(lo[1], hi[1] + 1)
                for i in self.bins.get((x, z), ())}

    def footprint_owners(self, polygon, clip, area):
        xz = polygon[:, [0, 2]]
        if area(xz) < 0:
            xz = xz[::-1]
        found = set()
        for i in self.candidates(xz):
            owner = int(self.owners[i])
            if owner in found:
                continue
            plane = self.xz[i] if self.det[i] > 0 else self.xz[i, ::-1]
            overlap = clip(xz, plane)
            if len(overlap) >= 3 and area(overlap) > 1e-8:
                found.add(owner)
        return found

    def projection_gap(self, polygon, owner):
        triangles = self.xz[self.triangles_by_owner[owner]]
        if not len(triangles):
            return None

        def distance_to_edges(points, a, b):
            ab = b - a
            offset = points - a
            square = np.sum(ab * ab, axis=-1)
            along = np.divide(np.sum(offset * ab, axis=-1), square,
                              out=np.zeros(offset.shape[:-1]), where=square > 0)
            return float(np.linalg.norm(offset - np.clip(along, 0, 1)[..., None] * ab, axis=-1).min())

        xz = polygon[:, [0, 2]]
        edges = triangles.reshape(-1, 2)
        next_edge = np.roll(triangles, -1, axis=1).reshape(-1, 2)
        return min(distance_to_edges(xz[:, None, :], edges, next_edge),
                   distance_to_edges(edges[:, None, :], xz, np.roll(xz, -1, axis=0)))


def score(index, native, count, clip, area, names, selected):
    b_owners = defaultdict(set)
    for i, b in enumerate(native.nvmd.a):
        if 0 < b < len(native.nvmd.b):
            b_owners[b].add(i)
    footprints = defaultdict(list)
    for face, row in native.rows_of.items():
        if row[0] == 65535:
            continue
        kind = 'mixed' if row[0] and row[1] else 'support' if row[0] else 'obstruction' if row[1] else 'neutral'
        footprints[kind].append((face, row))

    report = {}
    for kind, cohort in sorted(footprints.items()):
        sample = range(len(cohort)) if len(cohort) <= count else np.linspace(0, len(cohort) - 1, count, dtype=int)
        stats = Counter()
        missing = Counter()
        owner_details = defaultdict(set)
        gaps = defaultdict(list)
        for k in sample:
            face, row = cohort[k]
            polygon = native.polygon(face)
            mid = polygon.mean(axis=0)
            # One point per polygon plus one toward each corner. No label from
            # the native face influences which triangles or points are probed.
            contacts = [index.vertical_hits(point) for point in (mid, *((3 * mid + polygon) / 4))]
            top_at_mid = {owner: max(v[0] for v in h) for owner, h in contacts[0].items()}
            above_at_mid = sorted((min(d for d, _ in h if d >= 0), owner)
                                  for owner, h in contacts[0].items() if any(d >= 0 for d, _ in h))
            supports_at_mid = sorted((min(abs(d) for d, up in h if up), owner)
                                     for owner, h in contacts[0].items() if any(up for _, up in h))
            footprint = index.footprint_owners(polygon, clip, area) if kind != 'neutral' else set()
            for side, expected in [('field0', row[0]), ('field1', row[1])]:
                if not expected and kind != 'neutral':
                    continue
                wanted = b_owners[expected]
                closest = sorted(top_at_mid, key=lambda x: abs(top_at_mid[x]))
                above = [o for o in closest if top_at_mid[o] >= 0]
                below = [o for o in closest if top_at_mid[o] <= 0]
                stats[side + '_samples'] += 1
                if expected == 0:
                    stats[side + '_neutral_has_candidate_projection'] += bool(closest)
                    stats[side + '_neutral_has_collision_above'] += bool(above)
                    continue
                stats[side + '_owner_intersects_centroid'] += any(owner in contacts[0] for owner in wanted)
                stats[side + '_owner_intersects_any_sample'] += any(wanted.intersection(hit) for hit in contacts)
                stats[side + '_owner_intersects_exact_polygon'] += bool(wanted.intersection(footprint))
                stats[side + '_only_exact_polygon_owner'] += bool(footprint) and footprint.issubset(wanted)
                if not wanted.intersection(footprint):
                    if not wanted:
                        missing['missing_A_owner'] += 1
                    for owner in wanted:
                        key = names[owner] + (' (selected for collision)' if owner in selected else ' (excluded by MAPB)')
                        missing[key] += 1
                        owner_details[key].add(owner)
                        gaps[key].append(index.projection_gap(polygon, owner))
                stats[side + '_nearest_actual_contact_above'] += bool(above_at_mid) and above_at_mid[0][1] in wanted
                stats[side + '_nearest_upward_surface'] += bool(supports_at_mid) and supports_at_mid[0][1] in wanted
                if closest and closest[0] in wanted:
                    stats[side + '_nearest_top'] += 1
                if above and above[0] in wanted:
                    stats[side + '_nearest_top_above'] += 1
                if below and below[0] in wanted:
                    stats[side + '_nearest_top_below'] += 1
        report[kind] = {'full_census': len(cohort), 'metrics': dict(stats), 'missing_by_model': dict(missing),
                        'missing_owner_ids': {key: sorted(ids) for key, ids in owner_details.items()},
                        'outline_gaps_m': dict(gaps)}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf6', 'suite-tools', 'output'):
        p.add_argument(f'--{arg}', type=Path, required=True)
    p.add_argument('--map', dest='maps', action='append', required=True)
    p.add_argument('--samples-per-role', type=int, default=600)
    args = p.parse_args()
    sys.path[:0] = [str(args.suite_tools), str(args.project / 'source/components/missions/tools'),
                    str(args.project / 'source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap
    import native_map_collision
    import native_object_nav

    game = ArchiveSet(args.edf6)
    report = {}
    for level in args.maps:
        mac, mad = (game.read(f'MAP/{level}.{ext}') for ext in ('MAC', 'MAD'))
        mapb = bigmap.MapB(bigmap.Marc.parse(mac).get('map.mapb'))
        selected = set()
        names = {}
        for i in range(mapb.rec_n):
            d = mapb.def_index(i)
            names[i] = mapb.def_name(d)
            hp = struct.unpack_from('<f', mapb.raw, mapb.def_off + d * bigmap.DEF + 0x18)[0]
            if hp > 0 and mapb.def_type(d) != 3 and not mapb.def_name(d).lower().endswith(('.fmep', '.trb')):
                selected.add(i)
        world = native_map_collision.world_triangles(mac, mad, only=selected)
        index = ContactIndex(world['triangles'], world['owner'])
        variants = {}
        for suffix in ('NAVMESH_H', 'NAVMESH'):
            hkt, nvmd = (game.read(f'MAP/{level}.{suffix}.{ext}') for ext in ('HKT', 'NVMD'))
            result = score(index, native_object_nav.World(hkt, nvmd), args.samples_per_role,
                           native_object_nav.clip, native_object_nav.area, names, selected)
            variants[suffix] = {'hkt_sha256': sha256(hkt).hexdigest(),
                                'nvmd_sha256': sha256(nvmd).hexdigest(), 'roles': result}
            print(level, suffix, result, flush=True)
        report[level] = {'mac_sha256': sha256(mac).hexdigest(), 'mad_sha256': sha256(mad).hexdigest(),
                         'placements_selected': len(selected), 'collision_statistics': world['stats'],
                         'variants': variants}
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(report, file, indent=2)
        file.write('\n')


if __name__ == '__main__':
    main()
