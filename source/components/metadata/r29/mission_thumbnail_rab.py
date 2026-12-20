#!/usr/bin/env python3
"""R29 mission thumbnail IMAGE.RAB patch core.

Authority retained from EDF6 thumbnail research:
- runtime reads base MISSIONLIST.OFFLINE/ONLINE.IMAGE.RAB for pack missions;
- entry name = LIST field2 display key with '/' -> '_' plus '.dds';
- archive SSA version 0x110, TEXTURE table, opaque CMPL payloads;
- unaffected payload bytes must remain byte-identical.

Input authoring thumbnail is a raw DDS. It is CMPL-encoded using the canonical
retained deterministic literal CMPL encoder and round-trip verified before RAB packing.
"""
from __future__ import annotations
import hashlib, struct
from pathlib import Path
import cmpl_tool, rab_pack

def sha_bytes(b:bytes)->str:return hashlib.sha256(b).hexdigest()

def _u16z(data:bytes,pos:int)->str:
    chunks=[]
    while pos+2<=len(data):
        x=data[pos:pos+2];pos+=2
        if x==b'\0\0':break
        chunks.append(x)
    else:raise RuntimeError('unterminated UTF-16LE RAB string')
    return b''.join(chunks).decode('utf-16-le')

def parse_rab_bytes(data:bytes)->dict:
    if len(data)<0x28:raise RuntimeError('RAB too small')
    magic,version,content_start,max_size,max_dec,count,info_pos,names_pos,type_count,dirblk_pos=struct.unpack_from('<4s9I',data,0)
    if magic!=b'SSA\0':raise RuntimeError(f'unsupported RAB magic {magic!r}')
    if version!=0x110:raise RuntimeError(f'unsupported mission IMAGE.RAB version 0x{version:x}; expected 0x110')
    if type_count!=1:raise RuntimeError(f'mission IMAGE.RAB must have one type table, got {type_count}')
    if info_pos+count*0x20>len(data):raise RuntimeError('RAB info table out of range')
    if dirblk_pos+4>len(data):raise RuntimeError('RAB TEXTURE descriptor out of range')
    typ=_u16z(data,dirblk_pos+struct.unpack_from('<I',data,dirblk_pos)[0])
    if typ!='TEXTURE':raise RuntimeError(f'mission IMAGE.RAB type must be TEXTURE, got {typ!r}')
    entries=[];seen=set()
    for i in range(count):
        blk=info_pos+i*0x20
        name_rel,size=struct.unpack_from('<II',data,blk)[:2]
        cpos=struct.unpack_from('<I',data,blk+0x18)[0]
        npos=blk+name_rel
        if not (0<=npos<len(data)):raise RuntimeError(f'RAB entry {i} name out of range')
        name=_u16z(data,npos)
        if name.casefold() in seen:raise RuntimeError(f'duplicate case-fold RAB entry {name}')
        seen.add(name.casefold())
        if cpos+size>len(data):raise RuntimeError(f'RAB entry {name} payload out of range')
        entries.append((name,data[cpos:cpos+size]))
    return {'version':version,'type':typ,'content_start':content_start,'max_size':max_size,'max_decompressed':max_dec,'entries':entries}

def parse_rab(path:Path)->dict:return parse_rab_bytes(path.read_bytes())

def validate_raw_dds(raw:bytes)->tuple[int,int]:
    if len(raw)<128 or raw[:4]!=b'DDS ':raise RuntimeError('thumbnail source must be raw DDS with DDS magic')
    if struct.unpack_from('<I',raw,4)[0]!=124:raise RuntimeError('thumbnail DDS header size must be 124')
    h,w=struct.unpack_from('<II',raw,12)
    if not (1<=w<=16384 and 1<=h<=16384):raise RuntimeError(f'invalid thumbnail DDS dimensions {w}x{h}')
    return w,h

def entry_name_from_display_key(key:str)->str:
    k=key.strip().replace('\\','/')
    if not k or k.startswith('/') or '..' in k.split('/') or k.endswith('/') or k.lower().endswith('.dds'):
        raise RuntimeError(f'unsafe/unexpected LIST display thumbnail key {key!r}')
    out=k.replace('/','_')+'.dds'
    if '/' in out or '\\' in out:raise RuntimeError(f'failed thumbnail entry normalization {key!r}')
    return out

def patch_rab(base:Path,out:Path,replacements:dict[str,bytes])->dict:
    parsed=parse_rab(base); original=parsed['entries']; by_cf={n.casefold():i for i,(n,_) in enumerate(original)}
    slots=list(original); audit=[]; target_cf=set()
    for requested,raw in replacements.items():
        w,h=validate_raw_dds(raw); encoded=cmpl_tool.compress_literal(raw); cmpl_tool.verify_roundtrip(raw,encoded)
        cf=requested.casefold()
        if cf in target_cf:raise RuntimeError(f'duplicate requested thumbnail entry {requested}')
        target_cf.add(cf)
        if cf in by_cf:
            idx=by_cf[cf]; actual=slots[idx][0]; old=slots[idx][1];slots[idx]=(actual,encoded);action='replace'
        else:
            idx=len(slots);actual=requested;old=None;slots.append((actual,encoded));by_cf[cf]=idx;action='append'
        audit.append({'entry_name':actual,'requested_name':requested,'action':action,'index':idx,'width':w,'height':h,
                      'raw_dds_bytes':len(raw),'raw_dds_sha256':sha_bytes(raw),'cmpl_bytes':len(encoded),'cmpl_sha256':sha_bytes(encoded),
                      'replaced_old_payload_sha256':sha_bytes(old) if old is not None else None})
    out.parent.mkdir(parents=True,exist_ok=True);rab_pack.pack_rab(out,slots)
    check=parse_rab(out);got=check['entries']
    if [n for n,_ in got]!=[n for n,_ in slots]:raise RuntimeError('RAB output entry ordering/names mismatch')
    # Every non-target payload must be byte-identical; targets must decode exactly to authored DDS.
    orig_map={n.casefold():b for n,b in original}; repl_map={k.casefold():v for k,v in replacements.items()}
    for n,b in got:
        cf=n.casefold()
        if cf in repl_map:
            if cmpl_tool.decompress(b)!=repl_map[cf]:raise RuntimeError(f'RAB target CMPL round-trip mismatch: {n}')
        elif cf in orig_map and b!=orig_map[cf]:raise RuntimeError(f'unaffected RAB payload changed: {n}')
    return {'baseline':str(base),'output':str(out),'version':check['version'],'type':check['type'],'before_entries':len(original),'after_entries':len(got),
            'unchanged_payloads_verified':sum(1 for n,_ in got if n.casefold() not in repl_map and n.casefold() in orig_map),'changes':audit,'output_sha256':hashlib.sha256(out.read_bytes()).hexdigest()}
