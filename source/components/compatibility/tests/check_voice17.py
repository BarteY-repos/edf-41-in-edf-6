from pathlib import Path
import sys,mmap,struct,json
sys.path.insert(0,sys.argv[1])
import awe
root=Path(sys.argv[2])
for lang in ('EN','JA'):
 base='EDF41_VOICE.'+lang
 data=(root/(base+'_LIST.AWE')).read_bytes()
 cues=awe.read_awe(data)
 with (root/(base+'.AWB')).open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as blob:
  waves=awe.afs2_waves(blob)
  assert len(waves)==struct.unpack_from('<I',blob,8)[0] and data[4:6]==b'\0\2'
  assert all(0<=a<b<=len(blob) for a,b in waves.values())
  assert all(c.wave in waves for c in cues)
  durations={i:awe.hca_seconds(blob[a:a+64]) for i,(a,b) in waves.items()}
  print(lang,len(cues),len(waves),sum(abs(durations[c.wave]-c.seconds)>0.001 for c in cues),'duration mismatches',len(set(c.wave for c in cues)),'referenced waves')
 if lang=='EN':
  import re
  known={c.name for c in cues}
  keys=set()
  for f in root.parents[2].rglob('MISSION.AC'):
   used=set(re.findall(r'^\s*(?:RadioVoice|Voice2?)\s*\(\s*"([^"]+)"',f.read_text(encoding='utf-8-sig'),re.M))
   if f.parent.name=='M190':print('M190',len(used),len(used-known))
   keys.update(used)
  print('All scripts',len(keys),'absent',len(keys-known))

