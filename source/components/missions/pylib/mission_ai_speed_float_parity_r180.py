"""R180: original AI move-speed static float32 actor/value source->AC gate.

R163 proves SetAiMoveSpeed call counts but not float arguments.  Verify each
original native 3100 direct float32 constant together with its actor handle;
other source expressions remain explicit dynamic/unqualified cases.  Requires
the R163 count gate for total call preservation, and R179 local alias rules.
"""
from __future__ import annotations

from collections import Counter
import re

import bvm41
import mission_movement_parity_r163 as movement
import mission_route_actor_binding_parity_r179 as bindings
import mission_enemy_spawn_parity_r178 as enemy

SCHEMA='EDF41_R180_ORIGINAL_AI_MOVE_SPEED_ACTOR_STATIC_FLOAT32_AC_PARITY_V1'
WANTED={(bvm41.OP_NAT0,3100)}
DIRECT=re.compile(r'^\s*SetAiMoveSpeed\(')


class AiSpeedParityError(ValueError):
    pass


def source_sites(converted_bvm:bytes)->tuple[tuple[str,str|None,str|None,int|None],...]:
    prog=bvm41.parse(converted_bvm)
    fns={f.name:f for f in prog.funcs}
    all_calls={(f.name,i) for f in prog.funcs for i,x in enumerate(f.code)
               if (x.op,x.v) in WANTED}
    try:calls=bvm41.native_calls(prog,WANTED)
    except ValueError as exc:
        raise AiSpeedParityError('original AI speed BVM native stack undecodable') from exc
    if {(fn,i) for fn,i,_,_ in calls}!=all_calls:
        raise AiSpeedParityError('original AI speed native census incomplete')
    result=[]
    for fname,index,_,args in calls:
        if len(args)!=2:
            raise AiSpeedParityError('original AI speed native signature changed')
        fn=fns[fname]
        scale=fn.code[index-1] if index>0 else None
        if scale is None or scale.op!=bvm41.OP_PUSH or scale.n!=4:
            result.append((fname,None,None,None))
            continue
        if {index-1,index}&{x.v for x in fn.code if x.op in bvm41.JUMPS}:
            raise AiSpeedParityError('original AI speed branches into static scalar after actor')
        try:actor,kind=bindings.actor_from_source(prog,fn,index)
        except bindings.ActorBindingParityError as exc:
            raise AiSpeedParityError('original AI speed static source actor not directly loadable') from exc
        result.append((fname,actor,kind,scale.v&0xffffffff))
    return tuple(result)


def generated_static_speed_calls(ac:str)->Counter[tuple[str,int]]:
    counts=Counter()
    for line in ac.splitlines():
        match=DIRECT.match(line)
        if not match:continue
        try:args=movement._top_level_arguments(line,match.end()-1)
        except movement.MovementParityError as exc:
            raise AiSpeedParityError('emitted AI speed call malformed') from exc
        if len(args)!=2:
            raise AiSpeedParityError('emitted AI speed signature changed')
        match_float=enemy.FLOAT.fullmatch(args[1].strip())
        if not match_float:continue
        if not bindings.IDENTIFIER.fullmatch(args[0]):
            raise AiSpeedParityError('emitted static AI speed has non-direct actor handle')
        counts[(args[0],enemy.f32_bits(float(match_float.group(1))))]+=1
    return counts


def verify(source:tuple[tuple[str,str|None,str|None,int|None],...],
           active:set[str]|frozenset[str],generated:Counter,
           aliases:dict[str,str])->dict:
    static=Counter();dynamic=0;used=0;global_sites=0;local_sites=0
    for fn,actor,kind,bits in source:
        if fn not in active:continue
        used+=1
        if bits is None:
            dynamic+=1
            continue
        actual_actor=aliases.get(actor,actor) if kind=='local' else actor
        static[(actual_actor,bits)]+=1
        global_sites+=int(kind=='global')
        local_sites+=int(kind=='local')
    if static-generated:
        raise AiSpeedParityError(
            f'original AI speed source actor + static float32 AC parity drift: '
            f'missing={sum((static-generated).values())}')
    return {'schema':SCHEMA,
        'status':'PASS_ORIGINAL_AI_SPEED_ACTOR_AND_EXACT_STATIC_FLOAT32_TO_ACTUAL_AC_PARITY',
        'source_AI_move_speed_natives_total':len(source),
        'active_source_AI_move_speed_natives':used,
        'dormant_source_AI_move_speed_natives_not_emitted':len(source)-used,
        'active_static_AI_speed_actor_float32_pairs_verified':sum(static.values()),
        'active_dynamic_AI_speed_source_values_not_numerically_qualified':dynamic,
        'active_static_source_speed_global_actor_pairs':global_sites,
        'active_static_source_speed_local_actor_pairs':local_sites,
        'private_actor_names_speed_literals_or_BVM_exported':False,
        'EDF6_runtime_NPC_speed_pathfinding_or_agent_filter_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(source_sites(converted_bvm),movement.source_active_functions(asm),
                  generated_static_speed_calls(ac),bindings.typed_local_object_aliases(ac))
