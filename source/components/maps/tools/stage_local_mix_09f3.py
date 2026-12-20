"""Isolated test with the installed Mod Platform core. Never target a game installation."""
from pathlib import Path
import hashlib,sys,os,ctypes,shutil,json
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    p,game,rc=map(lambda x:Path(x).resolve(strict=True),sys.argv[1:4])
    test=p/'active_rc1_local_mix_core09f3'
    if test.exists() or test.resolve().is_relative_to(game):raise ValueError(test)
    test.mkdir()
    for file in ('Root.cpk','DX11.cpk','Chunk01.cpk','Chunk02.cpk'):
        os.link(p/'bundle_sk_bc3_lod_v2_r4_qualification'/file,test/file)
    src=game/'Mods'
    dest=test/'Mods'
    for f in src.rglob('*'):
        if f.is_symlink() or f.is_junction():raise ValueError(f)
        if not f.is_file():continue
        rel=f.relative_to(src)
        if rel.parts[0]=='.edf6ml' and rel.as_posix()!='.edf6ml/EDF6MLCore.dll':
            if rel.parent.as_posix()!='.edf6ml/state' or rel.suffix=='.lock':continue
        target=dest/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(f,target)
    print('Local mod sources staged',flush=True)
    state=dest/'.edf6ml/state'
    inputs={f.name:digest(f) for f in state.glob('*.json')}
    (test/'inputs.json').write_text(json.dumps(inputs,indent=2))
    dll=dest/'.edf6ml/EDF6MLCore.dll'
    if digest(dll)!='09f394413f1a309c70080990baf7b4017ca29bc6adf07652913f4910258467be':raise ValueError('Core mismatch')
    source=rc/'Mods/MissionBundles/EDF41_Standalone'
    output=dest/'MissionBundles/EDF41_Standalone'
    if output.exists():raise ValueError('Already present')
    # Reuse only the disposable local fixture's RC1 files, independent of production.
    prior=p/'active_rc1_local_mix_qualification/Mods/MissionBundles/EDF41_Standalone'
    if not (state/'QUALIFICATION_NO_SHARED_ASSET_MIGRATION').exists():raise ValueError('Missing isolation marker')
    if set(x.relative_to(prior) for x in prior.rglob('*') if x.is_file())!=set(x.relative_to(source) for x in source.rglob('*') if x.is_file()):raise ValueError('Fixture file set')
    shutil.copytree(prior,output,copy_function=os.link)
    print('RC1 copy ready',flush=True)
    os.chdir(test)
    core=ctypes.CDLL(str(dll))
    fn=core.EDF6MLCore_PrepareW
    fn.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32]
    fn.restype=ctypes.c_uint32
    result=[]
    for i in range(2):
        code=fn(str(test),0)
        if code:raise ValueError(('Prepare',code))
        marker=dest/'.edf6ml/shadow/GENERATION_COMPLETE_V1'
        result.append(marker.read_text().strip())
        print('Prepare',i,result[-1],flush=True)
    if result[0]!=result[1]:raise ValueError('Generation not reused')
    print((dest/'.edf6ml/shadow/MISSION_ACTIVE_SLOT_MAP.tsv').read_text())
if __name__=='__main__':main()



