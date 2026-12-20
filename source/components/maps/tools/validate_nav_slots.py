"""Derive reference slots from MAC and MAD before comparing with native A, B states and C references."""
import json,struct,sys
from collections import Counter
from pathlib import Path
import numpy as np
sys.path.insert(1,str(Path(__file__).resolve().parents[1]/'pylib'))
from source_nav_layout import slot_states,plan_slots

def run(p,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap, map_legacy, sgo, hkcms, hktag
    from source_model_nav_geometry import resource_key as key
    game=ArchiveSet(edf6)
    result, totals = {}, Counter()
    for file in sorted(game.entries):
        if not file.endswith('.NAVMESH_H.NVMD'):
            continue
        level=file.split('.')[0]
        mac=bigmap.Marc.parse(game.read(level+'.MAC'))
        mb=bigmap.MapB(mac.get('map.mapb'))
        defs={}
        for i in range(mb.def_n):
            at=mb.def_off+i*bigmap.DEF+4
            ptr=struct.unpack_from('<i',mb.raw,at)[0]
            st=at+ptr
            d=sgo.load(data=mb.raw[st:map_legacy.sgo_extent(mb.raw,st)]) if ptr else {}
            defs[i]=mb.def_name(i).lower(),mb.def_type(i),d.get('FenceType',-1)
        features=[defs[mb.def_index(i)] for i in range(mb.rec_n)]
        names={n.partition('.')[0].casefold() for n in hkcms.bodies(hktag.Tag(
            bigmap.Marc.parse(game.read(level+'.MAD')).get('collision.hkt')))}
        mo=mac.get('map.mapo')
        strings=dict(map_legacy.pool_strings(mo))
        def off(at):return struct.unpack_from('<i',mo,at)[0]
        def has(i,name):
            if name.endswith('.mdx'):return key(name) in names
            if not name.endswith('.mosb'):return False
            entry=off(8)+i*28
            for j in range(off(entry+8)):
                loc=entry+off(entry+4)+j*4
                slot=loc+off(loc)
                ref=off(slot+4) or off(slot+32)
                if ref and key(strings[slot+ref]) in names:return True
            return False
        available=[has(i,f[0]) for i,f in enumerate(features)]
        def permanent(i):
            if not features[i][0].endswith('.mosb'):return False
            entry=off(8)+i*28
            for j in range(off(entry+8)):
                loc=entry+off(entry+4)+j*4
                slot=loc+off(loc)
                ref=off(slot+4) or off(slot+32)
                if mo[slot]==1 and ref and key(strings[slot+ref]) in names:return True
            return False
        slots=[slot_states(name,cat,fence,available[i],permanent(i))
               for i,(name,cat,fence) in enumerate(features)]
        for col,profile in enumerate(('NAVMESH_H','NAVMESH')):
            states={i:x[col] for i,x in enumerate(slots) if x[col]}
            reserve=[i for i,x in enumerate(slots) if x[col]==0]
            links,indices=plan_slots(len(features),states,reserve)
            expected=tuple(0 if i is None else states[i] for i in indices)
            raw=game.read(level+'.'+profile+'.NVMD')
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            b=[struct.unpack_from('<If',raw,u[6]+8*i) for i in range(u[5])]
            if links!=a or u[3]!=len(links)-1 or expected!=tuple(x[0] for x in b):
                raise ValueError((level,profile,len(a),len(links),len(b),len(expected)))
            if any(raw[u[6]+8*i:u[6]+8*i+8]!=bytes(8) for i,v in enumerate(indices) if v is None):
                raise ValueError('Nonzero placeholder')
            c=np.frombuffer(raw,'<3H',u[7],u[8])
            users=set(map(int,c[:,:2].ravel()))-{65535,0}
            if users!=set(states and [links[i] for i in states] or []): raise ValueError('C references a reserved B')
            from source_nav_layout import seed_rows
            data=game.read(level+'.'+profile+'.HKT')
            tag=hktag.Tag(data)
            used=set()
            for k in range(1,len(tag.items)):
                kind,at,count=tag.item(k)
                if kind!='hkaiNavMesh':continue
                _,o,num=tag.item(tag.u32(at+16))
                used.update(np.frombuffer(data,'<I',num,o).tolist())
            rows=list(map(tuple,c.tolist()))
            face_rows={rows[j] for j in used}
            costs={z for x,y,z in face_rows}
            required=set(seed_rows(links,costs))
            if required-set(rows): print('missing',level,profile,len(required-set(rows)),flush=True)
            beyond=set(rows)-face_rows-required-{(65535,)*3}
            stats=dict(seeds=len(required),missing_seeds=len(required-set(rows)),
                       extra_retained=len(beyond),profiles_without_extra=int(not beyond),
                       unsorted=int(rows!=sorted(set(rows),key=lambda r:r[::-1],reverse=True)),placements=len(features),a=len(links),b=len(indices),active=len(states),
                       gaps=len(indices)-1-len(states),trailing_reservations=len(reserve)-len(indices)+1+len(states),
                       c_rows=len(c),c_unique_owners=len(users))
            result[level+'.'+profile]=stats
            totals.update(stats)
    return dict(scope='EXACT_A_B_STATES_AND_EMPTY_ROWS_NOT_ACTIVE_HEIGHTS',profiles=result,totals=dict(totals))

if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(len(data['profiles']),data['totals'])
    with Path(sys.argv[3]).open('x') as out: json.dump(data,out,indent=2)
