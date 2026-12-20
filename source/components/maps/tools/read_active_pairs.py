"""Second reader for actual file pairs. Compare all raw face ids to ordered binding fingerprints."""
from pathlib import Path
from collections import Counter
import json,sys,struct,hashlib
import numpy as np
from hktag import Tag
from active_nav_multitile import plan_owners
from ordered_nav_binding import read
def sha(data):return hashlib.sha256(data).hexdigest()
def scan(base,folder,name,expected,slots,heights):
    level,profile=name.rsplit('_',1)
    report=read(folder/(name+'.json'))
    files={}
    for file,h in report['hashes'].items():
        data=(folder/file).read_bytes()
        if sha(data)!=h:raise ValueError(file)
        files[Path(file).suffix]=data
    raw,data=files['.NVMD'],files['.HKT']
    u=struct.unpack_from('<11I',raw)
    a=np.frombuffer(raw,'<H',u[2],u[4])
    b=np.frombuffer(raw,'<2I',u[5],u[6])
    c=np.frombuffer(raw,'<3H',u[7],u[8])
    d=np.frombuffer(raw,'<I',u[10],u[9])
    spec=heights[level][profile]
    links,rows=plan_owners(slots[level]['profiles'][profile]['counts']['placements'],spec['owners'],spec['reserved_mapb'])
    if a.tolist()!=list(links) or b.tobytes()!=b''.join(struct.pack('<If',*r) for r in rows):raise ValueError('Different A/B')
    if not np.all(c[0]==65535) or d.tolist()!=list(range(expected['counts']['tiles'])):raise ValueError('C/D layout')
    tag=Tag(data)
    blocks=[]
    for i in range(1,len(tag.items)):
        kind,at,count=tag.item(i)
        if kind!='hkaiNavMesh':continue
        _,p,n=tag.item(tag.u32(at+16))
        _,_,faces=tag.item(tag.u32(at))
        ids=np.frombuffer(data,'<I',n,p)
        if n!=faces or not n or ids.min()==0 or ids.max()>=len(c):raise ValueError('Face data')
        blocks.append(c[ids])
    v=np.concatenate(blocks)
    if len(blocks)!=len(d) or sha(v.tobytes())!=expected['ordered_rows_sha256']:raise ValueError('C digest '+name)
    stats=Counter(tiles=len(d),faces=len(v),active=int(np.count_nonzero(b[:,0])),mixed=int(np.all(v[:,:2]!=0,axis=1).sum()))
    result=dict(counts=stats,hashes=report['hashes'],ordered_rows_sha256=sha(v.tobytes()))
    if level=='SK_VALLEY01':
        proof=read(base/'NAV_VALLEY_SPLIT_IR.json')['variants'][profile]['geometry_check']
        lost=set(map(tuple,proof['lost_support']))
        actual={(uid,int(j)) for uid,x in enumerate(blocks) for j in np.flatnonzero(x[:,0]==312)}
        bottom=proof['lower_crossing_existing_edges_clear_of_both_bridge_meshes']
        if (a[311]!=312 or b[312,0]!=1 or actual!=lost or
            any(312 in blocks[t][j,:2] or blocks[t][j,1]!=0 for t,j in bottom)):raise ValueError('Bridge readback')
        result.update(bridge_slot=312,mask=int(b[312,0]),deck=len(actual),dry_passage=len(bottom))
    return result
def main():
    base,folder,out=map(Path,sys.argv[1:4])
    bindings=read(base/'NAV_BINDING_DRY.json')['profiles']
    slots=read(base/'NAV_SOURCE_SLOT_LAYOUT.json')['maps']
    heights=read(base/'NAV_CONVERTED_HEIGHTS.json')['maps']
    results={}
    for name in sorted(bindings):
        if not (folder/(name+'.json')).exists():continue
        results[name]=scan(base,folder,name,bindings[name],slots,heights)
    counts=sum((r['counts'] for r in results.values()),Counter())
    print(len(results),counts,flush=True)
    if len(results)==32:
        with out.open('x') as stream:json.dump(dict(totals=counts,profiles=results,runtime_tested=False),stream,indent=2)
if __name__=='__main__':main()

