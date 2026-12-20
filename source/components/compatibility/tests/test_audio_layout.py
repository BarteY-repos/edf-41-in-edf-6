from pathlib import Path
import tempfile,sys,shutil,subprocess
scan,game=map(Path,sys.argv[1:3])
rel=Path('Mods/MissionBundles/EDF41_Standalone')
dll=rel/'plugins/EDF41Compatibility.dll'
bank=rel/'override/SOUND/PC'
for pair,se in [(True,True),(True,False),(False,True),(False,False)]:
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp)
  (root/dll.parent).mkdir(parents=True)
  shutil.copyfile(sys.argv[3] if len(sys.argv)>3 else game/dll,root/dll)
  (root/bank).mkdir(parents=True)
  for suffix in (['.AWB','_LIST.AWE'] if pair else ['.AWB']):
   name=bank/('EDF41_VOICE.EN'+suffix)
   with (game/name).open('rb') as f:(root/name).write_bytes(f.read(64))
  effect=bank/'EDF41_WEAPON_SE.ACB'
  loose=root/'Mods/SOUND/PC'/effect.name
  loose.parent.mkdir(parents=True)
  loose.write_bytes(b'wrong')
  if se:shutil.copyfile(game/effect,root/effect)
  (root/'plan.txt').touch()
  subprocess.run([scan,game/'EDF.dll',root/dll,'plan.txt'],check=True,cwd=root,stdout=subprocess.DEVNULL)
  line=next(l for l in (root/'EDF41Compatibility.log').read_text().splitlines() if 'bundle voice EN pair' in l)
  print(line)
  assert ('pair PASS' in line)==pair and 'path=./Mods/MissionBundles/EDF41_Standalone/override/SOUND/PC/EDF41_VOICE.EN.AWB' in line
  line=next(l for l in (root/'EDF41Compatibility.log').read_text().splitlines() if 'bundle SE ' in l)
  print(line)
  assert ('SE PASS' in line)==se and 'path=./Mods/MissionBundles/EDF41_Standalone/override/SOUND/PC/EDF41_WEAPON_SE.ACB' in line
