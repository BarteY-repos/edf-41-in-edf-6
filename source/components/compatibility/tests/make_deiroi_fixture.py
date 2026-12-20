from pathlib import Path
import sys,struct
out,patch=map(Path,sys.argv[1:])
src=out/'source/src'
b=bytearray()
refs=[]
for line in patch.read_text().split('label raycast_fix')[1].split('raycast_point:')[0].splitlines():
 s=line.split(';')[0].strip()
 if s.startswith('rel32!'):
  ref=s.split()[1]
  refs.append((len(b),ref))
  b+=bytes(4)
 else:b+=bytes.fromhex(s)
h=2166136261
for x in b:h=((h^x)*16777619)&0xffffffff
print(len(b),refs,hex(h))
for i,x in refs:
 val={'raycast_structure':0x400000-160,'raycast_structure+c':0x400000-148}.get(x)
 struct.pack_into('<i',b,i,(val or int(x,16))-0x400000-i-4)
(out/'fixture.bin').write_bytes(b)
