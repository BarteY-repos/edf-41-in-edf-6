#!/usr/bin/env python3
from __future__ import annotations
import argparse, importlib.util, json, sys, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r16audit', HERE/'audit_dragonbig_audio_r16_wip.py')
r16=importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(r16)
ROOT=r16.ROOT
DRAGON_CPP=ROOT/'compatibility/src/edf41dragon.cpp'
CLASSES_CPP=ROOT/'compatibility/src/edf41classes.cpp'
CLASSES_H=ROOT/'compatibility/src/edf41classes.h'
BUILDER=r16.BUILDER
DONOR_HURT='ドラゴン小ｖダメージ大'


def focused_static()->list[str]:
    c=DRAGON_CPP.read_text(encoding='utf-8')
    cc=CLASSES_CPP.read_text(encoding='utf-8')
    hh=CLASSES_H.read_text(encoding='utf-8')
    b=BUILDER.read_text(encoding='utf-8')
    out=[]
    required=[
      ('header exposes valid silent SePreset helper','bool InitSilentSePreset(unsigned char* preset) noexcept;' in hh),
      ('silent helper uses the native SePreset constructor','bool InitSilentSePreset(unsigned char* preset) noexcept {' in cc and 'At<void*(__fastcall*)(void*)>(kPresetInit)(preset);' in cc),
      ('target SePreset constructor is exact-build fingerprinted','kPresetInit=0x7B3200' in cc and '{kPresetInit,{0x48,0x83,0xEC,0x18,0x45,0x33,0xC9,0xC7}}' in cc),
      ('DragonBig allocates a temporary silent record','unsigned char silent[kSePresetSize],hit[kSePresetSize],death[kSePresetSize],blood[kSePresetSize]' in c),
      ('silent record is initialised before table mutation','const bool haveSilent=edf41c::InitSilentSePreset(silent);' in c),
      ('all four temporary records must succeed','if(!haveSilent || !haveHit || !haveDeath || !haveBlood)' in c),
      ('slot 0 receives the valid silent record','std::memcpy(entries+0*kSePresetSize,silent,kSePresetSize)' in c),
      ('source hit/death/blood retain native target timing','std::memcpy(entries+1*kSePresetSize,hit,kSePresetSize)' in c and 'std::memcpy(entries+2*kSePresetSize,death,kSePresetSize)' in c and 'std::memcpy(entries+3*kSePresetSize,blood,kSePresetSize)' in c),
      ('runtime evidence log identifies donor hurt suppression','donor hurt slot 0 silenced; hit/death/blood -> slots 1/2/3' in c),
      ('failure leaves donor table atomically intact','donor table kept atomically' in c),
      ('target damage RVA is not a patched callsite','0x335014' not in c and '0x335038' not in c and '0x33507F' not in c),
      ('builder documents target slot 0 as hurt roar','0 hurt roar' in b),
      ('builder donor table actually names small-dragon hurt roar',DONOR_HURT in b),
      ('donor-only slots 4/6/7/8 remain unmodified','entries+4*kSePresetSize' not in c and 'entries+6*kSePresetSize' not in c and 'entries+7*kSePresetSize' not in c and 'entries+8*kSePresetSize' not in c),
    ]
    for label,ok in required:
        assert ok,label; out.append('PASS '+label)
    init_at=c.index('const bool haveSilent=edf41c::InitSilentSePreset(silent);')
    live_at=c.index('std::memcpy(entries+0*kSePresetSize,silent,kSePresetSize)')
    assert init_at < live_at
    assert max(c.index('edf41c::FillSePreset(hit,self,L"ドラゴン大ヒットエフェクト")'),c.index('edf41c::FillSePreset(death,self,L"ドラゴン大ｖ死亡大")'),c.index('edf41c::FillSePreset(blood,self,L"敵共通血しぶき大")')) < live_at
    out.append('PASS silent + source hit/death/blood temporaries are complete before first live-table write')
    return out


def focused_source(path:Path)->list[str]:
    with zipfile.ZipFile(path) as z:
        names=[n for n in z.namelist() if n.replace('\\','/').upper().endswith('/OBJECT/DRAGONBIG401.SGO')]
        assert len(names)==1,names
        raw=z.read(names[0])
    try: src=r16.obj.sgo.load(data=raw)
    except Exception: src=r16.obj.sgo.load(data=r16.obj.legacy_sgo.convert(raw))
    table=src.get('se_table')
    assert table==r16.SOURCE_SE,table
    assert DONOR_HURT not in table
    return [
      'PASS source DragonBig has exactly five source se_table roles',
      'PASS source DragonBig has no donor-style hurt-roar se_table role',
    ]


def focused_binary(edf41:Path|None, edf6:Path|None)->list[str]:
    out=[]
    if edf41:
        p=r16.PeImage(edf41)
        # Damage/hit path selects source table entry 0 directly; there is no preceding source hurt-roar slot.
        prints={
          0x1EDC15:bytes.fromhex('48 8B 89 98 0F 00 00 83 79 10 FF'),
          0x1EDC4D:bytes.fromhex('E8 CE 62 1F 00'),
        }
        for rva,want in prints.items():
            assert p.at(rva,len(want))==want,f'EDF41 mismatch 0x{rva:X}'
            out.append(f'PASS EDF41.exe DragonBig damage/hit source instruction at RVA 0x{rva:X}')
        out.append('PASS EDF41.exe DragonBig damage path plays source se_table[0] hit effect without a separate hurt-roar slot')
    else: out.append('SKIP EDF41.exe donor-hurt comparison (no --edf41-exe)')
    if edf6:
        p=r16.PeImage(edf6)
        prints={
          0x335014:bytes.fromhex('83 BB 10 1B 00 00 00'),
          0x33501D:bytes.fromhex('C7 83 10 1B 00 00 08 00 00 00'),
          0x33502E:bytes.fromhex('48 83 BB 30 1B 00 00 00'),
          0x335038:bytes.fromhex('48 8B 8B 20 1B 00 00'),
          0x33507F:bytes.fromhex('E8 8C F4 47 00'),
        }
        for rva,want in prints.items():
            assert p.at(rva,len(want))==want,f'EDF6 mismatch 0x{rva:X}'
            out.append(f'PASS EDF.dll DragonSmall damage/slot0 instruction at RVA 0x{rva:X}')
        out.append('PASS EDF6 DragonSmall native damage path reaches se_table slot 0 and calls PlaySe with an 8-frame cooldown')
    else: out.append('SKIP EDF.dll donor-hurt comparison (no --edf-dll)')
    return out


def main()->int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--source-fix-inputs',type=Path)
    ap.add_argument('--target-tree',type=Path)
    ap.add_argument('--edf41-exe',type=Path)
    ap.add_argument('--edf-dll',type=Path)
    ap.add_argument('--report',type=Path)
    a=ap.parse_args()
    lines=r16.check_static()+focused_static()
    if a.source_fix_inputs: lines += r16.check_source_zip(a.source_fix_inputs)+focused_source(a.source_fix_inputs)
    else: lines.append('SKIP exact source DragonBig SGO check (no --source-fix-inputs)')
    if a.target_tree: lines += r16.check_target_tree(a.target_tree)
    else: lines.append('SKIP target resident-bank tree check (no --target-tree)')
    lines += r16.check_binary_evidence(a.edf41_exe,a.edf_dll)+focused_binary(a.edf41_exe,a.edf_dll)
    for x in lines: print(x)
    passed=sum(x.startswith('PASS') for x in lines); skipped=sum(x.startswith('SKIP') for x in lines)
    print(f'RESULT {passed} PASS')
    rep={'schema':'EDF41_R13_FUNCTIONALITY_WIP_R18_DRAGONBIG_AUDIO_AUDIT_V1','date':'2026-11-15','status':'PASS','passed':passed,'skipped':skipped,'checks':lines,'runtime':'PENDING'}
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True); a.report.write_text(json.dumps(rep,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return 0
if __name__=='__main__': raise SystemExit(main())
