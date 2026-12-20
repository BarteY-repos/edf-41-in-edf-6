"""Extract the three convex hulls of the actual 4.1 shield for a local build."""
import hk2014 as h,sys,math,hashlib
from pathlib import Path
data=Path(sys.argv[1]).read_bytes()
t=h.read(data)
body,=[o for o in t.objects if o.type.name=='hkpRigidBody' and o['name']=='RagDollProxys.gun_shield']
parts=t.objects[body['collidable']['shape']-1]['childInfo']
assert len(parts)==3
out=['// Generated from RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT '+hashlib.sha256(data).hexdigest()]
for i,part in enumerate(parts):
 shape=t.objects[part['shape']-1]
 assert shape.type.name=='hkpConvexVerticesShape'
 planes=shape['planeEquations']
 assert len(planes)>3
 out.append('inline constexpr float hull%d[][4]={'%i)
 for plane in planes:
  assert all(map(math.isfinite,plane))
  vertices=[(*row[j::4],1) for row in shape["rotatedVertices"] for j in range(4)][:shape["numVertices"]]
  err=max(sum(v*w for v,w in zip(plane,p)) for p in vertices)
  if err>0.001:
   # One lower panel plane cuts the authored convex vertices. Use its support distance.
   assert i==2 and abs(err-1.168059)<.00001
   plane=(*plane[:3],plane[3]-err)
  assert max(sum(v*w for v,w in zip(plane,p)) for p in vertices)<.001
  out.append('    {'+','.join(repr(v)+'f' for v in plane)+'},')
 out.append('};')
 out.append("inline constexpr float radius%d=%sf;"%(i,shape["radius"]))
 print(i,len(planes),shape['radius'])
Path(sys.argv[2]).write_text('\n'.join(out)+'\n')


