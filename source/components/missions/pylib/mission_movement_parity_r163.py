"""R163: source BVM -> emitted EDF6 AC movement-command preservation gate.

Checks script-level SetAiRoute, SetAiPath and SetAiMoveSpeed, including the
source translator's intentional dormant Func_N pruning.  A named route/path is
compared byte-for-text in the script; its terrain owner, reachability and NPC
gameplay are NOT certified.  A name missing from a mission RMPA might be owned
by a map RMPA, so this module does not assume a mission-local route owner.
"""
from __future__ import annotations

from collections import Counter
import json
import re

import bvm41
import mission_ac_engine


SCHEMA = 'EDF41_R163_BVM_TO_AC_AI_MOVEMENT_SCRIPT_PARITY_V1'
MOVEMENT_NATIVES = {3100: 'SetAiMoveSpeed', 3101: 'SetAiRoute', 3102: 'SetAiPath'}
NAMED_MOVEMENT = frozenset(('SetAiRoute', 'SetAiPath'))
NATIVE_SITES = frozenset((bvm41.OP_NAT0, native) for native in MOVEMENT_NATIVES)
DIRECT_AC_CALL = re.compile(r'^[ \t]*(SetAiMoveSpeed|SetAiRoute|SetAiPath)\(')


class MovementParityError(ValueError):
    pass


def source_active_functions(asm_text: str) -> frozenset[str]:
    """The same entry/event/Func_N pruning used by the maintained AC adapter."""
    _, blocks = mission_ac_engine.parse_asm(asm_text)
    wrappers, loc_to_wrapper = mission_ac_engine.resolve_wrappers(blocks)
    index = mission_ac_engine.block_index(blocks)
    regions = []
    for fn, entry in wrappers.items():
        if fn in mission_ac_engine.NEVER_EMIT or fn in mission_ac_engine.SPECIAL_RETURNING_HELPERS:
            continue
        regions.append((fn, mission_ac_engine.function_region(
            blocks, index, entry, set(wrappers))))
    raw_events, _ = mission_ac_engine.collect_events(regions, loc_to_wrapper)
    all_functions = {fn for fn, _ in regions}
    direct = {}
    for fn, items in regions:
        direct[fn] = {loc_to_wrapper.get(inst.operand.split()[0])
                      for kind, inst in items if kind == 'inst' and
                      inst.mnemonic == 'call' and inst.operand}
    reachable = {'Main'} if 'Main' in all_functions else set()
    while True:
        after = reachable | {cal for fn in reachable for cal in direct.get(fn, ())
                             if cal in all_functions}
        after |= {ev.target for ev in raw_events
                  if ev.owner in reachable and ev.target in all_functions}
        if after == reachable:
            break
        reachable = after
    return frozenset(fn for fn in all_functions
                     if fn in reachable or not re.fullmatch(r'Func_\d+', fn))


def source_movement_sites(converted_bvm: bytes) -> tuple[tuple[str, str, str | None], ...]:
    """Read all native sites, preserving literal route/path strings and function names."""
    program = bvm41.parse(converted_bvm)
    every = {(fn.name, pc, instruction.v)
             for fn in program.funcs for pc, instruction in enumerate(fn.code)
             if (instruction.op, instruction.v) in NATIVE_SITES}
    calls = bvm41.native_calls(program, set(NATIVE_SITES))
    visited = {(fn, pc, instruction.v) for fn, pc, instruction, _ in calls}
    if every != visited:
        raise MovementParityError('BVM movement native sites not fully covered by stack analysis')
    result = []
    for fn, _, instruction, arguments in calls:
        call = MOVEMENT_NATIVES[instruction.v]
        name = None
        if call in NAMED_MOVEMENT:
            arg = arguments[1]
            if len(arg.values) == 1:
                kind, literal = next(iter(arg.values))
                if kind == 's' and literal is not None:
                    name = literal
        result.append((fn, call, name))
    return tuple(result)


def _top_level_arguments(line: str, open_paren: int) -> tuple[str, ...]:
    """Split a direct call, respecting quoted commas and nested handle expressions."""
    parts = []
    start = open_paren + 1
    depth = 0
    quote = False
    escaped = False
    for i in range(open_paren + 1, len(line)):
        ch = line[i]
        if quote:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                quote = False
            continue
        if ch == '"':
            quote = True
        elif ch in '([{':
            depth += 1
        elif ch in ']}':
            depth -= 1
            if depth < 0:
                raise MovementParityError('invalid emitted AC movement argument nesting')
        elif ch == ')':
            if depth == 0:
                parts.append(line[start:i].strip())
                if not line[i+1:].strip().startswith(';'):
                    raise MovementParityError('emitted AC movement is not a direct statement')
                return tuple(parts)
            depth -= 1
        elif ch == ',' and depth == 0:
            parts.append(line[start:i].strip())
            start = i + 1
    raise MovementParityError('emitted AC movement call is incomplete')


def generated_movement_references(ac_source: str) -> Counter[tuple[str, str | None]]:
    """Only global direct calls emitted for native 3100/3101/3102."""
    calls: Counter[tuple[str, str | None]] = Counter()
    for line in ac_source.splitlines():
        found = DIRECT_AC_CALL.match(line)
        if found is None:
            continue
        call = found.group(1)
        args = _top_level_arguments(line, found.end() - 1)
        if len(args) != 2:
            raise MovementParityError(f'emitted {call} has unexpected argument count')
        name = None
        if call in NAMED_MOVEMENT and re.fullmatch(r'"(?:[^"\\]|\\.)*"', args[1]):
            try:
                name = json.loads(args[1])
            except ValueError as exc:
                raise MovementParityError('invalid emitted AC movement string') from exc
        calls[(call, name)] += 1
    return calls


def verify_movement_parity(source_sites: tuple[tuple[str, str, str | None], ...],
                           active_functions: frozenset[str] | set[str],
                           emitted: Counter[tuple[str, str | None]]) -> dict:
    active = Counter((call, name) for fn, call, name in source_sites if fn in active_functions)
    dormant = Counter((call, name) for fn, call, name in source_sites if fn not in active_functions)
    if active != emitted:
        missing = sum((active - emitted).values())
        extra = sum((emitted - active).values())
        raise MovementParityError(f'AC movement native/route-name parity drift: missing={missing}, extra={extra}')
    by_call = lambda c: {name: sum(v for (op, _), v in c.items() if op == name)
                         for name in MOVEMENT_NATIVES.values()}
    return {
        'schema': SCHEMA,
        'status': 'PASS_SOURCE_BVM_TO_AC_MOVEMENT_SCRIPT_PARITY',
        'native_movement_sites_total': len(source_sites),
        'active_AC_movement_calls': sum(active.values()),
        'dormant_unemitted_source_movement_sites': sum(dormant.values()),
        'active_by_native': by_call(active),
        'dormant_by_native': by_call(dormant),
        'active_route_and_path_static_names_verified': sum(
            value for (call, name), value in active.items()
            if call in NAMED_MOVEMENT and name is not None),
        'dynamic_route_or_path_sites_unqualified': sum(
            value for (call, name), value in active.items()
            if call in NAMED_MOVEMENT and name is None),
        'route_owner_and_ground_contact_verified': False,
        'EDF6_NPC_gameplay_verified': False,
    }


def inspect(converted_bvm: bytes, asm_text: str, ac_source: str) -> dict:
    """Fail a real mission build before promoting output AC on any script drift."""
    sites = source_movement_sites(converted_bvm)
    active = source_active_functions(asm_text)
    return verify_movement_parity(sites, active, generated_movement_references(ac_source))
