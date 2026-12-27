from pathlib import Path
import sys,json,hashlib
from collections import Counter
import numpy as np
p,game,output,dll=map(Path,sys.argv[1:5])
sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib','source/components/maps/collision_backend')]
from build_raw_edf41_missions import ArchiveSet
from source_nav_groups import SourceGroups
from source_collision_lifecycle import placements
from source_nav_stream import source_blocks,classify,has_deck,support_reach
from edf41_source_mad import e41_bodies
archive=ArchiveSet(game)
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
ref=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
result={}
from source_nav_clip_api import Clip,patches
from contextlib import ExitStack
from active_nav_multitile import tile_key
from types import SimpleNamespace
import struct
expected=json.loads((base/'NAV_PROFILE_RECAST_IR.json').read_bytes())['maps']
from source_nav_pieces import registered_pieces
target=Path(sys.argv[5])
for level in sys.argv[6:] or sorted(ref):
    row=ref[level]
    mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
    if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
    reader,bodies=e41_bodies(mad)
    objects=list(placements(mac))
    groups=SourceGroups(reader,bodies)
    resolve=source_blocks(reader,groups)
    volume=registered_pieces(reader,groups,'registered')
    metrics={profile:Counter() for profile in row['candidate_owners']}
    states={k:{i:state for i,state,_ in v} for k,v in row['candidate_owners'].items()}
    report={}
    with ExitStack() as stack:
        indexes={}
        for profile in states:
            key=level+'_'+profile
            tris=[]
            with np.load(output/(key+'.npz'),allow_pickle=False) as src:
                for uid,count,digest in expected[level]['variants'][profile]['tile_order']:
                    vertices,faces=src[f'v{uid}'],src[f'f{uid}']
                    h=hashlib.sha256(struct.pack('<III',uid,len(vertices),len(faces)))
                    h.update(vertices.tobytes())
                    h.update(np.column_stack((np.full(len(faces),3,np.int32),faces)).astype('<i4').tobytes())
                    if len(faces)!=count or h.hexdigest()!=digest:raise ValueError('Stale tile')
                    tris.append(vertices[faces])
            indexes[profile]=stack.enter_context(Clip(dll,np.concatenate(tris)))
        for i in sorted(set.union(*(set(st) for st in states.values()))):
            obj=objects[i]
            t=None
            for profile,st in states.items():
                if i not in st:continue
                deck=has_deck(level,obj,profile)
                if deck or (profile=='HUMAN' and st[i]==1):
                    if t is None:t=np.concatenate([t for body,part,t in resolve(obj)])
                    mask=classify(t,obj.position[1],st[i],profile,deck)['conditional_support']
                    if mask.any():
                        reach=support_reach(level,obj,profile)
                        indexes[profile].add(t[mask],i+1,-reach,reach)
                else:
                    hi=1.7 if profile=='HUMAN' else 6.
                    for body,solid,points in volume(obj):
                        if solid:
                            ok=indexes[profile].solid(points,-i-1,.01,hi)
                            metrics[profile]['swept_solids' if ok else 'zero_projection']+=1
                        else:
                            indexes[profile].add(points,-i-1,.01,hi)
                            metrics[profile]['mesh_triangles']+=len(points)
        for profile,index in indexes.items():
            raw=index.export()
            labels=[set() for i in index.area]
            stats=metrics[profile]
            for i,a,l,pts in patches(raw):
                labels[i].add(l)
                stats['patches']+=1
                if any(x>0 for x in l):stats['support_area']+=float(a)
                if any(x<0 for x in l):stats['obstacle_area']+=float(a)
            for sets in labels:
                if sets=={()}:stats['outside']+=1
                elif len(sets)>1:stats['partial']+=1
                else:stats['uniform_contact']+=1
                if any(sum(x>0 for x in l)>1 or sum(x<0 for x in l)>1 for l in sets):stats['conflict']+=1
                if any(any(x>0 for x in l) and any(x<0 for x in l) for l in sets):stats['mixed']+=1
            key=level+'_'+profile
            with (target/(key+'.patches.npz')).open('xb') as f:np.savez_compressed(f,raw=raw)
            stats['faces']=len(index.area)
            report[profile]=dict(stats)
            print(key,stats,flush=True)
    with (target/(level+'.contacts.json')).open('x') as out:json.dump(report,out,indent=2)



