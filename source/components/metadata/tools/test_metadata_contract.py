#!/usr/bin/env python3
from __future__ import annotations
import importlib.util, io, tempfile
from pathlib import Path
from PIL import Image

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('meta_builder',HERE/'build_edf41_missionpack_metadata.py')
mb=importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(mb)


def dds(w=440,h=220,seed=0):
 im=Image.new('RGB',(w,h),(20+seed,40+seed,60+seed)); b=io.BytesIO(); im.save(b,'DDS',pixel_format='DXT1'); return b.getvalue()

def levels(base):
 """Five difficulties, every number different, so that a value from the wrong game shows."""
 return [[[base+d,base+d+.5],[base+d+.1]*4,[base+d,base+d,.5],[base+d,base+d,1.0],[base+d,.5],[base+d,1.5],[base+d]*2,[int(base)+d]*2] for d in range(5)]

def source_config():
 """EDF4.1: no MST member, so everything after it is one member earlier."""
 return mb.sgo.write_depth_first(1,{'ModeList':[[f'Mode{o}','Desc',0,'BGM',0,['A','B','C'],levels(100.0),o,o] for o in (0,1)]})

def stock_config():
 rows=[]
 for like in (0,1,2):
  for online in (0,1):
   title='OnlineScenario' if online else 'Scenario'
   rows.append([f'GameMode_{title}',f'Desc_{title}',0,f'BGM_STOCK_{like}',0,f'STOCK{like}.MST',
                ['app:/Mission/A.LIST.SGO','app:/Mission/A.TXT.%LOCALE%.SGO','app:/Mission/A.IMAGE.RAB'],levels(10.0),online,like,online])
 members={'ModeList':rows,'PackageName':'DefaultPackage','SoldierInit':'SI','SoldierWeaponCategory':'SWC','WeaponTable':'WT','WeaponText':'WX'}
 return mb.sgo.write_depth_first(1,members)

def list_template():
 root=mb.dsgo.Node([mb.dsgo.Node([],{})],{0:'table'}); return mb.dsgo.compact(mb.dsgo.Document(root,[]))

def text_template():
 return mb.sgo.write_depth_first(1,{'table':[['stock','stock brief']]})

def main():
 for pid,cfg in mb.PACKS.items():
  out=mb._mode_config(stock_config(),cfg,source_config()); ver,m=mb.sgo.read(out); assert tuple(m)==mb.REQ_CONFIG
  rows=mb.sgo.plain(m['ModeList']); assert len(rows)==2
  for online,row in enumerate(rows):
   mode='ONLINE' if online else 'OFFLINE'; title='Online' if online else 'Offline'; slot=cfg['source_slot']
   assert row[0]==f'GameMode_{title}_MissionPack{slot:02d}'; assert row[3]==cfg['bgm']; assert row[5]==cfg['mst']; assert row[8]==online and row[9]==slot and row[10]==online
   for d,level in enumerate(row[7]):
    for k,value in enumerate(level):
     ours,at=(source_config(),6) if k in (0,1,3,4,5) else (stock_config(),7)
     assert value==mb.sgo.plain(mb.sgo.read(ours)[1]['ModeList'])[online][at][d][k],(d,k)
   assert row[6][0].endswith(f'MISSIONPACK{slot:02d}.{mode}.LIST.SGO')
  raw,keys=mb._list_bytes(list_template(),['M001','M002'],cfg); table=mb.dsgo.parse(raw).root.get('table').items
  assert keys==[f"{cfg['tag']}/M001",f"{cfg['tag']}/M002"]
  assert table[0].items[1]==f'app:/Mission/{keys[0]}' and table[0].items[2]==keys[0]
  assert table[0].items[3].items==[1.0] and table[1].items[3].items==[2.0]
  assert table[0].items[9]==0.0 and table[1].items[9]==0.5 and table[0].items[10]==8.0
  tb=mb._txt_bytes(text_template(),[('T1','B1'),('T2','B2')]); assert mb.sgo.plain(mb.sgo.read(tb)[1])['table']==[['T1','B1'],['T2','B2']]
 with tempfile.TemporaryDirectory() as td:
  td=Path(td); native=dds(seed=1); authored={'EDF41_M001.dds':dds(seed=2),'EDF41_M002.dds':dds(seed=3)}
  base=td/'base.rab'; mb.rab_pack.pack_rab(base,[('NATIVE_ENTRY.dds',mb.cmpl_tool.compress_literal(native))])
  dest=td/'merged.rab'; rep=mb.mission_thumbnail_rab.patch_rab(base,dest,authored)
  assert rep['before_entries']==1 and rep['after_entries']==3 and rep['unchanged_payloads_verified']==1
  got=dict(mb.mission_thumbnail_rab.parse_rab(dest)['entries']); assert mb.cmpl_tool.decompress(got['NATIVE_ENTRY.dds'])==native
  for k,v in authored.items(): assert mb.cmpl_tool.decompress(got[k])==v
 print('PASS metadata/profile/LIST/TXT/R29 synthetic contract')
 return 0
if __name__=='__main__': raise SystemExit(main())
