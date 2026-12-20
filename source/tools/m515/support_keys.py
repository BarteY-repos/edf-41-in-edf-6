from pathlib import Path
import sys
root=Path(__file__).resolve().parents[2]/'components'
sys.path[:0]=[str(root/x/'pylib') for x in ('maps','audio')]
import dsgo,awe
game=Path(sys.argv[1])
groups=dsgo.to_py(dsgo.parse((game/'Root.cpk_unpacked/SOUND/SUPPORT_UNIT_TALK.SGO').read_bytes()).root)
banks=[{c.name for c in awe.read_awe(p.read_bytes())} for p in (game/'SOUND/PC').glob('TIKYUU5_VOICE.*_LIST.AWE')]
assert len(banks)>=2
choices={}
for group in groups.values():
 for row in group[4]:
  if round(row[12],3)!=0.1:continue
  name=row[0]
  assert name.startswith('AZ')
  later={r[0] for r in group[4] if r[0].startswith('AZ') and .1<r[11]<.15 and r[0][5:]==name[5:] and r[13]==row[13]}
  choices[name]=choices.get(name,later)&later
out=[]
for k,v in sorted(choices.items()):
 valid=sorted(j for j in v if all(k not in bank or j in bank for bank in banks))
 assert valid and any(k in bank for bank in banks),k
 out.append('    {"%s","%s"},'%(k,valid[(int(k[2:5])-1)%len(valid)]))
assert len(out)==56
(root/'compatibility/src/edf41_support.inc').write_text('\n'.join(out)+'\n')
print(len(out),'support keys verified in',len(banks),'banks')
