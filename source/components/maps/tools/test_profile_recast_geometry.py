"""Offline regression for collision roles and flat roofs, no game output."""
from pathlib import Path
import sys,ctypes,hashlib
import numpy as np
p=Path(sys.argv[1])
u=p/'upstream_nav_2026_12_10'
sys.path[:0]=[str(u/'pylib'),str(p/'source/components/maps/pylib')]
import import_navmesh,edf6native
from source_nav_world import SurfaceBlock
from source_nav_stream import classify
from source_nav_recast import inputs
from source_nav_contacts import vertical_hits
dll=u/'navbake_research.dll'
if hashlib.sha256(dll.read_bytes()).hexdigest()!='a9b5abe8042b63c964dfacee712101ed44dbb1ad1a92b3633e72bb7fca02e52b':raise ValueError('Changed Recast')
lib=ctypes.CDLL(str(dll))
for symbol in ('edf6_navbake_tiles','edf6_navbake_free'):
    fn=getattr(lib,symbol)
    fn.restype,fn.argtypes=edf6native._PROTOTYPES[symbol]
edf6native._LIB=False

def plane(x,z,w,h,y):
    a=np.array([[x,y,z],[x,y,z+h],[x+w,y,z+h],[x+w,y,z]],float)
    return a[[[0,1,2],[0,2,3]]]

def blocks(deck):
    for i in range(6):
        tris=plane(-50,-20,100,40,0) if not i else plane(-46+18*(i-1),-8,14,16,10)
        yield {p:SurfaceBlock(i,i,None,tris,classify(tris,0,int(i>0),p,deck and i>0)) for p in ('HUMAN','BIG')}

def evaluate(deck):
    for profile,v,t,stats in inputs(blocks(deck)):
        edf6native._LIB=lib
        try:nav=import_navmesh.bake_triangles(v,t,config=import_navmesh.BakeConfig(large=profile=='BIG',agent_max_slope=50.,max_threads=2))
        finally:edf6native._LIB=False
        tris=[]
        for section in nav.sections:
            for j,n in zip(section.poly_starts,section.poly_nverts):
                ring=section.vertices[section.edge_a[j:j+n]]
                tris.extend([[ring[0],a,b] for a,b in zip(ring[1:],ring[2:])])
        probes=np.array([[x,y,0] for y in (0,10) for x in range(-39,34,18)])
        found=set()
        for hit,tri,dy in vertical_hits(probes,tris,.3):found.update(hit.tolist())
        expected=set(range(10 if deck else 5))
        if found!=expected:raise AssertionError((profile,deck,found))
        print(profile,'deck' if deck else 'roof',sorted(found))
evaluate(False)
evaluate(True)

