#!/usr/bin/env python3
"""Fail-closed source-weather and native EDF6 donor-weather structural checks.

Native EDF6 weather profiles are opaque DSGO type-2 blobs, not named DSGO
containers. Historical EDF4.1-derived source weather uses named members.
These are distinct validation contracts; never use the source-weather gate to
judge a byte-for-byte stock EDF6 donor.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'pylib'))
import bigmap, dsgo, mdb
REQ=('_lights','_ambient','_sky','_envMap','_tone','_sun','_lowBloom','_highBloom',
     '_fog','_brightnessFog','_farClipZ','_shadowOffset','_wind')

def weather_members(value:dsgo.Value)->set[str]:
    """Collect semantic member names, not raw bytes (DSGO names are UTF-16LE)."""
    members=set()
    def walk(node:dsgo.Value)->None:
        if isinstance(node,dsgo.Node):
            members.update(node.names.values())
            for child in node.items:walk(child)
    walk(value)
    return members

def check_stock_profile(document:dsgo.Document,source:bytes,weather:str)->list[str]:
    """Check actual native EDF6 weather structure observed in 35/35 donor pairs.

    The profile payload is opaque to the generic DSGO reader. We validate its
    root type/name/size and embedded UTF-16 identifiers, not invent a decoded
    graph or claim semantic validation of the opaque nested payload.
    """
    errors=[]
    root=document.root
    try:
        scene_type=root.get('_sceneType')
        if not isinstance(scene_type,float):errors.append('_sceneType is not numeric')
    except KeyError:
        errors.append('missing native _sceneType member')
    key=weather.casefold()
    try:
        profile=root.get(key)
        if not isinstance(profile,dsgo.Blob) or profile.kind!=2:
            errors.append(f'native weather profile {key} is not a type-2 blob')
        elif not profile.data:
            errors.append(f'native weather profile {key} is empty')
    except KeyError:
        errors.append(f'missing native weather profile {key}')
    missing=[name for name in REQ if name.encode('utf-16le') not in source]
    if missing:
        errors.append('missing embedded UTF-16 weather identifiers: '+','.join(missing))
    return errors

def check_bytes(mae_bytes:bytes,rab_bytes:bytes,mae_label='<mae>',rab_label='<rab>',*,native_weather:str|None=None,source_weather_profile:str|None=None):
    if native_weather is not None and source_weather_profile is not None:
        raise ValueError('choose native donor or explicit source weather profile')
    errs=[]
    try:
        arc=bigmap.Marc.parse(mae_bytes); files=[(n.lower(),d) for n,d in arc.files]
        ds=[d for n,d in files if n=='weathers.dsgo']
        rm=[(n,d) for n,d in files if n.endswith('.rmpa')]
        if len(ds)!=1: errs.append(f'weathers.dsgo count={len(ds)}')
        if len(rm)!=1: errs.append(f'weather RMPA count={len(rm)}')
        if ds:
            try:
                document=dsgo.parse(ds[0])
                if native_weather is not None or source_weather_profile is not None:
                    errs.extend(check_stock_profile(document,ds[0],native_weather or source_weather_profile))
                else:
                    members=weather_members(document.root)
                    missing=[name for name in REQ if name not in members]
                    if missing: errs.append('missing required weather nodes: '+','.join(missing))
            except Exception as e:
                errs.append(f'weathers.dsgo: {type(e).__name__}: {e}')
        if rm and not rm[0][1]: errs.append('empty weather RMPA')
    except Exception as e: errs.append(f'MAE: {type(e).__name__}: {e}')
    try:
        rr=mdb.rab_read(rab_bytes)
        if not rr.files: errs.append('weather RAB has no members')
    except Exception as e: errs.append(f'RAB: {type(e).__name__}: {e}')
    return {'mae':mae_label,'rab':rab_label,'mode':'native_edf6_donor' if native_weather is not None else 'source_weather','pass':not errs,'errors':errs}

def check(mae:Path,rab:Path,native_weather:str|None=None):
    return check_bytes(mae.read_bytes(),rab.read_bytes(),str(mae),str(rab),native_weather=native_weather)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('mae',type=Path);ap.add_argument('rab',type=Path);ap.add_argument('--json-out',type=Path);ap.add_argument('--native-weather')
    a=ap.parse_args();r=check(a.mae,a.rab,a.native_weather);print(json.dumps(r,indent=2,ensure_ascii=False))
    if a.json_out:a.json_out.write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding='utf-8')
    raise SystemExit(0 if r['pass'] else 1)
if __name__=='__main__':main()
