#!/usr/bin/env python3
"""R178: sanitized 147-mission audit of private converted BVM/ASM vs AC.

Example:
  python components/missions/tools/audit_original_all147_enemy_spawn_ac_parity_r178.py \
    --work /private/source/work --out /private/generated/out \
    --report R178_ORIGINAL147_CREATE_ENEMY_PRODUCTION_AC_PARITY_2026-11-24.json
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'pylib'))
sys.path.insert(0,str(ROOT/'adapter'))

import mission_enemy_spawn_parity_r178 as enemy


def audit(work:Path,out:Path)->dict:
    expected=json.loads((ROOT/'reports/EXPECTED_MISSION_ORDER.json').read_text(encoding='utf-8'))
    all_rows=[];totals=Counter();packs={}
    for pack,ids in expected.items():
        if pack not in ('campaign','dlc1','dlc2'):
            continue
        if pack=='campaign':
            # EXPECTED_MISSION_ORDER describes 89 offline campaign missions.
            # EDF4.1's full original ONLINE campaign also has nine additional
            # mission IDs; the qualified R165 original build retains all 98.
            actual={p.parent.name for p in (work/pack).glob('*/MISSION.BVM')}
            if len(actual)!=98 or not set(ids).issubset(actual):
                raise AssertionError('expected 98 original campaign missions '
                                     'including all 89 offline mission IDs')
            ids=[*ids,*sorted(actual-set(ids))]
        pack_counts=Counter()
        for mid in ids:
            source=work/pack/mid/'MISSION.BVM'
            asm=work/pack/mid/'MISSION.asm'
            ac=out/pack/'missions'/mid/'MISSION.AC'
            if not all(p.is_file() for p in (source,asm,ac)):
                raise FileNotFoundError(f'{pack}/{mid}: missing BVM/ASM/AC original build artifact')
            result=enemy.inspect(source.read_bytes(),asm.read_text(encoding='utf-8'),
                                 ac.read_text(encoding='utf-8-sig'))
            if result['status']!='PASS_SOURCE_BVM_TO_ACTUAL_AC_ENEMY_SPAWN_MODEL_FLAG_AND_STATIC_SCALE_PARITY':
                raise RuntimeError(f'{pack}/{mid}: R178 source contract not PASS')
            row={'pack':pack,'mission':mid,'status':'PASS'}
            for key in ('original_CreateEnemy_native_sites',
                        'active_original_CreateEnemy_calls_in_generated_AC',
                        'dormant_original_CreateEnemy_natives_not_emitted',
                        'original_active_static_scale_float32_values_verified',
                        'original_active_dynamic_scale_sites_not_numerically_qualified'):
                row[key]=result[key]
                pack_counts[key]+=result[key]
                totals[key]+=result[key]
            all_rows.append(row)
        packs[pack]={'mission_count':len(ids),**dict(sorted(pack_counts.items()))}
    if len(all_rows)!=147:
        raise AssertionError(f'expected exactly 147 original missions; got {len(all_rows)}')
    return {'schema':enemy.SCHEMA,'status':'PASS_ORIGINAL_147_ACTUAL_AC_PRODUCTION_ENEMY_SPAWN_PARITY',
            'date_utc':str(date.today()),'verified_missions':len(all_rows),
            'totals':dict(sorted(totals.items())),'packs':packs,'missions':all_rows,
            'model_path_comparison':'casefold only: EDF5->EDF6 transpiler normalizes app:/Object/ spelling',
            'source_spawn_name_comparison':'exact Unicode strings, case sensitive',
            'source_scale_comparison':'exact original float32 bits for direct native PUSH; '
                                      'dynamic loads/expressions explicitly not qualified',
            'source_strings_or_model_paths_exported':False,
            'EDF6_runtime_enemy_spawning_or_navigation_verified':False}


def main()->None:
    p=argparse.ArgumentParser()
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    a=p.parse_args()
    result=audit(a.work,a.out)
    a.report.parent.mkdir(parents=True,exist_ok=True)
    a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'verified_missions':result['verified_missions'],
                      'totals':result['totals']},ensure_ascii=False))


if __name__=='__main__':main()
