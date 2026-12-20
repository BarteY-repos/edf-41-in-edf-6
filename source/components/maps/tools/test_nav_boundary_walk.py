"""Reconstruct the validated, ordered profile IR and cluster hierarchy without serialization."""
import math,sys,json,hashlib
import numpy as np
from pathlib import Path
from types import SimpleNamespace
from active_nav_multitile import tile_key

def reconstruct(path,order,digest,workers):
    from fresh_navmesh_ir import BakeOptions,_finish_ir
    from fresh_navmesh_streaming_auto import build_auto_streaming
    if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('Stale IR archive')
    irs=[]
    with np.load(path,allow_pickle=False) as src:
        for uid,n,key in order:
            v,f=src[f'v{uid}'],src[f'f{uid}']
            if uid!=len(irs) or f.shape!=(n,3) or f.min()<0 or f.max()>=len(v):raise ValueError(uid)
            t=v[f]
            norm=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
            if not np.all(norm[:,1]>0):raise ValueError('Non-upward triangle')
            norm/=np.linalg.norm(norm,axis=1)[:,None]
            rows=[(tuple(face),tuple(normal),math.degrees(math.acos(min(1.,normal[1])))) for face,normal in zip(f.tolist(),norm.tolist(),strict=True)]
            ir=_finish_ir(tuple(map(tuple,v.tolist())),rows,options=BakeOptions(),source_triangle_count=n,
                source_face_count=n,source_topology='triangles',rejected_slope=0)
            if tile_key(SimpleNamespace(ir=ir,uid=uid))!=key:raise ValueError(('Tile mismatch',uid))
            irs.append(ir)
        links=list(map(tuple,src['links'].tolist()))
    import fresh_navmesh_clearance as clear
    from nav_boundary_api import make_walk
    import os
    count=0
    for i in sorted(range(len(irs)),key=lambda j:len(irs[j].faces))[::8]+[max(range(len(irs)),key=lambda j:len(irs[j].faces))]:
        ir=irs[i]
        fast=make_walk(ir,Path(os.environ['EDF_BOUNDARY_DLL']))
        by=clear._face_edges(ir)
        for j in range(0,len(ir.faces),max(1,len(ir.faces)//100)):
            for d in (1.,10.):
                a=clear.gather_boundary_segments(ir,j,d,by_face=by)
                b=fast(ir,j,d,by_face=by)
                if a!=b:raise ValueError((i,j,d,a[:2],b[:2]))
                count+=1
        print(i,len(ir.faces),count,flush=True)
def main():
    p,cache,out=map(Path,sys.argv[1:4])
    nav=p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'
    sys.path[:0]=[str(nav),str(nav.parent/'backend')]
    base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
    maps=json.loads((base/'NAV_PROFILE_RECAST_IR.json').read_bytes())['maps']
    profiles=json.loads((base/'NAV_PROFILE_VOLUMES.json').read_bytes())['profiles']
    for name in sys.argv[4:] or sorted(profiles):
        level,profile=name.rsplit('_',1)
        if (out/(name+'.json')).exists():continue
        order=maps[level]['variants'][profile]['tile_order']
        digest=profiles[name]['sha256'][0]
        if (cache/(name+'.json')).exists():
            ordered=json.loads((cache/(name+'.json')).read_bytes())
            graph=(cache.parent/'graph21'/(name+'.json')).read_bytes()
            if hashlib.sha256(graph).hexdigest()!=ordered['graph_sha256']:raise ValueError('Graph mismatch')
            order=json.loads(graph)['order']
            digest=ordered['ordered_sha256']
        top=reconstruct(cache/(name+'.npz'),order,digest,4)

if __name__=='__main__':main()





