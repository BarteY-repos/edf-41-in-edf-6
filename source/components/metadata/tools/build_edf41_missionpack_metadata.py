#!/usr/bin/env python3
"""Build EDF4.1 MissionPack metadata/profile/localized text and runtime thumbnail overrides.

Authority:
- EDF4.1/All Forces plan41 semantics: source slots 69/70/71, i/len progress,
  flags=8, display keys EDF41[/MP01/MP02]/<id>, story/DLC1/DLC2 stock profiles,
  BGM and MST identities.
- Mod Platform legacy_import rebases only physical mission paths / source slot.
- Mission Studio R29: runtime thumbnails are the two BASE IMAGE.RAB archives,
  with entry name = exact LIST field2, '/' -> '_' + '.dds', preserving all
  unaffected EDF6 payloads byte-identical.
"""
from __future__ import annotations
import argparse, copy, hashlib, io, json, sys
from pathlib import Path

COMPONENTS=Path(__file__).resolve().parents[2]
MISSION_PY=COMPONENTS/'missions'/'pylib'
MAP_PY=COMPONENTS/'maps'/'pylib'
R29=COMPONENTS/'metadata'/'r29'
sys.path[:0]=[str(R29),str(MISSION_PY),str(MAP_PY)]
import cpk, crilayla, dsgo, edf41dlc, edf41zh, sgo  # noqa: E402
import cmpl_tool, mission_thumbnail_rab, rab_pack  # noqa: E402

ARCHIVES=('Root.cpk','Chunk01.cpk','Chunk02.cpk','DX11.cpk')
LOCALES=('CN','EN','JA','KR','SC')
PACKS={
 'campaign':{
   'source_slot':69,'tag':'EDF41','like':0,'bgm':'BGM_E4S02_EDFHonbu','mst':'E41M.MST',
   'names':{'CN':'EDF4.1 本篇','EN':'EDF4.1 Main Story','JA':'EDF4.1 本編','KR':'EDF4.1 본편','SC':'EDF4.1 本篇'},
   'descs':{'CN':'遊玩 EDF4.1 本篇。','EN':'Play the EDF4.1 story.','JA':'EDF4.1 の本編をプレイします。','KR':'EDF4.1 본편을 플레이합니다.','SC':'游玩 EDF4.1 本篇。'},
 },
 'dlc1':{
   'source_slot':70,'tag':'EDF41MP01','like':1,'bgm':'BGM_Sinkou_intermission','mst':'E4P1.MST',
   'names':{'CN':'EDF4.1 任務包１','EN':'EDF4.1 Mission Pack 1','JA':'EDF4.1 ミッションパック１','KR':'EDF4.1 미션 팩 1','SC':'EDF4.1 任务包１'},
   'descs':{'CN':'遊玩 EDF4.1 任務包１。','EN':'Play EDF4.1 Mission Pack 1.','JA':'EDF4.1 ミッションパック１をプレイします。','KR':'EDF4.1 미션 팩 1을(를) 플레이합니다.','SC':'游玩 EDF4.1 任务包１。'},
 },
 'dlc2':{
   'source_slot':71,'tag':'EDF41MP02','like':2,'bgm':'BGM_Sinkou_taisenmenu','mst':'E4P2.MST',
   'names':{'CN':'EDF4.1 任務包２','EN':'EDF4.1 Mission Pack 2','JA':'EDF4.1 ミッションパック２','KR':'EDF4.1 미션 팩 2','SC':'EDF4.1 任务包２'},
   'descs':{'CN':'遊玩 EDF4.1 任務包２。','EN':'Play EDF4.1 Mission Pack 2.','JA':'EDF4.1 ミッションパック２をプレイします。','KR':'EDF4.1 미션 팩 2을(를) 플레이합니다.','SC':'游玩 EDF4.1 任务包２。'},
 },
}
M_NAME,M_DESC,M_BGM,M_MST,M_FILES,M_DIFFICULTY,M_ONLINE,M_CONTENT,M_TYPE=0,1,3,5,6,7,8,9,10
E41_DIFFICULTY=6  # EDF4.1 has no MST member, so its difficulties are one member earlier
# Members of one difficulty that come from EDF4.1: enemy level range, player-count factors, online health and attack,
# allied soldiers, and the pair next to them. 2 (weapon boxes), 6 and 7 (weapon and armor limits online) stay EDF6's,
# because the player uses EDF6 equipment.
E41_BALANCE=(0,1,3,4,5)
REQ_CONFIG=('ModeList','PackageName','SoldierInit','SoldierWeaponCategory','WeaponTable','WeaponText')

def sha_bytes(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def sha_file(p:Path)->str:return sha_bytes(p.read_bytes())

class ArchiveSet:
 def __init__(self,root:Path):
  self.entries={};self.handles=[]
  for name in ARCHIVES:
   path=root/name
   if not path.is_file():continue
   arc=cpk.Cpk(str(path));self.handles.append(arc)
   for d,n in arc.index:self.entries.setdefault(f'{d}/{n}'.upper(),(arc,d,n))
  if not self.handles:raise RuntimeError(f'no CPK archives under {root}')
 def read(self,rel:str)->bytes:
  arc,d,n=self.entries[rel.upper()];e=arc.index[(d,n)]
  with open(arc.path,'rb') as h:h.seek(arc.base+int(e['FileOffset']));data=h.read(int(e['FileSize']))
  return crilayla.decompress(data) if int(e['ExtractSize'])!=int(e['FileSize']) else data

def mission_ids(raw:bytes)->list[str]:
 rows=sgo.plain(sgo.read(raw)[1])['table'];return [str(r[1]) for r in rows]

def _patch_text_rows(orig:list,zh_root:Path|None,app_id:int|None)->tuple[dict[str,list[tuple[str,str]]],dict[str,str]]:
 out={'EN':[],'JA':[],'KR':[],'CN':[],'SC':[]};prov={}
 for r in orig:
  if len(r)<4:raise RuntimeError('MISSIONTEXT row too short')
  ja=(str(r[0]),str(r[1]));en=(str(r[2]).strip(),str(r[3]))
  out['JA'].append(ja);out['EN'].append(en);out['KR'].append(en)
 prov['JA']='EDF4.1 MISSIONTEXT JA';prov['EN']='EDF4.1 MISSIONTEXT EN';prov['KR']='fallback: EN (EDF4.1 has no Korean)'
 chinese=None;note=None
 if zh_root is not None:
  try:
   chinese,note=edf41zh.mission_texts(str(zh_root),orig,app_id)
  except SystemExit as e:
   # Missing patch file is a supported fallback; a present but structurally wrong
   # patch is not silently accepted. locate() uses the same message for both, so
   # only fall back when the expected path is genuinely absent.
   parts=((str(app_id),) if app_id else ()) + ('mission','MISSIONTEXT.SGO')
   at=zh_root
   exists=True
   for part in parts:
    if not at.is_dir():exists=False;break
    hit=next((x for x in at.iterdir() if x.name.upper()==part.upper()),None)
    if hit is None:exists=False;break
    at=hit
   if exists:raise RuntimeError(str(e)) from e
 if chinese is None:
  out['SC']=list(out['EN']);out['CN']=list(out['EN'])
  prov['SC']='fallback: EN (Simplified Chinese patch absent)';prov['CN']='fallback: EN (Simplified Chinese patch absent)'
 else:
  out['SC']=list(chinese);prov['SC']='community patch: '+str(note)
  converted=[];ok=True
  for a,b in chinese:
   ca,cb=edf41zh.traditional(a),edf41zh.traditional(b)
   if ca is None or cb is None:ok=False;break
   converted.append((ca,cb))
  if ok:
   out['CN']=converted;prov['CN']='SC -> Traditional via OpenCC s2tw + EDF6 house forms'
  else:
   out['CN']=list(out['EN']);prov['CN']='fallback: EN (OpenCC unavailable)'
 return out,prov

def _source_balance(raw:bytes)->dict[int,list]:
 """EDF4.1's five difficulties, offline (0) and online (1), from its CONFIG.SGO or a DLC's PACKAGE.SGO."""
 table=sgo.read(raw)[1]['ModeList'];out={}
 for online in (0,1):
  levels=table[online][E41_DIFFICULTY]
  if int(table[online][M_ONLINE-1])!=online or len(levels)!=5 or any(len(x)!=8 for x in levels):
   raise RuntimeError('EDF4.1 ModeList has an unknown layout')
  out[online]=levels
 return out

def _mode_config(stock_raw:bytes,cfg:dict,source_raw:bytes)->bytes:
 ver,members=sgo.read(stock_raw)
 if tuple(members)!=REQ_CONFIG:raise RuntimeError(f'DefaultPackage CONFIG roots {tuple(members)!r}, expected {REQ_CONFIG!r}')
 table=members['ModeList']
 chosen={}
 for row in table:
  if not isinstance(row,list) or len(row)<11:continue
  try:online=int(row[M_ONLINE]);content=int(row[M_CONTENT]);typ=int(row[M_TYPE])
  except (TypeError,ValueError):continue
  if online==typ and content==cfg['like'] and online in (0,1):chosen[online]=row
 if set(chosen)!={0,1}:raise RuntimeError(f"stock CONFIG lacks exact offline/online profile for content {cfg['like']}")
 rows=[];slot=cfg['source_slot'];balance=_source_balance(source_raw)
 for online in (0,1):
  mode='ONLINE' if online else 'OFFLINE';title='Online' if online else 'Offline'
  r=copy.deepcopy(chosen[online])
  r[M_NAME]=f'GameMode_{title}_MissionPack{slot:02d}'
  r[M_DESC]=f'GameMode_Desc_{title}_MissionPack{slot:02d}'
  r[M_BGM]=cfg['bgm'];r[M_MST]=cfg['mst']
  r[M_FILES]=[f'app:/Mission/MISSIONLIST_MISSIONPACK{slot:02d}.{mode}.LIST.SGO',f'app:/Mission/MISSIONLIST_MISSIONPACK{slot:02d}.{mode}.TXT.%LOCALE%.SGO',f'app:/Mission/MISSIONLIST_MISSIONPACK{slot:02d}.{mode}.IMAGE.RAB']
  if len(r[M_DIFFICULTY])!=5 or any(len(x)!=8 for x in r[M_DIFFICULTY]):raise RuntimeError('EDF6 ModeList has an unknown layout')
  for level,original in zip(r[M_DIFFICULTY],balance[online]):
   for k in E41_BALANCE:
    if len(level[k])!=len(original[k]):raise RuntimeError(f'ModeList difficulty member {k} differs in length')
    level[k]=copy.deepcopy(original[k])
  r[M_ONLINE]=online;r[M_CONTENT]=slot;r[M_TYPE]=online
  rows.append(r)
 members['ModeList']=rows
 return sgo.write_depth_first(ver,members)

def _successors(n:int)->list[list[int]]:return [[i+1] for i in range(n)]

def _list_bytes(template:bytes,ids:list[str],cfg:dict)->tuple[bytes,list[str]]:
 doc=dsgo.parse(template);table=doc.root.get('table')
 keys=[f"{cfg['tag']}/{mid}" for mid in ids];n=len(ids);rows=[]
 for i,(mid,key,nxt) in enumerate(zip(ids,keys,_successors(n))):
  rows.append(dsgo.Node([float(i),f'app:/Mission/{key}',key,dsgo.Node([float(x) for x in nxt]),float(i),0.0,0.0,0.0,cfg['bgm'],round(i/n,4),8.0],{10:'flags'}))
 table.items[:]=rows
 return dsgo.compact(doc),keys

def _txt_bytes(template:bytes,rows:list[tuple[str,str]])->bytes:
 ver,m=sgo.read(template);m['table']=[[a,b] for a,b in rows];return sgo.write_depth_first(ver,m)

def _raw_source_thumbs(rab_raw:bytes,ids:list[str])->dict[str,bytes]:
 p=mission_thumbnail_rab.parse_rab_bytes(rab_raw);by={n.upper():b for n,b in p['entries']};out={}
 for mid in ids:
  blob=by.get(f'{mid}.DDS'.upper())
  if blob is None:raise RuntimeError(f'source thumbnail missing: {mid}.dds')
  raw=cmpl_tool.decompress(blob) if blob[:4]==b'CMPL' else blob
  mission_thumbnail_rab.validate_raw_dds(raw);out[mid]=raw
 return out

def _source_or_labeled_thumb(rab_raw:bytes,mid:str)->tuple[bytes,str]:
 """Use stock EDF4.1 artwork where possible; clearly mark absent art."""
 p=mission_thumbnail_rab.parse_rab_bytes(rab_raw)
 by={n.upper():b for n,b in p['entries']}
 blob=by.get(f'{mid}.DDS'.upper())
 if blob is not None:
  raw=cmpl_tool.decompress(blob) if blob[:4]==b'CMPL' else blob
  mission_thumbnail_rab.validate_raw_dds(raw)
  return raw,'ORIGINAL_EDF41_TEXTURE'
 from PIL import Image, ImageDraw
 img=Image.new('RGB',(660,330),(32,43,56));draw=ImageDraw.Draw(img)
 draw.rectangle((25,25,635,305),outline=(145,159,175),width=3)
 draw.text((45,120),f'EDF4.1 ONLINE: {mid}',fill=(235,238,241))
 draw.text((45,157),'Source thumbnail unavailable',fill=(194,203,213))
 sink=io.BytesIO();img.save(sink,'DDS',pixel_format='DXT1')
 raw=sink.getvalue();mission_thumbnail_rab.validate_raw_dds(raw)
 return raw,'LABELED_PLACEHOLDER_NO_SOURCE_ART'

def _resize_dds(raw:bytes)->bytes:
 try:from PIL import Image
 except ImportError as e:raise RuntimeError('Pillow is required for EDF4.1 660x330 -> EDF6 440x220 DXT1 thumbnail conversion') from e
 img=Image.open(io.BytesIO(raw)).convert('RGB')
 resampling=getattr(Image,'Resampling',Image).LANCZOS
 img=img.resize((440,220),resampling)
 b=io.BytesIO();img.save(b,'DDS',pixel_format='DXT1');out=b.getvalue();mission_thumbnail_rab.validate_raw_dds(out);return out

def _pack_image(path:Path,keys:list[str],thumbs:dict[str,bytes],ids:list[str])->dict:
 slots=[]
 for key,mid in zip(keys,ids):
  name=mission_thumbnail_rab.entry_name_from_display_key(key);raw=thumbs[mid];enc=cmpl_tool.compress_literal(raw);cmpl_tool.verify_roundtrip(raw,enc);slots.append((name,enc))
 path.parent.mkdir(parents=True,exist_ok=True);rab_pack.pack_rab(path,slots)
 parsed=mission_thumbnail_rab.parse_rab(path)
 if [n for n,_ in parsed['entries']]!=[n for n,_ in slots]:raise RuntimeError('pack IMAGE.RAB entry mismatch')
 return {'entries':len(slots),'sha256':sha_file(path)}

def _write(path:Path,data:bytes)->dict:
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);return {'path':path.as_posix(),'bytes':len(data),'sha256':sha_bytes(data)}

def _stable_rab_report(report:dict)->dict:
 """Drop staging filesystem paths from persistent evidence; hashes/content remain authoritative."""
 out=dict(report);out.pop('baseline',None);out.pop('output',None);return out

def main()->int:
 ap=argparse.ArgumentParser();ap.add_argument('--edf41',required=True,type=Path);ap.add_argument('--edf6',required=True,type=Path);ap.add_argument('--missions-report',required=True,type=Path);ap.add_argument('--online-extra-report',required=True,type=Path);ap.add_argument('--out',required=True,type=Path);ap.add_argument('--zh',type=Path)
 a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 e41=ArchiveSet(a.edf41);e6=ArchiveSet(a.edf6);dlcs=edf41dlc.find(str(a.edf41))
 if set(dlcs)!={'mp01','mp02'}:raise RuntimeError(f'expected mp01+mp02, got {sorted(dlcs)}')
 report=json.loads(a.missions_report.read_text(encoding='utf-8'));want={k:[x['id'] for x in report['rows'] if x['pack']==k] for k in PACKS}
 extra_report=json.loads(a.online_extra_report.read_text(encoding='utf-8'))
 if extra_report.get('status')!='PASS_OFFLINE_SOURCE_CONVERSION__RUNTIME_NOT_TESTED' or len(extra_report.get('rows',[]))!=9:raise RuntimeError('nine original extra missions not fully built')
 extra_ids=[x['id'] for x in extra_report['rows']]
 full_order=extra_report['summary']['campaign_order']
 if (len(full_order)!=98 or len(set(full_order))!=98 or
     [mid for mid in full_order if mid in want['campaign']]!=want['campaign'] or
     [mid for mid in full_order if mid not in want['campaign']]!=extra_ids):
  raise RuntimeError('98-campaign original source order/evidence mismatch')
 want['campaign']=full_order
 zh=a.zh if a.zh is not None else a.edf41/'mods';zh=zh if zh.is_dir() else None
 stock_cfg=e6.read('DEFAULTPACKAGE/CONFIG.SGO')
 source={
  'campaign':(e41.read('MISSION/MISSIONLIST.SGO'),e41.read('MISSION/MISSIONTEXT.SGO'),e41.read('MISSION/MISSIONIMAGE.RAB'),None),
  'dlc1':(dlcs['mp01'].read('MISSION/MISSIONLIST.SGO'),dlcs['mp01'].read('MISSION/MISSIONTEXT.SGO'),dlcs['mp01'].read('MISSION/MISSIONIMAGE.RAB'),dlcs['mp01'].app_id),
  'dlc2':(dlcs['mp02'].read('MISSION/MISSIONLIST.SGO'),dlcs['mp02'].read('MISSION/MISSIONTEXT.SGO'),dlcs['mp02'].read('MISSION/MISSIONIMAGE.RAB'),dlcs['mp02'].app_id),
 }
 balance_src={'campaign':e41.read('DEFAULTPACKAGE/CONFIG.SGO'),'dlc1':dlcs['mp01'].read('PACKAGE.SGO'),'dlc2':dlcs['mp02'].read('PACKAGE.SGO')}
 all_repl={};pack_reports={};all_keys=[];thumb_fallback=[]
 for pid,cfg in PACKS.items():
  list_src,text_src,image_src,app_id=source[pid];source_ids=mission_ids(list_src);ids=want[pid]
  if ((pid!='campaign' and source_ids!=ids) or
      (pid=='campaign' and [mid for mid in ids if mid in source_ids]!=source_ids)):
   raise RuntimeError(f'{pid}: source MissionList order differs from mission build authority')
  text_rows=sgo.plain(sgo.read(text_src)[1])['table']
  if len(text_rows)!=len(source_ids):raise RuntimeError(f'{pid}: text/list count mismatch')
  localized_old,prov=_patch_text_rows(text_rows,zh,app_id)
  localized={loc:dict(zip(source_ids,localized_old[loc])) for loc in LOCALES}
  if pid=='campaign':
   for row in extra_report['rows']:
    mid=row['id'];raw=row.get('original_text') or row.get('catalog_text')
    en=(str(raw[2]).strip(),str(raw[3])) if isinstance(raw,list) and len(raw)>=4 else (row['title'],row.get('description',''))
    ja=(str(raw[0]),str(raw[1])) if isinstance(raw,list) and len(raw)>=4 else en
    for loc in LOCALES:localized[loc][mid]=ja if loc=='JA' else en
   prov['extra_9']='original online-only mission payloads; retail source text preferred, attributed community titles fallback, ID otherwise'
  localized={loc:[localized[loc][mid] for mid in ids] for loc in LOCALES}
  raw_thumbs=_raw_source_thumbs(image_src,source_ids)
  if pid=='campaign':
   for mid in extra_ids:
    raw_thumbs[mid],origin=_source_or_labeled_thumb(image_src,mid)
    if origin!='ORIGINAL_EDF41_TEXTURE':thumb_fallback.append(mid)
  converted={mid:_resize_dds(raw_thumbs[mid]) for mid in ids}
  root=a.out/'packs'/pid/'metadata';root.mkdir(parents=True,exist_ok=True)
  cfg_raw=_mode_config(stock_cfg,cfg,balance_src[pid]);cfg_meta=_write(root/'CONFIG.SGO',cfg_raw)
  variants=[];mode_reports={};keys_ref=None
  for mode in ('OFFLINE','ONLINE'):
   lb,keys=_list_bytes(e6.read(f'MISSION/MISSIONLIST.{mode}.LIST.SGO'),ids,cfg)
   if keys_ref is None:keys_ref=keys
   elif keys!=keys_ref:raise RuntimeError(f'{pid}: OFFLINE/ONLINE field2 key drift')
   _write(root/f'{mode}.LIST.SGO',lb)
   txt_rows=[]
   for loc in LOCALES:
    tb=_txt_bytes(e6.read(f'MISSION/MISSIONLIST.{mode}.TXT.{loc}.SGO'),localized[loc]);p=root/f'{mode}.TXT.{loc}.SGO';_write(p,tb);txt_rows.append({'locale':loc,'path':f'metadata/{p.name}'})
   image_info=_pack_image(root/f'{mode}.IMAGE.RAB',keys,converted,ids)
   variants.append({'mode':mode,'list':f'metadata/{mode}.LIST.SGO','image':f'metadata/{mode}.IMAGE.RAB','txt':txt_rows,'display':{loc:{'name':cfg['names'][loc],'description':cfg['descs'][loc]} for loc in LOCALES}})
   mode_reports[mode]={'list_sha256':sha_file(root/f'{mode}.LIST.SGO'),'image':image_info,'txt_sha256':{loc:sha_file(root/f'{mode}.TXT.{loc}.SGO') for loc in LOCALES}}
  assert keys_ref is not None
  for key,mid in zip(keys_ref,ids):
   ename=mission_thumbnail_rab.entry_name_from_display_key(key)
   if ename.casefold() in {x.casefold() for x in all_repl}:raise RuntimeError(f'duplicate base thumbnail name {ename}')
   all_repl[ename]=converted[mid];all_keys.append({'pack':pid,'id':mid,'field2':key,'entry':ename,'raw_dds_sha256':sha_bytes(converted[mid])})
  pack_reports[pid]={'source_slot':cfg['source_slot'],'tag':cfg['tag'],'like':cfg['like'],'bgm':cfg['bgm'],'mst':cfg['mst'],'mission_count':len(ids),'mode_config_sha256':cfg_meta['sha256'],'localization_provenance':prov,'variants':mode_reports,'legacy_import':{'mission_root':'missions','variants':variants}}
 # Runtime-positive base IMAGE.RAB merge. Preserve every native payload byte-identical.
 override=a.out/'override'/'MISSION';override.mkdir(parents=True,exist_ok=True);base_reports={};written=[]
 for mode in ('OFFLINE','ONLINE'):
  base=a.out/f'_base_{mode}.IMAGE.RAB';base.write_bytes(e6.read(f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB'))
  dest=override/f'MISSIONLIST.{mode}.IMAGE.RAB';rr=_stable_rab_report(mission_thumbnail_rab.patch_rab(base,dest,all_repl));base.unlink()
  rr['baseline_sha256']=sha_bytes(e6.read(f'MISSION/MISSIONLIST.{mode}.IMAGE.RAB'));base_reports[mode]=rr
  written.append({'path':f'MISSION/{dest.name}','bytes':dest.stat().st_size,'sha256':sha_file(dest)})
 result={'schema':'EDF41_MISSIONPACK_METADATA_HF2_V1','status':'PASS_OFFLINE','authority':'EDF4.1 + All Forces plan41; R29 base IMAGE.RAB runtime authority','source_slots':{'campaign':69,'dlc1':70,'dlc2':71},'packs':pack_reports,'thumbnail_keys':all_keys,'base_image_overrides':base_reports,'written':written,'online_extra_title_origin':{x['id']:x['title_provenance'] for x in extra_report['rows']},'online_extra_thumbnail_placeholder_ids':thumb_fallback,'runtime':'NOT_TESTED','multiplayer':'NOT_TESTED'}
 (a.out/'MISSIONPACK_METADATA_BUILD_REPORT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'status':result['status'],'packs':{k:v['mission_count'] for k,v in pack_reports.items()},'thumbnails':len(all_repl)},indent=2));return 0
if __name__=='__main__':raise SystemExit(main())
