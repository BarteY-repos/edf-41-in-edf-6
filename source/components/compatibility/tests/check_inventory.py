from pathlib import Path
import sys,json,hashlib
report,folder=map(Path,sys.argv[1:])
files=json.loads(report.read_bytes())['files_sha256']
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
bad=[k for k,h in files.items() if not (folder/k).is_file() or digest(folder/k)!=h]
extra=[p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.relative_to(folder).as_posix() not in files]
print(json.dumps(dict(total=len(files),size=sum((folder/k).stat().st_size for k in files if (folder/k).is_file()),bad=bad,extra=extra)))

