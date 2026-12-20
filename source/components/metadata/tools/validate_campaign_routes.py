"""Read the three published EDF41 views and exercise the metadata generator in memory."""
import sys,json,hashlib,re
from pathlib import Path
p,game,root,views,out=map(Path,sys.argv[1:])
sys.path[:0]=[str(p/'source/components'/x) for x in ('metadata/tools','missions/tools')]
import build_edf41_missionpack_metadata as mb
from build_raw_edf41_missions import ArchiveSet

def require(test,reason):
    if not test:raise ValueError(reason)
def table(blob):
    return mb.sgo.load(data=blob)['table']
def check():
    native=ArchiveSet(game)
    manifest=json.loads((root/'bundle.json').read_bytes())
    report=dict(native={},packs={},scope='Read existing publication and check new LIST in memory. No game execution.')
    maps=set()
    for pack,(name,n,ref,edf5) in zip(manifest['packs'],[('campaign',98,'',3),('dlc1',26,'_DLC1',4),('dlc2',23,'_DLC2',5)],strict=True):
        require(pack['id']==name,name)
        folder=root/pack['root']
        roster=json.loads((folder/'pack.json').read_bytes())['missions']
        ids=[r['id'] for r in roster]
        require(len(set(ids))==len(ids)==n,name)
        rec=report['packs'][name]={'missions':[],'lists':{}}
        slot=pack['preferred_slot']
        view=views/f'MP{slot:02d}_edf41-standalone_{name}'/'MISSION'
        for mode in ('OFFLINE','ONLINE'):
            original=table(native.read(f'MISSION/MISSIONLIST{ref}.{mode}.LIST.SGO'))
            port=table((game/f'Mods/MISSION/MISSIONLIST_MISSIONPACK{edf5:02d}.{mode}.LIST.SGO').read_bytes())
            require(all(t[-1][3]==[len(t)] for t in (original,port)),name+mode)
            report['native'][name+'_'+mode]=[len(original),len(port)]
            raw=(folder/f'metadata/{mode}.LIST.SGO').read_bytes()
            old=table(raw)
            published=table((view/f'MISSIONLIST_MISSIONPACK{slot:02d}.{mode}.LIST.SGO').read_bytes())
            updated,_=mb._list_bytes(raw,ids,mb.PACKS[name])
            new=table(updated)
            require(len(new)==len(old)==len(published)==n,name)
            delta=[]
            for j,(a,b,c) in enumerate(zip(old,new,published)):
                require(b[0]==j and b[3]==[j+1] and b[4]==j,(name,j))
                require(a[0]==c[0] and a[2:]==c[2:] and c[1].endswith(f'/MissionPack{slot:02d}/'+ids[j]),(j,c))
                for k in range(len(a)):
                    if a[k]!=b[k]:delta.append([j,k])
            require(delta in ([],[[n-1,3]]),delta[:3])
            rec['lists'][mode]=dict(changed_zero_based=delta,planned_sha256=hashlib.sha256(updated).hexdigest())
        for j,r in enumerate(roster,1):
            mid=r['id']
            d=folder/'missions'/mid
            marker=json.loads((d/'mission.json').read_bytes())
            require(marker['ordinal']==j and r['ordinal']==j,mid)
            for ext in ('AC','RMPA'):
                raw=(d/('MISSION.'+ext)).read_bytes()
                require(marker[ext.lower()+'_sha256']==hashlib.sha256(raw).hexdigest(),mid)
            ac=(d/'MISSION.AC').read_text(encoding='utf-8-sig')
            calls=re.findall(r'\b(PreloadMap|Map)\("app:/Map/([^"]+)\.mac",\s*"([^"]+)"',ac,re.I)
            targets={(m.upper(),weather.upper()) for _,m,weather in calls}
            require(len(targets)==1,(mid,calls))
            m,weather=targets.pop()
            maps.add(m)
            for file in [m+'.MAC',m+'.MAD',m+'.RAB',m+'_'+weather+'.MAE',m+'_'+weather+'.RAB']:
                require((root/'override/MAP'/file).is_file(),(mid,file))
            rec['missions'].append([j,mid,r['title'],m,weather])
    require(len(maps)==16,maps)
    report['maps']=sorted(maps)
    with out.open('x',encoding='utf8') as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print('PASS',len(maps),[len(r['missions']) for r in report['packs'].values()])
check()

