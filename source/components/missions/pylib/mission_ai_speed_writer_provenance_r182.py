"""R182: source float32 AI-speed variable WRITERS -> actual EDF6 AC parity.

R181 verifies 126 native3100 actor/expression trees at use sites.  Here we
verify exact float32 source writer literals, including compiler pointer stores,
at their original function scopes; also calculate exact BVM CFG local reaching
definitions.  No claim that EDF6 runtime globals/events/aliasing have identical
values or that NPC NAV works in the game.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
import re

import bvm41
import mission_ai_speed_expression_parity_r181 as speed_ast
import mission_enemy_spawn_parity_r178 as enemy
import mission_movement_parity_r163 as movement
import mission_route_actor_binding_parity_r179 as actors

SCHEMA='EDF41_R182_ORIGINAL_DYNAMIC_AI_SPEED_FLOAT32_WRITER_AC_CFG_PROVENANCE_V1'
WANTED=(bvm41.OP_NAT0,3100)
NAME=r'[A-Za-z_]\w*'
FN_HEAD=re.compile(r'^void\s+('+NAME+r')\(\)\s*\n\{',re.MULTILINE)
EVENT_TARGET=re.compile(r'EDF5_SOURCE_EVENT_TARGET:\s*(Func_\d+)')
SET_FLOAT=re.compile(r'^[ \t]*('+NAME+r')[ \t]*=[ \t]*([^;\n]+);[ \t]*(?:(?://[^\n]*)|(?:/\*[^\n]*\*/))?[ \t]*$',re.MULTILINE)
INIT_FLOAT=re.compile(r'^float[ \t]+('+NAME+r')[ \t]*=[ \t]*([^;\n]+);',re.MULTILINE)


class SpeedWriterParityError(ValueError):
    pass


@dataclass(frozen=True)
class SpeedUse:
    function:str
    index:int
    scope:str
    slot:int


@dataclass(frozen=True)
class SpeedWriter:
    function:str
    index:int
    variable:str
    bits:int
    mode:str
    scope:str
    slot:int


def variable_uses(prog:bvm41.Program,active:set[str]|frozenset[str])->tuple[SpeedUse,...]:
    """One entry per speed expression variable operand (not per native call)."""
    out=[]
    for fn in prog.funcs:
        if fn.name not in active:continue
        for i,x in enumerate(fn.code):
            if (x.op,x.v)!=WANTED:continue
            if i<2:
                raise SpeedWriterParityError('native3100 source arguments incomplete')
            end=fn.code[i-1]
            if end.op==bvm41.OP_PUSH and end.n==4:continue
            if end.op in (bvm41.OP_PUSHL,bvm41.OP_PUSHG):
                operands=(end,)
            elif end.op in speed_ast.BIN and end.t==3 and i>=4:
                operands=tuple(fn.code[i-3:i-1])
            else:
                raise SpeedWriterParityError('original dynamic-speed expression no longer a known AST')
            for operand in operands:
                if operand.op not in (bvm41.OP_PUSHL,bvm41.OP_PUSHG):continue
                scope='global' if operand.op==bvm41.OP_PUSHG else 'local'
                if not isinstance(operand.v,int) or operand.v<0 or (
                    scope=='global' and operand.v>=len(prog.globals)):
                    raise SpeedWriterParityError('original AI speed scalar variable slot invalid')
                out.append(SpeedUse(fn.name,i,scope,operand.v))
    return tuple(out)


def speed_variable_name(prog:bvm41.Program,kind:str,slot:int)->str:
    name=prog.globals[slot] if kind=='global' else f'loc_0x{slot:02x}'
    if not actors.IDENTIFIER.fullmatch(name):
        raise SpeedWriterParityError('speed scalar source symbol not a direct identifier')
    return name


def _writer_at(code:list[bvm41.Ins],i:int,kind:str,slot:int)->str|None:
    x=code[i]
    if kind=='global' and x.op==bvm41.OP_STOREG and x.v==slot:
        return 'direct_global'
    if kind=='local' and x.op==bvm41.OP_STOREL and x.v==slot:
        return 'direct_local'
    if i<2 or x.op not in (bvm41.OP_STOREI,bvm41.OP_STOREIND):return None
    address=code[i-2]
    if kind=='local' and address.op==bvm41.OP_PUSHLA and address.v==slot:
        return 'indirect_local'
    if (kind=='global' and address.op==bvm41.OP_PUSH and address.n<4
            and address.v==slot):
        return 'indirect_global'
    return None


def source_writers(prog:bvm41.Program,uses:tuple[SpeedUse,...],
                   active:set[str]|frozenset[str])->tuple[SpeedWriter,...]:
    needed={(u.scope,u.function if u.scope=='local' else '',u.slot) for u in uses}
    all_functions={fn.name:fn for fn in prog.funcs}
    out=[]
    for kind,owner,slot in sorted(needed):
        name=speed_variable_name(prog,kind,slot)
        sources=[('INIT',prog.init)] if kind=='global' else []
        if kind=='global':
            sources.extend((fn.name,fn.code) for fn in prog.funcs if fn.name in active)
        else:
            sources.append((owner,all_functions[owner].code))
        found=0
        for function,code in sources:
            jump_targets={x.v for x in code if x.op in bvm41.JUMPS}
            for i in range(len(code)):
                mode=_writer_at(code,i,kind,slot)
                if mode is None:continue
                if i==0 or code[i-1].op!=bvm41.OP_PUSH or code[i-1].n!=4:
                    raise SpeedWriterParityError('AI-speed source scalar writer is not immediate float32')
                if (mode.startswith('indirect') and (i<2 or
                    (code[i].op==bvm41.OP_STOREI and code[i].t!=3))):
                    raise SpeedWriterParityError('AI-speed indirect scalar writer lost typed float operation')
                start=i-2 if mode.startswith('indirect') else i-1
                if any(j in jump_targets for j in range(start+1,i+1)):
                    raise SpeedWriterParityError('AI-speed source writer has branch into expression tail')
                bits=code[i-1].v
                if not isinstance(bits,int):
                    raise SpeedWriterParityError('source speed writer literal not integer raw float32 bits')
                out.append(SpeedWriter(function,i,name,bits&0xffffffff,mode,kind,slot))
                found+=1
        if found==0:
            raise SpeedWriterParityError('original AI-speed scalar has no qualified float32 writer')
    return tuple(out)


def local_reaching_definitions(fn:bvm41.Function,site:int,writes:frozenset[int])->frozenset[int|None]:
    """Exact finite-state BVM instruction-index CFG; None means a bypass path."""
    if not 0<=fn.entry<len(fn.code) or not 0<=site<len(fn.code):
        raise SpeedWriterParityError('original speed BVM function/CFG index outside source')
    pending=deque([(fn.entry,None)])
    seen=set();out=set()
    while pending:
        state=pending.popleft()
        if state in seen:continue
        seen.add(state)
        i,definition=state
        if i==site:
            out.add(definition)
            continue
        x=fn.code[i]
        if x.op==bvm41.OP_JMP:
            next_indices=(x.v,)
        elif x.op in bvm41.JUMPS:
            next_indices=(x.v,i+1)
        elif x.op in (bvm41.OP_RET,bvm41.OP_END):
            next_indices=()
        else:
            next_indices=(i+1,)
        for nxt in next_indices:
            if not isinstance(nxt,int) or not 0<=nxt<len(fn.code):
                raise SpeedWriterParityError('source CFG edge outside function body')
            pending.append((nxt,i if i in writes else definition))
    return frozenset(out)


def generated_float_writers(ac:str,
                            targets:frozenset[tuple[str,str]])->Counter[tuple[str,str,int]]:
    """Real emitted assignments bound to Main/Func_N source usercode, not siblings."""
    matches=list(FN_HEAD.finditer(ac));result=Counter()
    if not matches:
        if targets:raise SpeedWriterParityError('generated AC missing function boundaries')
        return result
    init_text=ac[:matches[0].start()]
    for name,value in INIT_FLOAT.findall(init_text):
        if ('INIT',name) not in targets:continue
        literal=enemy.FLOAT.fullmatch(value.strip())
        if literal:result[('INIT',name,enemy.f32_bits(float(literal.group(1))))]+=1
    seen_functions={'Main'}
    for i,m in enumerate(matches):
        emitted_name=m.group(1)
        if not emitted_name.endswith('_usercode'):continue
        code=ac[m.end():matches[i+1].start() if i+1<len(matches) else len(ac)]
        if emitted_name=='Main_usercode':
            function='Main'
        else:
            marker=EVENT_TARGET.findall(code)
            if len(marker)!=1:
                raise SpeedWriterParityError('generated event usercode lost unique source target')
            function=marker[0]
            if function in seen_functions:
                raise SpeedWriterParityError('generated duplicate original event-source body')
            seen_functions.add(function)
        for name,value in SET_FLOAT.findall(code):
            if (function,name) not in targets:continue
            literal=enemy.FLOAT.fullmatch(value.strip())
            if literal:result[(function,name,enemy.f32_bits(float(literal.group(1))))]+=1
    return result


def verify(converted_bvm:bytes,asm:str,ac:str)->dict:
    active=movement.source_active_functions(asm)
    prog=bvm41.parse(converted_bvm)
    known=speed_ast.source_sites(converted_bvm)
    dynamic=sum(fn in active for fn,*_ in known)
    uses=variable_uses(prog,active)
    if dynamic and not uses:
        raise SpeedWriterParityError('active dynamic speed natives lost all scalar operands')
    source=source_writers(prog,uses,active)
    targets=frozenset((w.function,w.variable) for w in source)
    actual=generated_float_writers(ac,targets)
    wanted=Counter((w.function,w.variable,w.bits) for w in source)
    if wanted!=actual:
        raise SpeedWriterParityError(
            f'original AI speed float32 WRITER source-function-to-AC parity drift: '
            f'missing={sum((wanted-actual).values())}, '
            f'extra={sum((actual-wanted).values())}')
    by_function={fn.name:fn for fn in prog.funcs}
    by_local={}
    for w in source:
        if w.scope=='local':by_local.setdefault((w.function,w.slot),set()).add(w.index)
    reaching=Counter()
    for use in uses:
        if use.scope!='local':continue
        candidates=frozenset(by_local.get((use.function,use.slot),set()))
        definitions=local_reaching_definitions(by_function[use.function],use.index,candidates)
        if not definitions or None in definitions:
            raise SpeedWriterParityError('original speed local scalar has unqualified CFG writer bypass')
        reaching['exactly_one_source_writer' if len(definitions)==1 else
                 'multiple_branch_dependent_source_writers']+=1
    modes=Counter(w.mode for w in source)
    global_uses=sum(u.scope=='global' for u in uses)
    return {'schema':SCHEMA,
        'status':'PASS_ORIGINAL_AI_SPEED_FLOAT32_WRITERS_EXACT_AC_AND_LOCAL_CFG_PROVENANCE',
        'active_dynamic_speed_native_sites_reexamined':dynamic,
        'active_dynamic_speed_source_scalar_operand_reads':len(uses),
        'active_speed_local_scalar_operand_reads_CFG_defined':sum(reaching.values()),
        'active_speed_global_scalar_operand_reads_event_order_not_proven':global_uses,
        'source_local_speed_reaching_definition_classes':dict(sorted(reaching.items())),
        'source_literal_float32_writer_sites_matched_in_exact_AC_function':sum(wanted.values()),
        'source_float32_writer_modes':dict(sorted(modes.items())),
        'source_writer_function_identity_and_value_bits_exported':False,
        'runtime_variable_values_cross_event_alias_order_EDF6_NAV_or_gameplay_verified':False}
