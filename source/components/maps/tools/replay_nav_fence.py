"""Replay the native EDF6 FenceType getter on re-laid EDF4.1 MAPB definitions, offline."""
from pathlib import Path
from collections import Counter
import sys,struct,json,hashlib


def run(p,edf41,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                         'source/components/maps/pylib','source/components/maps/tools')]
    from replay_nvmd_native_face_lifecycle import NativeFaceFilter,EXPECTED_DLL,DATA,BASE,STACK,RETURN,x
    from source_nav_state import effective_fence,state_pair
    from build_raw_edf41_missions import ArchiveSet
    import bigmap,map_legacy,sgo
    src=ArchiveSet(edf41)
    ref=json.loads((p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())
    dll=(edf6/'EDF.dll').read_bytes()
    native=NativeFaceFilter(dll,struct.pack('<11I',0,0x130,*([0]*9)))
    vm=native.vm
    obj=DATA+0x100000
    def read(cat,blob):
        if len(blob)>0xf0000: raise ValueError('oversize')
        native.write(obj+0x1c8,'<QQ',obj+0x800,obj+0x1000 if blob else 0)
        native.write(obj+0x800,'<I',cat)
        if blob: vm.mem_write(obj+0x1000,bytes(blob))
        sp=STACK+0xf000-8
        native.write(sp,'<Q',RETURN)
        vm.reg_write(x.UC_X86_REG_RSP,sp)
        vm.reg_write(x.UC_X86_REG_RCX,obj)
        try:
            vm.emu_start(BASE+0x127b10,RETURN,count=50000)
        except Exception:
            print('rva',hex(vm.reg_read(x.UC_X86_REG_RIP)-BASE),'cat',cat,'len',len(blob))
            raise
        if vm.reg_read(x.UC_X86_REG_RIP)!=RETURN: raise RuntimeError('did not return')
        return vm.reg_read(x.UC_X86_REG_EAX)
    controls={}
    for cat in (1,2,3,4,5,6,7,8,9,10,11):
        default=read(cat,b'')
        for field in (-1,0,1,2,3):
            # One integer node, name table and a single UTF-16LE key.
            data=struct.pack('<4s5I3i2i',b'SGO\0',0x102,1,24,1,36,1,0,field,8,0)+'FenceType\0'.encode('utf-16le')
            value=read(cat,data)
            if value!=effective_fence(cat,field) or value!=(default if field==-1 else field): raise ValueError((cat,field,value))
            controls[f'{cat}:{field}']=value
    if len(ref['maps'])!=16: raise ValueError('incomplete roster')
    maps={}
    totals=Counter()
    for name,row in ref['maps'].items():
        mac=src.read('MAP/'+name+'.MAC')
        if hashlib.sha256(mac).hexdigest()!=row['mac_sha256']: raise ValueError(name)
        mb=bigmap.MapB(map_legacy.mapb_from_legacy(dict(map_legacy.parse_marc_lenient(mac)[1])['map.mapb']))
        counts=Counter()
        values={}
        for i in range(mb.def_n):
            at=mb.def_off+i*bigmap.DEF+4
            ptr=struct.unpack_from('<i',mb.raw,at)[0]
            st=at+ptr
            blob=mb.raw[st:map_legacy.sgo_extent(mb.raw,st)] if ptr else b''
            cat=mb.def_type(i)
            val=read(cat,blob)
            if blob and 'FenceType' in sgo.load(data=blob): raise ValueError('unexpected override')
            if val!=effective_fence(cat,None): raise ValueError((cat,val))
            counts['defs_with_sgo' if blob else 'defs_without_sgo']+=1
            values[i]=val
        actual=[[],[]]
        for i in range(mb.rec_n):
            idx=mb.def_index(i)
            counts[f'category_{mb.def_type(idx)}_effective_{values[idx]}']+=1
            if str(i) in row['by_mapb'] and row['by_mapb'][str(i)][0]:
                counts[f'category_{mb.def_type(idx)}_geometry']+=1
            tops=row['by_mapb'].get(str(i),[{}])[0]
            pair=state_pair(mb.def_type(idx),None,bool(set(tops)-{'far'}))
            for col in range(2):
                if pair[col]: actual[col].append([i,pair[col]])
        for col,profile in enumerate(('HUMAN','BIG')):
            if actual[col]!=[o[:2] for o in row['candidate_owners'][profile]]: raise ValueError(name)
        for profile,owners in row['candidate_owners'].items():
            for i,state,_ in owners:
                if values[mb.def_index(i)]!={1:2,2:1}[state]: raise ValueError((name,i,state))
                counts[profile+'_candidate_consistent']+=1
        maps[name]=dict(counts)
        totals.update(counts)
    return dict(scope='EDF6_FENCE_GETTER_ONLY_NOT_NAV_PRODUCER',dll_sha256=EXPECTED_DLL,rva='127B10',synthetic_controls=controls,maps=maps,totals=dict(totals))


if __name__=='__main__':
    data=run(*map(Path,sys.argv[1:4]))
    print(data['totals'])
    with Path(sys.argv[4]).open('x') as out:
        json.dump(data,out,indent=2)
