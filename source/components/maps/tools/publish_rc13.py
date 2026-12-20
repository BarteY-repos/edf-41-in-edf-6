"""Preserve original RC1. Make a separate RC1.3 release, reusing unchanged content."""
from pathlib import Path
import sys,hashlib,os,json,shutil
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
original,hotfix,dest=map(Path,sys.argv[1:])
report=original/'BUILD_REPORT.json'
if sha(report)!='4df55adf103e9236efc5bd31159fdb22fd3d71607e08ec5b1d3b2b2e833e40ca':raise ValueError('Wrong RC1')
data=json.loads(report.read_bytes())
folder=data['bundle']
meta=json.loads((hotfix/folder/'bundle.json').read_bytes())
plugin=meta['runtime_plugins'][0]
if meta['version']!='0.5.0-active-rc1.3' or plugin['sha256']!='b8a6a5b4b6df9a24713b7be6648cd15e42317378f5b5b1cd64babecbf4caaa7d':raise ValueError('Wrong patch')
if dest.exists():raise FileExistsError(dest)
tmp=dest.with_name('.'+dest.name+'.stage')
tmp.mkdir()
for name,expected in data['files_sha256'].items():
    target=tmp/folder/name
    target.parent.mkdir(exist_ok=True,parents=True)
    if name in ['bundle.json',plugin['path']]:
        shutil.copyfile(hotfix/folder/name,target)
        data['files_sha256'][name]=sha(target)
    else:
        source=original/folder/name
        if not source.resolve().is_relative_to((original/folder).resolve()):raise ValueError(name)
        os.link(source,target)
if sha(tmp/folder/plugin['path'])!=plugin['sha256']:raise ValueError('DLL mismatch')
data['compatibility_hotfix']=dict(version='0.7.16.0',prior_inventory=sha(report),changed_files=['bundle.json',plugin['path']],runtime_tested=False)
(tmp/'BUILD_REPORT.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
(tmp/'CZYTAJ.md').write_text((original/'CZYTAJ.md').read_text(encoding='utf8').replace('kandydat do testów offline','Active RC1.3').replace('Wymaga EDF6','Ta wersja zawiera obsługę wyboru misji Mod Platform dla DeroyGeneratorFix i poprawkę pierwszego zapisu logu EDF41Compatibility.dll. Przy aktualizacji RC1 wymień razem bundle.json oraz plugins/EDF41Compatibility.dll przy wyłączonej grze.\n\nWymaga EDF6'),encoding='utf8')
tmp.rename(dest)
print(dest,sha(dest/'BUILD_REPORT.json'))
