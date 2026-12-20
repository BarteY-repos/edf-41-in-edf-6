"""Read stored EDF4.1 mesh material words and count indexed triangles, without baking."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys


def run(p,edf41):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                         'source/components/maps/pylib','reference_r338/components/maps/backend')]
    from edf41_source_mad import e41_bodies,resolved_object
    from build_raw_edf41_missions import ArchiveSet
    game=ArchiveSet(edf41)
    ref=json.loads((p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())
    reports={}
    totals=Counter()
    for name,row in ref['maps'].items():
        mad=game.read('MAP/'+name+'.MAD')
        if hashlib.sha256(mad).hexdigest()!=row['mad_sha256']: raise ValueError(name)
        reader,bodies=e41_bodies(mad)
        counts=Counter()
        words=Counter()
        high={}
        for k,obj in reader.objects.items():
            if obj.class_name!='hkpStorageExtendedMeshShapeMeshSubpartStorage': continue
            pool=resolved_object(reader,k)
            defs=[int(mat.get('userData',0)) for mat in pool.get('materials',[])]
            words.update(defs)
            idx=pool.get('indices32') or pool.get('indices16') or pool.get('indices8') or []
            if len(idx)%4: raise ValueError('bad stride')
            count=len(idx)//4
            tags=pool.get('materialIndices') or pool.get('materialIndices16') or []
            if tags and len(tags)<count: raise ValueError('short indices')
            counts['pools']+=1
            counts['triangles']+=count
            if any(w>>16 for w in defs): high[k]=defs
            if not tags:
                counts['unindexed']+=count
                continue
            for tag,n in Counter(tags[:count]).items():
                if not 0<=tag<len(defs):
                    counts['unknown_index']+=n
                else:
                    counts[f'word_hi_{defs[tag]>>16}']+=n
        reports[name]=dict(mad_sha256=row['mad_sha256'],counts=dict(counts),materials=dict(words),nonzero_high=high)
        totals.update(counts)
        print(name,dict(counts),flush=True)
    return dict(scope='STORAGE_POOL_COUNTS_NOT_PLACED_TRIANGLES',maps=reports,totals=dict(totals))


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['totals'])
    with Path(sys.argv[3]).open('x') as out: json.dump(data,out,indent=2)
