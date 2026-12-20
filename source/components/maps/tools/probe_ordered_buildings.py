"""Destruction scenario on the authored graph, not an engine simulation."""
from pathlib import Path
import numpy as np,sys,json,hashlib
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from build_raw_edf41_missions import ArchiveSet
from source_collision_lifecycle import placements
from active_nav_multitile import plan_owners
game,base,folder,out=map(Path,sys.argv[1:])
level='NW_KOUSOUBLD01'
maps=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps'][level]
raw=ArchiveSet(game).read('MAP/'+level+'.MAC')
assert hashlib.sha256(raw).hexdigest()==maps['mac_sha256']
obj=list(placements(raw))
states=[dict(s['states']) for s in maps['profiles'].values()]
ids=[p.index for p in obj if p.base_damage_eligible and '_map_bd' in p.asset.casefold() and all(d.get(p.index)==1 for d in states)]
centres=np.array([obj[i].position for i in ids])
d,idx=cKDTree(centres).query(centres,k=5)
chosen=[ids[i] for i in idx[d[:,-1].argmin()]]
foot=[dict(id=i,position=obj[i].position,asset=obj[i].asset) for i in chosen]
print(foot)
records={}
for profile in ['HUMAN','BIG']:
    spec=json.loads((base/'NAV_CONVERTED_HEIGHTS.json').read_bytes())['maps'][level][profile]
    links,rows=plan_owners(len(obj),spec['owners'],spec['reserved_mapb'])
    name=level+'_'+profile
    archive=folder/(name+'.npz')
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    assert digest==json.loads((base/'NAV_ORDERED_PROFILES.json').read_bytes())['profiles'][name]['ordered_sha256']
    edges=[]
    areas=[]
    with np.load(archive,allow_pickle=False) as data:
        a,b=data['mapb'].T
        offsets=data['offsets']
        for k,start in enumerate(offsets[:-1]):
            v=data['v'+str(k)]
            f=data['f'+str(k)]
            xyz=v[f]
            areas.extend(np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0])[:,1]*.5)
            lookup={}
            for fi,tri in enumerate(f.tolist(),int(start)):
                for i,x in enumerate(tri):
                    y=tri[(i+1)%3]
                    if (y,x) in lookup:edges.append((fi,lookup.pop((y,x))))
                    else:lookup[x,y]=fi
        for u,i,_,v,j,_ in data['links']:edges.append((offsets[u]+i,offsets[v]+j))
    area=np.asarray(areas)
    x,y=np.array(edges).T
    gone=set()
    results=[]
    for owner in [None]+chosen:
        if owner is not None:
            pending=[owner]
            while pending:
                i=pending.pop()
                if i in gone:continue
                gone.add(i)
                pending.extend(obj[i].collapse_children)
        active=~np.isin(a,list(gone))&((b<0)|np.isin(b,list(gone)))
        keep=active[x]&active[y]
        g=coo_matrix((np.ones(int(keep.sum()),'u1'),(x[keep],y[keep])),shape=(len(a),len(a)))
        _,comp=connected_components(g,directed=False)
        largest=np.bincount(comp[active],weights=area[active]).argmax()
        if owner is None:initial=active
        opened=active&~initial
        lost=initial&~active
        step=dict(mapb=owner,slot=links[owner] if owner is not None else None,gone=sorted(gone),
            opened=int(opened.sum()),lost=int(lost.sum()),opened_m2=float(area[opened].sum()),lost_m2=float(area[lost].sum()),
            opened_main_m2=float(area[opened&(comp==largest)].sum()),main_m2=float(area[active&(comp==largest)].sum()))
        results.append(step)
        print(profile,owner,step['slot'],len(gone),*[round(step[k],2) for k in ('opened_m2','lost_m2','opened_main_m2','main_m2')])
    records[profile]=dict(sha256=digest,steps=results)
with out.open('x') as stream:json.dump(dict(map=level,buildings=foot,profiles=records,scope='Source adjacency and projected areas. Assume intact support required, intact obstruction blocks, recursive MAPB child collapse. No NPC or runtime result.'),stream,indent=2)

