"""Source-only terrain material contacts against the EDF6 material vocabulary."""
from pathlib import Path
import numpy as np
from source_collision_lifecycle import placements
import mdb,sys,json,hashlib
from build_raw_edf41_missions import ArchiveSet
from collections import Counter
game,base,palette,target=map(Path,sys.argv[1:5])
arch=ArchiveSet(game)
dictionary=json.loads(palette.read_bytes())
def code(name):
    key=name.casefold().removesuffix('_mtl_dx')
    values=set(dictionary.get(key,()))
    if not values:
        values={x for prefix in ('fldp_','fld_') for x in dictionary.get(prefix+key,())}
    return int(next(iter(values))) if len(values)==1 and 'absent' not in values else -1
layout=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())['maps']
for level in sys.argv[5:] or sorted(layout):
    mac=arch.read('MAP/'+level+'.MAC')
    if hashlib.sha256(mac).hexdigest()!=layout[level]['mac_sha256']:raise ValueError(level)
    objects=[o for o in placements(mac) if o.category==3 and o.position==(0.,0.,0.) and not any(o.rotation_degrees) and o.asset.lower().endswith('.mdx')]
    if not objects:continue
    rab=arch.read('MAP/'+level+'.RAB')
    files={f.name.casefold():f for f in mdb.rab_read(rab).files}
    records=[]
    triangles=[]
    labels=[]
    classes=Counter()
    for obj in objects:
        name=obj.asset[:-4].casefold()+'.mdb'
        if name not in files:continue
        model=mdb.mdb_read(files[name].data)
        mats=[model.names[m.name] or '' for m in model.materials]
        counts=Counter()
        bones=np.array(mdb.bind_world(model)).reshape(-1,4,4)
        for part in model.objects:
            for me in part.meshes:
                if not me.indices:continue
                pos=next(e for e in me.elems if e.name.casefold()=='position')
                if pos.fmt not in (4,7):raise ValueError((name,pos.fmt))
                width=2 if pos.fmt==7 else 4
                pts=np.ndarray((me.nverts,3),'<f'+str(width),buffer=me.vdata,offset=pos.offset,strides=(me.vsize,width)).astype(float)
                if part.bone>=0 and not np.allclose(bones[part.bone],np.eye(4),atol=1.e-5):
                    raise ValueError((level,name,part.bone,bones[part.bone]))
                tri=pts[np.frombuffer(me.indices,'<u2').reshape(-1,3)]
                material=mats[me.material]
                value=code(material)
                counts[material]+=len(tri)
                classes[value]+=len(tri)
                triangles.append(tri)
                labels.extend([value]*len(tri))
        records.append(dict(name=name,mapb=obj.index,materials=dict(counts)))
    print(level,len(records),classes,flush=True)
    if not triangles:continue
    dest=target/(level+'.npz')
    with dest.open('xb') as f:np.savez_compressed(f,t=np.concatenate(triangles),c=np.array(labels,'i1'))
    with (target/(level+'.json')).open('x') as f:json.dump(dict(rab_sha256=hashlib.sha256(rab).hexdigest(),
        sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),models=records,counts=classes),f,indent=2)




