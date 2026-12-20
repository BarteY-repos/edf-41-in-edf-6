"""Exercise retained field0 rows on genuine BIG tables. Does not infer BIG agent scheduling."""
from hashlib import sha256
import struct
import json
from pathlib import Path
import sys


def run(p,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                          'source/components/maps/tools')]
    from replay_nvmd_native_face_lifecycle import NativeFaceFilter,EXPECTED_DLL
    from build_raw_edf41_missions import ArchiveSet
    game=ArchiveSet(edf6)
    dll=(edf6/'EDF.dll').read_bytes()
    reports={}
    for file in sorted(game.entries):
        if not file.endswith('.NAVMESH.NVMD'):
            continue
        data=game.read(file)
        u=struct.unpack_from('<11I',data)
        a=struct.unpack_from('<%dH'%u[2],data,u[4])
        c=[struct.unpack_from('<3H',data,u[8]+6*i) for i in range(u[7])]
        index={v:i for i,v in enumerate(c)}
        pairs=[(i,b,index[b,0,k],index[0,0,k],k) for i,b in enumerate(a) if b!=65535
               for k in (0,1,2) if (b,0,k) in index and (0,0,k) in index]
        row={'sha256':sha256(data).hexdigest(),'active':sum(x!=65535 for x in a),
             'retained_support_neutral_pairs':len(pairs),'cases':0}
        reports[file]=row
        if not pairs:
            continue
        vm=NativeFaceFilter(dll,data)
        for owner,b,s,n,k in dict.fromkeys([pairs[0],pairs[len(pairs)//2],pairs[-1]]):
            for flag in (0,8):
                vm.write(vm.agent+0xe8,'<B',flag)
                for first,second,expected in [(n,None,True),(s,None,False),(n,s,False),(s,n,False),(s,s,False),(n,n,True)]:
                    vm.activate_every_owner()
                    vm.write(vm.query+0x38,'<Q',vm.edge_query if second is not None else 0)
                    if second is not None:
                        vm.write(vm.mesh_faces,'<2I',first,second)
                    before=vm.check_face(first,0.)
                    vm.collapse(owner,b)
                    after=vm.check_face(first,0.)
                    if (before,after)!=(True,expected):
                        raise ValueError((file,owner,b,first,second,flag,before,after))
                    row['cases']+=1
    return {'scope':'RETAINED_BIG_ROWS_WITH_SYNTHETIC_ADJACENCY_COMMON_NATIVE_FILTER_ONLY',
            'dll_sha256':EXPECTED_DLL,'maps_with_cases':sum(bool(x['cases']) for x in reports.values()),
            'total_cases':sum(x['cases'] for x in reports.values()),'profiles':reports}


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['maps_with_cases'],data['total_cases'])
    with Path(sys.argv[3]).open('x') as out:
        json.dump(data,out,indent=2)

