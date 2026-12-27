#!/usr/bin/env python3
"""Build the 138 EDF4.1 mission script payloads directly from a user-owned EDF4.1 install.

Story and DLC BVMs are converted by bvm41.to_edf5(), decompiled to the maintained
EDF5-style ASM IR, then transpiled by the qualified R2 EDF5->EDF6 AC adapter.
MISSION.RMPA and BEFORE.RMPA use the legacy->EDF6 RMPA converter.  BEFORE stays
BVM because EDF6 Before() consumes before.bvm natively.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'pylib'),str(ROOT/'community'),str(ROOT/'adapter')]
import bvm41, cpk, crilayla, edf41dlc, rmpa_legacy, route_anchors, friend_spawn_contract_r131, mission_nav_source_contract_r157, mission_movement_parity_r163, mission_friend_recruit_parity_r171, mission_friend_squad_arguments_parity_r240, mission_friend_individual_group_arguments_parity_r241, mission_enemy_spawn_parity_r178, mission_route_actor_binding_parity_r179, mission_ai_speed_float_parity_r180, mission_ai_speed_expression_parity_r181, mission_ai_speed_writer_provenance_r182, mission_ai_speed_global_event_scope_r183, sgo
from mission_util.bvm_decompiler import BvmData
import mission_ac_engine
from mission_ac_tool import validate_ac, _report_diagnostic_severities

ARCHIVES=('Root.cpk','Chunk01.cpk','Chunk02.cpk','DX11.cpk')
EXPECTED=json.loads((ROOT/'reports/EXPECTED_MISSION_ORDER.json').read_text())
BEFORE_IDS={'M190','M192','M016','M015'}
ORIGINAL_MAP_FAMILIES=mission_nav_source_contract_r157.canonical_original_maps(
    ROOT.parent/'maps/upstream/edf41_maps.py')

def sha(data:bytes)->str:return hashlib.sha256(data).hexdigest()
def file_sha(p:Path)->str:return sha(p.read_bytes())

class ArchiveSet:
    def __init__(self,root:Path):
        self.entries={}
        self.handles=[]
        for name in ARCHIVES:
            path=root/name
            if not path.is_file(): continue
            arc=cpk.Cpk(str(path)); self.handles.append(arc)
            for d,n in arc.index:
                self.entries.setdefault(f'{d}/{n}'.upper(),(arc,d,n))
        if not self.handles: raise SystemExit(f'no EDF4.1 CPK archives found under {root}')
    def has(self,rel:str)->bool:return rel.upper() in self.entries
    def read(self,rel:str)->bytes:
        try: arc,d,n=self.entries[rel.upper()]
        except KeyError: raise KeyError(rel) from None
        e=arc.index[(d,n)]
        with open(arc.path,'rb') as h:
            h.seek(arc.base+int(e['FileOffset'])); data=h.read(int(e['FileSize']))
        return crilayla.decompress(data) if int(e['ExtractSize'])!=int(e['FileSize']) else data

def mission_ids_from_list(raw:bytes)->list[str]:
    rows=sgo.plain(sgo.read(raw)[1])['table']
    ids=[]
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row)<2: raise ValueError(f'bad MissionList row: {row!r}')
        ids.append(str(row[1]))
    return ids

def assert_order(kind:str,ids:list[str])->None:
    want=EXPECTED[kind]
    if ids!=want:
        missing=[x for x in want if x not in ids]; extra=[x for x in ids if x not in want]
        raise SystemExit(f'{kind} MissionList mismatch: got {len(ids)}, expected {len(want)}; missing={missing}, extra={extra}')

def decompile(bvm_path:Path,asm_path:Path)->None:
    b=BvmData(False); b.read(str(bvm_path)); asm_path.parent.mkdir(parents=True,exist_ok=True); b.output_file(asm_path)

def correct_player_ground(mid:str,data:bytes)->bytes:
    # M302 point 6 is below the SK_SANGAKU02 terrain (Y 134.75..135.5).
    # Never relocate a changed source or move another point sharing a height.
    if mid!='M302' or sha(data)!='1b0f8f269024d8cc21bfab64392bd959eaa4928d18914f477392c19f5010609f':
        return data
    scene=rmpa_legacy.decode6(data)[0]
    point=scene['points']['list'][0]['items'][0]['items'][0]
    if point['name']!='プレイヤー' or point['id']!=6 or point['pos'][1].hex()!='42fd8be3':
        raise ValueError('M302 start point drift')
    point['pos']=(point['pos'][0],bytes.fromhex('43080000'),*point['pos'][2:])  # Y 136
    return rmpa_legacy.encode6(scene)

def adapt_runtime_ac(data:bytes,mid:str)->bytes:
    if b'EVENT_LIGHT_ENV_UNDERGROUND' not in data:
        for line in data.splitlines():
            if line.startswith(b'    Map(') and any(x in line.lower() for x in (b'/nw_underground01.mac"',b'/ig_cave01.mac"',b'/ig_hornetcave01.mac"')):
                data=data.replace(line,line+b'\n    { EventLightTool lampEnv; lampEnv.EnvMode(EVENT_LIGHT_ENV_UNDERGROUND); }',1)
                break
    return data

def transpile(asm_path:Path,ac_path:Path,report_path:Path)->dict:
    ac_path.parent.mkdir(parents=True,exist_ok=True)
    mission_ac_engine.transpile(str(asm_path),str(ac_path),str(report_path))
    ac_path.write_bytes(adapt_runtime_ac(ac_path.read_bytes(),asm_path.parent.name))
    v=validate_ac(ac_path); v.pop('path',None); d=_report_diagnostic_severities(report_path)
    ok=not v['errors'] and not v['warnings'] and d['warning']==0 and d['error']==0
    return {'ok':ok,'validation':v,'engine_diagnostics':d,'ac_sha256':file_sha(ac_path)}

def build_one(kind:str,mid:str,title:str,description:str,read,has,out:Path,work:Path)->dict:
    prefix=f'MISSION/{mid}'
    before_bvm=prefix+'/BEFORE.BVM'; before_rmpa=prefix+'/BEFORE.RMPA'
    source_before_bvm=has(before_bvm); source_before_rmpa=has(before_rmpa)
    if source_before_bvm!=source_before_rmpa:
        raise SystemExit(f'{kind}/{mid}: partial BEFORE pair')
    row={'pack':kind,'id':mid,'title':title,'description':description,'before':False,'ok':False}
    raw_bvm=read(prefix+'/MISSION.BVM')
    converted=bvm41.to_edf5(raw_bvm,rewrite=bvm41.edf6_strings(edf41dlc.rewrite))
    raw_rmpa=read(prefix+'/MISSION.RMPA'); rmpa=rmpa_legacy.rmpa_from_legacy(raw_rmpa)
    # Fail before touching any generated mission outputs when source point
    # identities would be lost. All 147 missions use this common builder.
    friend_contract=friend_spawn_contract_r131.inspect(converted,raw_rmpa,rmpa)
    if friend_contract['status']!='PASS_POINT_CONVERSION_IDENTITY':
        raise SystemExit(f'{kind}/{mid}: converted RMPA changed original point identities')
    bvm_path=work/kind/mid/'MISSION.BVM'; bvm_path.parent.mkdir(parents=True,exist_ok=True); bvm_path.write_bytes(converted)
    asm_path=work/kind/mid/'MISSION.asm'; decompile(bvm_path,asm_path)
    target=out/kind/'missions'/mid; target.mkdir(parents=True,exist_ok=True)
    # Stage the transpiled script until its Map() choice is proved identical
    # to the original *raw* 4.1 BVM and source mission RMPA anchor census.
    # Source drift cannot overwrite a previously generated MISSION.AC.
    pending_ac=target/'MISSION.AC.r157_pending'
    try:
        tr=transpile(asm_path,pending_ac,work/kind/mid/'MISSION.transpile-report.txt')
        # The source-preservation checks below are necessary but not enough:
        # an AC with independent validator/transpiler warnings must never
        # replace the previously qualified script, even on a resumed build.
        if not tr['ok']:
            raise SystemExit(f'{kind}/{mid}: transpiled AC failed structural/diagnostic preflight')
        nav_contract=mission_nav_source_contract_r157.inspect(
            raw_bvm,converted,raw_rmpa,pending_ac.read_text(encoding='utf-8-sig'),
            friend_contract,canonical_map_names=ORIGINAL_MAP_FAMILIES)
        # Keep named AI routes/paths and movement speeds in the actual 138+9
        # source builder. A translated script may compile successfully while
        # silently losing a scripted NPC route or redirecting its literal name.
        movement_contract=mission_movement_parity_r163.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R171: a structurally valid script may still make an EDF4.1 ally
        # non-recruitable, redirect a friend spawn or drop a squad entirely.
        # Refuse to promote it unless source native 1010/1011/1012 flags and
        # named spawn arguments survive the actual EDF6 AC generation.
        friend_recruit_contract=mission_friend_recruit_parity_r171.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R178: keep the original enemy creation point, SGO model, activation
        # flag and every exact source float32 scale in the *actual* AC.  Fail
        # before replacing a previously qualified script on any drift.
        enemy_spawn_contract=mission_enemy_spawn_parity_r178.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R179: R163 checks route names but cannot catch SetAiRoute/Path on
        # the wrong actor with the same literal.  Qualify the direct BVM
        # global/local handle + exact route string pair in the actual AC.
        actor_route_contract=mission_route_actor_binding_parity_r179.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R180: retain the original speed *value* and actor, not just 3100
        # native count.  Dynamic speed expressions stay explicitly unknown.
        ai_speed_contract=mission_ai_speed_float_parity_r180.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R181: check the 3100 dynamic speed's BVM variable/arithmetic AST,
        # operand ordering and actor before accepting the generated AC.
        # This does not imply numerical runtime-variable equivalence.
        dynamic_ai_speed_contract=mission_ai_speed_expression_parity_r181.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R182: source speed scalar assignments (including indirect float32
        # pointer stores) must survive in the original AC function with the
        # same float32 bits; record BVM CFG local reaching-definition proof.
        ai_speed_writer_contract=mission_ai_speed_writer_provenance_r182.verify(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R183: global speed value source/write/usage event placement can be
        # corrupted while retaining all native speed ASTs and writer literals.
        # Check the actual source Func_N -> emitted AC handler location.
        global_speed_event_contract=mission_ai_speed_global_event_scope_r183.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R240: R171 intentionally checks only point and recruit flag. Preserve
        # *all seven* original 1011 arguments (radius, both models, count, HP
        # scale expression and flag) before promoting any of the 147 ACs.
        friend_squad_arguments_contract=mission_friend_squad_arguments_parity_r240.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        # R241: complete the same native argument fidelity for 1010 direct
        # friends/vehicles and 1012 groups, without assuming an EDF6 spawn.
        friend_individual_group_arguments_contract=mission_friend_individual_group_arguments_parity_r241.inspect(
            converted,asm_path.read_text(encoding='utf-8'),
            pending_ac.read_text(encoding='utf-8-sig'))
        if mid in route_anchors.SPREAD:   # after the contracts: they compare with EDF 4.1's own numbers
            pending_ac.write_bytes(route_anchors.spread_groups(mid,pending_ac.read_bytes().decode('utf-8')).encode('utf-8'))
            tr['ac_sha256']=file_sha(pending_ac)
        pending_ac.replace(target/'MISSION.AC')
    finally:
        pending_ac.unlink(missing_ok=True)
    rmpa=correct_player_ground(mid,rmpa)
    rmpa=route_anchors.correct_route_anchors(mid,rmpa)
    rmpa=route_anchors.correct_spawn_points(mid,rmpa)
    (target/'MISSION.RMPA').write_bytes(rmpa)
    # Every campaign/DLC mission, including the nine original online-only
    # missions that reuse build_one, receives the same preflight. This proves
    # preservation of named spawn point *identity*, not live ground contact.
    row['friend_spawn_contract']=friend_contract
    row['mission_nav_source_contract']=nav_contract
    row['movement_script_parity_contract']=movement_contract
    row['friend_recruit_parity_contract']=friend_recruit_contract
    row['friend_squad_arguments_parity_contract']=friend_squad_arguments_contract
    row['friend_individual_group_arguments_parity_contract']=friend_individual_group_arguments_contract
    row['enemy_spawn_parity_contract']=enemy_spawn_contract
    row['actor_route_binding_parity_contract']=actor_route_contract
    row['ai_speed_float_parity_contract']=ai_speed_contract
    row['dynamic_ai_speed_expression_parity_contract']=dynamic_ai_speed_contract
    row['ai_speed_writer_provenance_contract']=ai_speed_writer_contract
    row['global_ai_speed_event_scope_contract']=global_speed_event_contract
    row.update(tr); row.update({'raw_bvm_sha256':sha(raw_bvm),'raw_rmpa_sha256':sha(raw_rmpa),
                                'converted_bvm_sha256':sha(converted),'rmpa_sha256':sha(rmpa)})
    if source_before_bvm:
        cb=bvm41.to_edf5(read(before_bvm),rewrite=bvm41.edf6_strings(edf41dlc.rewrite))
        cr=rmpa_legacy.rmpa_from_legacy(read(before_rmpa))
        (target/'BEFORE.BVM').write_bytes(cb); (target/'BEFORE.RMPA').write_bytes(cr)
        row['before']=True; row['before_bvm_sha256']=sha(cb); row['before_rmpa_sha256']=sha(cr)
    else:
        # A resumable 138/9 source rebuild reuses this generated mission
        # directory. If an original optional pre-mission scene is now absent,
        # retain neither stale generated file: the final bundle assembler
        # copies existing BEFORE files, and its 147-mission validator would
        # otherwise reject the entire build (or a partial consumer could
        # accidentally consume the old scene).
        for filename in ('BEFORE.BVM', 'BEFORE.RMPA'):
            (target/filename).unlink(missing_ok=True)
    row['ok']=bool(row['ok'])
    return row

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument('--edf41',required=True,type=Path); ap.add_argument('--out',required=True,type=Path); ap.add_argument('--work',type=Path)
    a=ap.parse_args(); out=a.out.resolve(); work=(a.work or out/'_mission_work').resolve(); out.mkdir(parents=True,exist_ok=True); work.mkdir(parents=True,exist_ok=True)
    story=ArchiveSet(a.edf41)
    campaign=mission_ids_from_list(story.read('MISSION/MISSIONLIST.SGO')); assert_order('campaign',campaign)
    campaign_text=sgo.plain(sgo.read(story.read('MISSION/MISSIONTEXT.SGO'))[1])['table']
    packs=edf41dlc.find(str(a.edf41))
    if set(packs)!={'mp01','mp02'}: raise SystemExit(f'expected EDF4.1 DLC mp01+mp02, found {sorted(packs)}')
    dlc1=mission_ids_from_list(packs['mp01'].read('MISSION/MISSIONLIST.SGO')); assert_order('dlc1',dlc1)
    dlc2=mission_ids_from_list(packs['mp02'].read('MISSION/MISSIONLIST.SGO')); assert_order('dlc2',dlc2)
    dlc1_text=sgo.plain(sgo.read(packs['mp01'].read('MISSION/MISSIONTEXT.SGO'))[1])['table']
    dlc2_text=sgo.plain(sgo.read(packs['mp02'].read('MISSION/MISSIONTEXT.SGO'))[1])['table']
    rows=[]
    for kind,ids,reader,texts in [('campaign',campaign,story,campaign_text),('dlc1',dlc1,packs['mp01'],dlc1_text),('dlc2',dlc2,packs['mp02'],dlc2_text)]:
        if len(texts)!=len(ids): raise SystemExit(f'{kind}: MissionText count {len(texts)} != MissionList count {len(ids)}')
        if isinstance(reader,ArchiveSet):
            read,has=reader.read,reader.has
        else:
            read=reader.read; has=lambda rel,r=reader: rel.upper() in r.files
        for i,(mid,text) in enumerate(zip(ids,texts),1):
            title=str(text[2]).strip() if len(text)>2 else mid
            desc=str(text[3]) if len(text)>3 else ''
            print(f'[{kind} {i}/{len(ids)}] {mid}',flush=True)
            rows.append(build_one(kind,mid,title,desc,read,has,out,work))
    before=sorted(r['id'] for r in rows if r['before'])
    errors=sum(r['engine_diagnostics']['error'] for r in rows); warnings=sum(r['engine_diagnostics']['warning'] for r in rows)
    summary={'schema':'EDF41_RAW_MISSIONS_R7_REPORT','counts':{'campaign':len(campaign),'dlc1':len(dlc1),'dlc2':len(dlc2),'total':len(rows)},
             'offline_pass':sum(r['ok'] for r in rows),'failed':sum(not r['ok'] for r in rows),'warnings':warnings,'errors':errors,'before_ids':before,
             'before_exact_expected':before==sorted(BEFORE_IDS),'runtime_status':'NOT_TESTED'}
    report={'summary':summary,'rows':rows}; (out/'MISSION_SOURCE_REPORT.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))
    return 0 if summary['offline_pass']==138 and not warnings and not errors and summary['before_exact_expected'] else 2
if __name__=='__main__': raise SystemExit(main())
