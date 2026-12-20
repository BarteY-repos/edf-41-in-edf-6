"""Evidence-backed EDF4.1 gameplay variants of stock EDF6 friendly Vehicle402/403/404.

The output stays on EDF6's native classes/schema. Only material gameplay differences proven by the
2026-11-04 raw SGO corpus are restored, and only under private OBJECT/EDF41 + WEAPON/EDF41_VEHICLE paths.
Stock EDF6 files are never overridden.
"""
from __future__ import annotations

import copy
import struct
from dataclasses import dataclass

import dsgo
import edf41friends
import sgo

PRIVATE_WEAPON_FOLDER = 'EDF41_VEHICLE'


@dataclass(frozen=True)
class WeaponPatch:
    target: str   # EDF6 weapon SGO used as schema/runtime base (WEAPON/...)
    source: str   # EDF4.1 weapon SGO whose selected gameplay values are authority
    fields: tuple[str, ...]


# Raw-corpus evidence, 2026-11-04. Do not broaden without a new source-vs-target audit.
PATCHES: dict[str, tuple[WeaponPatch, ...]] = {
    'VEHICLE402_ROCKET_AI.SGO': (
        WeaponPatch('WEAPON/V_402ROCKET_ROCKETCANNON_AI.SGO',
                    'WEAPON/V_402ROCKET_ROCKETCANNON.SGO', ('AmmoCount',)),
    ),
    'VEHICLE403_TANK_AI.SGO': (
        WeaponPatch('WEAPON/V_403TANK_CANNON01.SGO', 'WEAPON/V_403TANK_CANNON01.SGO',
                    ('AmmoDamage', 'AmmoSpeed', 'AmmoHitSizeAdjust')),
        WeaponPatch('WEAPON/V_403TANK_MACHINEGUN.SGO', 'WEAPON/V_403TANK_MACHINEGUN.SGO',
                    ('AmmoSpeed',)),
    ),
    'VEHICLE404_BIGTANK_AI.SGO': (
        WeaponPatch('WEAPON/V_404BIGTANK_AI_MAINCANNON.SGO', 'WEAPON/V_404BIGTANK_AI_MAINCANNON.SGO',
                    ('AmmoDamage', 'AmmoSpeed', 'AmmoAlive', 'ReloadTime')),
        WeaponPatch('WEAPON/V_404BIGTANK_MAINCANNON.SGO', 'WEAPON/V_404BIGTANK_MAINCANNON.SGO',
                    ('AmmoDamage', 'AmmoSpeed', 'AmmoAlive')),
    ),
}


def private_weapon(rel: str) -> str:
    return f'WEAPON/{PRIVATE_WEAPON_FOLDER}/{rel.rsplit("/", 1)[-1]}'


def app(rel: str) -> str:
    return 'app:/' + rel.replace('\\', '/')


def _number(v) -> float:
    if isinstance(v, sgo.Float):
        return v.value
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    raise ValueError(f'expected numeric SGO scalar, got {type(v).__name__}')


def _like(target, value: float):
    """`value` encoded with target's scalar node type; EDF6 schema/type remains authority."""
    if isinstance(target, sgo.Float):
        return sgo.Float(struct.pack('<f', float(value)))
    if isinstance(target, float):
        return float(value)
    if isinstance(target, int) and not isinstance(target, bool):
        return int(round(value))
    raise ValueError(f'cannot preserve scalar type {type(target).__name__}')


def patch_weapon(target_data: bytes, source_data: bytes, fields: tuple[str, ...]) -> bytes:
    source_plain = sgo.load(data=source_data)
    if target_data[:4] == b'DSGO':
        doc = dsgo.parse(target_data)
        target_plain = dsgo.to_py(doc.root)
        before_class = target_plain.get('xgs_scene_object_class')
        for key in fields:
            if key not in target_plain or key not in source_plain:
                raise ValueError(f'weapon field {key} missing from target/source')
            old = doc.root.get(key)
            if not isinstance(old, float):
                raise ValueError(f'DSGO weapon field {key} is not numeric')
            doc.root.set(key, float(source_plain[key]))
        out = dsgo.compact(doc)
    else:
        version, target = sgo.read(target_data)
        before_class = sgo.plain(target.get('xgs_scene_object_class'))
        _source_version, source = sgo.read(source_data)
        for key in fields:
            if key not in target or key not in source:
                raise ValueError(f'weapon field {key} missing from target/source')
            target[key] = _like(target[key], _number(source[key]))
        out = sgo.write_depth_first(version, target)
    check = sgo.load(data=out)
    if check.get('xgs_scene_object_class') != before_class:
        raise ValueError('weapon class changed while applying fidelity scalars')
    for key in fields:
        if abs(float(check[key]) - float(source_plain[key])) > 1e-5 * max(1.0, abs(float(source_plain[key]))):
            raise ValueError(f'weapon field {key} did not take source value')
    return out


def _rewrite_paths(v, mapping: dict[str, str]):
    if isinstance(v, list):
        return [_rewrite_paths(x, mapping) for x in v]
    if isinstance(v, str):
        return mapping.get(v.lower(), v)
    return copy.deepcopy(v)


def _compare_view(v):
    """Case-insensitive only for app:/ resource paths; all other values remain exact."""
    if isinstance(v, list):
        return [_compare_view(x) for x in v]
    if isinstance(v, dict):
        return {k: _compare_view(x) for k, x in v.items()}
    if isinstance(v, str) and v.lower().startswith('app:/'):
        return v.lower()
    return v


def build(games, root: str) -> dict[str, bytes]:
    """Build one private EDF4.1 gameplay variant from EDF6's stock object + weapons."""
    key = root.upper()
    if key not in PATCHES:
        raise ValueError(f'not a friend vehicle fidelity root: {root}')
    weapons = PATCHES[key]
    stock_rel = 'OBJECT/' + key
    expected_class, _uses = edf41friends.FIDELITY_VEHICLES[stock_rel]
    private_rel = edf41friends.fidelity_rel(stock_rel)

    version, members = sgo.read(games.read6(stock_rel))
    source_plain = sgo.load(data=games.read4(stock_rel))
    target_plain = sgo.plain(members)
    if target_plain.get('xgs_scene_object_class') != expected_class:
        raise ValueError(f'{root}: stock class drift')
    if source_plain.get('vehicle_riding_position') is None or target_plain.get('vehicle_riding_position') is None:
        raise ValueError(f'{root}: seat contract missing')
    source_seats = source_plain['vehicle_riding_position']
    seats = members['vehicle_riding_position']
    if len(source_seats) != len(seats):
        raise ValueError(f'{root}: source/target seat count differs')
    # [4] is the class mask. Preserve only this material gameplay capability; keep EDF6's 7-field seat schema,
    # entry distance/timing/fallout fields and pose/runtime identifiers intact.
    for i, (old, new) in enumerate(zip(source_seats, seats)):
        if len(old) <= 4 or len(new) <= 4:
            raise ValueError(f'{root}: seat {i} lacks class mask')
        new[4] = _like(new[4], float(old[4]))

    files: dict[str, bytes] = {}
    path_map: dict[str, str] = {}
    for wp in weapons:
        private = private_weapon(wp.target)
        if private in files:
            raise ValueError(f'{root}: duplicate private weapon {private}')
        files[private] = patch_weapon(games.read6(wp.target), games.read4(wp.source), wp.fields)
        path_map[app(wp.target).lower()] = app(private)

    # Rewrite only exact weapon references whose gameplay scalars were proven divergent. All other vehicle and
    # weapon resources stay stock EDF6. This covers mission_setup, player/gunner vehicle_setup and preloads when present.
    for key2 in ('mission_setup', 'vehicle_setup', 'resource'):
        if key2 in members:
            members[key2] = _rewrite_paths(members[key2], path_map)

    files[private_rel] = sgo.write_depth_first(version, members)
    check = sgo.load(data=files[private_rel])
    if check.get('xgs_scene_object_class') != expected_class:
        raise ValueError(f'{root}: private object class changed')
    for i, old in enumerate(source_seats):
        if int(check['vehicle_riding_position'][i][4]) != int(old[4]):
            raise ValueError(f'{root}: seat {i} class mask not preserved')
    # EDF6 runtime/schema remains authority outside the class mask + exact weapon path substitutions.
    original = sgo.load(data=games.read6(stock_rel))
    normalized = copy.deepcopy(check)
    original2 = copy.deepcopy(original)
    for i in range(len(source_seats)):
        normalized['vehicle_riding_position'][i][4] = original2['vehicle_riding_position'][i][4]
    reverse = {app(private_weapon(wp.target)).lower(): app(wp.target) for wp in weapons}
    for key2 in ('mission_setup', 'vehicle_setup', 'resource'):
        if key2 in normalized:
            normalized[key2] = _rewrite_paths(normalized[key2], reverse)
    if _compare_view(normalized) != _compare_view(original2):
        changed = sorted(k for k in set(normalized) | set(original2)
                         if _compare_view(normalized.get(k)) != _compare_view(original2.get(k)))
        raise ValueError(f'{root}: compatibility object changed non-approved EDF6 fields: {changed}')
    return files
