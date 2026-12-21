"""Cache constant calculations only for one immutable tile per spawned worker."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from contextlib import contextmanager

def cached_tile(arg):
    import fresh_navmesh_cluster as cl
    import fresh_navmesh_graph_cost as gc
    from fresh_navmesh_streaming_auto import make_auto_tile
    ir,uid=arg
    import fresh_navmesh_clearance as clear
    from nav_boundary_api import make_walk
    from pathlib import Path
    import os
    gather=clear.gather_boundary_segments
    fast=make_walk(ir,Path(os.environ['EDF_BOUNDARY_DLL'])) if 'EDF_BOUNDARY_DLL' in os.environ else gather
    find=clear.find_mcp
    optimized=find
    if 'EDF_BOUNDARY_DLL' in os.environ and Path(os.environ['EDF_BOUNDARY_DLL']).with_name('nav_mcp.pyd').exists():
        from nav_mcp_api import mcp
        optimized=mcp
    original=cl._portal_transition_cost
    starts=gc._face_edge_starts
    validate=type(ir).validate
    validate(ir)
    offsets=starts(ir)
    costs={}
    def portal(mesh,centres,normals,i,j,e,base):
        if mesh is not ir:return original(mesh,centres,normals,i,j,e,base)
        if e not in costs:costs[e]=original(mesh,centres,normals,i,j,e,0.)
        return cl._fadd(base,costs[e])
    try:
        clear.find_mcp=optimized
        clear.gather_boundary_segments=fast
        cl._portal_transition_cost=portal
        gc._face_edge_starts=lambda mesh:offsets if mesh is ir else starts(mesh)
        type(ir).validate=lambda mesh:None if mesh is ir else validate(mesh)
        answer=make_auto_tile(ir,uid)
    finally:
        clear.find_mcp=find
        clear.gather_boundary_segments=gather
        cl._portal_transition_cost=original
        gc._face_edge_starts=starts
        type(ir).validate=validate
    validate(ir)
    return answer

def persisted(arg):
    import os,json,hashlib,gzip
    from pathlib import Path
    from types import SimpleNamespace
    from dataclasses import asdict
    from active_nav_multitile import tile_key
    from fresh_navmesh_multitile import TileSpec
    from fresh_navmesh_clearance import ClearanceSeedData,ClearanceProfile
    ir,uid=arg
    if 'EDF_TILE_CACHE' not in os.environ:return cached_tile(arg)
    key=tile_key(SimpleNamespace(ir=ir,uid=uid))
    file=Path(os.environ['EDF_TILE_CACHE'])/(key+'.json.gz')
    fresh=None
    if not file.exists():
        fresh=cached_tile(arg).tile
        payload=dict(key=key,clusters=fresh.cluster_indices,faces=fresh.representative_faces,
            positions=fresh.representative_positions,costs=[[i,j,x] for (i,j),x in fresh.internal_graph_costs.items()],
            seed=asdict(fresh.clearance_seed))
        blob=json.dumps(payload,allow_nan=False,separators=(',',':')).encode()
        tmp=file.with_suffix('.'+str(os.getpid())+'.tmp')
        with gzip.open(tmp,'xb',compresslevel=2) as stream:
            stream.write(hashlib.sha256(blob).digest()+blob)
        # Windows rename is exclusive. A worker may already be reading the winner.
        try:tmp.rename(file)
        except (FileExistsError,PermissionError):
            if not file.is_file():raise
            with gzip.open(file,'rb') as winner:
                if winner.read()!=hashlib.sha256(blob).digest()+blob:raise ValueError('Different concurrent tile')
            tmp.unlink()
    with gzip.open(file,'rb') as stream:
        digest=stream.read(32)
        blob=stream.read()
    if digest!=hashlib.sha256(blob).digest():raise ValueError('Corrupt tile cache')
    d=json.loads(blob)
    if d['key']!=key:raise ValueError('Stale tile cache')
    seed=d['seed']
    seed['profile']=ClearanceProfile(**seed['profile'])
    for k in ['face_offsets','edge_pair_clearances','vertex_clearances']:seed[k]=tuple(seed[k])
    seed['mcp_data']=tuple(map(tuple,seed['mcp_data']))
    tile=TileSpec(uid,ir,tuple(d['clusters']),tuple(d['faces']),{(i,j):x for i,j,x in d['costs']},
        tuple(map(tuple,d['positions'])),ClearanceSeedData(**seed))
    tile.validate()
    if fresh is not None and tile!=fresh:raise ValueError('Lossy cache')
    return SimpleNamespace(tile=tile)

def batch(irs,*,workers=1):
    if not irs or type(workers)!=int or not 1<=workers<=8:raise ValueError('Bad tile set')
    if workers==1:
        # The profiles run in parallel already: no second process, no copies of the tiles between processes.
        return tuple(persisted((ir,i)) for i,ir in enumerate(irs))
    tasks=sorted(((ir,i) for i,ir in enumerate(irs)),key=lambda t:-len(t[0].faces))
    with ProcessPoolExecutor(max_workers=min(workers,len(irs)),mp_context=get_context('spawn')) as pool:
        return tuple(sorted(pool.map(persisted,tasks),key=lambda answer:answer.tile.uid))

@contextmanager
def cached_workers():
    import fresh_navmesh_streaming_auto as auto
    old=auto.make_auto_tiles
    try:
        auto.make_auto_tiles=batch
        yield
    finally:auto.make_auto_tiles=old







