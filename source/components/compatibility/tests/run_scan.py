from pathlib import Path
import hashlib,sys,json,subprocess,re,tempfile
game,previous=map(Path,sys.argv[1:3])
mods=game/'Mods'
shadow=mods/'.edf6ml/shadow'
pack=mods/'MissionBundles/EDF41_Standalone'
dll=pack/'plugins/EDF41Compatibility.dll'
edf=game/'EDF.dll'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(edf)=='0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916'
assert sha(dll)==json.loads((pack/'bundle.json').read_bytes())['runtime_plugins'][0]['sha256']
if len(sys.argv)>3:dll=Path(sys.argv[3])
assert sha(dll)=='7a329d7a35e9af9063c141bb6a2f77d5c0b6607333c6a5e79d52ee9e7c9b0b7e'
assert sha(previous)=='8825e50bf1138c7117c533c76a55009264e8045ebc752e8d5193b468aef3fc1c'
items=[(0,p,'-') for p in sorted((mods/'Patches').glob('*.txt'))]
for f in ['PATCH_SOURCES_V1.tsv','PATCH_SCOPED_SOURCES_V3.tsv']:
 for line in (shadow/f).read_text().splitlines()[2:]:
  if not line or line=='EOF':continue
  fields=line.split('\t')
  p=Path(bytes.fromhex(fields[0]).decode())
  assert p.resolve().is_relative_to(mods.resolve())
  if len(fields)==2:items.append((0,p,'-'))
  else:
   assert sha(p)==fields[4] and bytes.fromhex(fields[2])==b'dlc4missionpack'
   items.append((2 if fields[4]=='8fec8cadf33f8d243af0af0a2f68091a1a935654fd5e25496ee0002d3dcafe9d' else 1,p,fields[3]))
assert len(items)==12
exe=Path(__file__).resolve().with_name('scan.exe')
out=Path(tempfile.mkdtemp(dir=exe.parent))
print(out)
results={}
profiles=[('clean',dll,[]),('globals',dll,items[:8]),('old',previous,items),('full',dll,items),('scoped',dll,items[8:])]
profiles += [('single'+str(i),dll,[p]) for i,p in enumerate(items)]
profiles += [('except'+str(i),dll,items[:i]+items[i+1:]) for i in range(len(items))]
profiles += [('owners'+str(mask),dll,items[:8]+[p for i,p in enumerate(items[8:]) if mask>>i&1]) for mask in range(1,15)]
profiles += [('repeat'+str(i),dll,items) for i in range(5)]
expected='MissionCmd3025 Edf41Ai Fortress Dragon Insects SmallDragon Before Sound Mother301 UfoRobo Deiroi Mother401'.split()
errors=[]
for name,lib,subset in profiles:
 d=out/name;d.mkdir()
 plan=d/'plan.txt'
 with plan.open('w') as stream:
  for i,(mode,p,slots) in enumerate(subset):
   (d/f'{i}.txt').write_bytes(p.read_bytes())
   print(mode,f'{i}.txt',slots,file=stream)
 proc=subprocess.run([exe,edf,lib,plan],cwd=d,capture_output=True,timeout=60)
 data=(proc.stdout+proc.stderr).decode(errors='replace')
 (d/'report.txt').write_text(data)
 log=d/'EDF41Compatibility.log'
 text=log.read_text() if log.exists() else ''
 installs=dict(re.findall(r'install (\S+)\s+(PASS|FAIL)',text))
 results[name]=dict(rc=proc.returncode,installs=installs,summary=data.splitlines()[-1:] or [''],deiroi=[s for s in text.splitlines() if 'EDF41DEIROI' in s])
 old=lib==previous
 has_owner=any(p.name=='DeroyGeneratorFix.txt' for _,p,_ in subset)
 want={k:('FAIL' if old and k=='Deiroi' else 'PASS') for k in expected}
 valid=(installs==want and proc.returncode==int(old) and ' overlap=0 ' in data and ('scoped replay PASS' in text)==(has_owner and not old))
 if old:
  actual=(game/'EDF41Compatibility.log').read_text().splitlines()
  saved=text.splitlines()
  results[name]['replicated']=any(actual[i:i+len(saved)]==saved for i in range(len(actual)))
  valid=valid and results[name]['replicated']
 if name=='full':valid=valid and 'scoped-owner-atomic alloc=13 regions=20' in data
 if not valid:errors.append(name)
 if not valid or name in ('old','full'):print(name,proc.returncode,len(installs),[k for k,v in installs.items() if v!='PASS'],data.splitlines()[-1:],results[name]['deiroi'])
(out/'scan.json').write_text(json.dumps(dict(errors=errors,dll=sha(dll),edf=sha(edf),patches={p.name:sha(p) for _,p,_ in items},results=results),indent=2))



print('profiles',len(results),'errors',errors)
if errors:sys.exit(1)
