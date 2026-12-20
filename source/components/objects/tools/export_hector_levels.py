"""Export with Python from the private build folder. Arguments are EDF4.1, EDF6 and the converted bundle.
Variable offline rows carry the mission scale only. Read raw level from the actor. Online rows use a separate opt-in damage path.
Run against the source build used for R9. Review changed actor expressions before updating the table.
"""
from pathlib import Path
import make_edf41_objects as m,re,csv,collections,sys
old,game,base=map(Path,sys.argv[1:])
g=m.Games(str(old),str(game))
ds=m.dsgo
pins={'M414': '1eab7d7270eb27ec57d679bea14f5b672da8f232080aaf380ab454971a5029e8', 'DM202': '5ef1affd7bf4f3cacd9fce8357b15e3144a67a8834988c1937250f9738f8a41a', 'M131': '4def72912a0fd0d47768112d169e56ce3e8f8094af86c0da297d99a7ba7b78ed', 'M411': 'a4525343c2f9562103778b8e8ed1ee7956092711ddb7dbf212dff5729f6652d6', 'M207': '2052492465d7ae40962cb42281401b50f2324f5e82ab33711a0993b7cd28d61f'}
rows=[];profiles=[];scales=[];network=[];factors=[];seen=set()

for name,(gen,l,r,_) in m.HECTOR_VARIANTS.items():
 data=m.sgo.load(data=g.read4('OBJECT/'+name))
 assert 'game_object_level_adjust' not in data
 assert [w[-1].split('_')[-1][0].upper() for w in data['hector_weapon']]==[l,r],name
 root=ds.parse((base/'override/OBJECT'/name).read_bytes()).root
 if 'game_object_level_adjust' in root.names.values():raise ValueError(name)
 t=ds.to_py(root.get('edf41_hector'))
 for i,arm in enumerate([l,r]):
  kind,glow,z=t['fx'][i][:3]
  assert 'SCLG'[int(kind)]==arm
  seen.add((gen,arm,int(kind),int(glow),z))
for gen,arm,kind,glow,z in sorted(seen):
 profiles.append(f"    {{{gen},'{arm}',{kind},{glow},{z}f}},")
for pack,read in [('campaign',g.read4),('dlc1',g.dlc['mp01'].read),('dlc2',g.dlc['mp02'].read)]:
 modes=m.sgo.load(data=read('DEFAULTPACKAGE/CONFIG.SGO' if pack=='campaign' else 'PACKAGE.SGO'))['ModeList']
 target=m.sgo.load(data=(base/pack/'metadata/CONFIG.SGO').read_bytes())['ModeList'][1][7]
 normal_ids={mid for _,mid in m.sgo.load(data=read(modes[0][5][0].split(':/')[1].upper()))['table']}
 for diff,source in enumerate(modes[1][6]):
  port=target[diff]
  # EDF6 54F0DF, 54F0E4: the normal enemy hit already applies both factors.
  if source[1]!=port[1] or len(port[1])!=4 or min(port[1])<=0 or port[3][1]<=0:
   raise ValueError('recheck player factor parity')
  factors.append(f'    {{L"{pack}",{diff},{source[3][1]}f,{port[3][1]}f}},')
 for online,mode in enumerate(modes[:2]):
  table=m.sgo.load(data=read(mode[5][0].split(':/')[1].upper()))['table']
  for index,(_,mid) in enumerate(table):
   ac=base/pack/'missions'/mid/'MISSION.AC'
   if not ac.exists():raise ValueError(mid)
   if mid in pins and m.hashlib.sha256(ac.read_bytes()).hexdigest()!=pins[mid]:raise ValueError('review actor levels: '+mid)
   text=ac.read_text(encoding='utf-8-sig')
   variants=collections.defaultdict(set)
   raw=read('MISSION/'+mid+'/MISSION.BVM');original=raw.upper()
   for line in text.splitlines():
    mo=re.search(r'/object/(HECTOR[34]01[CGLS]{2}\.SGO)", (.*)',line,re.I)
    if not mo or 'Preload(' in line:continue
    v=mo[1].upper()
    assert v.encode('utf-16le') in original,(mid,v)
    args=mo[2].split(', ')
    value=args[1] if 'EnemyGenerator(' in line else args[0]
    # Fail closed for changed helper expressions in the reviewed AC files.
    if not re.fullmatch(r'[0-9.]+f',value):
     const=re.findall(r'(?m)^float '+re.escape(value)+r' = ([0-9.]+)f;',text)
     if len(const)==1 and len(re.findall(r'\b'+re.escape(value)+r' = ',text))==1:value=const[0]+'f'
     elif mid=='M414' and value=='loc_0x03':value='0.7f'
     elif mid=='DM202' and value=='loc_0x01':value='0.5f'
     elif mid=='M131' and value=='loc_0x05':value='1.0f'
     elif mid=='M411' and value.startswith(('loc_0x02','(loc_0x02')):value=str(.8*(.75 if '0.75f' in value else .5 if '0.5f' in value else 1))+'f'
     elif mid=='M207' and value=='loc_0x01':value='difficulty'
    variants[v].add(value)
   for v,values in variants.items():
    gen,l,r,_=m.HECTOR_VARIANTS[v]
    known=len(values)==1 and (next(iter(values))=='difficulty' or re.fullmatch('[0-9.]+f',next(iter(values))))
    if not known:print('dynamic',pack,mid,v,values)
    levels=[]
    for diff,d in enumerate(mode[6]):
     lo,hi=d[0];level=lo+(hi-lo)*index/(len(table)-1)
     factor=(.7 if diff<2 else .75) if values=={'difficulty'} else float(next(iter(values))[:-1]) if known else 0
     scale=level*factor/10
     if not online:assert d[3][1]==1 and d[1]==[1]*4
     levels.append(scale if known else level/10)
     for players,mult in enumerate(d[1],1):
      for arm in [l,r]:
       dmg={'C':40*scale,'G':scale*(2.5 if gen=='301' else 1),'L':20*(1+(scale-1)*(.25 if gen=='301' else .3)),'S':0}[arm]
       rows.append([pack,mid,index,len(table),online,diff,players,v,arm,level,factor or '',d[3][1],mult,round(dmg*d[3][1]*mult,6) if known else ''])
    row='    {L"'+pack+'",L"'+mid+'",'+gen+",'"+l+"','"+r+"',{"+','.join(f'{x:.9f}f' for x in levels)+'}'+('' if known else ',true')+'},'
    if online:
     network.append(row)
     # The port permits solo access to missions with no offline source row.
     # Preserve their only authored index, without adding a room multiplier.
     if mid not in normal_ids:scales.append(row)
    else:scales.append(row)
with open('coefficients.csv','w',encoding='utf-8-sig',newline='') as h:
 w=csv.writer(h);w.writerow('pack id index length online difficulty players variant arm level actor multiplier playerMultiplier damageInput'.split());w.writerows(rows)
print(len(rows),len(scales),len(profiles))
Path('hector_tables.inc').write_text('// Generated from local EDF4.1 lists, weapon slots and mission scripts.\nconstexpr Profile profiles[]={\n'+'\n'.join(profiles)+'\n};\nconstexpr Row rows[]={\n'+'\n'.join(scales)+'\n};\n')

with Path('hector_tables.inc').open('a') as f:
 for decl,data in [('Row onlineRows',network),('Ratio ratios',factors)]:
  print('constexpr '+decl+'[]={',*data,'};',sep=chr(10),file=f)
print('network',len(network),len(factors))
