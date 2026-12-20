#!/usr/bin/env python3
from __future__ import annotations
import hashlib,re,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if len(sys.argv)!=2: raise SystemExit('usage: audit_missioncmd3025_lite.py <EDF.dll>')
p=Path(sys.argv[1]); raw=p.read_bytes()
want='0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916'
assert hashlib.sha256(raw).hexdigest()==want
u16=lambda o:struct.unpack_from('<H',raw,o)[0]
u32=lambda o:struct.unpack_from('<I',raw,o)[0]
pe=u32(0x3c); assert raw[pe:pe+4]==b'PE\0\0'; fh=pe+4; opt=fh+20; nsec=u16(fh+2); osz=u16(fh+16); sec=opt+osz
secs=[]
for i in range(nsec):
 o=sec+i*40; vs,va,rs,rp=struct.unpack_from('<IIII',raw,o+8); secs.append((va,max(vs,rs),rp,rs))
def off(rva):
 if rva<u32(opt+60): return rva
 for va,span,rp,rs in secs:
  if va<=rva<va+span:
   d=rva-va; assert d<rs; return rp+d
 raise AssertionError(hex(rva))
def rb(rva,n): return raw[off(rva):off(rva)+n]
def call_target(rva):
 b=rb(rva,5); assert b[0]==0xE8,(hex(rva),b.hex()); d=struct.unpack_from('<i',b,1)[0]; return rva+5+d
assert call_target(0x1DD8BD)==0x1E31F0
# Caller argument setup directly before stock bulk registration: r8=[rdi+108], rdx=[rdi+F8], rcx=r15.
assert rb(0x1DD8AC,0x16)==bytes.fromhex('4c8b8708010000488b97f8000000498bcfe82e590000')
# Stock registrar shape: engine vtable +0x48, callconv r9d=2, aux argument on stack +0x20, indirect call r10.
assert rb(0x1EC4B6,4)==bytes.fromhex('4c8b5048')
assert rb(0x1EC501,6)==bytes.fromhex('41b902000000')
assert rb(0x1EC541,8)==bytes.fromhex('48895c242041ffd2')
# Object resolver and durability offsets/100.0 source contract are present in R7 source.
src=(ROOT/'src/edf41missioncmd.cpp').read_text(encoding='utf-8')
for token in ['kRegistrationCallSite=0x1DD8BD','kBulkRegistration=0x1E31F0','kObjectResolver=0x19E420',
              'kRegisterGlobalFunctionVtable=0x48','kAngelScriptCallCdeclObjLastLike=2',
              'EDF41_MultiplyObjectHealth(const ::Object& in, float )','kMaxDurabilityAt','kDurabilityAt',
              '_mm_min_ss','RedirectCall(image+kRegistrationCallSite,image+kBulkRegistration']:
 assert token in src,token
# Resolver is executable/nonzero and the exact constant used by the old native bridge is 100.0f.
assert rb(0x19E420,4)==bytes.fromhex('40574883')
assert struct.unpack('<f',rb(0x1765A68,4))[0]==100.0
# R7 no longer carries the competing Patcher script and no longer compiles the legacy map hook.
assert not (ROOT/'patches/EDF41MissionCommands.txt').exists()
cm=(ROOT/'CMakeLists.txt').read_text()
assert 'src/edf41missioncmd.cpp' in cm and 'src/legacymap.cpp' not in cm
print('PASS: 3025 chained AngelScript registration contract + resolver/HP semantics verified against pinned EDF.dll')
