#!/usr/bin/env python3
"""Independent actual-original 147 BVM/ASM/AC R182 AI speed writer audit.

Public JSON contains only aggregate classes and mission IDs. The private
source/AC values, actor/variable names, ASM and numeric speed bits never leave
the local caller's work/out paths.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'pylib'),str(ROOT/'adapter')]
import mission_ai_speed_writer_provenance_r182 as writer
import mission_ai_speed_expression_parity_r181 as expression


NUMERIC_KEYS=(
    'active_dynamic_speed_native_sites_reexamined',
    'active_dynamic_speed_source_scalar_operand_reads',
    'active_speed_local_scalar_operand_reads_CFG_defined',
    'active_speed_global_scalar_operand_reads_event_order_not_proven',
    'source_literal_float32_writer_sites_matched_in_exact_AC_function')


def audit(work:Path,out:Path)->dict:
    roster=json.loads((ROOT/'reports/EXPECTED_MISSION_ORDER.json').read_text(encoding='utf-8'))
    totals=Counter();modes=Counter();cfg=Counter();rows=[];packs={}
    for pack,ids in roster.items():
        if pack not in ('campaign','dlc1','dlc2'):continue
        source_ids={p.parent.name for p in (work/pack).glob('*/MISSION.BVM')}
        if pack=='campaign':
            if len(source_ids)!=98 or not set(ids).issubset(source_ids):
                raise ValueError('original campaign must contain 89 offline + 9 online-exclusive')
            ordered=list(ids)+sorted(source_ids-set(ids))
        else:
            if set(ids)!=source_ids:
                raise ValueError(f'{pack} original DLC roster changed')
            ordered=list(ids)
        counts=Counter()
        for mid in ordered:
            bvm=work/pack/mid/'MISSION.BVM'
            asm=work/pack/mid/'MISSION.asm'
            ac=out/pack/'missions'/mid/'MISSION.AC'
            if not all(p.is_file() for p in (bvm,asm,ac)):
                raise FileNotFoundError(f'missing original source/output for {pack}/{mid}')
            raw=bvm.read_bytes();decompiled=asm.read_text(encoding='utf-8')
            generated=ac.read_text(encoding='utf-8-sig')
            checked=writer.verify(raw,decompiled,generated)
            prior=expression.inspect(raw,decompiled,generated)
            if checked['active_dynamic_speed_native_sites_reexamined']!=prior[
                    'active_source_dynamic_speed_expressions_verified']:
                raise AssertionError(f'{pack}/{mid}: R181/R182 native dynamic source drift')
            counts['mission_count']+=1
            for k in NUMERIC_KEYS:
                totals[k]+=checked[k];counts[k]+=checked[k]
            cfg.update(checked['source_local_speed_reaching_definition_classes'])
            modes.update(checked['source_float32_writer_modes'])
            rows.append({'pack':pack,'mission':mid,'status':'PASS',
                         **{k:checked[k] for k in NUMERIC_KEYS},
                         'local_CFG_reaching_definitions':checked[
                             'source_local_speed_reaching_definition_classes'],
                         'source_float32_writer_modes':checked['source_float32_writer_modes']})
        packs[pack]=dict(sorted(counts.items()))
    if len(rows)!=147 or [packs[x]['mission_count'] for x in ('campaign','dlc1','dlc2')]!=[98,26,23]:
        raise AssertionError('expected exact original 98+26+23 missions')
    if [totals[k] for k in NUMERIC_KEYS]!=[126,142,85,57,53]:
        raise AssertionError('original dynamic AI speed writer/source operands census changed')
    if cfg!=Counter({'exactly_one_source_writer':74,
                     'multiple_branch_dependent_source_writers':11}):
        raise AssertionError('original CFG reaching definition census changed')
    if modes!=Counter({'direct_local':19,'indirect_local':15,
                       'direct_global':4,'indirect_global':15}):
        raise AssertionError('original direct vs indirect speed writer census changed')
    return {
        'schema':'EDF41_R182_ORIGINAL147_AI_SPEED_SOURCE_FLOAT32_WRITER_CFG_PARITY_V1',
        'status':'PASS_ALL147_ORIGINAL_AI_SPEED_EXACT_WRITER_FLOAT32_AND_LOCAL_CFG_PROVENANCE',
        'date_europe_warsaw':str(datetime.now(ZoneInfo('Europe/Warsaw')).date()),
        'verified_original_missions':147,
        'source_gate_schema':writer.SCHEMA,
        'source_inputs':'actual EDF4.1 original 147 converted BVM, decompiled ASM, emitted EDF6 AC',
        'totals':dict(sorted(totals.items())),
        'local_source_CFG_reaching_definition_classes':dict(sorted(cfg.items())),
        'float32_speed_writer_source_opcode_classes':dict(sorted(modes.items())),
        'packs':packs,'per_original_mission':rows,
        'proof':'Distinct source variable writer sites, including indirect local/global typed stores, '
                'literal raw float32 bits, exact source function-to-emitted usercode scope and '
                'BVM instruction CFG reaching-definitions for local speed operands.',
        'limits':'Global numeric values and event firing timing, hidden pointer alias mutation, '
                 'EDF6 runtime NPC AI speed/pathfinding/agent filters not qualified.',
        'source_original_actor_or_variable_names_float32_values_ASM_AC_or_BVM_exported':False,
        'EDF6_runtime_NPC_NAV_or_gameplay_verified':False}


def main()->None:
    p=argparse.ArgumentParser()
    p.add_argument('--work',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--report',required=True,type=Path)
    args=p.parse_args()
    result=audit(args.work,args.out)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'totals':result['totals'],
                      'source_writers':result['float32_speed_writer_source_opcode_classes'],
                      'source_local_cfg':result['local_source_CFG_reaching_definition_classes']}))


if __name__=='__main__':main()
