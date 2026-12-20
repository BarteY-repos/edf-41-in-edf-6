#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, struct, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DRAGON=ROOT/'compatibility/src/edf41dragon.cpp'
BUILDER=ROOT/'objects/tools/make_edf41_objects.py'

EDF41_SHA='39b4abf7fe722175741a5e0a154063b27ef8c589a1aa5f86c84853571ac7bda8'
EDF6_SHA='0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916'

class PE:
    def __init__(self,p:Path):
        self.p=p; self.data=p.read_bytes()
        assert self.data[:2]==b'MZ'
        pe=struct.unpack_from('<I',self.data,0x3c)[0]
        assert self.data[pe:pe+4]==b'PE\0\0'
        coff=pe+4; n=struct.unpack_from('<H',self.data,coff+2)[0]; opt=struct.unpack_from('<H',self.data,coff+16)[0]
        sec=coff+20+opt; self.s=[]
        for i in range(n):
            at=sec+i*40
            vs,va,rs,rp=struct.unpack_from('<IIII',self.data,at+8)
            self.s.append((va,max(vs,rs),rp,rs))
    def at(self,rva:int,n:int)->bytes:
        for va,span,rp,rs in self.s:
            if va<=rva<va+span:
                off=rp+rva-va
                assert off+n<=rp+rs
                return self.data[off:off+n]
        raise AssertionError(f'unmapped RVA {rva:#x}')

def sha(p:Path)->str:return hashlib.sha256(p.read_bytes()).hexdigest()

def main()->int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--edf41-exe',type=Path)
    ap.add_argument('--edf-dll',type=Path)
    ap.add_argument('--report',type=Path)
    a=ap.parse_args()
    checks=[]
    def ck(name,cond,detail=''):
        assert cond, f'{name}: {detail}'
        checks.append({'name':name,'pass':True,'detail':detail})

    c=DRAGON.read_text(encoding='utf-8')
    b=BUILDER.read_text(encoding='utf-8')
    # Source metadata and target translation are explicit; target slot 8 remains donor glide-entry audio.
    ck('builder_captures_all_source_se_table','source_names = list(dict.fromkeys([*source_table, source_contact[0]]))' in b and "members['edf41_se'] = se41_exact(games, source_names)" in b)
    ck('runtime_pass_one_shot_field','bool passSoundPlayed=false;' in c)
    ck('runtime_armed_on_glide_pass','d->glidePass=true;' in c and 'd->passSoundPlayed=false;' in c)
    ck('runtime_requires_live_target','if(d->glidePass && !d->passSoundPlayed && state==d->glideAttack)' in c and 'if(target) {' in c)
    ck('runtime_source_flame_window','w.state==state && time>=w.from && time<=w.to' in c)
    ck('runtime_source_y30','dy=(at[1]+30.0f)-pos[1]' in c)
    ck('runtime_source_forward_plane','dx*forward[0]+dy*forward[1]+dz*forward[2]' in c and 'dot<0.0f' in c)
    ck('runtime_or_condition','if(flameActive || dot<0.0f)' in c)
    event_at=c.index('d->passSoundPlayed=true;')
    play_at=c.index('edf41c::PlaySe(self,L"ドラゴン大通過",pos,nullptr)')
    ck('runtime_event_advances_before_audio_result',event_at<play_at)
    ck('runtime_sound_at_dragon_position','edf41c::PlaySe(self,L"ドラゴン大通過",pos,nullptr)' in c)
    ck('runtime_evidence_reason','source pass-by SE fired: reason=%s dot=%.2f played=%d' in c)
    ck('target_slot8_not_rewritten','entries+8*kSePresetSize' not in c)

    if a.edf41_exe:
        ck('source_identity',sha(a.edf41_exe)==EDF41_SHA,sha(a.edf41_exe))
        p=PE(a.edf41_exe)
        # MAB event registration: 火炎開始 -> setter true, 火炎終了 -> setter false.
        for name,rva,want in [
            ('register_flame_begin',0x1EC774,bytes.fromhex('48 8D 05 45 20 00 00')),
            ('register_flame_end',0x1EC7DE,bytes.fromhex('48 8D 05 FB 1F 00 00')),
            ('flame_begin_setter',0x1EE7C0,bytes.fromhex('33 C0 C6 81 20 0F 00 00 01 48 89 81 24 0F 00 00 C3')),
            ('flame_end_setter',0x1EE7E0,bytes.fromhex('C6 81 20 0F 00 00 00 C3')),
            ('prepass_flag_test',0x1F149D,bytes.fromhex('80 BB 20 0F 00 00 00')),
            ('prepass_state_target',0x1F14F2,bytes.fromhex('48 8D 05 87 00 00 00')),
            ('pass_se_slot3',0x1F158D,bytes.fromhex('48 8B 89 98 0F 00 00 48 81 C1 C0 00 00 00')),
            ('pass_sound_position',0x1F15A5,bytes.fromhex('0F 10 83 90 00 00 00')),
        ]:
            ck('source_'+name,p.at(rva,len(want))==want)
        ck('source_flame_begin_name',p.at(0x9F6E30,10).decode('utf-16le').rstrip('\0')=='火炎開始')
        ck('source_flame_end_name',p.at(0x9F6E18,10).decode('utf-16le').rstrip('\0')=='火炎終了')
        ck('source_target_y_plus_30',struct.unpack('<f',p.at(0xAB67E0,4))[0]==30.0)
        # Exact dot path: target - self position, multiplied by self forward, transition only when dot < 0.
        ck('source_dot_forward_x',p.at(0x1F14CA,8)==bytes.fromhex('F3 0F 59 B3 84 00 00 00'))
        ck('source_dot_forward_y',p.at(0x1F14D2,8)==bytes.fromhex('F3 0F 59 83 80 00 00 00'))
        ck('source_dot_forward_z',p.at(0x1F14DA,8)==bytes.fromhex('F3 0F 59 8B 88 00 00 00'))
        ck('source_dot_zero_compare',p.at(0x1F14EA,8)==bytes.fromhex('0F 57 C0 0F 2F C6 76 3A'))
    else:
        checks.append({'name':'source_binary','pass':None,'detail':'SKIP no --edf41-exe'})

    if a.edf_dll:
        ck('target_identity',sha(a.edf_dll)==EDF6_SHA,sha(a.edf_dll))
        p=PE(a.edf_dll)
        # Target DragonSmall independently confirms live target body/fallback positions and self forward/position fields.
        ck('target_body_or_object_position',p.at(0x32FD19,31)==bytes.fromhex(
            '4C 39 B8 78 03 00 00 75 08 48 05 90 00 00 00 EB 0E 48 8B 80 68 03 00 00 48 8B 00 48 83 C0 10'))
        ck('target_forward_at_80',p.at(0x32FD3B,7)==bytes.fromhex('0F 10 9B 80 00 00 00'))
        ck('target_position_at_90',p.at(0x32FD47,7)==bytes.fromhex('0F 5C 93 90 00 00 00'))
        # Native target slot 8 is glide-entry audio (+0x400 in a 0x80-stride table), proving it is not the source pass event.
        ck('target_glide_slot8_entry',p.at(0x33A4D2,34)==bytes.fromhex(
            '48 83 BF 30 1B 00 00 08 77 09 48 8D 0D 9D BB C3 01 EB 0E 48 8B 8F 20 1B 00 00 48 81 C1 00 04 00 00'))
        ck('target_glide_slot8_plays_at_self_pos',p.at(0x33A4F3,14)==bytes.fromhex('48 8D 97 90 00 00 00 4C 8D 87 38 1B 00 00'))
    else:
        checks.append({'name':'target_binary','pass':None,'detail':'SKIP no --edf-dll'})

    passed=sum(x.get('pass') is True for x in checks)
    total=sum(x.get('pass') is not None for x in checks)
    rep={
        'schema':'EDF41_R13_FUNCTIONALITY_WIP_R16_DRAGONBIG_PASS_AUDIT_V1',
        'date':'2026-11-15','status':'PASS','passed':passed,'total':total,'checks':checks,
        'conclusion':'SOURCE_PASS_EVENT_RECONCILED__FLAME_BEGIN_OR_TARGET_PLANE_CROSSING__TARGET_SLOT8_NOT_REUSED__RUNTIME_PENDING',
        'runtime':'PENDING'
    }
    out=a.report or ROOT/'reports/R13_FUNCTIONALITY_WIP_R16_DRAGONBIG_PASS_AUDIT.json'
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(rep,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'status':'PASS','passed':passed,'total':total,'report':str(out)},indent=2))
    return 0
if __name__=='__main__':raise SystemExit(main())
