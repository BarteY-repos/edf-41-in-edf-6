"""Run against the 16 converted EDF4.1 maps without writing any game data."""
import mmap,sys
from pathlib import Path
from map_materials import MaterialRules,mdb,require

def validate(game,folder):
    rules=MaterialRules(game,'E41M515_')
    for key in rules.rules:
        alias=rules.prepare(key)
        require((alias==key)==key.endswith('_NOENV'),key)
    maps=0
    for p in Path(folder).glob('*.MAC'):
        if p.stem=='NW_HILLYCITY_M0515':continue
        maps+=1
        with p.with_suffix('.RAB').open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
            for i in mdb.rab_read(mm).files:
                if not i.name.lower().endswith('.mdb'):continue
                raw=i.data
                converted=rules.model(raw)
                a,b=mdb.mdb_read(raw),mdb.mdb_read(converted)
                for x,y in zip(a.materials,b.materials,strict=True):
                    require(rules.prepare(x.shader)==y.shader,i.name)
                    y.shader=x.shader
                    for old,new in zip(x.params,y.params,strict=True):
                        if old!=new:
                            require(x.shader.upper() in ('SND_MAP_FIELD_BASIC','SND_MAP_SIMPLE_CLIP')
                                    and old.name=='specular_pow' and new.value[0]==0
                                    and not any(next(v for v in x.params if v.name=='specular_color').value[:3]),i.name)
                            new.value[0]=old.value[0]
                require(a==b,('unrelated model edit',i.name))
    print('maps',maps,'materials',sum(rules.count.values()),'matte',rules.matte)
    require(maps>0 and len(rules.rules)==33,'missing inputs')
    try:rules.prepare('UNREVIEWED_MAP_SHADER')
    except ValueError:pass
    else:raise AssertionError('unknown shader accepted')
if __name__=='__main__':validate(*sys.argv[1:])
