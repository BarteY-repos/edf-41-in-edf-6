"""Join the final ordered graph to source roles and field material evidence without writing game assets."""
import os,sys,json,hashlib
from pathlib import Path
from collections import Counter
import numpy as np
p,cache,graphs,roles,fields,dest,*roots=map(Path,sys.argv[1:])
nav=p/'source/components/maps/nav_backend'
sys.path[:0]=[str(nav),str(nav.parent/'backend')]
from subdivision_graph import graph
from active_nav_multitile import tile_key,validate_live_pair,plan_owners
from source_nav_contacts import vertical_hits
from source_nav_layout import verify_layout
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
def load(path):return json.loads(path.read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
layout=load(base/'NAV_SOURCE_SLOT_LAYOUT.json')
volumes=load(base/'NAV_PROFILE_VOLUMES.json')['profiles']
heights=load(base/'NAV_CONVERTED_HEIGHTS.json')['maps']
deck=load(base/'NAV_VALLEY_SPLIT_IR.json')
def run(name):
    level,profile=name.rsplit('_',1)
    proven=load(graphs/(name+'.json'))
    data=load(roles/(name+'.json'))
    root=next(r for r in roots if (r/(name+'.json')).exists())
    split=load(root/(name+'.json'))
    if split['inputs']!=volumes[name]['sha256'] or not split['sha256']==data['split']==proven['split']:raise ValueError('Stale split')
    g=graph(cache,root,name)
    order=[[t.uid,len(t.ir.faces),tile_key(t)] for t in g.tiles]
    if order!=proven['order']:raise ValueError('Mismatched final IR')
    row=layout['maps'][level]
    spec=heights[level][profile]
    placement_count=row['profiles'][profile]['counts']['placements']
    verify_layout(dict(spec,map=level,profile=profile,mac_sha256=row['mac_sha256'],mad_sha256=row['mad_sha256'],placement_count=placement_count),layout)
    links,records=plan_owners(placement_count,spec['owners'],spec['reserved_mapb'])
    ids={tuple(group):i for i,group in enumerate(split['labelsets'])}
    if len(ids)!=len(data['assignments']):raise ValueError('Bad label table')
    overrides=dict(data['support_overrides'])
    if len(overrides)!=len(data['support_overrides']) or None in overrides.values():raise ValueError('Unresolved support')
    selected=set()
    lower=set()
    if level=='SK_VALLEY01':
        proof=deck['variants'][profile]['geometry_check']
        if not proof['pass_geometry'] or order!=proof['tile_order']:raise ValueError('Stale Valley')
        selected=set(map(tuple,proof['lost_support']))
        lower=set(map(tuple,proof['lower_crossing_existing_edges_clear_of_both_bridge_meshes']))
    xyz=[]
    owner=[]
    payload={}
    offsets=[0]
    counts=Counter()
    for tile,groups,children in zip(g.tiles,g.labels,g.child_rows,strict=True):
        uid=tile.uid
        verts=np.array(tile.ir.vertices,dtype='<f8')
        faces=np.array([f.vertices for f in tile.ir.faces],dtype='<i4')
        payload['v'+str(uid)]=verts
        payload['f'+str(uid)]=faces
        xyz.append(verts[faces].mean(1))
        offsets.append(offsets[-1]+len(faces))
        if len(groups)!=len(faces):raise ValueError('Role count')
        for i,(labels,index) in enumerate(zip(groups,children,strict=True)):
            s,o=data['assignments'][ids[tuple(labels)]]
            positive=[x-1 for x in labels if x>0 and not(level=='SK_VALLEY01' and x==312)]
            negative=[-x-1 for x in labels if x<0]
            if len(positive)>1:s=overrides.pop(index)
            if (s not in (positive or [None]) or o!=min(negative,default=None)):raise ValueError('Non-source role')
            on_deck=(uid,i) in selected
            if on_deck:
                if s is not None:raise ValueError('Deck overlap')
                s=311
            if (uid,i) in lower and (s==311 or o is not None):raise ValueError('Lower path blocked')
            a,b=[0 if x is None else links[x] for x in (s,o)]
            validate_live_pair(profile,(records[a][0],records[b][0]),on_deck)
            counts['mixed' if a and b else 'support_only' if a else 'obstruction_only' if b else 'no_active_contact']+=1
            owner.append([-1 if x is None else x for x in (s,o)])
    if overrides:raise ValueError('Unused support decision')
    pairs=[(s.a_tile,e.a_face,e.a_local_edge,s.b_tile,e.b_face,e.b_local_edge) for s in g.seams for e in s.mesh_connections]
    payload['links']=np.array(pairs,'<i4').reshape(-1,6)
    payload['offsets']=np.array(offsets,'<i4')
    payload['mapb']=np.array(owner,'<i4')
    points=np.concatenate(xyz)
    del g,xyz,owner
    mat=fields/(level+'.npz')
    mask=np.zeros(len(points),'u1')
    if mat.exists():
        if sha(mat)!=load(mat.with_suffix('.json'))['sha256']:raise ValueError('Stale field')
        with np.load(mat,allow_pickle=False) as rec:t,c=rec['t'],rec['c']
        for pi,ti,dy in vertical_hits(points,t,.2):
            np.bitwise_or.at(mask,pi,1<<np.where(c[ti]<0,3,c[ti]))
    payload['material_bits']=mask
    counts.update(tiles=len(order),faces=len(points),links=len(pairs),deck=len(selected))
    if counts['faces']!=proven['counts']['faces']:raise ValueError('Lost rows')
    out=dest/(name+'.npz')
    with out.open('xb') as f:np.savez_compressed(f,**payload)
    hit=dict(enumerate(np.bincount(mask,minlength=16).tolist()))
    info=dict(counts=counts,material_contact_mask=hit,ordered_sha256=sha(out),source_split=split['sha256'],roles_sha256=sha(roles/(name+'.json')),graph_sha256=sha(graphs/(name+'.json')))
    with out.with_suffix('.json').open('x') as f:json.dump(info,f,indent=2)
    print(name,counts,flush=True)
for path in sorted(roles.glob('*.json')):
    if os.environ.get('EDF_NAV_PROFILE',path.stem)==path.stem and not (dest/path.name).exists():run(path.stem)
