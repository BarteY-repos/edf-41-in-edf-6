import sys,random
from pathlib import Path
nav=Path(sys.argv[1])/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'
sys.path[:0]=[str(nav),str(nav.parent/'backend')]
from fresh_navmesh_clearance import BoundarySegment,find_mcp,ClearanceProfile
from nav_mcp_api import mcp
rng=random.Random(47908)
for i in range(5000):
    base=rng.uniform(-1800.,1800.)
    scale=rng.choice([.00001,.001,1,3,10,20,100])
    def p():return tuple(base+scale*rng.uniform(-1,1) for _ in range(2))
    a,b=p(),p()
    walls=[BoundarySegment(p(),p()) for _ in range(rng.randrange(16))]
    if i%7==0:walls.append(BoundarySegment(a,b))
    if i%11==0:walls.append(BoundarySegment(a,a))
    if i%13==0:walls+=walls
    profile=ClearanceProfile()
    result=mcp(a,b,walls,profile)
    ref=find_mcp(a,b,walls,profile)
    if ref!=result:raise ValueError((i,ref,result))
print('5000 MCP results exactly equal')

