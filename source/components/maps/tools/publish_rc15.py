"""Preserve original RC1. Make a separate RC1.5 release, reusing unchanged content."""
from pathlib import Path
import sys,hashlib,os,json,shutil
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
original,hotfix,dest=map(Path,sys.argv[1:])
report=original/'BUILD_REPORT.json'
if sha(report)!='62287add0056b0677b6a062f80ac448a222f152593c3bc211c138d9fc91fd513':raise ValueError('Wrong RC1')
data=json.loads(report.read_bytes())
folder=data['bundle']
meta=json.loads((hotfix/folder/'bundle.json').read_bytes())
plugin=meta['runtime_plugins'][0]
if meta['version']!='0.5.0-active-rc1.5' or plugin['sha256']!='1d0179a81cbf915b0a4937433c3f7d80c73112e4b30f7a284707b44d4de8dfb1':raise ValueError('Wrong patch')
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
data['compatibility_hotfix']=dict(version='0.7.17.0',prior_inventory=sha(report),changed_files=['bundle.json',plugin['path']],runtime_tested=False)
(tmp/'BUILD_REPORT.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
(tmp/'CZYTAJ.md').write_text((original/'CZYTAJ.md').read_text(encoding='utf8').replace('Active RC1.4','Active RC1.5').replace('RC1.4 poprawia','RC1.5 odczytuje angielski i japoński bank głosów z katalogu override/SOUND/PC własnego pakietu. Zachowuje poprawki RC1.4 obejmujące'),encoding='utf8')
tmp.rename(dest)
print(dest,sha(dest/'BUILD_REPORT.json'))
