from pathlib import Path
import sys,json,hashlib
from collections import Counter
from source_collision_lifecycle import placements
from build_raw_edf41_missions import ArchiveSet
game,base,out=map(Path,sys.argv[1:])
archive=ArchiveSet(game)
ab=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())
rows=[]
for level,row in ab['maps'].items():
    if not any(row['choice_sensitive'].values()):continue
    mac=archive.read('MAP/'+level+'.MAC')
    if hashlib.sha256(mac).hexdigest()!=row['mac_sha256']:raise ValueError(level)
    objects=list(placements(mac))
    children=set(i for obj in objects for i in obj.collapse_children)
    for profile,values in row['choice_sensitive'].items():
        states={i:s for i,s,y in row['candidate_owners'][profile]}
        stats=Counter()
        for i,lo,hi in values:
            o=objects[i]
            stats[o.asset,o.max_durability,i in children,states[i]]+=1
        for keys,count in sorted(stats.items()):
            rows.append([level,profile,*keys,count])
            print(rows[-1])
if sum(x[-1] for x in rows)!=534:raise ValueError('Roster')
with out.open('x') as f:json.dump(dict(columns=['map','profile','asset','max_durability','child','state','count'],rows=rows),f,indent=2)
