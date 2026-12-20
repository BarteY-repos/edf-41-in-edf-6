"""Run Mod Platform Prepare on an isolated fixture containing archives and Mods only."""
from pathlib import Path
import hashlib,json,os,subprocess,sys
def sha(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def load(f):return json.loads(f.read_bytes())
def main():
    p,candidate,game=map(lambda x:Path(x).resolve(strict=True),sys.argv[1:4])
    sys.path.insert(0,str(p/'bundle_tools'))
    from stage_native_full_sk import stage
    from verify_native_publication import verify
    fixture=p/'active_rc1_r4_qualification'
    archives=p/'bundle_sk_bc3_lod_v2_r4_qualification'
    prior=load(candidate/'BUILD_REPORT.json')
    if prior.get('active_nav_structural_readback') is not True or len(prior['active_nav_preflight'])!=32:raise ValueError('Missing active profiles')
    root=candidate/prior['bundle']
    if not root.resolve().is_relative_to(candidate) or fixture.exists():raise ValueError('Need new isolated profile')
    fixture.mkdir()
    for name in ['Root.cpk','Chunk01.cpk','Chunk02.cpk','DX11.cpk']:
        if (archives/name).stat().st_size!=(game/name).stat().st_size:raise ValueError(name)
        os.link(archives/name,fixture/name)
    stage(candidate,fixture)
    log=fixture/'prepare.log'
    with log.open('xb') as stream:
        subprocess.run([str(p/'bundle_tools/verify_native_core.exe'),str(fixture)],cwd=fixture,stdout=stream,stderr=subprocess.STDOUT,check=True)
    status=verify(fixture,log,{'candidate_path':str(candidate)})
    views=fixture/'Mods/.edf6ml/shadow/PackViews'
    routes=fixture/'routes.json'
    subprocess.run([sys.executable,'-B',str(p/'source/components/metadata/tools/validate_campaign_routes.py'),str(p),str(game),str(root),str(views),str(routes)],check=True)
    current=load(routes)
    baseline=load(p/'source/components/metadata/CAMPAIGN_ROUTES_147.json')
    if current['maps']!=baseline['maps']:raise ValueError('Different map roster')
    counts={}
    for pack,slot in [('campaign',7),('dlc1',10),('dlc2',11)]:
        row=current['packs'][pack]
        if baseline['packs'][pack]['missions']!=row['missions'] or any(v['changed_zero_based'] for v in row['lists'].values()):raise ValueError('Published order')
        folder=views/f'MP{slot:02d}_edf41-standalone_{pack}'/'MISSION'/f'MissionPack{slot:02d}'
        if {d.name for d in folder.iterdir() if d.is_dir()}!={m[1] for m in row['missions']}:raise ValueError('Missing mission folder')
        pairs=0
        for _,id,*_ in row['missions']:
            for name in ('MISSION.AC','MISSION.RMPA','BEFORE.BVM','BEFORE.RMPA'):
                rel=f'{pack}/missions/{id}/{name}'
                file=folder/id/name
                if rel in prior['files_sha256']:
                    if sha(file)!=prior['files_sha256'][rel]:raise ValueError(rel)
                    pairs+=int(name=='BEFORE.BVM')
                elif file.exists() or name.startswith('MISSION.'):raise ValueError(rel)
        counts[pack]=dict(missions=len(row['missions']),before=pairs)
    if sum(r['before'] for r in counts.values())!=4:raise ValueError('Before scenes')
    status.update(counts=counts,inventory_sha256=sha(candidate/'BUILD_REPORT.json'),runtime_tested=False)
    with (fixture/'qualification.json').open('x') as stream:json.dump(status,stream,indent=2)
    print(status)
if __name__=='__main__':main()

