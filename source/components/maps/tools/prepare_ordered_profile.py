"""Join the final split hierarchy to the active writer. CLI runs preflight only."""
import sys,json,hashlib
from pathlib import Path
import numpy as np
from ordered_nav_binding import read,sha,ordered_source
from active_nav_multitile import bind_source
from profile_nav_topology import reconstruct
from cached_nav_tiles import cached_workers
from build_raw_edf41_missions import ArchiveSet

def prepare(project,game,folder,name,workers=4):
    nav=project/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'
    sys.path[:0]=[str(nav),str(nav.parent/'backend')]
    from fresh_navmesh_multitile_bundle import prepare_tiles
    base=project/'source/components/maps/evidence/active_nav_source_2026_12_11'
    src=ordered_source(base,folder,name)
    level,profile=src['map'],src['profile']
    for ext in ['MAC','MAD']:
        if hashlib.sha256(game.read('MAP/'+level+'.'+ext)).hexdigest()!=src[ext.lower()+'_sha256']:raise ValueError('Different game input')
    suffix='NAVMESH_H' if profile=='HUMAN' else 'NAVMESH'
    proof=read(base/'NAV_ORDERED_PROFILES.json')['profiles'][name]
    expected=read(base/'NAV_BINDING_DRY.json')['profiles'][name]
    order=[[t['uid'],len(t['faces']),t['ordered_ir_sha256']] for t in src['tiles']]
    with cached_workers():
        topology=reconstruct(folder/(name+'.npz'),order,proof['ordered_sha256'],workers)
    count=src['placement_count']
    plan=bind_source(src,level,suffix,count,topology.tiles)
    bound=prepare_tiles(topology.tiles,count,plan,False)
    digest=hashlib.sha256()
    rows=np.asarray(plan.rows,dtype='<u2')
    for tile in bound:
        if tile.clearance_seed is None or tile.source_c_face_indices is None:raise ValueError('Missing active data')
        digest.update(rows[list(tile.source_c_face_indices)].tobytes())
    if digest.hexdigest()!=expected['ordered_rows_sha256']:raise ValueError('Changed C links')
    counts=dict(tiles=len(bound),faces=sum(len(t.ir.faces) for t in bound),
        clusters=sum(len(t.representative_faces) for t in bound),seams=len(topology.seams),
        links=sum(len(s.mesh_connections) for s in topology.seams))
    for k in ('tiles','faces','seams','links'):
        if counts[k]!=proof['verified_counts'][k]:raise ValueError('Changed topology')
    evidence=dict(profile=name,counts=counts,ordered_sha256=proof['ordered_sha256'],ordered_rows_sha256=digest.hexdigest(),
        a=len(plan.a_links),b=len(plan.b_records),c=len(plan.rows),files_generated=False)
    return topology,plan,evidence

def serialize_verified(topology,plan,evidence,approved_profiles):
    """Writer entry only after a complete preflight. Caller is responsible for staging."""
    from fresh_navmesh_multitile_bundle import build_multitile_bundle
    name=evidence['profile']
    if (len(approved_profiles)!=32 or approved_profiles.get(name)!=evidence or
        any(row.get('profile')!=key or row.get('files_generated') is not False for key,row in approved_profiles.items())):
        raise ValueError('Missing complete preflight')
    return build_multitile_bundle(topology.tiles,topology.seams,placement_count=plan.placement_count,
        navmesh_variant='high' if name.endswith('_HUMAN') else 'low',native_neutral_c=False,active=plan)

def main():
    p,game,folder,out=map(Path,sys.argv[1:5])
    arch=ArchiveSet(game)
    for name in sys.argv[5:]:
        dest=out/(name+'.json')
        if dest.exists():continue
        topology,plan,report=prepare(p,arch,folder,name,4)
        if dest.exists():
            if read(dest)!=report:raise ValueError('Non-repeatable hierarchy')
        else:
            with dest.open('x') as stream:json.dump(report,stream,indent=2)
        print(name,report['counts'],flush=True)
        del topology,plan

if __name__=='__main__':main()



