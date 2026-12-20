"""R179: exact native BVM actor-handle -> named SetAiRoute/Path AC parity.

R163 already counts SetAiRoute/SetAiPath names, but cannot detect e.g. an
accidental SetAiRoute(enemy_2, "same route") for the original enemy_1.
This source gate checks the actor variable and route literal *together*.
Original BVM local slot names can be split into typed `_obj` aliases in the
emitted AC; only an actual local CreateEnemy/CreateFriend assignment permits
that known compiler alias. No runtime actor lifetime or route resolver claim.
"""
from __future__ import annotations

from collections import Counter
import json
import re

import bvm41
import mission_movement_parity_r163 as movement

SCHEMA='EDF41_R179_ORIGINAL_NAMED_AI_ROUTE_PATH_BVM_ACTOR_IDENTITY_TO_AC_PARITY_V1'
NATIVE={3101:'SetAiRoute',3102:'SetAiPath'}
WANTED={(bvm41.OP_NAT0,i) for i in NATIVE}
DIRECT=re.compile(r'^\s*(SetAiRoute|SetAiPath)\(')
ALIAS_SOURCE=re.compile(r'^\s*(loc_0x[0-9a-f]+_obj)\s*=\s*'
                        r'Create(?:Enemy|Friend(?:Squad|Group)?)\(',re.MULTILINE)
IDENTIFIER=re.compile(r'^[A-Za-z_]\w*$')


class ActorBindingParityError(ValueError):
    pass


def typed_local_object_aliases(ac:str)->dict[str,str]:
    """Only compiler-local slot aliases actually assigned from native actor creation."""
    aliases={}
    for name in ALIAS_SOURCE.findall(ac):
        base=name.removesuffix('_obj')
        if base in aliases and aliases[base]!=name:
            raise ActorBindingParityError('multiple typed aliases of same BVM local slot')
        aliases[base]=name
    return aliases


def actor_from_source(prog:bvm41.Program,fn:bvm41.Function,index:int)->tuple[str,str]:
    if index<2:
        raise ActorBindingParityError('native SetAiRoute/Path lacks adjacent actor instruction')
    actor=fn.code[index-2]
    if actor.op==bvm41.OP_PUSHG and isinstance(actor.v,int) and 0<=actor.v<len(prog.globals):
        return prog.globals[actor.v],'global'
    if actor.op==bvm41.OP_PUSHL and isinstance(actor.v,int) and actor.v>=0:
        return f'loc_0x{actor.v:02x}','local'
    raise ActorBindingParityError('original named route actor not a direct global/local handle load')


def source_sites(converted_bvm:bytes)->tuple[tuple[str,str,str,str,str],...]:
    prog=bvm41.parse(converted_bvm)
    fns={fn.name:fn for fn in prog.funcs}
    census={(fn.name,i) for fn in prog.funcs for i,x in enumerate(fn.code)
            if (x.op,x.v) in WANTED}
    try:
        calls=bvm41.native_calls(prog,WANTED)
    except ValueError as exc:
        raise ActorBindingParityError('original BVM route/path native stack is undecodable') from exc
    if {(fn,i) for fn,i,_,_ in calls}!=census:
        raise ActorBindingParityError('original named route/path BVM census incomplete')
    out=[]
    for fname,index,native,args in calls:
        f=fns[fname]
        if len(args)!=2 or index<2 or f.code[index-1].op!=bvm41.OP_PUSHS:
            raise ActorBindingParityError('original route/path literal must be an adjacent source string')
        if args[1].s!=f.code[index-1].v:
            raise ActorBindingParityError('source BVM route/path stack literal is not unique')
        # A jump directly into the string push or native call could bypass
        # the adjacent actor load and falsify this producer argument binding.
        target={x.v for x in f.code if x.op in bvm41.JUMPS}
        if index-1 in target or index in target:
            raise ActorBindingParityError('original route/path has control-flow entry after actor load')
        actor,kind=actor_from_source(prog,f,index)
        out.append((fname,NATIVE[native.v],actor,str(args[1].s),kind))
    return tuple(out)


def generated_calls(ac:str)->Counter[tuple[str,str,str]]:
    result=Counter()
    for line in ac.splitlines():
        m=DIRECT.match(line)
        if not m:continue
        try:
            args=movement._top_level_arguments(line,m.end()-1)
        except movement.MovementParityError as exc:
            raise ActorBindingParityError('emitted route/path call malformed') from exc
        if len(args)!=2 or not IDENTIFIER.fullmatch(args[0]):
            raise ActorBindingParityError('emitted route/path actor is not a direct handle variable')
        try:route=json.loads(args[1])
        except (ValueError,TypeError) as exc:
            raise ActorBindingParityError('emitted named route/path is not a string literal') from exc
        if not isinstance(route,str):
            raise ActorBindingParityError('emitted named route/path must be a string')
        result[(m.group(1),args[0],route)]+=1
    return result


def verify(source:tuple[tuple[str,str,str,str,str],...],
           active:set[str]|frozenset[str],generated:Counter,
           aliases:dict[str,str])->dict:
    expected=Counter()
    kinds=Counter()
    alias_sites=0
    for fn,op,actor,route,kind in source:
        if fn not in active:continue
        name=aliases.get(actor,actor) if kind=='local' else actor
        alias_sites+=int(name!=actor)
        kinds[kind]+=1
        expected[(op,name,route)]+=1
    if expected!=generated:
        raise ActorBindingParityError(
            f'original named route/path ACTOR + literal AC parity drift: '
            f'missing={sum((expected-generated).values())}, '
            f'extra={sum((generated-expected).values())}')
    return {'schema':SCHEMA,
        'status':'PASS_ORIGINAL_BVM_ACTOR_HANDLE_AND_NAMED_ROUTE_PATH_TO_ACTUAL_AC_PARITY',
        'source_route_path_natives_total':len(source),
        'active_source_named_route_path_actor_bindings_verified':sum(expected.values()),
        'dormant_source_named_route_path_sites_not_emitted':len(source)-sum(expected.values()),
        'active_source_global_actor_handle_sites':kinds['global'],
        'active_source_local_actor_handle_sites':kinds['local'],
        'active_source_local_typed_object_alias_sites':alias_sites,
        'source_actor_names_route_literals_or_original_BVM_exported':False,
        'EDF6_runtime_actor_lifetime_waypoint_lookup_or_NAV_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(source_sites(converted_bvm),movement.source_active_functions(asm),
                  generated_calls(ac),typed_local_object_aliases(ac))
