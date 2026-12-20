"""R178: fail-closed original CreateEnemy -> generated EDF6 AC source parity.

Checks each active original native 2000 spawn-name, SGO path, creation flag,
and each provably immediate source scale (float32).  A BVM load/expression
is not promoted to a proven numerical equality.  This is translation
fidelity only, not evidence of EDF6 runtime spawn or AI navigation.
"""
from __future__ import annotations

from collections import Counter
import json
import re
import struct

import bvm41
import mission_movement_parity_r163 as movement

SCHEMA='EDF41_R178_ORIGINAL_CREATE_ENEMY_NATIVE_AC_SPAWN_MODEL_FLAG_STATIC_SCALE_PARITY_V1'
WANTED={(bvm41.OP_NAT0,2000)}
CALL=re.compile(r'^\s*(?:[A-Za-z_]\w*\s*=\s*)?CreateEnemy\(')
FLOAT=re.compile(r'^([+-]?(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?))f?$')


class EnemySpawnParityError(ValueError):
    pass


def f32_bits(value:float)->int:
    return struct.unpack('<I',struct.pack('<f',value))[0]


def source_flag(fn:bvm41.Function,index:int)->str:
    if not 0<index<len(fn.code):
        raise EnemySpawnParityError('original enemy native missing source flag push')
    x=fn.code[index-1]
    if x.op==bvm41.OP_PUSH1:return 'true'
    if x.op==bvm41.OP_PUSH and x.v in (0,1):
        return 'true' if x.v==1 else 'false'
    if x.op==bvm41.OP_PUSH and isinstance(x.v,int):
        raise EnemySpawnParityError('source enemy native non-boolean immediate activation flag')
    return 'dynamic'


def source_scale_bits(fn:bvm41.Function,index:int)->int|None:
    if index<2:return None
    x=fn.code[index-2]
    # Native signature 2000's third argument is float.  A direct four-byte
    # source PUSH is exact; all loads, calls and expressions remain unknown.
    if x.op==bvm41.OP_PUSH and x.n==4 and isinstance(x.v,int):
        return x.v & 0xFFFFFFFF
    return None


def source_sites(converted_bvm:bytes)->tuple[tuple[str,str,str,str,int|None],...]:
    prog=bvm41.parse(converted_bvm)
    fns={fn.name:fn for fn in prog.funcs}
    actual={(fn.name,i) for fn in prog.funcs for i,x in enumerate(fn.code)
            if (x.op,x.v) in WANTED}
    try:
        calls=bvm41.native_calls(prog,WANTED)
    except ValueError as exc:
        raise EnemySpawnParityError('original enemy native BVM stack undecodable') from exc
    if {(fn,index) for fn,index,_,_ in calls}!=actual:
        raise EnemySpawnParityError('original enemy native BVM census incomplete')
    out=[]
    for fname,index,_,args in calls:
        if len(args)!=4 or args[0].s is None or args[1].s is None:
            raise EnemySpawnParityError('original CreateEnemy signature or static spawn/model invalid')
        out.append((fname,args[0].s,args[1].s,source_flag(fns[fname],index),
                    source_scale_bits(fns[fname],index)))
    return tuple(out)


def generated_calls(ac:str)->tuple[tuple[str,str,str,int|None],...]:
    rows=[]
    for line in ac.splitlines():
        match=CALL.match(line)
        if not match:continue
        try:
            args=movement._top_level_arguments(line,match.end()-1)
        except movement.MovementParityError as exc:
            raise EnemySpawnParityError('malformed emitted CreateEnemy call') from exc
        if len(args)!=4:
            raise EnemySpawnParityError('emitted CreateEnemy signature changed')
        try:
            spawn=json.loads(args[0]);model=json.loads(args[1])
        except (ValueError,TypeError) as exc:
            raise EnemySpawnParityError('emitted CreateEnemy spawn/model no longer literal') from exc
        if not isinstance(spawn,str) or not isinstance(model,str):
            raise EnemySpawnParityError('emitted CreateEnemy spawn/model not strings')
        flag=args[3] if args[3] in ('true','false') else 'dynamic'
        scale=FLOAT.fullmatch(args[2].strip())
        bits=f32_bits(float(scale.group(1))) if scale else None
        rows.append((spawn,model,flag,bits))
    return tuple(rows)


def verify(source:tuple[tuple[str,str,str,str,int|None],...],
           active:set[str]|frozenset[str],
           generated:tuple[tuple[str,str,str,int|None],...])->dict:
    # The EDF5->EDF6 transpiler canonically lowercases the `app:/Object/`
    # prefix/path found in EDF4.1, without switching assets.  Treat SGO
    # paths case-insensitively, but keep authored spawn labels exact.
    used=[(spawn,model.casefold(),flag,bits)
          for fn,spawn,model,flag,bits in source if fn in active]
    generated=tuple((spawn,model.casefold(),flag,bits)
                    for spawn,model,flag,bits in generated)
    dormant=len(source)-len(used)
    actual=Counter((spawn,model,flag) for spawn,model,flag,_ in generated)
    expected=Counter((spawn,model,flag) for spawn,model,flag,_ in used)
    if actual!=expected:
        raise EnemySpawnParityError(
            f'CreateEnemy spawn/model/flag drift: missing={sum((expected-actual).values())}, '
            f'extra={sum((actual-expected).values())}')
    # A static original float32 must appear at least as often under the same
    # spawn/model/flag combination in the actual generated script.  Dynamic
    # source expressions are deliberately not asserted byte-equivalent.
    static_source=Counter(row for row in used if row[3] is not None)
    static_generated=Counter(row for row in generated if row[3] is not None)
    if static_source-static_generated:
        raise EnemySpawnParityError(
            'CreateEnemy original literal float32 scale changed or disappeared: '
            f'missing={sum((static_source-static_generated).values())}')
    dynamic=sum(bits is None for _,_,_,bits in used)
    flags=Counter(flag for _,_,flag,_ in used)
    return {'schema':SCHEMA,
        'status':'PASS_SOURCE_BVM_TO_ACTUAL_AC_ENEMY_SPAWN_MODEL_FLAG_AND_STATIC_SCALE_PARITY',
        'original_CreateEnemy_native_sites':len(source),
        'active_original_CreateEnemy_calls_in_generated_AC':len(used),
        'dormant_original_CreateEnemy_natives_not_emitted':dormant,
        'original_active_static_scale_float32_values_verified':sum(static_source.values()),
        'original_active_dynamic_scale_sites_not_numerically_qualified':dynamic,
        'original_active_source_flags':dict(sorted(flags.items())),
        'spawn_names_or_model_paths_embedded_in_report':False,
        'EDF6_runtime_enemy_spawning_or_navigation_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(source_sites(converted_bvm),movement.source_active_functions(asm),
                  generated_calls(ac))
