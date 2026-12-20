#!/usr/bin/env python3
"""Dependency-free static audit for the EDF4.1 BEFORE hook against the pinned EDF6 EDF.dll.
No code is loaded/executed. It maps PE sections, checks the source-declared patch bytes,
known call/RIP-relative targets, registrations and the UI-name translation used by bvm41.
"""
from __future__ import annotations
import re, struct, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if len(sys.argv)!=2:
    raise SystemExit('usage: audit_before_native_lite.py <EDF.dll>')
dll=Path(sys.argv[1]); raw=dll.read_bytes()

def u16(o): return struct.unpack_from('<H',raw,o)[0]
def u32(o): return struct.unpack_from('<I',raw,o)[0]
pe=u32(0x3c)
assert raw[pe:pe+4]==b'PE\0\0'
fh=pe+4
machine=u16(fh); sections=u16(fh+2); timestamp=u32(fh+4); opt_size=u16(fh+16)
assert machine==0x8664,hex(machine)
assert timestamp==0x678CCB46,hex(timestamp)
opt=fh+20
assert u16(opt)==0x20b
image_base=struct.unpack_from('<Q',raw,opt+24)[0]
size_image=u32(opt+56)
assert size_image==0x022CE000,hex(size_image)
sec=opt+opt_size
S=[]
for i in range(sections):
    o=sec+i*40
    name=raw[o:o+8].split(b'\0',1)[0].decode(errors='replace')
    vs,va,rs,rp=struct.unpack_from('<IIII',raw,o+8)
    S.append((name,va,max(vs,rs),rp,rs))

def off(rva:int)->int:
    if rva < u32(opt+60): return rva
    for _n,va,span,rp,rs in S:
        if va<=rva<va+span:
            d=rva-va
            if d>=rs: raise AssertionError(f'RVA {rva:x} in zero-fill')
            return rp+d
    raise AssertionError(f'unmapped RVA {rva:x}')
def rb(rva,n):
    o=off(rva); return raw[o:o+n]
def rel32_target(rva, opcode):
    b=rb(rva,len(opcode)+4); assert b.startswith(opcode),(hex(rva),b.hex())
    d=struct.unpack_from('<i',b,len(opcode))[0]
    return rva+len(opcode)+4+d
def cstr(rva):
    o=off(rva); e=raw.index(b'\0',o); return raw[o:e].decode()
def wstr(rva):
    o=off(rva); e=o
    while raw[e:e+2]!=b'\0\0': e+=2
    return raw[o:e].decode('utf-16le')

src=(ROOT/'src/edf41before.cpp').read_text(encoding='utf-8')
consts={n:int(v,16) for n,v in re.findall(r'\b(k[A-Za-z]+)=(0x[0-9A-Fa-f]+)',src)}
arrays=0
for name,body in re.findall(r'const unsigned char (k[A-Za-z]+)Code\[\]=\{([^}]*)\}',src):
    expected=bytes(int(x,16) for x in re.findall(r'0x([0-9A-Fa-f]{2})',body))
    assert rb(consts[name],len(expected))==expected,(name,hex(consts[name]))
    arrays+=1
assert arrays==3,arrays
site=consts['kSceneLoadCall']; loader=consts['kScriptLoad']; delete_all=consts['kDeleteAllMenuUi']
assert rel32_target(site,b'\xE8')==loader
# LEA rcx,[rip+disp32] registration -> Before; LEA rdx,[rip+disp32] -> declaration.
assert rel32_target(0x71D8DC,b'\x48\x8d\x0d')==0x70DA00
assert cstr(rel32_target(0x71D90A,b'\x48\x8d\x15'))=='int Before()'
assert 0x70DA00<consts['kBeforeOpen']<site<0x70DCD3
assert wstr(rel32_target(0x70DA9E,b'\x48\x8d\x15'))=='/before.bvm'
assert rel32_target(consts['kBeforeOpen']+4,b'\xE8')==0x50E20
assert rb(0x70DB21,6)==bytes.fromhex('0f842c010000')
assert rel32_target(0x71D3CA,b'\x48\x8d\x0d')==delete_all
assert cstr(rel32_target(0x71D433,b'\x48\x8d\x15'))=='void _DeleteAllMenuUi()'
# UI translation contract from the exact upstream bvm41 used by the builder.
sys.path.insert(0,str(ROOT/'pylib'))
import bvm41
for old,new in bvm41.UI_NAMES.items():
    assert old.encode('utf-16le') not in raw and old.encode() not in raw,old
    assert new.encode('utf-16le') in raw,new
assert wstr(rel32_target(0x7FBDF0,b'\x48\x8d\x05'))==bvm41.UI_NAMES['ui_fade_screen_test']
print('PASS: BEFORE patch bytes, Before() loader, _DeleteAllMenuUi and fade-screen mapping verified')
