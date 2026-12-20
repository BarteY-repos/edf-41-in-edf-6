#!/usr/bin/env python3
from __future__ import annotations
import argparse,collections,json,struct,sys
from pathlib import Path
_HERE=Path(__file__).resolve().parent
if str(_HERE) not in sys.path: sys.path.insert(0,str(_HERE))
from tagreader2015 import TagReader
from havok2020_serializer import load_mad_payload,ITEM_PTR,ITEM_VARN

KNOWN_OBJECT_TYPES={'hkRootLevelContainer','hknpPhysicsSceneData','hknpPhysicsSystemData','hknpCompoundShape','hknpConvexShape','hknpCompressedMeshShape','hknpCompressedMeshShapeData','hknpShapeMassProperties','hkStringObject','hknpMaterialPalette','hknpRefMaterial','hknpMaterialLibrary','hknpMotionPropertiesLibrary','hknpBodyQualityLibrary','hknpRefWorldCinfo','hknpRefMassDistribution'}
KNOWN_ARRAY_TYPES={'hkRootLevelContainer::NamedVariant','hkFreeListArrayElement','hkcdCompressedAabbCodecs::Aabb4BytesCodec','hkcdCompressedAabbCodecs::Aabb5BytesCodec','hkcdSimdTree::Node','hknpMaterialDescriptor'}

def readstr(r,idx):
 if not idx:return ''
 it=r.items[idx];q=r.dataStart+it.offset;b=r.d[q:q+it.count]
 return b.split(b'\0')[0].decode('utf-8','replace')

def validate(path):
 payload=load_mad_payload(path);r=TagReader(payload)
 errs=[]
 if len(r.items)<4:errs.append('fewer than root scaffold items')
 # TagReader exposes isPtr; validate object/array policies.
 for i,it in enumerate(r.items[1:],1):
  if it.count<=0: errs.append(f'zero-count ITEM {i}')
  if it.typ is None: errs.append(f'ITEM {i} has invalid type') ; continue
  n=it.typ.name
  if n in KNOWN_OBJECT_TYPES and not it.isPtr:errs.append(f'object {n} ITEM {i} is VARN')
  if n in KNOWN_ARRAY_TYPES and it.isPtr:errs.append(f'array {n} ITEM {i} is PTR')
 # root chain
 if r.items[1].typ.name!='hkRootLevelContainer' or not r.items[1].isPtr:errs.append('Item1 not root PTR')
 ro=r.dataStart+r.items[1].offset;nv=struct.unpack_from('<I',r.d,ro)[0]
 if nv!=2:errs.append(f'root namedVariants ref {nv}, expected 2')
 nvit=r.items[nv];nb=r.dataStart+nvit.offset
 variants=[]
 for i in range(nvit.count):
  ni,ci,vi=struct.unpack_from('<III',r.d,nb+i*12);variants.append((readstr(r,ni),readstr(r,ci),vi))
 if not variants or variants[0][0]!='Physics Scene Data' or variants[0][1]!='hknpPhysicsSceneData' or variants[0][2]!=3:errs.append(f'bad Physics Scene Data variant {variants[:1]}')
 if r.items[3].typ.name!='hknpPhysicsSceneData' or not r.items[3].isPtr:errs.append('Item3 not scene PTR')
 # scene/system/body array
 so=r.dataStart+r.items[3].offset;sysrefs=struct.unpack_from('<I',r.d,so)[0]
 if not sysrefs:errs.append('scene system refs null'); system=0
 else:
  sit=r.items[sysrefs];sb=r.dataStart+sit.offset;system=struct.unpack_from('<I',r.d,sb)[0]
 if not system or r.items[system].typ.name!='hknpPhysicsSystemData':errs.append(f'bad system ref {system}')
 bodies=[];shape_types=collections.Counter();names=[]
 if system:
  o=r.dataStart+r.items[system].offset;bi=struct.unpack_from('<I',r.d,o+8)[0]
  if not bi:errs.append('body array null')
  else:
   bit=r.items[bi];q=r.dataStart+bit.offset
   if bit.count!=181:errs.append(f'body count {bit.count}, expected 181')
   for i in range(bit.count):
    p=q+i*160;sh=struct.unpack_from('<I',r.d,p)[0];ni=struct.unpack_from('<I',r.d,p+20)[0];name=readstr(r,ni);names.append(name)
    if not (0<sh<len(r.items)):errs.append(f'body {i} invalid shape ref {sh}');continue
    shape_types[r.items[sh].typ.name]+=1;bodies.append((name,sh))
   if names!=sorted(names,key=str.casefold):errs.append('body names are not case-insensitively sorted')
 # selected compound invariants
 comp_count=0;mesh_children=0;bad_comp=[]
 for name,sh in bodies:
  if r.items[sh].typ.name!='hknpCompoundShape':continue
  comp_count+=1;o=r.dataStart+r.items[sh].offset;arr=struct.unpack_from('<I',r.d,o+28)[0]
  if not arr:bad_comp.append((name,'null child array'));continue
  ait=r.items[arr]
  if ait.typ.name!='hkFreeListArrayElement' or ait.isPtr:bad_comp.append((name,'bad freelist item kind/type'))
  if struct.unpack_from('<i',r.d,o+32)[0]!=-1:bad_comp.append((name,'firstFree'))
  if struct.unpack_from('<I',r.d,o+36)[0]!=ait.count:bad_comp.append((name,'numAllocated'))
  ab=r.dataStart+ait.offset
  for j in range(ait.count):
   q=ab+j*64
   # hknpShapeInstance physical layout (inherited by the zero-size alias):
   # leafIndex u16@28, flags u8@30, shapeTag u16@44, destructionTag u16@46, shape ref u32@48.
   leaf=struct.unpack_from('<H',r.d,q+28)[0];flags=struct.unpack_from('<B',r.d,q+30)[0]
   stag=struct.unpack_from('<H',r.d,q+44)[0];dtag=struct.unpack_from('<H',r.d,q+46)[0]
   if (leaf,flags,stag,dtag)!=(0xffff,0x40,0xffff,0xffff):bad_comp.append((name,f'instance {j} sentinels {(leaf,flags,stag,dtag)}'));break
   c=struct.unpack_from('<I',r.d,q+48)[0]
   if 0<c<len(r.items) and r.items[c].typ and r.items[c].typ.name=='hknpCompressedMeshShape':mesh_children+=1
 if bad_comp:errs.extend(f'{x}: {y}' for x,y in bad_comp[:20])
 # all raw 32-bit references cannot generically be scanned; TagReader root graph decode is a stronger type-driven check.
 try:root=r.readItemValue(1);root_ok=isinstance(root,dict)
 except Exception as e:root_ok=False;errs.append(f'root graph decode failed: {type(e).__name__}: {e}')
 return {'path':str(path),'sdk':payload[12:24].decode('ascii','replace'),'type_count':len(r.types)-1,'item_count':len(r.items)-1,'variants':variants,'body_count':len(names),'shape_types':dict(shape_types),'compound_count':comp_count,'compressed_mesh_children_under_compounds':mesh_children,'root_graph_decode':root_ok,'errors':errs,'pass':not errs}

if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('path');ap.add_argument('--json-out');a=ap.parse_args();rep=validate(a.path);print(json.dumps(rep,indent=2,ensure_ascii=False));
 if a.json_out:open(a.json_out,'w').write(json.dumps(rep,indent=2,ensure_ascii=False))
 raise SystemExit(0 if rep['pass'] else 1)
