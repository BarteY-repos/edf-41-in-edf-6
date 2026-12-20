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
for level in sorted(ref):
    row=ref[level]
    mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
    if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
    reader,bodies=e41_bodies(mad)
    objects=list(placements(mac))
    stats={k:Counter() for k in ('HUMAN','BIG')}
    seen={k:set() for k in stats}
    def field(i):
        return field_mac_mad(level,asset(level+'.MAC'),asset(level+'.MAD'),i)
    for batch in world(level,objects,reader,SourceGroups(reader,bodies),field):
        for profile,block in batch.items():
            masks=block.masks
            counts=stats[profile]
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
    result[level]=stats
    print(level,stats['HUMAN']['plain_surface'],stats['BIG']['plain_surface'],flush=True)
if len(result)!=16:raise ValueError('Missing map')
with output.open('x') as out:json.dump(result,out,indent=2)

