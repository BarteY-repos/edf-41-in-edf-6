"""Stream source collision and per-profile masks in MAPB order, without exporting a mesh."""
from dataclasses import dataclass
import numpy as np
from source_nav_stream import source_blocks,classify,has_deck
from source_nav_layout import source_slots

@dataclass(frozen=True)
class SurfaceBlock:
    placement:int
    body:int|None
    slot:int|None
    triangles:np.ndarray
    masks:dict

    def bake_input(self):
        # Conditional obstacles will be overlaid on the still-present ground.
        return self.triangles[~(self.masks['conditional_obstruction'] | self.masks['degenerate'])]


def field_mac_mad(level,mac,mad,owner):
    from bigmap import MapB,Marc
    from hktag import Tag
    import hkcms
    mb=MapB(Marc.parse(mac).get('map.mapb'))
    stem=level.lower()+'_fld2mgrid'
    if (mb.def_name(mb.def_index(owner)).lower()!=stem+'.fmep' or mb.pos(owner)!=(0.,0.,0.)):
        raise ValueError('Field placement changed')
    raw=Marc.parse(mad).get('collision.hkt')
    tag=Tag(raw)
    body=hkcms.bodies(tag)[stem+'.'+stem]
    tris=hkcms.Compound(tag,raw,body).triangles()
    if tris.shape!=(2000000,3,3):raise ValueError('Field is not full resolution')
    return tris


def world(level,objects,reader,groups,field=None):
    profiles=source_slots(objects,groups)
    states={k:dict(p['states']) for k,p in profiles.items()}
    resolve=source_blocks(reader,groups)
    for obj in objects:
        i=obj.index
        if obj.asset.lower().endswith('.shfb'):
            if field is None or any(i in v for v in states.values()):raise ValueError('Field is not static')
            blocks=((None,None,field(i)),)
        else:
            blocks=resolve(obj)
        count=0
        for body,part,tris in blocks:
            for start in range(0,len(tris),65536):
                t=tris[start:start+65536]
                count+=len(t)
                out={}
                for profile,table in states.items():
                    state=table.get(i,0)
                    # BIG sees low HUMAN objects as ordinary collision, as in native_nav_rebuild.
                    masks=classify(t,obj.position[1],state,profile,has_deck(level,obj,profile))
                    out[profile]=SurfaceBlock(i,body,None if part is None else part.source_slot,t,masks)
                yield out
        if not count and any(i in v for v in states.values()):raise ValueError(('Owner without shape',level,i))
        if level=='SK_VALLEY01' and i==311 and count!=2738:raise ValueError('Valley deck geometry changed')

