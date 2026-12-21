"""Recheck tile ordering, child-to-parent ownership and profile seams. No game files."""
from pathlib import Path
import os,sys,json,hashlib
from collections import Counter
import numpy as np
p,cache,dest,*roots=map(Path,sys.argv[1:])
nav=p/'source/components/maps/nav_backend'
sys.path[:0]=[str(nav),str(nav.parent/'backend')]
from subdivision_graph import graph
from active_nav_multitile import tile_key,validate_live_pair
from source_nav_layout import plan_slots
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
slots=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps']
ref=json.loads((base/'NAV_PROFILE_VOLUMES.json').read_bytes())['profiles']
valley=json.loads((base/'NAV_VALLEY_SPLIT_IR.json').read_bytes())
for name,metadata in sorted(ref.items()):
    if os.environ.get('EDF_NAV_PROFILE',name)!=name:continue
    paths=[folder for folder in roots if (folder/(name+'.json')).exists()]
    if not paths or (dest/(name+'.json')).exists():continue
    level,profile=name.rsplit('_',1)
    layout=slots[level]['profiles'][profile]
    states=dict(layout['states'])
    links,_=plan_slots(layout['counts']['placements'],states,layout['reserved_mapb'])
    folder=paths[0]
    split=json.loads((folder/(name+'.json')).read_bytes())
    if split['inputs']!=metadata['sha256']:raise ValueError('Stale split')
    try:
        g=graph(cache,folder,name)
    except Exception as err:
        print(name,type(err).__name__,str(err)[:200],flush=True)
        continue
    info=Counter()
    deck=set()
    order=[[t.uid,len(t.ir.faces),tile_key(t)] for t in g.tiles]
    if level=='SK_VALLEY01':
        proof=valley['variants'][profile]['geometry_check']
        if proof['tile_order']!=order:raise ValueError('Stale Valley')
        deck=set(map(tuple,proof['lost_support']))
    for uid,rows in enumerate(g.labels):
        for i,labels in enumerate(rows):
            support=[x-1 for x in labels if x>0 and not(level=='SK_VALLEY01' and x==312)]
            obstruction=[-x-1 for x in labels if x<0]
            is_deck=(uid,i) in deck
            if is_deck:support.append(311)
            if any(links[x]==65535 for x in support+obstruction):raise ValueError('Inactive owner')
            if max(len(support),len(obstruction))>1:info['overlap']+=1
            if support and obstruction:info['mixed']+=1
            if support:info['support']+=1
            if obstruction:info['obstruction']+=1
            if not support and not obstruction:info['without_owner']+=1
            for s in support or [None]:
                for o in obstruction or [None]:
                    validate_live_pair(profile,(states.get(s,0),states.get(o,0)),is_deck)
    info.update(faces=sum(x[1] for x in order),tiles=len(order),seams=len(g.seams),links=sum(len(s.mesh_connections) for s in g.seams))
    print(name,info,flush=True)
    with (dest/(name+'.json')).open('x') as f:json.dump(dict(counts=info,order=order,split=split['sha256']),f)
    del g
