from pathlib import Path
import sys,json
from collections import Counter
folder,width_path,source,out=map(Path,sys.argv[1:])
width=json.loads(width_path.read_bytes())
world=json.loads(source.read_bytes())
profiles={file.stem:json.loads(file.read_bytes()) for file in sorted(folder.glob('*.json'))}
if set(profiles)!=set(world) or set(profiles)!=set(width) or len(profiles)!=16:raise ValueError('Missing source')
totals=Counter()
for name,row in profiles.items():
    if row['map']!=name or set(row['variants'])!={'HUMAN','BIG'}:raise ValueError(name)
    for profile,rec in row['variants'].items():
        if 'collapsed_wall' in rec:rec['collapsed_input']=rec.pop('collapsed_wall')
        w=width[name][profile]
        if (rec['source']!=w['input'] or rec['source']+rec['collapsed_input']!=world[name][profile]['bake_input']
                or any(rec[k]!=w[k] for k in ('collapsed_input','reversed_wall'))):raise ValueError((name,profile))
        rec['precision']=w
        if name=='SK_VALLEY01':
            g=rec['geometry_check']
            if not g['pass_geometry']:raise ValueError('Bridge failed')
            rec['ir_triangles']=sum(t[1] for t in g['tile_order'])
            rec['tile_order']=g['tile_order']
        if len(rec['tile_order'])!=rec['tiles'] or len(set(t[0] for t in rec['tile_order']))!=rec['tiles']:raise ValueError(name)
        totals.update({k:rec[k] for k in ('source','tiles','ir_triangles','collapsed_input')})
print(totals,max(v.get('max_width_m',0.) for row in width.values() for v in row.values()))
with out.open('x') as f:json.dump(dict(scope='Profile IR only, no modifiers, no file generation',totals=totals,maps=profiles),f,indent=2)

