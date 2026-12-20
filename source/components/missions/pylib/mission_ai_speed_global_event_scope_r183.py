"""R183: original global-speed native3100 event function -> exact emitted AC.

R181 checks native speed actor/AST without caring where the call appears in
the event graph. R182 checks float32 variable writers in their source function.
Moving a correct-looking SetAiMoveSpeed(global_var) to another event changes
timing and must fail before AC promotion. This proves authored function
placement, NOT event firing order, numeric speed values or NPC NAV runtime.
"""
from __future__ import annotations

from collections import Counter

import bvm41
import mission_ai_speed_expression_parity_r181 as speed
import mission_ai_speed_writer_provenance_r182 as writers
import mission_movement_parity_r163 as movement
import mission_route_actor_binding_parity_r179 as actors

SCHEMA='EDF41_R183_ORIGINAL_GLOBAL_AI_SPEED_SOURCE_EVENT_TO_AC_SCOPE_PARITY_V1'


class GlobalSpeedEventScopeParityError(ValueError):
    pass


def _vars(tree:tuple)->frozenset[str]:
    if tree[0]=='var':return frozenset((tree[1],))
    if tree[0]=='f32':return frozenset()
    if tree[0]=='bin':return _vars(tree[2])|_vars(tree[3])
    raise GlobalSpeedEventScopeParityError('source/generated speed AST exceeds R181 grammar')


def source_global_speed_calls(converted_bvm:bytes,
                              active:set[str]|frozenset[str],
                              ac:str)->tuple[Counter[tuple[str,str,tuple]],frozenset[str],int]:
    prog=bvm41.parse(converted_bvm)
    sites=speed.source_sites(converted_bvm)
    uses=writers.variable_uses(prog,active)
    glob=frozenset((u.function,u.index) for u in uses if u.scope=='global')
    symbols=frozenset(writers.speed_variable_name(prog,'global',u.slot)
                      for u in uses if u.scope=='global')
    local=frozenset(writers.speed_variable_name(prog,'local',u.slot)
                    for u in uses if u.scope=='local')
    if symbols & local:
        raise GlobalSpeedEventScopeParityError('source global and local speed scalar aliases collide')
    ids=[(f.name,i) for f in prog.funcs for i,x in enumerate(f.code)
         if (x.op,x.v)==(bvm41.OP_NAT0,3100) and i>0 and
         not (f.code[i-1].op==bvm41.OP_PUSH and f.code[i-1].n==4)]
    if len(ids)!=len(sites) or any(key[0]!=row[0] for key,row in zip(ids,sites)):
        raise GlobalSpeedEventScopeParityError('original dynamic native3100 ordinal census drift')
    aliases=actors.typed_local_object_aliases(ac)
    expected=Counter()
    for key,(fname,actor,kind,expression,_) in zip(ids,sites):
        if key not in glob:continue
        if not (_vars(expression)&symbols):
            raise GlobalSpeedEventScopeParityError('source global speed operand not in native AST')
        actual_actor=aliases.get(actor,actor) if kind=='local' else actor
        expected[(fname,actual_actor,expression)]+=1
    if sum(expected.values())!=len(glob):
        raise GlobalSpeedEventScopeParityError('global speed site has multiple scalar operands not qualified')
    return expected,symbols,len([u for u in uses if u.scope=='global'])


def generated_global_speed_calls(ac:str,symbols:frozenset[str])->Counter[tuple[str,str,tuple]]:
    result=Counter()
    blocks=list(writers.FN_HEAD.finditer(ac))
    if not blocks:raise GlobalSpeedEventScopeParityError('generated AC lacks usercode function boundaries')
    seen=set()
    for i,match in enumerate(blocks):
        name=match.group(1)
        if not name.endswith('_usercode'):continue
        body=ac[match.end():blocks[i+1].start() if i+1<len(blocks) else len(ac)]
        if name=='Main_usercode':
            source_fn='Main'
        else:
            targets=writers.EVENT_TARGET.findall(body)
            if len(targets)!=1:
                raise GlobalSpeedEventScopeParityError('generated event lost unique original function marker')
            source_fn=targets[0]
        if source_fn in seen:
            raise GlobalSpeedEventScopeParityError('duplicate original event function emitted')
        seen.add(source_fn)
        for (actor,expression),count in speed.generated_dynamic_calls(body).items():
            if _vars(expression)&symbols:
                result[(source_fn,actor,expression)]+=count
    return result


def verify(converted_bvm:bytes,active:set[str]|frozenset[str],ac:str)->dict:
    wanted,globals_used,operand_count=source_global_speed_calls(converted_bvm,active,ac)
    got=generated_global_speed_calls(ac,globals_used)
    if wanted!=got:
        raise GlobalSpeedEventScopeParityError(
            f'original AI global-speed SOURCE EVENT/function -> emitted AC scope drift: '
            f'missing={sum((wanted-got).values())}, '
            f'extra={sum((got-wanted).values())}')
    return {'schema':SCHEMA,
        'status':'PASS_ORIGINAL_GLOBAL_AI_SPEED_ACTOR_AST_AND_SOURCE_EVENT_AC_SCOPE_PARITY',
        'active_global_scalar_speed_operand_reads':operand_count,
        'active_global_speed_native_calls_in_exact_source_event_function':sum(wanted.values()),
        'unique_original_source_functions_with_global_speed_calls':len({key[0] for key in wanted}),
        'source_function_variable_names_or_speed_literals_exported':False,
        'cross_event_firing_order_numeric_speed_value_or_EDF6_NPC_NAV_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(converted_bvm,movement.source_active_functions(asm),ac)
