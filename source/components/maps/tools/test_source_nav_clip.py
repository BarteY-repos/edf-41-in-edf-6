from pathlib import Path
import sys
import numpy as np
from collections import Counter
from source_nav_partition import surface_planes,partition,area
from source_nav_clip_api import Clip,patches

def test(dll):
    rng=np.random.default_rng(4116)
    for k in range(500):
        offset=rng.uniform(-1200,1200,3)
        face=np.array([[0,0,0],[0,.1,3],[3,0,0]])+offset
        contacts=[]
        with Clip(dll,face[None]) as c:
            for j,label in enumerate((3,-2,3,7)):
                tri=rng.uniform(-1,4,(3,3))+offset
                lo,hi=(-.2,.2) if label>0 else (.01,1.7)
                contacts.append((label,surface_planes(tri,lo,hi)))
                c.add(tri[None],label,lo,hi)
            measured=Counter()
            for i,a,ls,v in patches(c.export()):
                if abs(a-area(v))>1.e-9:raise AssertionError(k)
                measured[frozenset(ls)]+=a
        expected=Counter()
        for u in partition(face,contacts):expected[u.labels]+=area(u.vertices)
        if max(abs(expected[x]-measured[x]) for x in set(expected)|set(measured))>1.e-7:
            raise AssertionError((k,measured,expected))
    with Clip(dll,face[None]) as c:
        c.add(face[None],1,0.,0.)
        c.add(face[None],-3,0.,0.)
        if list(patches(c.export()))[0][2]!=(1,-3):raise AssertionError('Mixed')
    print('PASS 500 random projected contact sets and coplanar mixed roles')
    from source_nav_partition import prism,clip
    for k in range(300):
        points=rng.uniform(-2,3,(12,3))+offset
        expected=area(clip(tuple(map(tuple,face)),prism(points,.01,1.7))[0])
        with Clip(dll,face[None]) as c:
            c.solid(points,-12,.01,1.7)
            measured=sum(a for i,a,l,v in patches(c.export()) if l==(-12,))
            if abs(measured-expected)>1.e-7:raise AssertionError((k,measured,expected))
    cube=(np.indices((2,2,2)).reshape(3,-1).T*2.-1)*[5,10,5]
    with Clip(dll,face[None]-offset) as c:
        c.solid(cube,-1,.01,6)
        c.solid(cube+[0,17,0],-2,.01,6)
        if [l for i,a,l,v in patches(c.export())]!=[(-1,)]:raise AssertionError('Interior or overhead')
    print('PASS 300 swept convex contacts, interior and overhead clearance')
if __name__=='__main__':test(Path(sys.argv[1]))



