from pathlib import Path
import numpy as np
from source_nav_clip_api import patches
from collections import Counter
import json,sys,hashlib
cache,folder,base,out=map(Path,sys.argv[1:5])
prior=json.loads((base/'NAV_PROFILE_CONTACTS.json').read_bytes())['profiles']
ref=json.loads((base/'NAV_PROFILE_RECAST_IR.json').read_bytes())['maps']
all_stats={}
summary=Counter()
for level in sorted(ref):
    stats=json.loads((folder/(level+'.contacts.json')).read_bytes())
    for profile,counts in stats.items():
        key=level+'_'+profile
        ir=ref[level]['variants'][profile]
        if set(stats)!={'HUMAN','BIG'}:raise ValueError(level)
        if counts['faces']!=ir['ir_triangles']:raise ValueError(key)
        paths=[cache/(key+'.npz'),folder/(key+'.patches.npz')]
        if hashlib.sha256(paths[0].read_bytes()).hexdigest()!=prior[key]['sha256'][0]:raise ValueError('Stale IR')
        with np.load(paths[0],allow_pickle=False) as data:offsets=data['offsets']
        with np.load(paths[1],allow_pickle=False) as data:raw=data['raw']
        if level=='SK_VALLEY01':
            g=ir['geometry_check']
            lost={int(offsets[t]+i) for t,i in g['lost_support']}
            bottom={int(offsets[t]+i) for t,i in g['lower_crossing_existing_edges_clear_of_both_bridge_meshes']}
            deckhits=set()
        conflicts=Counter()
        owners=set()
        values=Counter()
        for i,a,labels,points in patches(raw):
            owners.update(abs(x)-1 for x in labels)
            if len(labels)>1:
                for group in ([x for x in labels if x<0],[x for x in labels if x>0]):
                    if len(group)>1:
                        conflicts[tuple(group)]+=float(a)
                        values['conflict_area_m2']+=float(a)
            if level=='SK_VALLEY01' and 312 in labels:deckhits.add(i)
            if a<1.e-8:values['tiny_fragments']+=1
        if level=='SK_VALLEY01':
            if not lost<=deckhits or bottom&deckhits:raise ValueError('Bridge disagreement')
            values.update(bridge_contacts=len(deckhits),verified_loss_hits=len(lost&deckhits),lower_hits=len(bottom&deckhits))
        values['owner_contacts']=len(owners)
        gain=counts.get('obstacle_area',0)-prior[key].get('obstacle_area',0)
        if abs(counts.get('support_area',0)-prior[key].get('support_area',0))>1.e-6 or gain<-.00001:raise ValueError((key,gain))
        values['obstacle_gain_m2']=gain
        summary.update(counts)
        summary.update(values)
        all_stats[key]=dict(counts,**values,conflicting_sets=[list(owners_)+[ar] for owners_,ar in conflicts.most_common()],
            sha256=[hashlib.sha256(f.read_bytes()).hexdigest() for f in paths])
        print(key,values,flush=True)
print(summary)
with out.open('x') as f:json.dump(dict(scope='Convex solids with swept clearance. Mesh surfaces only. Not final assignments.',summary=summary,profiles=all_stats),f,indent=2)



