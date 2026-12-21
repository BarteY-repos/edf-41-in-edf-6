#!/usr/bin/env python3
"""Build only EDF4.1 resources required by the 138-mission MissionBundle.

No converted game payload is shipped with this source checkpoint. Inputs are the
user's EDF4.1 + EDF6 installations. Output preserves the exact audited All Forces mission-object closure as a frozen
base. Evidence-backed functionality may extend it only through explicitly validated,
source-reachable deltas; unrelated vehicles/outfits/player weapons remain fail-closed.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'pylib')); sys.path.insert(0,str(HERE/'tools'))
import make_edf41_objects as gen
import rabpool
import object_generation_cache
import object_reference_reconciliation as refcheck
from object_fidelity_vehicle_gates_r256 import check_fidelity_vehicles

REF=HERE/'reference'/'ALL_FORCES_OBJECTS_REFERENCE.json'
CLOSURE=HERE/'reference'/'MISSION_OBJECT_CLOSURE.json'

BASE_LOGICAL_FILE_COUNT=333
SHIELD_ROOTS={
    'OBJECT/HECTOR401CS.SGO',
    'OBJECT/HECTOR401LS.SGO',
    'OBJECT/HECTOR401SC.SGO',
    'OBJECT/HECTOR401SG.SGO',
    'OBJECT/HECTOR401SS.SGO',
}
SHIELD_PROXY='OBJECT/HECTOR401_SHIELD_PROXY.SGO'
SHIELD_SOURCE_RAGDOLL='OBJECT/RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT'
FRIEND_APPEAL_PREFIX='OBJECT/EDF41/ARMYSOLDIER/APPEAL/'
FRIEND_TALK_PREFIX='SOUND/EDF41/'

def norm(s:str)->str:return s.replace('\\','/').upper()

def is_friend_appeal_or_talk(key:str)->bool:
    k=norm(key)
    return ((k.startswith(FRIEND_APPEAL_PREFIX) and k.endswith('.CANM'))
            or (k.startswith(FRIEND_TALK_PREFIX) and k.endswith('_TALK.SGO')))

def reachable_generated(files:dict[str,bytes],root:str,games=None,ignored:list[str]|None=None)->set[str]:
    """Logical generated-file closure reachable through app:/ references from one SGO."""
    by_norm={norm(k):k for k in files}
    keep:set[str]=set();todo=[norm(root)]
    while todo:
        key=todo.pop()
        if key in keep:
            continue
        real=by_norm.get(key)
        if real is None:
            # EDF4.1 SGOs also reference optional *_LIGHT.MRAB names that
            # neither game's archives contain. The original object builder
            # deliberately omits these rather than inventing a model file.
            if (games is not None and key.endswith('_LIGHT.MRAB')
                    and not games.has4(key) and key not in games.have6):
                if ignored is not None:
                    ignored.append(key)
                continue
            # A real EDF6-owned dependency need not be copied into the mod.
            if games is not None and key in games.have6:
                continue
            raise RuntimeError(f'{root}: generated dependency missing: {key}')
        keep.add(key)
        if key.endswith('.SGO'):
            try:
                members=gen.sgo.load(data=files[real])
            except Exception as e:
                raise RuntimeError(f'{real}: cannot inspect generated SGO dependency graph: {e}') from e
            for value in gen.strings(members):
                if not isinstance(value,str) or not value.lower().startswith('app:/'):
                    continue
                dep=norm(gen.rel_of(value))
                # Shield proxy is an object-side physics child only. It may not
                # become a route for player weapons, maps, audio or unrelated payloads.
                if not dep.startswith('OBJECT/'):
                    raise RuntimeError(f'{real}: shield proxy dependency escapes OBJECT/: {dep}')
                todo.append(dep)
    return keep

def validate_shield_proxy_delta(closure:dict,data:dict,files:dict[str,bytes],expected_objs:dict[str,dict],actual_objs:dict[str,dict],games=None)->dict:
    """Validate the only authorized extension of the frozen 114/333 mission-object closure."""
    expected_files={norm(x):x for x in closure['files']}
    actual_files={norm(x):x for x in data.get('files',{})}
    if len(expected_files)!=BASE_LOGICAL_FILE_COUNT:
        raise RuntimeError(f'base mission-object closure count drift: {len(expected_files)} != {BASE_LOGICAL_FILE_COUNT}')
    missing=sorted(set(expected_files)-set(actual_files))
    if missing:
        raise RuntimeError(f'base mission-object files missing after Shield Hector delta: {missing[:8]}')
    if norm(SHIELD_PROXY) not in actual_files:
        raise RuntimeError(f'{SHIELD_PROXY}: authorized Shield Hector proxy was not generated')

    ignored_refs=[]
    proxy_closure=reachable_generated(files,SHIELD_PROXY,games,ignored_refs)
    friend_assets={k for k in actual_files if is_friend_appeal_or_talk(k)}
    if not friend_assets:
        raise RuntimeError('expected friend appeal/talk files (OBJECT/EDF41/ARMYSOLDIER/APPEAL/*.CANM, SOUND/EDF41/*_TALK.SGO) were not generated')
    added=proxy_closure-set(expected_files)
    extra=set(actual_files)-set(expected_files)-friend_assets
    if extra!=added:
        raise RuntimeError(f'unauthorized mission-object closure extension: expected proxy delta={sorted(added)} extra={sorted(extra)}')
    if norm(SHIELD_PROXY) not in added:
        raise RuntimeError('Shield Hector proxy unexpectedly aliases a historical closure file')
    if any(not x.startswith('OBJECT/') for x in added):
        raise RuntimeError(f'Shield Hector proxy delta escaped OBJECT/: {sorted(added)}')

    proxy=gen.sgo.load(data=files[actual_files[norm(SHIELD_PROXY)]])
    if str(proxy.get('xgs_scene_object_class'))!=gen.HECTOR_SHIELD_PROXY_CLASS:
        raise RuntimeError(f'{SHIELD_PROXY}: class drift {proxy.get("xgs_scene_object_class")!r}')
    refs={norm(gen.rel_of(x)) for x in gen.strings(proxy) if isinstance(x,str) and x.lower().startswith('app:/')}
    if norm(SHIELD_SOURCE_RAGDOLL) not in refs:
        raise RuntimeError(f'{SHIELD_PROXY}: source shield ragdoll is not directly retained')

    shield_keys={norm(x) for x in SHIELD_ROOTS}
    if not shield_keys<=set(expected_objs):
        raise RuntimeError(f'frozen closure lacks expected Shield Hector roots: {sorted(shield_keys-set(expected_objs))}')
    for key,exp in expected_objs.items():
        got=actual_objs[key]
        efiles={norm(x) for x in exp.get('files',[])}
        gfiles={norm(x) for x in got.get('files',[])}
        if key in shield_keys:
            if gfiles-friend_assets!=efiles|added:
                raise RuntimeError(f'{key}: Shield Hector dependency delta drift; expected only source proxy closure')
            root=gen.sgo.load(data=files[actual_files[key]])
            h=root.get('edf41_hector')
            if not isinstance(h,dict):
                raise RuntimeError(f'{key}: missing edf41_hector runtime metadata')
            arms=h.get('shield_arms')
            if not isinstance(arms,list) or len(arms)!=2 or sum(float(x) for x in arms)<1.0:
                raise RuntimeError(f'{key}: invalid shield_arms metadata {arms!r}')
            proxy_ref=h.get('shield_proxy')
            if not isinstance(proxy_ref,str) or norm(gen.rel_of(proxy_ref))!=norm(SHIELD_PROXY):
                raise RuntimeError(f'{key}: shield_proxy metadata drift {proxy_ref!r}')
        elif gfiles-friend_assets!=efiles:
            raise RuntimeError(f'{key}: dependency-file closure drift')

    return {
        'status':'PASS',
        'policy':'FROZEN_114_333_BASE_PLUS_SHIELD_PROXY_AND_FRIEND_APPEAL_TALK',
        'root_count':len(shield_keys),
        'base_logical_file_count':len(expected_files),
        'proxy_closure_file_count':len(proxy_closure),
        'added_logical_file_count':len(added),
        'added_files':[actual_files[x] for x in sorted(added)],
        'expected_friend_file_count':len(friend_assets),
        'expected_friend_files':[actual_files[x] for x in sorted(friend_assets)],
        'proxy_closure_files':[actual_files[x] for x in sorted(proxy_closure)],
        'absent_optional_light_references':sorted(set(ignored_refs)),
    }

def main()->int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--edf41',required=True,help='EDF4.1 game root')
    ap.add_argument('--edf6',required=True,help='EDF6 game root')
    ap.add_argument('--out',type=Path,required=True,help='output root containing objects/ + objects.json')
    ap.add_argument('--cache-dir',type=Path,help='persistent generated-object checkpoint for resume')
    a=ap.parse_args()
    closure=json.loads(CLOSURE.read_text(encoding='utf-8'))
    ref=json.loads(REF.read_text(encoding='utf-8'))
    roots=tuple(closure['source_roots'])
    cached = None
    cache_sig = None
    if a.cache_dir:
        cache_sig=object_generation_cache.signature(a.edf41,a.edf6,HERE)
        print('[objects] Checking generated-object checkpoint...',flush=True)
        cached=object_generation_cache.load(a.cache_dir,cache_sig)
    if cached is not None:
        data,files=cached
        print(f'[objects] RESUME: restored {len(files)} generated source assets; skipping expensive conversion.',flush=True)
    else:
        print('[objects] Reading game archives and converting source objects (this step may take several minutes).',flush=True)
        start=time.monotonic()
        data,files=gen.build(a.edf41,a.edf6,roots)
        print(f'[objects] Converted source objects in {time.monotonic()-start:.1f}s.',flush=True)
        if a.cache_dir:
            print('[objects] Saving raw generated resources BEFORE validation, so a validation failure can resume.',flush=True)
            object_generation_cache.save(a.cache_dir,cache_sig,data,files)
    print('[objects] Verifying source-object dependency closure...',flush=True)
    expected_objs={norm(x['object']):x for x in closure['objects']}
    actual_rows=data.get('objects',[])+data.get('stock_completions',[])
    actual_objs={norm(x['object']):x for x in actual_rows}
    if set(actual_objs)!=set(expected_objs):
        missing=sorted(set(expected_objs)-set(actual_objs)); extra=sorted(set(actual_objs)-set(expected_objs))
        raise RuntimeError(f'object closure drift: missing={missing} extra={extra}')
    if data.get('skipped'):
        raise RuntimeError(f"mission object build skipped {len(data['skipped'])} roots: {data['skipped']}")
    for key, exp in expected_objs.items():
        got=actual_objs[key]
        if str(got.get('class'))!=str(exp.get('class')):
            raise RuntimeError(f'{key}: class drift {got.get("class")!r} != {exp.get("class")!r}')
    expected_files={norm(x):x for x in closure['files']}
    actual_files={norm(x):x for x in data.get('files',{})}
    # Re-read only the CPK directory indexes; no model payload is generated
    # here. Verify missing optional references against actual game ownership.
    shield_delta=validate_shield_proxy_delta(closure,data,files,expected_objs,actual_objs,
                                             gen.Games(a.edf41,a.edf6))
    weapon=[p for p in actual_files if p.startswith('WEAPON/')]
    fidelity_weapons={norm(x) for x in (
        'WEAPON/EDF41_VEHICLE/V_402ROCKET_ROCKETCANNON_AI.SGO',
        'WEAPON/EDF41_VEHICLE/V_403TANK_CANNON01.SGO',
        'WEAPON/EDF41_VEHICLE/V_403TANK_MACHINEGUN.SGO',
        'WEAPON/EDF41_VEHICLE/V_404BIGTANK_AI_MAINCANNON.SGO',
        'WEAPON/EDF41_VEHICLE/V_404BIGTANK_MAINCANNON.SGO',
    )}
    escaped=[p for p in weapon if not p.startswith('WEAPON/EDF41_NPC/') and p not in fidelity_weapons]
    if escaped:
        raise RuntimeError(f'player/non-approved WEAPON resource escaped mission-only scope: {escaped[:4]}')
    # Byte/hash reproducibility against the exact inherited registry. HF4 fidelity files are new by design and are
    # semantic-gated below rather than compared to an R10 HF3 hash that cannot exist.
    reference_audit=refcheck.reconcile(
        data,files,ref,closure,sgo_loader=lambda payload:gen.sgo.load(data=payload),
        exempt_added=set(shield_delta['added_files'])|set(shield_delta['expected_friend_files']))
    exact_delta=json.loads((HERE/'tools/OBJECT_REFERENCE_EXACT_DELTAS_R68.json').read_text(encoding='utf-8'))
    reference_audit['exact_delta_gate']=refcheck.exact_delta_gate(
        reference_audit,files,lambda payload:gen.sgo.load(data=payload),exact_delta)
    reference_audit['legacy_hash_status']=reference_audit['status']
    if reference_audit['exact_delta_gate']['status']=='PASS':
        reference_audit['status']='PASS_EXACT_SOURCE_DELTA_SEMANTICALLY_GATED'
        reference_audit['policy']='EXACT_SHA256_NARROW_SOURCE_DELTA_PLUS_SEMANTIC_GATES'
    if a.cache_dir:
        diagnostic=a.cache_dir.parent/'OBJECT_REFERENCE_RECONCILIATION.json'
    else:
        diagnostic=a.out.parent/'OBJECT_REFERENCE_RECONCILIATION.json'
    refcheck.save_report(diagnostic,reference_audit)
    print(f'[objects/audit] Wrote complete hash reconciliation: {diagnostic}',flush=True)
    if reference_audit['exact_delta_gate']['status']!='PASS':
        refcheck.print_summary(reference_audit)
        issues=reference_audit['exact_delta_gate']['issues']
        raise RuntimeError(f"object reference exact-delta semantic validation failed; "
                           f"{len(issues)} issues; first={issues[0] if issues else 'unknown'}; "
                           f"report={diagnostic}; "
                           'checkpoint preserved; no EDF6 launch authorized')
    if reference_audit['drift_count']:
        print(f"[objects/audit] Accepted {reference_audit['drift_count']} exactly pinned "
              'source-change hashes with semantic gates; all unrelated inherited hashes match.',flush=True)
    # Shared exact semantic gates also apply to the two-mission R256 subset.
    # Reuse them here; the full R6 pass still requires 402/403/404 all present.
    check_fidelity_vehicles(
        set(actual_files),
        lambda rel: gen.sgo.load(data=files[actual_files[norm(rel)]]),
        require_full=True,
    )
    # Write the same compact archive representation as upstream main().
    shutil.rmtree(a.out,ignore_errors=True); (a.out/'objects').mkdir(parents=True)
    sources={r:s for c in data.get('stock_completions',[]) for r,s in c.get('members_from',{}).items()}
    print('[objects] Dependency checks passed; packing object archives...',flush=True)
    packed=rabpool.pack(files,sources)
    written=[]
    for rel,b in packed.items():
        rel=rel.replace('\\','/')
        p=a.out/'objects'/Path(*rel.split('/')); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b)
        written.append({'path':rel,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()})
    written.sort(key=lambda x:x['path'])
    (a.out/'objects.json').write_text(json.dumps(data,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
    summary={
        'schema':'EDF41_MISSION_OBJECT_BUILD_R7_V1','status':'PASS','object_count':len(actual_objs),
        'base_logical_file_count':len(expected_files),'logical_file_count':len(actual_files),'packed_file_count':len(packed),'npc_weapon_dependency_count':sum(1 for p in weapon if p.startswith('WEAPON/EDF41_NPC/')),
        'fidelity_vehicle_weapon_dependency_count':sum(1 for p in weapon if p in fidelity_weapons),
        'player_weapon_dependency_count':0,
        'shield_hector_proxy_delta':shield_delta,
        'object_reference_reconciliation':{
            'status':reference_audit['status'],
            'legacy_reference_drift_count':reference_audit['drift_count'],
            'exact_delta_gate':reference_audit['exact_delta_gate'],
            'manifest_sha256':hashlib.sha256((HERE/'tools/OBJECT_REFERENCE_EXACT_DELTAS_R68.json').read_bytes()).hexdigest(),
        },
        'objects_json_sha256':hashlib.sha256((a.out/'objects.json').read_bytes()).hexdigest(),
        'written':written,
        'scope':'138-mission object closure only'
    }
    (a.out/'OBJECT_BUILD_SUMMARY.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2)); return 0
if __name__=='__main__': raise SystemExit(main())
