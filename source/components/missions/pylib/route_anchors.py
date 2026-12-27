"""Route points of three missions that stand on a cut-off piece of EDF 6's navigation mesh.

EDF 4.1 walks straight at a route point. EDF 6 asks its navigation mesh for a path, and these three points are
nearer to a small island of the mesh than to the part the units walk on, so no path is found and the unit stops.
Each point moves to the nearest place on the main mesh with some room to its edge. A route point has reached its
unit at 5 m (the default), without height.

Five more points of MP001 are for a broken bridge. 19 and 36 stood on it, 20 and 37 beside its ramp, nearer to the ramp than
to the street: both squads climbed what was left of it and came back down. They are now on the street behind the ramp, the
same way over a whole bridge. 35 moves 10 m across the bridge: from the canal below it the squad at x 134 took the western
way out, twice as long as the eastern one that the other squad took from x 144.

Two spawn points of M124 move too and three of its groups get more room, see SPAWNS and SPREAD.
"""
from __future__ import annotations

import hashlib
import struct

import rmpa_legacy

# mission: (SHA-256 of the converted MISSION.RMPA, {waypoint index: (old position, new position)})
ANCHORS = {
    # "ロケット砲01ルート2", the rocket vehicle: under a ramp, 5.5 m from the main mesh
    'M133': ('a5d3972204c7fd2091562d2d4516b042a25ac34b8db2274aba4474242250b3a4',
             {34: ((128.9794921875, 0.0, 100.92675018310547), (123.5, 0.0, 96.9))}),
    # "小隊01ルート", the end of the route
    'M210': ('54fdd9f739266143b8c10767ac0f7158df374f40e91fc556b0ccdec1886a2673',
             {22: ((-320.9801940917969, -4.8000001697801054e-05, -105.34498596191406), (-322.25, 0.0, -103.05))}),
    # "小隊01ルート02", its end 11.6 m up at a building
    'MP001': ('a75f7b3b8c791bdb2681e234cda0fe83f64a2dbfc4d94c6dfd6b108d6aba6218',
              {19: ((144.57835388183594, 10.000001907348633, 84.2107925415039), (137.0, 0.0, 139.0)),
               20: ((137.68116760253906, -0.06164199858903885, 126.3355712890625), (134.5, 0.0, 142.0)),
               35: ((134.5923614501953, 10.000005722045898, 5.601615905761719), (144.5, 10.0, 5.6)),
               36: ((133.2482452392578, 9.999979972839355, 87.79297637939453), (131.0, 0.0, 139.0)),
               37: ((130.1073455810547, -0.00011000000085914508, 114.09174346923828), (127.0, 0.0, 140.0)),
               28: ((-68.61968231201172, 11.60000228881836, 342.4419250488281), (-65.6, 0.0, 341.15))}),
}


# mission: (SHA-256 of the converted MISSION.RMPA, {point id: (name, old position, new position)})
SPAWNS = {
    # "敵09", 10 red ants: between two closed shutters 2 cm thick with closed rooms behind; now 50 m south of them.
    # At z -238, beside the western room (z -268 to -209), two of them still got in, at z -325 one: see SPREAD.
    # "敵0a", 10 spiders: above the tunnel's roof, where the game finds no ceiling and drops them on it; now on the floor.
    'M124': ('e65a66e03bdecc783a6a7efed57887e828c4fa92725553931c04c9fa101f64c2',
             {93: ('敵09', (-26.2, -12.0, -265.2), (-25.0, -12.0, -325.0)),
              94: ('敵0a', (-25.9, -2.0, -210.0), (-25.9, -12.0, -210.0))}),
}


# mission: (spawn point, creature, number): the radius it is created in, 1 m in EDF 4.1 (the game's own scripts often use 5).
# Ten big insects within 1 m push each other apart, and the station's walls and shutters are single thin surfaces. No way
# leads from the hall into the rooms behind the shutters, yet insects end up there. The hall is 18 m wide.
SPREAD = {'M124': {('敵08', 'GiantSpider01', 10): 5.0, ('敵09', 'Giantant02b', 10): 5.0, ('敵0a', 'GiantSpider01', 10): 5.0}}


def spread_groups(mid: str, script: str) -> str:
    """Give the groups of SPREAD their radius in a MISSION.AC; a script without exactly these calls is an error."""
    for (point, creature, count), radius in SPREAD.get(mid, {}).items():
        call = f'CreateEnemyGroupUG("{point}", %.1ff, "app:/object/{creature}.sgo", {count}, '
        if script.count(call % 1) != 1:
            raise ValueError(f'{mid}: the call for {point} drift')
        script = script.replace(call % 1, call % radius)
    return script


def position(waypoint: dict) -> tuple[float, float, float]:
    return struct.unpack('>3f', b''.join(waypoint['pos'][:3]))


def correct_route_anchors(mid: str, data: bytes) -> bytes:
    """Move the points of a known source; any other mission or a changed source comes back as it is."""
    want, moves = ANCHORS.get(mid, (None, {}))
    if hashlib.sha256(data).hexdigest() != want:
        return data
    scene = rmpa_legacy.decode6(data)[0]
    waypoints = scene['routes']['list'][0]['wps']
    for index, (old, new) in moves.items():
        waypoint = waypoints[index]
        if waypoint['index'] != index or position(waypoint) != old:
            raise ValueError(f'{mid}: route point {index} drift')
        waypoint['pos'] = (*(struct.pack('>f', v) for v in new), *waypoint['pos'][3:])
    return rmpa_legacy.encode6(scene)


def spawn_points(scene: dict) -> dict:
    return {item['id']: item for top in scene['points']['list'] for group in top['items']
            for item in group['items']}


def correct_spawn_points(mid: str, data: bytes) -> bytes:
    """Move the spawn points of a known source; the place a point looks at moves along."""
    want, moves = SPAWNS.get(mid, (None, {}))
    if hashlib.sha256(data).hexdigest() != want:
        return data
    scene = rmpa_legacy.decode6(data)[0]
    points = spawn_points(scene)
    for index, (name, old, new) in moves.items():
        point = points[index]
        if point['name'] != name or max(abs(a - b) for a, b in zip(position(point), old)) > 0.1:
            raise ValueError(f'{mid}: spawn point {index} drift')
        look = struct.unpack('>3f', b''.join(point['face'][:3]))
        step = [n - p for n, p in zip(new, position(point))]
        point['pos'] = (*(struct.pack('>f', v) for v in new), *point['pos'][3:])
        point['face'] = (*(struct.pack('>f', v + d) for v, d in zip(look, step)), *point['face'][3:])
    return rmpa_legacy.encode6(scene)
