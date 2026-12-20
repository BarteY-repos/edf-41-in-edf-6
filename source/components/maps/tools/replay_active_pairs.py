"""Replay the existing isolated EDF6 face filter on the authored C rows used by disk HKT."""
from pathlib import Path
import json,sys,struct,hashlib
import numpy as np
from hktag import Tag
from replay_nvmd_native_face_lifecycle import NativeFaceFilter,EXPECTED_DLL
from ordered_nav_binding import read
def test(dll,base,folder,name):
    report=read(folder/(name+'.json'))
    data={}
    for file,h in report['hashes'].items():
        raw=(folder/file).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=h:raise ValueError(file)
        data[Path(file).suffix]=raw
    nvmd,mesh=data['.NVMD'],data['.HKT']
    u=struct.unpack_from('<11I',nvmd)
    links=np.frombuffer(nvmd,'<H',u[2],u[4]).tolist()
    b=np.frombuffer(nvmd,'<2f',u[5],u[6])[:,1]
    c=np.frombuffer(nvmd,'<3H',u[7],u[8]).tolist()
    index={v:i for i,v in enumerate(links) if v!=65535}
    tag=Tag(mesh)
    faces=[]
    for i in range(1,len(tag.items)):
        kind,at,count=tag.item(i)
        if kind!='hkaiNavMesh':continue
        _,p,n=tag.item(tag.u32(at+16))
        faces.append(np.frombuffer(mesh,'<I',n,p))
    unique,counts=np.unique(np.concatenate(faces),return_counts=True)
    live=dict(zip(unique.tolist(),counts.tolist()))
    emulator=NativeFaceFilter(dll,nvmd)
    low=float(min(b))-32.
    high=float(max(b))+32.
    def check(i,dead):
        s,o,_=c[i]
        can_stand=s not in dead
        can_pass=not o or o in dead
        got=[emulator.check_face(i,t) for t in (low,high)]
        if got!=[can_stand and can_pass,can_stand]:raise ValueError((name,i,c[i],dead,got))
    result=dict(rows=len(live),faces=sum(live.values()),transitions=0)
    for i in live:
        emulator.activate_every_owner()
        check(i,set())
        for owner in c[i][:2]:
            if not owner:continue
            emulator.activate_every_owner()
            emulator.collapse(index[owner],owner)
            check(i,{owner})
            result['transitions']+=1
    if name.startswith('NW_KOUSOUBLD01_'):
        ids=[x['id'] for x in read(base/'NAV_ORDERED_BUILDINGS.json')['buildings']]
        slots=[links[x] for x in ids]
        selected=[i for i in live if set(c[i][:2]).intersection(slots)]
        if not all(any(s in c[i][:2] for i in selected) for s in slots):raise ValueError('Unused building')
        for mask in range(32):
            emulator.activate_every_owner()
            dead=set()
            for j,obj in enumerate(ids):
                if mask&(1<<j):
                    emulator.collapse(obj,slots[j])
                    dead.add(slots[j])
            observed=emulator.vm.mem_read(emulator.mask,emulator.b_count)
            if {k for k,x in enumerate(observed) if not x}!=dead:raise ValueError('Mask interference')
            for i in selected:check(i,dead)
        result.update(building_masks=32,building_rows=len(selected),building_slots=slots)
    if name.startswith('SK_VALLEY01_'):
        profile=name.rsplit('_',1)[1]
        proof=read(base/'NAV_VALLEY_SPLIT_IR.json')['variants'][profile]['geometry_check']
        deck=[int(faces[u][f]) for u,f in proof['lost_support']]
        lower=[int(faces[u][f]) for u,f in proof['lower_crossing_existing_edges_clear_of_both_bridge_meshes']]
        upper=[int(faces[u][f]) for u,f in proof['upper_crossing_existing_edges']]
        emulator.activate_every_owner()
        high_before=sum(emulator.check_face(i,high) for i in deck)
        upper_before=sum(emulator.check_face(i,low) for i in upper)
        before=[sum(emulator.check_face(i,low) for i in path) for path in [deck,lower]]
        emulator.collapse(311,links[311])
        after=[sum(emulator.check_face(i,low) for i in path) for path in [deck,lower]]
        high_after=sum(emulator.check_face(i,high) for i in deck)
        upper_after=sum(emulator.check_face(i,low) for i in upper)
        mixed=sum(bool(c[i][1]) for i in deck)
        if (before!=[len(deck)-mixed,len(lower)] or after!=[0,len(lower)] or high_before!=len(deck) or high_after
            or upper_before!=len(upper) or upper_after>=upper_before):raise ValueError((name,before,after,upper_before,upper_after))
        result.update(mixed_deck=mixed,high_deck=[high_before,high_after],upper_path=[len(upper),upper_before,upper_after])
        result.update(bridge_slot=links[311],deck_and_lower_before=before,deck_and_lower_after=after)
    return result
def main():
    game,base,folder,out=map(Path,sys.argv[1:5])
    dll=(game/'EDF.dll').read_bytes()
    out.mkdir(exist_ok=True)
    for file in sorted(folder.glob('*.json')):
        target=out/file.name
        if target.exists():continue
        result=test(dll,base,folder,file.stem)
        print(file.stem,result,flush=True)
        with target.open('x') as stream:json.dump(dict(dll=EXPECTED_DLL,input_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),result=result),stream)
if __name__=='__main__':main()



