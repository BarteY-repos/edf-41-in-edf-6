from pathlib import Path
import sys,json,hashlib
from collections import Counter
import numpy as np
p,game,bundle,output=map(Path,sys.argv[1:5])
sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib','reference_r338/components/maps/backend')]
from build_raw_edf41_missions import ArchiveSet
from source_nav_groups import SourceGroups
from source_collision_lifecycle import placements
from source_nav_stream import source_blocks,classify
from edf41_source_mad import e41_bodies
archive=ArchiveSet(game)
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
ref=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
result={}
from source_nav_world import world,field_mac_mad
verified=json.loads((bundle/'BUILD_REPORT.json').read_bytes())['files_sha256']
def asset(name):
    rel='override/MAP/'+name
    data=(bundle/'Mods/MissionBundles/EDF41_Standalone'/rel).read_bytes()
    if hashlib.sha256(data).hexdigest()!=verified[rel]:raise ValueError(name)
    return data
for level in ('NW_KOUSOUBLD01','SK_VALLEY01'):
    row=ref[level]
    mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
    if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
    reader,bodies=e41_bodies(mad)
    objects=list(placements(mac))
    stats={k:Counter() for k in ('HUMAN','BIG')}
    seen={k:set() for k in stats}
    def field(i):
        return field_mac_mad(level,asset(level+'.MAC'),asset(level+'.MAD'),i)
    from source_nav_contacts import vertical_hits
    grounds={k:[] for k in stats}
    targets={k:{} for k in stats}
    for batch in world(level,objects,reader,SourceGroups(reader,bodies),field):
        for profile,block in batch.items():
            masks=block.masks
            counts=stats[profile]
            tris=block.triangles
            if masks['plain_surface'].any():grounds[profile].append(tris[masks['plain_surface']])
            if masks['conditional_obstruction'].any():
                i=block.placement
                pivot=np.array(objects[i].position).reshape(1,3)
                obs=tris[masks['conditional_obstruction']]
                lo=obs.min(axis=1)
                hi=obs.max(axis=1)
                ids=np.all((lo[:,[0,2]]<=pivot[:,[0,2]])&(hi[:,[0,2]]>=pivot[:,[0,2]]),axis=1)
                heights=targets[profile].setdefault(i,[])
                for hit,tri,dy in vertical_hits(pivot,obs[ids],10000):
                    heights.extend((-dy).tolist())
            if not np.all(sum(m.astype(int) for m in masks.values())==1):raise ValueError('Masks overlap')
            counts.update({k:int(m.sum()) for k,m in masks.items()})
            if masks['conditional_obstruction'].any() or masks['conditional_support'].any() or masks['standing_wall'].any():
                seen[profile].add(block.placement)
            counts['bake_input']+=len(block.bake_input())
            if block.body is None:counts['field']+=len(block.triangles)
    for profile,counts in stats.items():
        expected={i for i,*rest in row['candidate_owners'][profile]}
        if expected!=seen[profile]:raise ValueError((level,profile,len(expected-seen[profile])))
        if not counts['plain_surface']:raise ValueError('Missing ground')
        counts['active_owners']=len(expected)
        ids=list(targets[profile])
        pivots=np.array([objects[i].position for i in ids])
        surface=np.concatenate(grounds[profile])
        del grounds[profile]
        floors=[set() for i in ids]
        for hit,tri,dy in vertical_hits(pivots,surface,2.5):
            for j,hgt in zip(hit,dy):floors[j].add(round(-float(hgt),5))
        counts['obstacle_centres']=len(ids)
        for i,levels in zip(ids,floors):
            head=1.7 if profile=='HUMAN' else 6.
            if levels:counts['ground_under_pivot']+=1
            if any(any(y+.01<t<y+head for t in targets[profile][i]) for y in levels):
                counts['obstacle_hit_over_ground']+=1
        print(profile,counts,flush=True)
    result[level]=stats
    print(level,stats['HUMAN']['plain_surface'],stats['BIG']['plain_surface'],flush=True)
if len(result)!=2:raise ValueError('Missing map')
with output.open('x') as out:json.dump(result,out,indent=2)

