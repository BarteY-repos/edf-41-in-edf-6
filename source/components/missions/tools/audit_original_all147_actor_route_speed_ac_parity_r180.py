#!/usr/bin/env python3
"""R179–R180 independent real original 147 BVM+ASM versus produced AC audit.

Reads private converted BVM, ASM, actual generated AC; writes only numeric
summaries and mission IDs, never original route strings or actor identifiers.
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
import mission_route_actor_binding_parity_r179 as route
import mission_ai_speed_float_parity_r180 as speed

ROUTE_KEYS=(
    'source_route_path_natives_total',
    'active_source_named_route_path_actor_bindings_verified',
    'dormant_source_named_route_path_sites_not_emitted',
    'active_source_global_actor_handle_sites',
    'active_source_local_actor_handle_sites',
    'active_source_local_typed_object_alias_sites')
SPEED_KEYS=(
    'source_AI_move_speed_natives_total',
    'active_source_AI_move_speed_natives',
    'dormant_source_AI_move_speed_natives_not_emitted',
    'active_static_AI_speed_actor_float32_pairs_verified',
    'active_dynamic_AI_speed_source_values_not_numerically_qualified',
    'active_static_source_speed_global_actor_pairs',
    'active_static_source_speed_local_actor_pairs')


def audit(work:Path,out:Path)->dict:
    expected=json.loads((ROOT/'reports/EXPECTED_MISSION_ORDER.json').read_text(encoding='utf-8'))
    totals=Counter();rows=[];pack_census={}
    for pack,offline_ids in expected.items():
        if pack not in ('campaign','dlc1','dlc2'):continue
        ids=list(offline_ids)
        if pack=='campaign':
            # Original online contains nine additional campaign missions.
            all_ids={p.parent.name for p in (work/pack).glob('*/MISSION.BVM')}
            if len(all_ids)!=98 or not set(ids).issubset(all_ids):
                raise AssertionError('original campaign roster must be 89 offline +9 online-exclusive')
            ids.extend(sorted(all_ids-set(ids)))
        pack_stats=Counter()
        for mid in ids:
            bvm=work/pack/mid/'MISSION.BVM'
            asm=work/pack/mid/'MISSION.asm'
            ac=out/pack/'missions'/mid/'MISSION.AC'
            if not all(p.is_file() for p in (bvm,asm,ac)):
                raise FileNotFoundError(f'missing original {pack}/{mid} BVM/ASM/AC')
            data=bvm.read_bytes();source_asm=asm.read_text(encoding='utf-8')
            target_ac=ac.read_text(encoding='utf-8-sig')
            r=route.inspect(data,source_asm,target_ac)
            s=speed.inspect(data,source_asm,target_ac)
            if not r['status'].startswith('PASS_') or not s['status'].startswith('PASS_'):
                raise RuntimeError(f'{pack}/{mid}: source actor route/speed AC fidelity not PASS')
            row={'pack':pack,'mission':mid,'route_binding':'PASS','ai_speed':'PASS'}
            for key in ROUTE_KEYS:
                row[key]=r[key];totals[key]+=r[key];pack_stats[key]+=r[key]
            for key in SPEED_KEYS:
                row[key]=s[key];totals[key]+=s[key];pack_stats[key]+=s[key]
            rows.append(row)
        pack_census[pack]={'mission_count':len(ids),**dict(sorted(pack_stats.items()))}
    if len(rows)!=147 or sum(v['mission_count'] for v in pack_census.values())!=147:
        raise AssertionError('expected exactly 147 original mission checks')
    if (totals['active_source_named_route_path_actor_bindings_verified']+
        totals['active_source_AI_move_speed_natives']!=1752):
        raise AssertionError('actual original 147 active R163 movement total changed')
    if (totals['dormant_source_named_route_path_sites_not_emitted']+
        totals['dormant_source_AI_move_speed_natives_not_emitted']!=12):
        raise AssertionError('actual original 147 R163 dormant total changed')
    return {'schema':'EDF41_R180_ORIGINAL147_ROUTE_ACTOR_AI_SPEED_PRODUCTION_PARITY_V1',
            'route_contract_schema':route.SCHEMA,'speed_contract_schema':speed.SCHEMA,
            'status':'PASS_ALL147_ORIGINAL_ROUTE_ACTOR_AND_STATIC_AI_SPEED_ACTOR_AC_PARITY',
            'date_utc':str(date.today()),'qualified_original_missions':len(rows),
            'totals':dict(sorted(totals.items())),'packs':pack_census,'missions':rows,
            'source_route_actor_proof':'native 3101/3102 direct global/local load plus adjacent literal; '
                                        'CFG no jump bypass; generated direct actor/name call multiset',
            'source_speed_proof':'native 3100 original direct float32 PUSH plus actor; '
                                 'dynamic speed expressions never promoted to numeric parity',
            'source_original_actor_names_route_literals_coordinates_or_BVM_exported':False,
            'EDF6_live_actor_lifetime_NAV_or_gameplay_verified':False}


def main()->None:
    p=argparse.ArgumentParser()
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args=p.parse_args()
    report=audit(args.work,args.out)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':report['status'],
                      'qualified_original_missions':report['qualified_original_missions'],
                      'totals':report['totals']},ensure_ascii=False))


if __name__=='__main__':main()
