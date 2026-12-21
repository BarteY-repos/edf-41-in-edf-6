"""Source-owned traversal presets and verified tile inputs. No serialization."""
import json,hashlib
import numpy as np
from source_nav_layout import verify_layout
from active_nav_multitile import bind_valley_support

def read(path):return json.loads(path.read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
MIXED={'IG_WRECKTOWN01','NW_HILLYCITY_LIGHT','NW_KASENJIKI01','NW_KOUSOUBLD01','NW_SINSUIKOUEN','NW_SOUKOGAI01'}
CAVES={'IG_CAVE01','IG_HORNETCAVE01'}
UNIFORM={'SK_CRATER01','SK_HEIGEN02','SK_KAIGAN01','SK_SANGAKU01','SK_SANGAKU02','SK_STEPMOUNTAIN01','SK_VALLEY01','NW_UNDERGROUND01'}

def preset(level,profile,mask,support):
    if profile not in ('HUMAN','BIG') or mask.dtype!=np.uint8 or mask.ndim!=1 or mask.shape!=support.shape or np.any(mask>15):
        raise ValueError('Bad material vector')
    if level in CAVES|UNIFORM:
        if np.any(mask&7):raise ValueError('Unexpected named ground material')
        return np.full(len(mask),int(level in UNIFORM),'u1')
    if level not in MIXED or not np.any(mask&2) or not np.any(mask&4):raise ValueError('Missing field material data')
    # Plurality of C classes in mixed EDF6 worlds, indexed by contact bitset.
    # No field hit and unknown names follow the untagged terrain preset.
    lut=np.array([0,0,1,0,2,1,2,0] if profile=='HUMAN' else [0,0,1,0,1,0,1,0],'u1')
    if np.any((mask&7)==7):raise ValueError('Unseen three-way contact')
    costs=lut[mask&7]
    costs[support>=0]=0
    return costs

def ordered_source(base,folder,name):
    level,profile=name.rsplit('_',1)
    proven=read(base/'NAV_ORDERED_PROFILES.json')['profiles'][name]
    graph_dir=folder.parent/'graph21' if (folder.parent/'graph21').is_dir() else folder.parent/'graph'
    graph=graph_dir/(name+'.json')
    path=folder/(name+'.npz')
    if sha(graph)!=proven['graph_sha256'] or sha(path)!=proven['ordered_sha256']:raise ValueError('Changed profile')
    layout=read(base/'NAV_SOURCE_SLOT_LAYOUT.json')
    row=layout['maps'][level]
    spec=read(base/'NAV_CONVERTED_HEIGHTS.json')['maps'][level][profile]
    source=dict(map=level,profile=profile,owners=spec['owners'],reserved_mapb=spec['reserved_mapb'],
        mac_sha256=row['mac_sha256'],mad_sha256=row['mad_sha256'],placement_count=row['profiles'][profile]['counts']['placements'],
        retained_faces=[],tiles=[])
    verify_layout(source,layout)
    with np.load(path,allow_pickle=False) as data:
        pairs=data['mapb']
        costs=preset(level,profile,data['material_bits'],pairs[:,0])
        offsets=data['offsets']
    order=read(graph)['order']
    if offsets[0]!=0 or offsets[-1]!=len(costs) or len(offsets)!=len(order)+1:raise ValueError('Offsets')
    for uid,n,key in order:
        start,end=offsets[uid:uid+2]
        if uid!=len(source['tiles']) or end-start!=n:raise ValueError('Tile order')
        faces=[(None if s==-1 else s,None if o==-1 else o,c) for (s,o),c in zip(pairs[start:end].tolist(),costs[start:end].tolist(),strict=True)]
        source['tiles'].append(dict(uid=uid,ordered_ir_sha256=key,faces=faces))
    if level=='SK_VALLEY01':source=bind_valley_support(source,read(base/'NAV_VALLEY_SPLIT_IR.json'))
    return source

