"""R171: source BVM -> actual EDF6 AngelScript friend/recruit flag parity.

The original 147 mission scripts use CreateFriend, CreateFriendSquad and
CreateFriendGroup. Check *both* their mission-owned spawn literals and their
recruitability flag in the active generated AC before promoting that script.
Dynamic flags remain explicitly unqualified: comparing two dynamic sites is
not proof that the expressions are semantically equal at runtime.
"""
from __future__ import annotations

from collections import Counter
import json
import re

import bvm41
import mission_movement_parity_r163 as movement

SCHEMA='EDF41_R171_ORIGINAL_FRIEND_CREATE_NATIVE_RECRUIT_FLAG_AC_PARITY_V1'
NATIVE_FRIEND={1010:'CreateFriend',1011:'CreateFriendSquad',1012:'CreateFriendGroup'}
WANTED=frozenset((bvm41.OP_NAT0,key) for key in NATIVE_FRIEND)
AC_CALL=re.compile(r'^\s*(?:[A-Za-z_]\w*\s*=\s*)?'
                   r'(CreateFriend(?:Squad|Group)?)\(')
AC_ARGS={'CreateFriend':4,'CreateFriendSquad':7,'CreateFriendGroup':6}


class FriendRecruitParityError(ValueError):
    pass


def source_flag(fn:bvm41.Function,native_index:int)->str:
    """Only exact raw/converted one-instruction bool push counts as literal."""
    if not 0<native_index<len(fn.code):raise FriendRecruitParityError('source friend native has no predecessor')
    prev=fn.code[native_index-1]
    if prev.op==bvm41.OP_PUSH1:return 'true'
    if prev.op==bvm41.OP_PUSH and prev.v in (0,1):
        return 'true' if prev.v else 'false'
    if prev.op==bvm41.OP_PUSH and isinstance(prev.v,int):
        raise FriendRecruitParityError('non-boolean immediate source recruit flag')
    return 'dynamic'


def source_sites(converted_bvm:bytes):
    prog=bvm41.parse(converted_bvm)
    fns={fn.name:fn for fn in prog.funcs}
    expected={(fn.name,i) for fn in prog.funcs for i,op in enumerate(fn.code)
              if (op.op,op.v) in WANTED}
    calls=bvm41.native_calls(prog,set(WANTED))
    if {(fn,i) for fn,i,_,_ in calls}!=expected:
        raise FriendRecruitParityError('source BVM friend native call graph was not fully decoded')
    result=[]
    for fname,index,native,args in calls:
        if len(args)!=AC_ARGS[NATIVE_FRIEND[native.v]]:
            raise FriendRecruitParityError('source friend native signature changed')
        source_spawn=args[0].s
        if source_spawn is None:
            # A dynamic position may be possible in a future mission, but
            # cannot be proven to survive an unstructured AC expression.
            raise FriendRecruitParityError('source friend spawn name is not a fixed literal')
        result.append((fname,NATIVE_FRIEND[native.v],source_spawn,
                       source_flag(fns[fname],index)))
    return tuple(result)


def generated_calls(ac:str)->Counter[tuple[str,str,str]]:
    """Count actual direct emitted calls, not comments or native metadata."""
    counts=Counter()
    for line in ac.splitlines():
        if not (match:=AC_CALL.match(line)):continue
        name=match.group(1)
        try:
            args=movement._top_level_arguments(line,match.end()-1)
        except movement.MovementParityError as exc:
            raise FriendRecruitParityError(f'malformed emitted {name} call') from exc
        if len(args)!=AC_ARGS[name]:
            raise FriendRecruitParityError(f'emitted {name} has wrong argument count')
        try:
            spawn=json.loads(args[0])
        except (json.JSONDecodeError,TypeError) as exc:
            raise FriendRecruitParityError('emitted friend spawn name is not literal') from exc
        if not isinstance(spawn,str):
            raise FriendRecruitParityError('emitted friend point is not a string')
        flag=args[-1]
        if flag not in ('true','false'):
            flag='dynamic'
        counts[name,spawn,flag]+=1
    return counts


def verify(source:tuple[tuple[str,str,str,str],...],active:set[str]|frozenset[str],
           emitted:Counter)->dict:
    used=Counter((name,spawn,flag) for fn,name,spawn,flag in source if fn in active)
    dormant=Counter((name,spawn,flag) for fn,name,spawn,flag in source if fn not in active)
    if used!=emitted:
        missing=sum((used-emitted).values());extra=sum((emitted-used).values())
        raise FriendRecruitParityError(
            f'friend spawn/native recruit flag AC parity drift: missing={missing}, extra={extra}')
    flag_count=Counter();native_count=Counter()
    for (native,_,flag),count in used.items():
        flag_count[flag]+=count;native_count[native]+=count
    return {'schema':SCHEMA,'status':'PASS_SOURCE_BVM_TO_AC_FRIEND_SPAWN_AND_RECRUIT_FLAG_PARITY',
        'source_friend_natives_total':len(source),'active_AC_friend_calls':sum(used.values()),
        'dormant_friend_natives_not_emitted':sum(dormant.values()),
        'active_source_recruit_flags':dict(sorted(flag_count.items())),
        'active_source_native_classes':dict(sorted(native_count.items())),
        'dynamic_recruit_flag_sites_not_semantically_qualified':flag_count['dynamic'],
        'source_spawn_literals_or_models_in_report':False,
        'EDF6_actual_recruit_interact_follow_or_NPC_gameplay_verified':False}


def inspect(converted_bvm:bytes,asm:str,ac:str)->dict:
    return verify(source_sites(converted_bvm),movement.source_active_functions(asm),generated_calls(ac))
