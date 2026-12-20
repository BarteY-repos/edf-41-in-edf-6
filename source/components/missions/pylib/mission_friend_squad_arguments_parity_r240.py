"""R240: fail-closed source BVM native 1011 -> actual AC argument fidelity.

The R171 guard proves spawn-name/recruit-flag parity, but cannot distinguish
two squads with the same spawn and flag whose radius, SGO model, count, or HP
scale changed during transpilation. This guard compares the full *ordered*
seven-argument expression of every active native 1011 using exact float32
literals and a deliberately small, explicit source/AC expression grammar.

No EDF6 agent placement, AI navigation, runtime SGO availability, or online
compatibility is inferred from script parity.
"""
from __future__ import annotations

import ast
from collections import Counter
import re

import bvm41
import mission_enemy_spawn_parity_r178 as enemy
import mission_friend_recruit_parity_r171 as recruit
import mission_movement_parity_r163 as movement


SCHEMA = 'EDF41_R240_ORIGINAL_CREATE_FRIEND_SQUAD_ALL_SEVEN_ARGUMENT_AC_PARITY_V1'
WANTED = {(bvm41.OP_NAT0, 1011)}
FLOAT_SUFFIX = re.compile(r'(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)f(?!\w)')
FLOAT_TO_INT = 0x12  # BVM ftoi
BIN = {0x04: '+', 0x05: '-', 0x06: '*', 0x07: '/'}


class SquadArgumentsParityError(ValueError):
    pass


def _source_expression(program: bvm41.Program, code: list[bvm41.Ins],
                       end: int, kind: str) -> tuple[tuple, int]:
    """Decode one pure postfix expression immediately preceding ``end``.

    The returned index is its first instruction. Unknown stack operations are
    rejected: treating their inputs as a literal would invent source proof.
    """
    if end <= 0:
        raise SquadArgumentsParityError('source CreateFriendSquad argument underflow')
    x = code[end - 1]
    if x.op == bvm41.OP_PUSHS and isinstance(x.v, str):
        if kind != 'str':
            raise SquadArgumentsParityError('unexpected original string argument type')
        return ('str', x.v), end - 1
    if x.op == bvm41.OP_PUSH1:
        return _constant(1, 1, kind), end - 1
    if x.op == bvm41.OP_PUSH and isinstance(x.v, int):
        return _constant(x.v, x.n, kind), end - 1
    if x.op == bvm41.OP_PUSHG and isinstance(x.v, int):
        if not 0 <= x.v < len(program.globals):
            raise SquadArgumentsParityError('original squad global index out of range')
        return ('var', program.globals[x.v]), end - 1
    if x.op == bvm41.OP_PUSHL and isinstance(x.v, int) and x.v >= 0:
        return ('var', f'loc_0x{x.v:02x}'), end - 1
    if x.op == FLOAT_TO_INT and kind in ('int', 'bool'):
        operand, start = _source_expression(program, code, end - 1, 'float')
        cast = ('ftoi', operand)
        return (('nonzero', cast) if kind == 'bool' else cast), start
    if x.op in BIN and x.t in (1, 2, 3) and kind in ('float', 'int'):
        right, start = _source_expression(program, code, end - 1, kind)
        left, start = _source_expression(program, code, start, kind)
        return ('bin', BIN[x.op], left, right), start
    raise SquadArgumentsParityError(
        f'unsupported original squad expression opcode {x.op:#x}; no presumed parity')


def _constant(value: int, size: int, kind: str) -> tuple:
    if kind == 'float':
        if size != 4:
            raise SquadArgumentsParityError('original squad float not represented by float32 push')
        return ('f32', value & 0xFFFFFFFF)
    if kind == 'str':
        raise SquadArgumentsParityError('original squad model/point not a string literal')
    if kind == 'bool' and value not in (0, 1):
        raise SquadArgumentsParityError('original squad non-boolean immediate flag')
    return ('bool', bool(value)) if kind == 'bool' else ('int', value)


def _original_arguments(program: bvm41.Program, fn: bvm41.Function,
                        native_index: int) -> tuple:
    types = ('str', 'float', 'str', 'str', 'int', 'float', 'bool')
    end = native_index
    result = []
    for kind in reversed(types):
        tree, end = _source_expression(program, fn.code, end, kind)
        result.append(tree)
    # No alternate control flow may enter halfway through this source argument
    # sequence and leave the asserted postfix expression invalid.
    targets = {int(x.v) for x in fn.code if x.op in bvm41.JUMPS and isinstance(x.v, int)}
    if any(i in targets for i in range(end + 1, native_index + 1)):
        raise SquadArgumentsParityError('original squad has jump into argument expression')
    return tuple(reversed(result))


def source_sites(converted_bvm: bytes) -> tuple[tuple[str, tuple], ...]:
    program = bvm41.parse(converted_bvm)
    sites = {(fn.name, i) for fn in program.funcs for i, x in enumerate(fn.code)
             if (x.op, x.v) in WANTED}
    try:
        decoded = bvm41.native_calls(program, WANTED)
    except ValueError as exc:
        raise SquadArgumentsParityError('original squad native stack undecodable') from exc
    if {(fn, i) for fn, i, _, _ in decoded} != sites:
        raise SquadArgumentsParityError('original squad native site census incomplete')
    fn_by_name = {fn.name: fn for fn in program.funcs}
    rows = []
    for name, index, _, args in decoded:
        expr = _original_arguments(program, fn_by_name[name], index)
        if len(args) != 7 or any(args[i].s is None or expr[i] != ('str', args[i].s)
                                 for i in (0, 2, 3)):
            raise SquadArgumentsParityError('original squad source string stack mismatch')
        rows.append((name, expr))
    return tuple(rows)


def _target_expr(src: str, kind: str) -> tuple:
    src = src.strip()
    if kind == 'str':
        try:
            import json
            value = json.loads(src)
        except (ValueError, TypeError) as exc:
            raise SquadArgumentsParityError('emitted squad model/point not a literal') from exc
        if not isinstance(value, str):
            raise SquadArgumentsParityError('emitted squad model/point is not string')
        return ('str', value)
    if kind == 'bool' and src in ('true', 'false'):
        return ('bool', src == 'true')
    try:
        node = ast.parse(FLOAT_SUFFIX.sub(lambda m: m.group(1), src), mode='eval').body
    except (ValueError, SyntaxError) as exc:
        raise SquadArgumentsParityError('emitted squad argument expression not parseable') from exc
    return _target_ast(node, kind)


def _target_ast(node: ast.AST, kind: str) -> tuple:
    if isinstance(node, ast.Name) and re.fullmatch(r'[A-Za-z_]\w*', node.id):
        return ('var', node.id)
    if (kind == 'bool' and isinstance(node, ast.Compare)
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
            and isinstance(node.comparators[0], ast.Constant)
            and type(node.comparators[0].value) is int and node.comparators[0].value == 0):
        cast = _target_ast(node.left, 'int')
        if cast[0] == 'ftoi':
            return ('nonzero', cast)
    if (kind == 'int' and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == 'int' and len(node.args) == 1 and not node.keywords):
        return ('ftoi', _target_ast(node.args[0], 'float'))
    if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Sub, ast.Mult, ast.Div):
        op = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/'}[type(node.op)]
        return ('bin', op, _target_ast(node.left, kind), _target_ast(node.right, kind))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float):
            sign = -1 if isinstance(node.op, ast.USub) else 1
            return _target_number(sign * node.operand.value, kind)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return _target_number(node.value, kind)
    raise SquadArgumentsParityError('emitted squad argument exceeds verified expression grammar')


def _target_number(value: int | float, kind: str) -> tuple:
    if kind == 'float':
        return ('f32', enemy.f32_bits(float(value)))
    if kind == 'int' and isinstance(value, int):
        return ('int', value)
    if kind == 'bool' and isinstance(value, int) and value in (0, 1):
        return ('bool', bool(value))
    raise SquadArgumentsParityError('emitted squad numeric argument changed type')


def _canonical(row: tuple) -> tuple:
    # EDF5 -> EDF6 lowercase SGO paths, without switching the model asset.
    return tuple(('str', expr[1].casefold()) if i in (2, 3) else expr
                 for i, expr in enumerate(row))


def generated_calls(ac: str) -> Counter[tuple]:
    rows = Counter()
    for line in ac.splitlines():
        match = recruit.AC_CALL.match(line)
        if not match or match.group(1) != 'CreateFriendSquad':
            continue
        try:
            args = movement._top_level_arguments(line, match.end() - 1)
        except movement.MovementParityError as exc:
            raise SquadArgumentsParityError('malformed emitted CreateFriendSquad call') from exc
        if len(args) != 7:
            raise SquadArgumentsParityError('emitted CreateFriendSquad signature changed')
        exprs = tuple(_target_expr(arg, kind) for arg, kind in zip(
            args, ('str', 'float', 'str', 'str', 'int', 'float', 'bool')))
        rows[_canonical(exprs)] += 1
    return rows


def verify(source: tuple[tuple[str, tuple], ...], active: set[str] | frozenset[str],
           emitted: Counter[tuple]) -> dict:
    expected = Counter(_canonical(args) for name, args in source if name in active)
    dormant = sum(name not in active for name, _ in source)
    if expected != emitted:
        raise SquadArgumentsParityError(
            'CreateFriendSquad source all-seven-argument drift: '
            f'missing={sum((expected - emitted).values())}, '
            f'extra={sum((emitted - expected).values())}')
    return {
        'schema': SCHEMA,
        'status': 'PASS_SOURCE_BVM_TO_ACTUAL_AC_FRIEND_SQUAD_ALL_SEVEN_ARGUMENT_PARITY',
        'original_squad_natives': len(source),
        'active_original_squads_all_seven_arguments_verified': sum(expected.values()),
        'dormant_source_squads_not_emitted': dormant,
        'active_dynamic_radius_expressions': sum(k[1][0] != 'f32' for k in expected.elements()),
        'active_dynamic_count_expressions': sum(k[4][0] != 'int' for k in expected.elements()),
        'active_dynamic_hp_scale_expressions': sum(k[5][0] != 'f32' for k in expected.elements()),
        'original_spawn_names_or_model_paths_in_report': False,
        'EDF6_runtime_squad_placement_ai_ground_or_online_verified': False,
    }


def inspect(converted_bvm: bytes, asm: str, ac: str) -> dict:
    return verify(source_sites(converted_bvm), movement.source_active_functions(asm),
                  generated_calls(ac))
