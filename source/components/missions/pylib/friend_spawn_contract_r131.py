"""Source-only EDF4.1 friendly-spawn / mission-RMPA conversion crosswalk.

This checks the *mission script and mission RMPA* only. A literal absent from
both files may be resolved by the engine from another point owner; it is not
proof that the original mission was broken. In contrast, changing or dropping
an original point during conversion is a port regression and fails the build.

No ground-hit, recruit-button, AI-movement, or EDF6 gameplay claim is made.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

import bvm41
import rmpa_legacy


# 1013 is an EDF5 follower-group helper lowered by mission_ac_engine.py; its
# leader handle precedes the spawn-point name. EDF6's native SIG6 deliberately
# lacks 1013, so it is registered only for this source-code inspection.
POINT_ARGUMENTS = {1010: 0, 1011: 0, 1012: 0, 1013: 1}
SOURCE_SIGNATURES = {**bvm41.SIG6, (bvm41.OP_NAT0, 1013): ('ipfpif', 0)}


def _points(tree: dict[str, Any]) -> list[tuple]:
    """Identity including section/set/point names, IDs and exact float bits."""
    return [
        (section['name'], point_set['name'], point['name'], point['id'],
         tuple(point['pos']), tuple(point['face']))
        for section in tree['points']['list']
        # decode5 calls the nested point-set array ``sets``; decode6's
        # generic section decoder calls the same level ``items``.
        for point_set in section.get('sets', section.get('items', []))
        for point in point_set['items']
    ]


def _point_names(rows: list[tuple]) -> set[str]:
    return {row[2] for row in rows}


def inspect(converted_bvm: bytes, original_rmpa: bytes, converted_rmpa: bytes) -> dict[str, Any]:
    """Return a transparent classification, not a synthetic runtime PASS.

    Only point conversion drift is a hard failure. Missing original points and
    dynamically selected names remain separately visible, without guessing a
    map owner or substituting a generic spawn location.
    """
    source, _ = rmpa_legacy.decode5(original_rmpa)
    target, _ = rmpa_legacy.decode6(converted_rmpa)
    src_rows, dst_rows = _points(source), _points(target)
    lost = list((Counter(src_rows) - Counter(dst_rows)).elements())
    added = list((Counter(dst_rows) - Counter(src_rows)).elements())
    source_names, target_names = _point_names(src_rows), _point_names(dst_rows)

    wanted = {(bvm41.OP_NAT0, native) for native in POINT_ARGUMENTS}
    program = bvm41.parse(converted_bvm)
    all_sites = {(func.name, pc, op.v) for func in program.funcs
                 for pc, op in enumerate(func.code)
                 if (op.op, op.v) in wanted}
    # A source stack walk can stop at an unrelated unknown native, so never
    # equate ``zero reachable calls`` with ``zero calls in the mission``.
    calls = bvm41.native_calls(program, wanted, SOURCE_SIGNATURES)
    visited_sites = {(func, pc, op.v) for func, pc, op, _ in calls}
    unvisited = sorted(all_sites - visited_sites)
    details = []
    source_unresolved, converted_missing, dynamic = 0, 0, 0
    for func, pc, instruction, args in calls:
        arg = args[POINT_ARGUMENTS[instruction.v]]
        names = sorted(arg.literals)
        unknown_path = any(t != 's' or value is None for t, value in arg.values)
        source_missing = [name for name in names if name not in source_names]
        output_missing = [name for name in names if name not in target_names]
        source_unresolved += len(source_missing)
        converted_missing += len(output_missing)
        dynamic += int(unknown_path or not names)
        details.append({
            'function': func, 'instruction': pc, 'native': instruction.v,
            'source_literal_points': names, 'unresolved_dynamic_path': unknown_path or not names,
            'absent_from_original_mission_rmpa': source_missing,
            'absent_from_converted_mission_rmpa': output_missing,
        })

    drift = bool(lost or added)
    return {
        'schema': 'EDF41_FRIEND_SPAWN_POINT_CONTRACT_R131_V1',
        'status': 'FAIL_POINT_CONVERSION_DRIFT' if drift else 'PASS_POINT_CONVERSION_IDENTITY',
        'qualification': 'SOURCE_ONLY__GROUND_RAY_AND_GAMEPLAY_NOT_TESTED',
        'source_point_count': len(src_rows),
        'converted_point_count': len(dst_rows),
        'point_records_lost': len(lost), 'point_records_added': len(added),
        'friend_calls_reachable_by_source_stack_walk': len(calls),
        'friend_native_sites_total': len(all_sites),
        'friend_native_sites_not_proven_by_stack_walk': len(unvisited),
        'source_stack_walk_coverage': ('COMPLETE_FOR_FRIEND_NATIVE_SITES'
                                       if not unvisited else 'INCOMPLETE_UNKNOWN_PREDECESSORS'),
        'unvisited_native_sites': [
            {'function': func, 'instruction': pc, 'native': native}
            for func, pc, native in unvisited
        ],
        'point_literals_absent_from_original_mission_rmpa': source_unresolved,
        'point_literals_absent_from_converted_mission_rmpa': converted_missing,
        'calls_with_dynamic_or_unknown_point': dynamic,
        'caveat': ('A missing original mission point may have another native point owner; '
                   'ground rays on layer 22 require runtime/geometry evidence.'),
        'calls': details,
    }
