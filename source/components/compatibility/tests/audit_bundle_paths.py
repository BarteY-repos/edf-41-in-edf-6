"""Read-only MissionBundle path audit. Arguments: EDF6 root, EDF4.1 root, project, report path."""
from pathlib import Path
import sys,json,hashlib,re,collections
game,original,proj,out=map(Path,sys.argv[1:])
def load(p):return json.loads(p.read_bytes())
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
comp=proj/'source/components'
sys.path[:0]=[str(comp/'audio/tools'),str(comp/'missions/tools'),str(comp/'objects/pylib')]
import edf41_sounds,dsgo
from build_raw_edf41_missions import ArchiveSet
stock=ArchiveSet(game)
source=ArchiveSet(original)
translations={}
root=game/'Mods/MissionBundles/EDF41_Standalone'
bundle=load(root/'bundle.json')
shadow=game/'Mods/.edf6ml/shadow'
override=root/bundle['override']
files=[p for p in root.rglob('*') if p.is_file()]
def rel(p):return p.relative_to(override).as_posix().lower()
virtual={rel(p) for p in files if override in p.parents}
errors=[]
counts=collections.Counter()
def check(ok,key,title):
 counts[key]+=1
 if not ok:errors.append(str(title))
def require(p):
 check(p.resolve().is_relative_to(root.resolve()) and p.is_file() and p.stat().st_size>0,'declared',p)
for row in bundle['runtime_plugins']:
 p=root/row['path'];require(p);check(sha(p)==row['sha256'],'dll',p)
providers={}
for line in (shadow/'MISSION_PROVIDER_MAP_V1.tsv').read_text().splitlines():
 row=line.split('\t')
 if len(row)==3 and row[0].isdigit():providers[row[0]]=row[1:]
slots={row[2]:row[0] for line in (shadow/'MISSION_ACTIVE_SLOT_MAP.tsv').read_text().splitlines() if len(row:=line.split('\t'))>=3 and row[1]==root.name}
for pack in bundle['packs']:
 folder=root/pack['root']
 slot=slots[pack['id']]
 view,resources=providers[slot]
 check((game/resources).resolve()==override.resolve(),'providers',slot)
 require(folder/'pack.json')
 config=folder/pack['mode_config']['path'];require(config)
 check(sha(config)==pack['mode_config']['sha256'],'configs',config)
 leg=pack['legacy_import']
 for row in load(folder/'pack.json')['missions']:
  label={'campaign':'edf41','dlc1':'edf41mp01','dlc2':'edf41mp02'}[pack['id']]
  translations['app:/mission/'+label+'/'+row['id'].lower()]=game/view/'MISSION'/('MissionPack'+slot)/row['id']
 for variant in leg['variants']:
  for kind in ['IMAGE.RAB','LIST.SGO']+['TXT.'+item['locale']+'.SGO' for item in variant['txt']]:
   stem='MISSIONLIST_MISSIONPACK'+slot+'.'+variant['mode']+'.'
   ref=game/view/'MISSION'/(stem+kind)
   check(ref.is_file(),'translated_metadata',ref)
   if kind=='LIST.SGO':
    raw=ref.read_bytes()
    for mission in load(folder/'pack.json')['missions']:
     path=view+'/MISSION/MissionPack'+slot+'/'+mission['id']
     check((path+'\0').encode('utf-16le') in raw,'translated_mission_paths',path)
   suffix='TXT.' if kind.startswith('TXT.') else kind
   translations['app:/mission/'+(stem.replace('PACK'+slot,'PACK'+str(pack['mode_config']['source_slot']))+suffix).lower()]=ref
  for k in ('list','image'):require(folder/variant[k])
  for row in variant['txt']:require(folder/row['path'])
 for row in load(folder/'pack.json')['missions']:
  mission=folder/leg['mission_root']/row['id']
  check(load(mission/'mission.json')['id']==row['id'],'missions',mission)
  for n in ('MISSION.AC','MISSION.RMPA'):require(mission/n)
  for p in mission.iterdir():
   dest=game/view/'MISSION'/('MissionPack'+slot)/row['id']/p.name
   check(dest.is_file() and sha(dest)==sha(p),'view_files',dest)
for p in override.rglob('*.members.json'):
 check(False,'unpacked_manifests',f'Unmaterialized archive manifest in runtime override: {p}')
if (override/'_members').exists():
 check(False,'unpacked_members_dir',f'Unmaterialized _members directory in runtime override: {override/"_members"}')
for lang in ('JA','EN'):
 for ext in ('.AWB','_LIST.AWE'):require(override/'SOUND/PC'/('EDF41_VOICE.'+lang+ext))
acb=override/edf41_sounds.WEAPON_REL
check(acb.read_bytes()==edf41_sounds.weapon_bank(str(game),str(original))[edf41_sounds.WEAPON_REL],'acb_exact',acb)
refs=collections.defaultdict(set)
rx=re.compile(r'(?i)(?:app:/|/cri_bind/|\.?/?mods/)[a-z0-9._/\\-]+')
def collect(name,text):
 for x in rx.findall(text):
  x=x.lower().replace('\\','/')
  refs[x].add(name)
def collect_bytes(src_name,b):
 collect(src_name,b.decode('latin1'))
 for i in [0,1]:collect(src_name,b[i:].decode('utf-16le',errors='ignore'))
for f in files:
 if f.suffix.lower() not in ('.sgo','.ac','.bvm','.json','.cas','.mae','.mac','.dll'):continue
 b=f.read_bytes()
 if not re.search(rb'(?i)app:/|cri_bind/|mods[/\\]|a\0p\0p\0:\0/|m\0o\0d\0s\0[/\\]',b):continue
 collect_bytes(f.name,b)
# Also recursively scan stock EDF6 SGO/DSGO files referenced by the bundle (e.g. MONSTER501_KING.SGO -> Monster501_King.rab)
seen_stock_sgos=set()
todo_stock=[key.removeprefix('app:/').removeprefix('/cri_bind/') for key in list(refs)
            if key.removeprefix('app:/').removeprefix('/cri_bind/').endswith('.sgo')]
while todo_stock:
 sp=todo_stock.pop()
 if sp in seen_stock_sgos or sp in virtual or not stock.has(sp):continue
 seen_stock_sgos.add(sp)
 sb=stock.read(sp)
 before_keys=set(refs)
 if sb[:4]==b'DSGO':
  for s in dsgo.parse(sb).pool:
   if re.search(r'(?i)app:/|cri_bind/|mods[/\\]',s):collect(Path(sp).name,s)
 else:
  collect_bytes(Path(sp).name,sb)
 for nk in set(refs)-before_keys:
  np=nk.removeprefix('app:/').removeprefix('/cri_bind/')
  if np.endswith('.sgo') and np not in seen_stock_sgos:todo_stock.append(np)
unknown={}
for key,names in refs.items():
 path=key.removeprefix('app:/').removeprefix('/cri_bind/')
 if path in virtual:counts['local']+=1
 elif stock.has(path):counts['stock']+=1
 elif key in translations and translations[key].exists():counts['translated']+=1
 elif path.startswith('sound/adx/') and (game/'SOUND/PC'/Path(path).name).is_file():counts['physical_acb']+=1
 elif path.endswith(('_light.rab','_light.mrab')) and not source.has(path):counts['optional_light_absent_both']+=1
 elif path.endswith('/appeal/') or path=='weapon/weapontext.':counts['prefix']+=1
 elif path=='weapon/icon/none':counts['icon_none']+=1
 else:unknown[key]=sorted(names)[:3]
out.write_text(json.dumps(dict(counts=counts,errors=errors,inspect=unknown,slots=slots),indent=2))
print(counts,len(errors),errors[:3],list(unknown.items())[:5])
if errors or unknown:sys.exit(1)
