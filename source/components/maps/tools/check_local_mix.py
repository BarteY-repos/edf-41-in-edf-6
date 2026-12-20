"""Check dynamic slot allocation and published EDF41 content alongside existing packs."""
import sys,json,hashlib
from pathlib import Path
from functools import lru_cache
p,rc,game,out=map(Path,sys.argv[1:])
sys.path.insert(0,str(p/'source/components/metadata/tools'))
import build_edf41_missionpack_metadata as mb
def read(f):return json.loads(f.read_bytes())
@lru_cache(None)
def sha(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def lines(path):
    return [s.split('\t') for s in path.read_text(encoding='utf-8-sig').splitlines() if s and not s.startswith('#') and s!='EOF' and '\t' in s]
def require(test,why):
    if not test:raise ValueError(why)
def local(f):
    require(f.resolve().is_relative_to(game.resolve()),str(f))
    return f
report=read(rc/'BUILD_REPORT.json')
shadow=game/'Mods/.edf6ml/shadow'
slots={pack:slot for slot,_,_,bundle,pack in lines(shadow/'MISSION_ACTIVE_SLOT_MAP.tsv') if bundle=='edf41-standalone'}
require(set(slots)==set(report['counts']) and len(set(slots.values()))==3,slots)
config={(slot,pack):(file,h) for slot,bundle,pack,file,h in lines(shadow/'MODE_CONFIG_LIST_V1.tsv') if bundle=='edf41-standalone'}
policy=dict(lines(shadow/'MISSION_ENTITLEMENT_POLICY_V1.tsv'))
providers={slot:(local(game/a),local(game/b)) for slot,a,b in lines(shadow/'MISSION_PROVIDER_MAP_V1.tsv') if slot in slots.values()}
routes={(s,scope,bytes.fromhex(tail).decode().casefold()):local(Path(bytes.fromhex(f).decode())) for s,scope,tail,f in lines(shadow/'MISSION_FILE_ROUTE_V1.tsv') if s in slots.values()}
files=report['files_sha256']
expected=read(p/'source/components/maps/evidence/active_nav_source_2026_12_11/CAMPAIGN_SUCCESSOR_LISTS.json')
assets={k.removeprefix('override/'):v for k,v in files.items() if k.startswith('override/')}
plan=(shadow/'MODULE_PLAN.txt').read_text(encoding='utf-8-sig').splitlines()
plugin=files['plugins/EDF41Compatibility.dll']
modules=[local(Path(bytes.fromhex(s.split()[1]).decode())) for s in plan if s.startswith('BDL ') and s.endswith(plugin)]
require(len(modules)==1 and sha(modules[0])==plugin,'Compatibility module')
result=dict(core=sha(game/'Mods/.edf6ml/EDF6MLCore.dll'),generation=(shadow/'GENERATION_COMPLETE_V1').read_text().strip(),
    slots=slots,packs={},assets_per_pack=len(assets),module=plugin,runtime_tested=False)
translations={loc:mb.sgo.load(data=(shadow/f'etc/TEXTTABLE_STEAM.{loc}.TXT_SGO').read_bytes()) for loc in ('CN','EN','JA','KR','SC')}
others=set()
for slot,bundle_id,pack_id,file,h in lines(shadow/'MODE_CONFIG_LIST_V1.tsv'):
    if bundle_id=='edf41-standalone':continue
    for row in mb.sgo.load(data=local(shadow/file.removeprefix('app:/')).read_bytes())['ModeList']:
        others.add(str(row[5]).upper())
for pack,slot in slots.items():
    require(policy[slot]=='LEGACY_PARITY' and int(slot)%2==dict(campaign=1,dlc1=0,dlc2=1)[pack],(pack,policy[slot]))
    view,bundle=providers[slot]
    app,h=config[slot,pack]
    mode=local(shadow/app.removeprefix('app:/'))
    require(sha(mode)==h,app)
    rows=mb.sgo.load(data=mode.read_bytes())['ModeList']
    require(len(rows)==2,app)
    mst={'campaign':'E41M.MST','dlc1':'E4P1.MST','dlc2':'E4P2.MST'}[pack]
    require(mst not in others,('MST collision',mst))
    for j,key in enumerate(('Offline','Online')):
        row=rows[j]
        require(row[0]==f'GameMode_{key}_MissionPack{slot}' and row[5]==mst and row[8:11]==[j,int(slot),j],(pack,row[:6]))
        for loc,table in translations.items():
            require(table[row[0]]==mb.PACKS[pack]['names'][loc] and table[row[1]]==mb.PACKS[pack]['descs'][loc],(pack,key,loc,table[row[0]]))
        names=[f'MISSIONLIST_MISSIONPACK{slot}.{key.upper()}.'+ext for ext in ['LIST.SGO','TXT.%LOCALE%.SGO','IMAGE.RAB']]
        require(row[6]==['app:/Mission/'+n for n in names],row[6])
        folder=view/'MISSION'
        for n in names:
            for loc in ('CN','EN','JA','KR','SC') if '%LOCALE%' in n else ('',):
                file=folder/n.replace('%LOCALE%',loc)
                require(file.is_file() and file.stat().st_size>0,file)
                if loc:
                    original=rc/report['bundle']/pack/'metadata'/f'{key.upper()}.TXT.{loc}.SGO'
                    require(mb.sgo.load(data=file.read_bytes())==mb.sgo.load(data=original.read_bytes()),file)
        table=mb.sgo.load(data=(folder/names[0]).read_bytes())['table']
        ids=expected[f'{pack}/metadata/{key.upper()}.LIST.SGO']['missions']
        require(len(table)==len(ids)==report['counts'][pack],pack)
        for i,(r,mid) in enumerate(zip(table,ids)):
            require(r[0]==r[4]==i and r[3]==[i+1] and r[1].endswith(f'/MissionPack{slot}/'+mid),(pack,mid,r[:5]))
            if not j:
                for n in ('MISSION.AC','MISSION.RMPA','BEFORE.BVM','BEFORE.RMPA'):
                    rel=f'{pack}/missions/{mid}/{n}'
                    if rel in files:require(sha(folder/f'MissionPack{slot}'/mid/n)==files[rel],rel)
    print(pack,slot,mst,len(ids),flush=True)
    for path,digest in assets.items():
        target=next((x for x in (routes.get((slot,'P',path.casefold())),view/path,routes.get((slot,'B',path.casefold())),bundle/path) if x and x.is_file()),None)
        require(target and sha(local(target))==digest,(pack,path))
    result['packs'][pack]=dict(slot=slot,save=mst,missions=len(ids),modes=2,locales=list(translations),config=h,policy=policy[slot])
with out.open('x') as stream:json.dump(result,stream,indent=2)
print('Verified',len(assets),slots)



