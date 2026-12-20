"""Preserve original RC1. Make a separate RC1.6 release, reusing unchanged content."""
from pathlib import Path
import sys,hashlib,os,json,shutil
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
original,hotfix,dest=map(Path,sys.argv[1:])
report=original/'BUILD_REPORT.json'
if sha(report)!='1496a45ee3ca22b2e40909895344a58f4d2948d3c264cdac12ba94932d9713a8':raise ValueError('Wrong RC1')
data=json.loads(report.read_bytes())
folder=data['bundle']
meta=json.loads((hotfix/folder/'bundle.json').read_bytes())
plugin=meta['runtime_plugins'][0]
if meta['version']!='0.5.0-active-rc1.6' or plugin['sha256']!='7a329d7a35e9af9063c141bb6a2f77d5c0b6607333c6a5e79d52ee9e7c9b0b7e':raise ValueError('Wrong patch')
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
data['compatibility_hotfix']=dict(version='0.7.18.0',prior_inventory=sha(report),changed_files=['bundle.json',plugin['path']],runtime_tested=False)
(tmp/'BUILD_REPORT.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
(tmp/'CZYTAJ.md').write_text((original/'CZYTAJ.md').read_text(encoding='utf8').replace('Active RC1.5','Active RC1.6').replace('RC1.5 odczytuje angielski','RC1.6 odczytuje bank efektów oraz angielski'),encoding='utf8')
tmp.rename(dest)
print(dest,sha(dest/'BUILD_REPORT.json'))
