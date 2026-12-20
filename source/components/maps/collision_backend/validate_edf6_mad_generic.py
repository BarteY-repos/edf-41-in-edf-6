#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, struct, sys
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'backend'))
from havok2020_serializer import load_mad_payload
from tagreader2015 import TagReader

def _readstr(r,idx):
    if not idx:return ''
    it=r.items[idx]; q=r.dataStart+it.offset; b=r.d[q:q+it.count]
    return b.split(b'\0')[0].decode('utf-8','replace')

def validate(path: Path):
    errs=[]
    try: payload=load_mad_payload(path)
    except Exception as e: return {'path':str(path),'pass':False,'errors':[f'MARC/payload: {type(e).__name__}: {e}']}
    try: r=TagReader(payload)
    except Exception as e: return {'path':str(path),'pass':False,'errors':[f'TagReader: {type(e).__name__}: {e}']}
    if len(r.items)<4: errs.append('fewer than root scaffold items')
    for i,it in enumerate(r.items[1:],1):
        if it.count<=0: errs.append(f'zero-count ITEM {i}')
        if it.typ is None: errs.append(f'ITEM {i} invalid type')
    variants=[]; body_names=[]; shape_types={}
    try:
        if r.items[1].typ.name!='hkRootLevelContainer' or not r.items[1].isPtr: errs.append('Item1 not hkRootLevelContainer PTR')
        ro=r.dataStart+r.items[1].offset; nv=struct.unpack_from('<I',r.d,ro)[0]
        if not (0<nv<len(r.items)): raise ValueError(f'bad namedVariants ref {nv}')
        nvit=r.items[nv]; nb=r.dataStart+nvit.offset
        for i in range(nvit.count):
            ni,ci,vi=struct.unpack_from('<III',r.d,nb+i*12); variants.append((_readstr(r,ni),_readstr(r,ci),vi))
        pv=[x for x in variants if x[0]=='Physics Scene Data' and x[1]=='hknpPhysicsSceneData']
        if len(pv)!=1: errs.append(f'Physics Scene Data variants={len(pv)}')
        else:
            scene=pv[0][2]; so=r.dataStart+r.items[scene].offset
            sysrefs=struct.unpack_from('<I',r.d,so)[0]; sit=r.items[sysrefs]; sb=r.dataStart+sit.offset
            systems=[struct.unpack_from('<I',r.d,sb+i*4)[0] for i in range(sit.count)]
            if len(systems)!=1: errs.append(f'physics system count={len(systems)}')
            if systems:
                system=systems[0]; o=r.dataStart+r.items[system].offset; bi=struct.unpack_from('<I',r.d,o+8)[0]
                bit=r.items[bi]; q=r.dataStart+bit.offset
                for i in range(bit.count):
                    p=q+i*160; sh=struct.unpack_from('<I',r.d,p)[0]; ni=struct.unpack_from('<I',r.d,p+20)[0]
                    body_names.append(_readstr(r,ni))
                    if not (0<sh<len(r.items)): errs.append(f'body {i} bad shape ref {sh}')
                    else:
                        typ=r.items[sh].typ.name if r.items[sh].typ else '<none>'; shape_types[typ]=shape_types.get(typ,0)+1
        try:
            root=r.readItemValue(1)
            if not isinstance(root,dict): errs.append('root graph decode non-dict')
        except Exception as e: errs.append(f'root graph decode: {type(e).__name__}: {e}')
    except Exception as e: errs.append(f'structure: {type(e).__name__}: {e}')
    if not body_names: errs.append('no physics bodies')
    if body_names and body_names!=sorted(body_names,key=str.casefold): errs.append('body names not casefold-sorted')
    return {'path':str(path),'sdk':payload[12:24].decode('ascii','replace'),'item_count':len(r.items)-1,
      'body_count':len(body_names),'shape_types':shape_types,'variants':variants,'errors':errs,'pass':not errs}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('path',type=Path); ap.add_argument('--json-out',type=Path)
    a=ap.parse_args(); rep=validate(a.path); print(json.dumps(rep,indent=2,ensure_ascii=False))
    if a.json_out: a.json_out.write_text(json.dumps(rep,indent=2,ensure_ascii=False),encoding='utf-8')
    raise SystemExit(0 if rep['pass'] else 1)
if __name__=='__main__': main()
