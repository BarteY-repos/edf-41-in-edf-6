#!/usr/bin/env python3
"""Independent R181 original 147 dynamic AI speed source-to-AC audit.

Inputs are private rebuilt converted BVM/ASM/AC; JSON contains only counts,
original mission IDs and expression *classes*, never private BVM or symbols.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'pylib'),str(ROOT/'adapter')]
import mission_ai_speed_expression_parity_r181 as dynamic_speed
import mission_ai_speed_float_parity_r180 as static_speed


def audit(work:Path,out:Path)->dict:
    expected=json.loads((ROOT/'reports/EXPECTED_MISSION_ORDER.json').read_text(encoding='utf-8'))
    totals=Counter();classes=Counter();rows=[];packs={}
    for pack,ids in expected.items():
        if pack not in ('campaign','dlc1','dlc2'):continue
        originals=set(ids)
        found={p.parent.name for p in (work/pack).glob('*/MISSION.BVM')}
        if pack=='campaign':
            if len(found)!=98 or not originals.issubset(found):
                raise AssertionError('original campaign must be 89 offline + 9 online-only')
            ordered=list(ids)+sorted(found-originals)
        else:
            if found!=originals:
                raise AssertionError(f'original {pack} roster mismatch')
            ordered=list(ids)
        pack_totals=Counter()
        for mid in ordered:
            bvm=work/pack/mid/'MISSION.BVM'
            asm=work/pack/mid/'MISSION.asm'
            ac=out/pack/'missions'/mid/'MISSION.AC'
            if not all(f.is_file() for f in (bvm,asm,ac)):
                raise FileNotFoundError(f'original {pack}/{mid} files missing')
            source=bvm.read_bytes();active=asm.read_text(encoding='utf-8')
            emitted=ac.read_text(encoding='utf-8-sig')
            symbolic=dynamic_speed.inspect(source,active,emitted)
            numerical=static_speed.inspect(source,active,emitted)
            verified=symbolic['active_source_dynamic_speed_expressions_verified']
            static=numerical['active_static_AI_speed_actor_float32_pairs_verified']
            if numerical['active_dynamic_AI_speed_source_values_not_numerically_qualified']!=verified:
                raise AssertionError(f'{pack}/{mid}: R180/R181 dynamic census mismatch')
            if verified+static!=numerical['active_source_AI_move_speed_natives']:
                raise AssertionError(f'{pack}/{mid}: R180/R181 active AI speed census mismatch')
            totals['active_dynamic_expression_actor_pairs_verified']+=verified
            totals['active_exact_static_float32_actor_pairs_verified']+=static
            totals['active_speed_natives_total']+=numerical['active_source_AI_move_speed_natives']
            totals['dormant_speed_natives_total']+=numerical['dormant_source_AI_move_speed_natives_not_emitted']
            classes.update(symbolic['active_source_expression_classes'])
            pack_totals['dynamic']+=verified
            pack_totals['static']+=static
            rows.append({'pack':pack,'mission':mid,'status':'PASS',
                         'active_dynamic_expression_actor_pairs':verified,
                         'active_static_float32_actor_pairs':static,
                         'expression_classes':symbolic['active_source_expression_classes']})
        packs[pack]={'mission_count':len(ordered),**dict(pack_totals)}
    if len(rows)!=147 or [packs[k]['mission_count'] for k in ('campaign','dlc1','dlc2')]!=[98,26,23]:
        raise AssertionError('original 147 mission roster changed')
    if totals['active_dynamic_expression_actor_pairs_verified']!=126:
        raise AssertionError('original 126 dynamic AI speed source expressions changed')
    if totals['active_exact_static_float32_actor_pairs_verified']!=538 or totals['active_speed_natives_total']!=664:
        raise AssertionError('original 538+126 AI speeds changed')
    if totals['dormant_speed_natives_total']!=1:
        raise AssertionError('original speed dormant-source count changed')
    return {
        'schema':'EDF41_R181_ORIGINAL147_DYNAMIC_AI_SPEED_SOURCE_EXPRESSION_PARITY_V1',
        'status':'PASS_147_ORIGINAL_MISSION_DYNAMIC_SPEED_SYMBOLIC_AST_ACTOR_PAIRS',
        'date_utc':str(date.today()),'source_input':'actual-original-converted-BVM-ASM-and-generated-AC',
        'qualified_original_missions':147,'dynamic_speed_contract_schema':dynamic_speed.SCHEMA,
        'numeric_static_speed_contract_schema':static_speed.SCHEMA,
        'totals':dict(sorted(totals.items())),
        'dynamic_expression_classes':dict(sorted(classes.items())),
        'packs':packs,'original_missions':rows,
        'proof':'Exact direct global/local actor + variable identity or ordered add/sub/mul expression tree; '
                'original binary float32 operands by bits; original branch-tail exclusion; '
                'real AC output checked before promotion; R163 total call census and R180 static bytes separately.',
        'not_proven':'Numerical values of BVM globals/locals at runtime, variable writers, '
                     'live EDF6 NPC route/pathfinding, spawn success or gameplay.',
        'source_actor_or_speed_variable_names_literal_float_values_or_BVM_exported':False,
        'EDF6_runtime_NPC_NAV_or_gameplay_test_pass':False}


def main()->None:
    p=argparse.ArgumentParser()
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args=p.parse_args()
    result=audit(args.work,args.out)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'totals':result['totals'],
                      'dynamic_expression_classes':result['dynamic_expression_classes']}))


if __name__=='__main__':main()
