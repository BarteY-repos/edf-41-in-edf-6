from pathlib import Path
import sys,json,hashlib
p,game,cache,folder,suite,out=map(Path,sys.argv[1:7])
u=p/'upstream_nav_2026_12_10'
nav=p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'
base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
sys.path[1:1]=[str(u/'pylib'),str(u),str(p/'source/components/maps/tools'),str(nav),str(suite)]
import edf6native,import_navmesh
from build_raw_edf41_missions import ArchiveSet
from valley_bridge_nav_input import original_bridge_collision
from check_valley_ir import check
import audit_source_nav_recast_full_sk
sys.path.insert(0,str(nav.parent/'backend'))
before=sys.path.copy()
import native_object_nav
sys.path[:]=before
sys.path.insert(0,str(nav))
from subdivision_graph import graph
from active_nav_multitile import bind_valley_support
level='SK_VALLEY01'
archive=ArchiveSet(game)
mac,mad=(archive.read('MAP/'+level+'.'+e) for e in ('MAC','MAD'))
ref=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps'][level]
if [hashlib.sha256(x).hexdigest() for x in (mac,mad)]!=[ref[k+'_sha256'] for k in ('mac','mad')]:raise ValueError(level)
registration=json.loads((base/'NVMD_EDF41_MODEL_AND_WRECK_POSE_REPLAY.json').read_bytes())
bridge=original_bridge_collision(mac,mad,registration)
report=dict(map=level,variants={})
for profile in ('HUMAN','BIG'):
    key=level+'_'+profile
    top=graph(cache,folder,key)
    top.clip_dll=Path(sys.argv[7])
    cfg=vars(import_navmesh.BakeConfig(large=profile=='BIG',agent_max_slope=50.,max_threads=4).resolved(2000.))
    routes=check(None,profile,cfg,bridge,mac,prepared=top)
    if not routes['pass_geometry']:raise ValueError('Bridge failed')
    from collections import Counter
    gap=Counter(tuple(top.labels[uid][i]) for uid,i in routes['lost_support'] if 312 not in top.labels[uid][i])
    print('Bound',cfg['cell_height'],'differences',gap,flush=True)
    routes['lost_without_initial_label']=[[uid,i,top.labels[uid][i]] for uid,i in routes['lost_support'] if 312 not in top.labels[uid][i]]
    routes['lost_with_other_support']=[[uid,i] for uid,i in routes['lost_support'] if any(x>0 and x!=312 for x in top.labels[uid][i])]
    if routes['lost_with_other_support']:raise ValueError('Competing support')
    for uid,i in routes['lower_crossing_existing_edges_clear_of_both_bridge_meshes']:
        if 312 in top.labels[uid][i]:raise ValueError('Lower path contact')
    info=json.loads((folder/(key+'.json')).read_bytes())
    del info['labelsets']
    report['variants'][profile]=dict(geometry_check=routes,split=info)
    del top
with out.open('x') as f:json.dump(report,f,indent=2)




