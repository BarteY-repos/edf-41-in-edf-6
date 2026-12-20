#!/usr/bin/env python3
from __future__ import annotations
import copy, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
MOD=ROOT/'components/objects/tools/run_mission_object_build.py'
spec=importlib.util.spec_from_file_location('omb',MOD)
omb=importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(omb)
gen=omb.gen
closure=json.loads((ROOT/'components/objects/reference/MISSION_OBJECT_CLOSURE.json').read_text(encoding='utf-8'))

def make_case():
    expected={omb.norm(x['object']):copy.deepcopy(x) for x in closure['objects']}
    actual=copy.deepcopy(expected)
    proxy=omb.SHIELD_PROXY
    rag=omb.SHIELD_SOURCE_RAGDOLL
    version=1
    proxy_bytes=gen.sgo.write_depth_first(version,{
        'xgs_scene_object_class':gen.HECTOR_SHIELD_PROXY_CLASS,
        'ragdoll':'app:/Object/'+Path(rag).name,
    })
    files={proxy:proxy_bytes,rag:b'legacy-shkt-fixture'}
    for key in {omb.norm(x) for x in omb.SHIELD_ROOTS}:
        real=expected[key]['object']
        root_bytes=gen.dsgo.compact(gen.dsgo.Document(gen.dsgo_value({
            'xgs_scene_object_class':expected[key]['class'],
            'edf41_hector':{'shield_arms':[1.0,0.0], 'shield_proxy':'app:/Object/'+Path(proxy).name},
        }),[]))
        files[real]=root_bytes
        actual[key]['files']=list(expected[key]['files'])+[proxy,rag]
    hashes={x:'0'*64 for x in closure['files']}
    hashes[proxy]='1'*64; hashes[rag]='2'*64
    data={'files':hashes}
    return expected,actual,data,files

def run(label,mutate=None,want=True):
    e,a,d,f=make_case()
    if mutate: mutate(e,a,d,f)
    try:
        out=omb.validate_shield_proxy_delta(closure,d,f,e,a)
        ok=out['status']=='PASS' and out['added_logical_file_count']==2 and out['root_count']==5
    except Exception as exc:
        ok=False; out=str(exc)
    passed=ok if want else not ok
    print(('PASS' if passed else 'FAIL'),label,'-',out if not isinstance(out,dict) else out['policy'])
    return passed

checks=[]
checks.append(run('positive_exact_authorized_proxy_delta'))
checks.append(run('reject_unrelated_extra_file',lambda e,a,d,f:d['files'].__setitem__('OBJECT/UNRELATED.SGO','3'*64),False))
def weapon_escape(e,a,d,f):
    proxy=f[omb.SHIELD_PROXY]
    v,m=gen.sgo.read(proxy);m['bad']='app:/Weapon/BAD.SGO';f[omb.SHIELD_PROXY]=gen.sgo.write_depth_first(v,m);f['WEAPON/BAD.SGO']=b'x';d['files']['WEAPON/BAD.SGO']='3'*64
    for key in {omb.norm(x) for x in omb.SHIELD_ROOTS}: a[key]['files'].append('WEAPON/BAD.SGO')
checks.append(run('reject_proxy_weapon_escape',weapon_escape,False))
def nonshield_drift(e,a,d,f):
    key=next(k for k in e if k not in {omb.norm(x) for x in omb.SHIELD_ROOTS})
    a[key]['files']=list(a[key]['files'])+[omb.SHIELD_PROXY,omb.SHIELD_SOURCE_RAGDOLL]
checks.append(run('reject_nonshield_dependency_drift',nonshield_drift,False))
def missing_marker(e,a,d,f):
    key=omb.norm('OBJECT/HECTOR401CS.SGO');real=e[key]['object'];f[real]=gen.dsgo.compact(gen.dsgo.Document(gen.dsgo_value({'xgs_scene_object_class':e[key]['class']}),[]))
checks.append(run('reject_missing_root_marker',missing_marker,False))
def missing_ragdoll(e,a,d,f):
    v,m=gen.sgo.read(f[omb.SHIELD_PROXY]);m.pop('ragdoll');f[omb.SHIELD_PROXY]=gen.sgo.write_depth_first(v,m)
    # the stale ragdoll is now an unrelated extra and should also fail
checks.append(run('reject_proxy_without_source_ragdoll',missing_ragdoll,False))
print(f'{sum(checks)}/{len(checks)} PASS')
raise SystemExit(0 if all(checks) else 1)
