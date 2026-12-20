"""Assess overlap of independently addressable MAPB states, without allocating owners."""
from pathlib import Path
import numpy as np
from collections import Counter
import json,sys,hashlib
from source_collision_lifecycle import placements
from build_raw_edf41_missions import ArchiveSet
game,base,out=map(Path,sys.argv[1:])
arch=ArchiveSet(game)
contacts=json.loads((base/'NAV_PROFILE_VOLUMES.json').read_bytes())['profiles']
source=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps']
allrows={}
total=Counter()
for level,row in source.items():
    mac=arch.read('MAP/'+level+'.MAC')
    if hashlib.sha256(mac).hexdigest()!=row['mac_sha256']:raise ValueError(level)
    objs=list(placements(mac))
    children=set(j for o in objs for j in o.collapse_children)
    for profile,spec in row['profiles'].items():
        key=level+'_'+profile
        active=dict(spec['states'])
        counts=Counter()
        records=[]
        for *labels,a in contacts[key]['conflicting_sets']:
            ids=[abs(x)-1 for x in labels]
            entries=[objs[i] for i in ids]
            if len(set(labels))!=len(labels) or not all(i in active for i in ids):raise ValueError(key)
            if all(x>0 for x in labels):role='support'
            elif all(x<0 for x in labels):role='obstacle'
            else:raise ValueError(labels)
            static=[i for i in ids if not objs[i].base_damage_eligible and i not in children]
            linked=any(i in o.collapse_children for i in ids for o in entries)
            mode='linked' if linked else 'all_ineligible' if len(static)==len(ids) else 'some_ineligible' if static else 'direct'
            tag=profile+'_'+role+'_'+mode
            counts[tag+'_m2']+=a
            counts[tag+'_sets']+=1
            records.append([tag,ids,a,[o.asset for o in entries],static])
        total.update(counts)
        allrows[key]=dict(counts=counts,sets=records)
print(total)
with out.open('x') as f:json.dump(dict(scope='Geometric intersections. Eligibility and direct child check only.',totals=total,profiles=allrows),f,indent=2)
