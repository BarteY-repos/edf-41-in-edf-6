"""Compare predictions from MAC+MAD only to the independently read original A/B states."""
from collections import Counter
import json
from pathlib import Path
import struct
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pylib"))
from source_nav_state import state_pair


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
        mo=mac.get('map.mapo')
        names={n.partition('.')[0].casefold() for n in hkcms.bodies(hktag.Tag(
            bigmap.Marc.parse(game.read(level+'.MAD')).get('collision.hkt')))}
        strings=dict(map_legacy.pool_strings(mo))
        def off(at):
            return struct.unpack_from('<i',mo,at)[0]
        def has(i,name):
            if name.endswith('.mdx'):
                return key(name) in names
            if not name.endswith('.mosb'):
                return False
            entry=off(8)+i*28
            for j in range(off(entry+8)):
                loc=entry+off(entry+4)+j*4
                slot=loc+off(loc)
                ref=off(slot+4) or off(slot+32)
                if ref and key(strings[slot+ref]) in names:
                    return True
            return False
        defs={}
        for i in range(mb.def_n):
            at=mb.def_off+i*bigmap.DEF
            ptr=struct.unpack_from('<i',mb.raw,at+4)[0]
            st=at+4+ptr
            d=sgo.load(data=mb.raw[st:map_legacy.sgo_extent(mb.raw,st)]) if ptr else {}
            defs[i]=mb.def_name(i).lower(),mb.def_type(i),d.get('FenceType',-1)
        features=[defs[mb.def_index(i)] for i in range(mb.rec_n)]
        prediction=[state_pair(cat,fence,has(i,name)) for i,(name,cat,fence) in enumerate(features)]
        for col,profile in enumerate(('NAVMESH_H','NAVMESH')):
            raw=game.read(level+'.'+profile+'.NVMD')
            u=struct.unpack_from('<11I',raw)
            a=struct.unpack_from('<%dH'%u[2],raw,u[4])
            b=[struct.unpack_from('<If',raw,u[6]+8*i) for i in range(u[5])]
            counts, failures = Counter(), Counter()
            for i,pair in enumerate(prediction):
                state=0 if i>=len(a) or a[i]==65535 else b[a[i]][0]
                counts[f'{profile}_predicted_{pair[col]}_observed_{state}']+=1
                if state!=pair[col]:
                    failures[str(features[i])]+=1
            result[level+'.'+profile]={'counts':dict(counts),'exceptions':dict(failures)}
            totals.update(counts)
        print(level,flush=True)
    return {'scope':'VALIDATION_ONLY_NO_MAP_DATA_TRANSFERRED','totals':dict(totals),'profiles':result}


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['totals'])
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2)

