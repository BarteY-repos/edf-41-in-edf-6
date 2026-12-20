"""R181: exact original native 3100 symbolic-speed expression -> actual AC gate.

This intentionally proves source expression *shape*, operand order, float32
literal bits and actor handle, NOT runtime variable values or EDF6 AI behavior.
R180 separately guards direct source float32 speeds; R163 guards all call counts.
"""
from __future__ import annotations

import ast
from collections import Counter
import re

import bvm41
import mission_ai_speed_float_parity_r180 as static_speed
import mission_enemy_spawn_parity_r178 as enemy
import mission_movement_parity_r163 as movement
import mission_route_actor_binding_parity_r179 as bindings

SCHEMA='EDF41_R181_ORIGINAL_DYNAMIC_AI_SPEED_ACTOR_EXPRESSION_AST_AC_PARITY_V1'
NATIVE={(bvm41.OP_NAT0,3100)}
BIN={0x04:'+',0x05:'-',0x06:'*'}
NUMF=re.compile(r'(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)f(?!\w)')


class DynamicAiSpeedParityError(ValueError):
    pass


def _handle(prog:bvm41.Program,x:bvm41.Ins)->tuple[str,str]:
    if x.op==bvm41.OP_PUSHG and isinstance(x.v,int) and 0<=x.v<len(prog.globals):
        return prog.globals[x.v],'global'
    if x.op==bvm41.OP_PUSHL and isinstance(x.v,int) and x.v>=0:
        return f'loc_0x{x.v:02x}','local'
    raise DynamicAiSpeedParityError('original dynamic-speed actor is not a direct handle load')


def _operand(prog:bvm41.Program,x:bvm41.Ins)->tuple:
    if x.op in (bvm41.OP_PUSHG,bvm41.OP_PUSHL):
        return ('var',_handle(prog,x)[0])
    if x.op==bvm41.OP_PUSH and x.n==4 and isinstance(x.v,int):
        return ('f32',x.v & 0xFFFFFFFF)
    raise DynamicAiSpeedParityError('original dynamic-speed operand not a direct variable/float32')


def source_sites(converted_bvm:bytes)->tuple[tuple[str,str,str,tuple,str],...]:
    prog=bvm41.parse(converted_bvm)
    funcs={f.name:f for f in prog.funcs}
    census={(f.name,i) for f in prog.funcs for i,x in enumerate(f.code)
            if (x.op,x.v) in NATIVE}
    try:calls=bvm41.native_calls(prog,NATIVE)
    except ValueError as exc:
        raise DynamicAiSpeedParityError('original AI speed native stack undecodable') from exc
    if {(name,i) for name,i,_,_ in calls}!=census:
        raise DynamicAiSpeedParityError('original AI speed native census incomplete')
    rows=[]
    for fname,index,_,args in calls:
        f=funcs[fname]
        if len(args)!=2 or index<2:
            raise DynamicAiSpeedParityError('original AI speed native arguments incomplete')
        last=f.code[index-1]
        if last.op==bvm41.OP_PUSH and last.n==4:
            continue  # R180 separately proves direct float32 sources.
        if last.op in (bvm41.OP_PUSHG,bvm41.OP_PUSHL):
            start=index-2
            speed_ast=_operand(prog,last)
            kind_of_source='load_global' if last.op==bvm41.OP_PUSHG else 'load_local'
        elif last.op in BIN and last.t==3:
            start=index-4
            if start<0:
                raise DynamicAiSpeedParityError('original binary speed missing actor and operands')
            speed_ast=('bin',BIN[last.op],_operand(prog,f.code[index-3]),
                       _operand(prog,f.code[index-2]))
            kind_of_source={'+':'float_add','-':'float_sub','*':'float_mul'}[BIN[last.op]]
        else:
            raise DynamicAiSpeedParityError('unsupported original AI speed expression; no silent waiver')
        actor,kind=_handle(prog,f.code[start])
        targets={x.v for x in f.code if x.op in bvm41.JUMPS}
        if any(j in targets for j in range(start+1,index+1)):
            raise DynamicAiSpeedParityError('original AI speed control-flow enters after actor push')
        rows.append((fname,actor,kind,speed_ast,kind_of_source))
    return tuple(rows)


def _ac_node(node:ast.AST)->tuple:
    if isinstance(node,ast.Name) and bindings.IDENTIFIER.fullmatch(node.id):
        return ('var',node.id)
    if isinstance(node,ast.BinOp) and type(node.op) in (ast.Add,ast.Sub,ast.Mult):
        symbol={ast.Add:'+',ast.Sub:'-',ast.Mult:'*'}[type(node.op)]
        return ('bin',symbol,_ac_node(node.left),_ac_node(node.right))
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
        if isinstance(node.operand,ast.Constant) and type(node.operand.value) in (int,float):
            factor=-1 if isinstance(node.op,ast.USub) else 1
            return ('f32',enemy.f32_bits(factor*float(node.operand.value)))
    if isinstance(node,ast.Constant) and type(node.value) in (int,float):
        return ('f32',enemy.f32_bits(float(node.value)))
    raise DynamicAiSpeedParityError('emitted dynamic AI speed expression exceeds verified grammar')


def generated_dynamic_calls(ac:str)->Counter[tuple[str,tuple]]:
    found=Counter()
    for line in ac.splitlines():
        match=static_speed.DIRECT.match(line)
        if not match:continue
        try:args=movement._top_level_arguments(line,match.end()-1)
        except movement.MovementParityError as exc:
            raise DynamicAiSpeedParityError('malformed emitted SetAiMoveSpeed') from exc
        if len(args)!=2 or not bindings.IDENTIFIER.fullmatch(args[0]):
            raise DynamicAiSpeedParityError('emitted AI speed actor/signature not direct')
        value=args[1].strip()
        if enemy.FLOAT.fullmatch(value):
            continue  # R180 covers direct literal target expressions.
        normalized=NUMF.sub(lambda m:m.group(1),value)
        try:parsed=ast.parse(normalized,mode='eval').body
        except (SyntaxError,ValueError) as exc:
            raise DynamicAiSpeedParityError('emitted dynamic AI speed not parseable') from exc
        tree=_ac_node(parsed)
        if tree[0]!='var' and tree[0]!='bin':
            raise DynamicAiSpeedParityError('emitted unexpected standalone dynamic speed literal')
        found[(args[0],tree)]+=1
    return found


def verify(source:tuple[tuple[str,str,str,tuple,str],...],
           active:set[str]|frozenset[str],generated:Counter,
           aliases:dict[str,str])->dict:
    expected=Counter();classes=Counter();kinds=Counter();aliases_used=0;dormant=0
    for fn,actor,kind,expression,category in source:
        if fn not in active:
            dormant+=1
            continue
        actual_actor=aliases.get(actor,actor) if kind=='local' else actor
        aliases_used+=int(actor!=actual_actor)
        expected[(actual_actor,expression)]+=1
        classes[category]+=1
        kinds[kind]+=1
    if expected!=generated:
        raise DynamicAiSpeedParityError(
            f'original dynamic AI speed ACTOR + expression AST AC parity drift: '
            f'missing={sum((expected-generated).values())}, '
            f'extra={sum((generated-expected).values())}')
    return {'schema':SCHEMA,
        'status':'PASS_ORIGINAL_DYNAMIC_AI_SPEED_ACTOR_AND_SYMBOLIC_EXPRESSION_TO_ACTUAL_AC_PARITY',
        'active_source_dynamic_speed_expressions_verified':sum(expected.values()),
        'dormant_source_dynamic_speed_sites_not_emitted':dormant,
        'active_source_expression_classes':dict(sorted(classes.items())),
        'active_source_global_actor_handles':kinds['global'],
        'active_source_local_actor_handles':kinds['local'],
        'active_source_typed_actor_aliases':aliases_used,
        'source_actor_or_variable_names_original_BVM_exported':False,
        'runtime_variable_values_speed_numerical_equivalence_or_EDF6_NAV_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(source_sites(converted_bvm),movement.source_active_functions(asm),
                  generated_dynamic_calls(ac),bindings.typed_local_object_aliases(ac))
