"""R241: native 1010/1012 complete argument parity against emitted EDF6 AC.

Complements R240 (1011 squads) and R171 (spawn/recruit identity). Reuses the
source-backed postfix/AC AST and exact float32 rules from R240; no per-mission
or per-map exception, model substitution, or runtime-physics claim.
"""
from __future__ import annotations

from collections import Counter

import bvm41
import mission_friend_recruit_parity_r171 as recruit
import mission_friend_squad_arguments_parity_r240 as squads
import mission_movement_parity_r163 as movement


SCHEMA = 'EDF41_R241_ORIGINAL_CREATE_FRIEND_AND_GROUP_COMPLETE_ARGUMENT_AC_PARITY_V1'
TYPE_BY_NATIVE = {
    1010: ('str', 'str', 'float', 'bool'),
    1012: ('str', 'float', 'str', 'int', 'float', 'bool'),
}
NAME_BY_NATIVE = {1010: 'CreateFriend', 1012: 'CreateFriendGroup'}
WANTED = {(bvm41.OP_NAT0, native) for native in TYPE_BY_NATIVE}


class FriendArgumentsParityError(ValueError):
    pass


def _canonical(name: str, args: tuple) -> tuple:
    # Case-normalization applies to genuine EDF4.1 object SGO paths only.
    model_index = 1 if name == 'CreateFriend' else 2
    return (name,) + tuple(('str', expr[1].casefold())
                           if i == model_index and expr[0] == 'str' else expr
                           for i, expr in enumerate(args))


def source_sites(converted_bvm: bytes) -> tuple[tuple[str, str, tuple], ...]:
    program = bvm41.parse(converted_bvm)
    fn_map = {fn.name: fn for fn in program.funcs}
    census = {(fn.name, pc) for fn in program.funcs for pc, x in enumerate(fn.code)
              if (x.op, x.v) in WANTED}
    try:
        calls = bvm41.native_calls(program, WANTED)
    except ValueError as exc:
        raise FriendArgumentsParityError('original friend/group native stack undecodable') from exc
    if {(fn, pc) for fn, pc, _, _ in calls} != census:
        raise FriendArgumentsParityError('original friend/group native census incomplete')
    rows = []
    for fn_name, index, call, walker_args in calls:
        name = NAME_BY_NATIVE[call.v]
        kinds = TYPE_BY_NATIVE[call.v]
        code = fn_map[fn_name].code
        pos = index
        expressions = []
        try:
            for kind in reversed(kinds):
                tree, pos = squads._source_expression(program, code, pos, kind)
                expressions.append(tree)
        except squads.SquadArgumentsParityError as exc:
            raise FriendArgumentsParityError(f'original {name} source expression unsupported') from exc
        args = tuple(reversed(expressions))
        targets = {int(x.v) for x in code if x.op in bvm41.JUMPS and isinstance(x.v, int)}
        if any(i in targets for i in range(pos + 1, index + 1)):
            raise FriendArgumentsParityError(f'original {name} jumps into native arguments')
        strings = (0, 1) if call.v == 1010 else (0, 2)
        if len(walker_args) != len(kinds) or any(
                walker_args[i].s is None or args[i] != ('str', walker_args[i].s)
                for i in strings):
            raise FriendArgumentsParityError(f'original {name} source strings are not exact')
        rows.append((fn_name, name, args))
    return tuple(rows)


def generated_calls(ac: str) -> Counter[tuple]:
    rows = Counter()
    for line in ac.splitlines():
        match = recruit.AC_CALL.match(line)
        if not match or match.group(1) not in NAME_BY_NATIVE.values():
            continue
        name = match.group(1)
        kind = 1010 if name == 'CreateFriend' else 1012
        try:
            arguments = movement._top_level_arguments(line, match.end() - 1)
        except movement.MovementParityError as exc:
            raise FriendArgumentsParityError(f'malformed emitted {name} call') from exc
        if len(arguments) != len(TYPE_BY_NATIVE[kind]):
            raise FriendArgumentsParityError(f'emitted {name} argument count changed')
        try:
            args = tuple(squads._target_expr(arg, t)
                         for arg, t in zip(arguments, TYPE_BY_NATIVE[kind]))
        except squads.SquadArgumentsParityError as exc:
            raise FriendArgumentsParityError(f'emitted {name} source argument unqualified') from exc
        rows[_canonical(name, args)] += 1
    return rows


def verify(source: tuple[tuple[str, str, tuple], ...],
           active: set[str] | frozenset[str], emitted: Counter[tuple]) -> dict:
    expected = Counter(_canonical(name, args) for fn, name, args in source if fn in active)
    dormant = sum(fn not in active for fn, _, _ in source)
    if expected != emitted:
        raise FriendArgumentsParityError(
            'CreateFriend/CreateFriendGroup full argument parity drift: '
            f'missing={sum((expected - emitted).values())}, '
            f'extra={sum((emitted - expected).values())}')
    return {
        'schema': SCHEMA,
        'status': 'PASS_ORIGINAL_1010_1012_ALL_SOURCE_ARGUMENTS_TO_ACTUAL_AC',
        'source_1010_1012_native_sites_total': len(source),
        'active_1010_friends_source_arguments_verified': sum(
            count for row, count in expected.items() if row[0] == 'CreateFriend'),
        'active_1012_groups_source_arguments_verified': sum(
            count for row, count in expected.items() if row[0] == 'CreateFriendGroup'),
        'dormant_source_friend_group_natives_not_emitted': dormant,
        'active_dynamic_scale_expressions': sum(
            count for row, count in expected.items()
            if row[-2][0] != 'f32'),
        'original_model_paths_and_spawn_names_embedded_in_report': False,
        'EDF6_runtime_vehicle_ground_contact_follower_ai_or_online_verified': False,
    }


def inspect(converted_bvm: bytes, asm: str, ac: str) -> dict:
    return verify(source_sites(converted_bvm), movement.source_active_functions(asm),
                  generated_calls(ac))
