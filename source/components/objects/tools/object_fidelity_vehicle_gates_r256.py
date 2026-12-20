"""Shared R6 fidelity gates for full builds and source-closed mission subsets.

Keep the production R6 values unchanged. A subset can omit vehicles, but
when it includes one it must carry and validate *all* of that vehicle's
source-owned object/weapon dependencies before producing any asset package.
"""
from __future__ import annotations

from collections.abc import Callable

ROOTS = {
    402: 'OBJECT/EDF41/VEHICLE402_ROCKET_AI.SGO',
    403: 'OBJECT/EDF41/VEHICLE403_TANK_AI.SGO',
    404: 'OBJECT/EDF41/VEHICLE404_BIGTANK_AI.SGO',
}
WEAPONS = {
    402: ('WEAPON/EDF41_VEHICLE/V_402ROCKET_ROCKETCANNON_AI.SGO',),
    403: ('WEAPON/EDF41_VEHICLE/V_403TANK_CANNON01.SGO',
          'WEAPON/EDF41_VEHICLE/V_403TANK_MACHINEGUN.SGO'),
    404: ('WEAPON/EDF41_VEHICLE/V_404BIGTANK_AI_MAINCANNON.SGO',
          'WEAPON/EDF41_VEHICLE/V_404BIGTANK_MAINCANNON.SGO'),
}
SEATS = {402: [9], 403: [9, 15, 15], 404: [9, 15, 15]}
SCALARS = {
    402: ((0, 'AmmoCount', 100.0),),
    403: ((0, 'AmmoDamage', 900.0), (0, 'AmmoSpeed', 6.0),
          (0, 'AmmoHitSizeAdjust', 0.25), (1, 'AmmoSpeed', 4.0)),
    404: ((0, 'AmmoDamage', 1500.0), (0, 'AmmoSpeed', 0.1),
          (0, 'AmmoAlive', 2400.0), (0, 'ReloadTime', 2400.0),
          (1, 'AmmoDamage', 1500.0), (1, 'AmmoSpeed', 0.1),
          (1, 'AmmoAlive', 2400.0)),
}


def check_fidelity_vehicles(paths: set[str], parse_sgo: Callable[[str], dict],
                            *, require_full: bool = False) -> dict:
    """Validate the existing 402/403/404 seat and weapon-scalar contracts.

    `paths` must already be the fully validated generated-file closure.
    This is a semantic gate, never permission to waive unrelated SHA drift.
    """
    selected = sorted(n for n, root in ROOTS.items() if root in paths)
    if require_full and selected != sorted(ROOTS):
        raise ValueError('full R6 fidelity-vehicle roots missing')
    permitted = {p for p in paths if p.startswith('WEAPON/EDF41_VEHICLE/')}
    expected = {p for n in selected for p in WEAPONS[n]}
    if permitted != expected:
        raise ValueError('fidelity vehicle weapon closure incomplete or unexpected')
    checks = 0
    for n in selected:
        root = parse_sgo(ROOTS[n])
        seats = root.get('vehicle_riding_position')
        if not isinstance(seats, list) or len(seats) != len(SEATS[n]):
            raise ValueError(f'fidelity vehicle {n} seat mask field missing')
        if [int(row[4]) for row in seats] != SEATS[n]:
            raise ValueError(f'fidelity vehicle {n} seat-mask drift')
        checks += 1
        weapon_docs = [parse_sgo(path) for path in WEAPONS[n]]
        for i, name, expected_value in SCALARS[n]:
            actual = float(weapon_docs[i][name])
            if not abs(actual - expected_value) <= 1e-4 * max(1.0, abs(expected_value)):
                raise ValueError(f'fidelity vehicle {n} {name} scalar drift')
            checks += 1
    return {'validated_vehicle_root_count': len(selected),
            'validated_fidelity_weapon_count': len(expected),
            'validated_seat_and_scalar_checks': checks,
            'status': 'PASS'}
