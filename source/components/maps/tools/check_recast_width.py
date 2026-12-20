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
    from source_nav_recast import oriented
    def field(i):return field_mac_mad(level,asset(level+'.MAC'),asset(level+'.MAD'),i)
    stats={k:Counter() for k in ('HUMAN','BIG')}
    for batch in world(level,objects,reader,SourceGroups(reader,bodies),field):
        for profile,block in batch.items():
            t,n,c=oriented(block)
            stats[profile].update(dict(input=len(t),reversed_wall=n,collapsed_input=c))
            if c:
                masks=block.masks
                keep=~(masks['conditional_obstruction']|masks['degenerate'])
                orig=block.triangles[keep]
                r=orig.astype(np.float32)
                lost=~np.any(np.cross(r[:,1]-r[:,0],r[:,2]-r[:,0])!=0,axis=1)
                edges=orig[lost]-np.roll(orig[lost],1,axis=1)
                altitude=np.linalg.norm(np.cross(edges[:,0],edges[:,1]),axis=1)/np.linalg.norm(edges,axis=2).max(1)
                stats[profile]['max_width_m']=max(stats[profile]['max_width_m'],float(altitude.max()))
                stats[profile]['collapsed_walkable']+=int((lost&(masks['plain_surface']|masks['conditional_support'])[keep]).sum())
    result[level]=stats
    print(level,stats,flush=True)
with output.open('x') as out:json.dump(result,out,indent=2)

