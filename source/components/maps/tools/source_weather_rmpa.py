"""Source geometry bridge and independent lineage check recovered from R199/R200."""
import importlib.util
import math
from pathlib import Path
import struct

from build_raw_edf41_missions import file_sha


BRIDGE_SHA='4ed106ce4775da96933a02e4cada4a41e062ad8b88cefbe7143584761a5565ba'


ITEM='EDF41_GLOBAL_ENVMAP'


ZERO=b'\x00\x00\x00\x00'


def load_historical_bridge(directory:Path):
    path=directory/'weather_rmpa_bridge.py'
    if not path.is_file() or file_sha(path)!=BRIDGE_SHA:
        raise ValueError('R200 exact historical weather_rmpa_bridge SHA not available')
    spec=importlib.util.spec_from_file_location('_r200_historical_weather_rmpa_bridge',path)
    if spec is None or spec.loader is None:
        raise ValueError('R200 historical RMPA bridge is not importable')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if not callable(getattr(module,'build',None)):
        raise ValueError('R200 original RMPA bridge build() missing')
    return module.build


def original_rect_to_r1e_bridge_json(source_doc:dict)->dict:
    """Translate only fields actually present in the sole source rectangle.

    Retains genuine float32 values; fail closed on unsupported nonzero
    auxiliary/angle/shape fields rather than quietly discarding them.
    """
    shapes=[s for sec in source_doc['shapes']['list']
            for group in sec.get('sets',()) for s in group.get('items',())]
    if len(shapes)!=1 or shapes[0].get('type')!='Rectangle':
        raise ValueError('R200 requires exactly one original source move_limit Rectangle')
    raw=shapes[0].get('data',[])
    if len(raw)!=1:
        raise ValueError('R200 source move_limit has no unique geometry block')
    src=raw[0]
    if any(key not in src for key in ('v0','v1','v2','f30','f34')):
        raise ValueError('R200 original source rectangle float32 blocks incomplete')
    if (len(src['v0'])!=4 or len(src['v1'])!=4 or len(src['v2'])!=4
            or any(v!=ZERO for v in src['v2'])
            or src['v0'][3]!=ZERO or src['v1'][3]!=ZERO
            or src['f30']!=ZERO or src['f34']!=ZERO):
        raise ValueError('R200 source rectangle has unsupported nonzero auxiliary geometry')
    def decode(name):
        vals=[struct.unpack('>f',v)[0] for v in src[name][:3]]
        if not all(math.isfinite(v) for v in vals):
            raise ValueError('R200 source rectangle has nonfinite coordinate')
        return vals
    center=decode('v0')
    rect=decode('v1')
    if any(v<=0 for v in rect):
        raise ValueError('R200 source rectangle has invalid width/height/depth')
    area={'name':ITEM,'shape type name':'Rectangle','shape center position':center,
          'Rectangle size_XYZ':rect,'Rectangle angle':0.0,
          'Sphere OR Cylinder diameter':0.0,'Cylinder height':0.0}
    spawn={'name':ITEM,'positions_1':center[:],
           'positions_2':[center[0],center[1],center[2]+1.0]}
    return {
        'route':{'sub Enum Groups':[]},
        'shape':{'sub Enum Groups':[
            {'sub Enum Group Name':'local_cubemap','base Data':[area]}]},
        'SpawnPoint':{'sub Enum Groups':[
            {'sub Enum Group Name':'local_cubemap','base Data':[spawn]}]},
    }


LINEAGE_KEY=('v0','v1','v2','f30','f34')


def _one(rows,description):
    if len(rows)!=1:
        raise ValueError(f'R199 expected exactly one {description}')
    return rows[0]


def _shape_groups(doc:dict,section:str)->list[dict]:
    return [group for top in doc[section]['list']
            for group in top.get('items',())]


def source_move_limit_lineage(source_doc:dict,target_doc:dict)->dict:
    """Independently compare original EDF4.1 shape bytes with R1E target.

    EDF4.1 has a global EnvmapTexture. R1E bridged it by reusing the
    original map's *one* source move_limit rectangle and its exact center,
    making a target-owned single local_cubemap area; no native donor map.
    """
    source_shapes=[shape for top in source_doc['shapes']['list']
                   for group in top.get('sets',())
                   for shape in group.get('items',())]
    src=_one(source_shapes,'original source move-limit rectangle')
    if src.get('type')!='Rectangle':
        raise ValueError('R199 original source move-limit shape is not Rectangle')
    source_data=_one(src.get('data',()),'source rectangle block')
    target_shapes=_shape_groups(target_doc,'shapes')
    if (len(target_shapes)!=1 or
            target_shapes[0].get('name')!='local_cubemap'):
        raise ValueError('R199 R1E weather shape group must be local_cubemap')
    tgt=_one(target_shapes[0].get('items',()),'R1E weather shape')
    if (tgt.get('type')!='Rectangle'
            or tgt.get('name')!='EDF41_GLOBAL_ENVMAP'):
        raise ValueError('R199 R1E source-derived shape identity drift')
    target_data=_one(tgt.get('data',()),'R1E target rectangle block')
    if any(source_data.get(key)!=target_data.get(key) for key in LINEAGE_KEY):
        raise ValueError('R199 R1E target cubemap rectangle differs from original move_limit')
    point_groups=_shape_groups(target_doc,'points')
    if len(point_groups)!=1 or point_groups[0].get('name')!='local_cubemap':
        raise ValueError('R199 R1E target point group must be local_cubemap')
    point=_one(point_groups[0].get('items',()),'R1E weather capture point')
    if (point.get('name')!='EDF41_GLOBAL_ENVMAP'
            or len(point.get('pos',()))!=4 or
            tuple(point['pos'][:3])!=tuple(source_data['v0'][:3])):
        raise ValueError('R199 R1E capture point center differs from original move_limit')
    return {
        'source_EDF41_move_limit_rectangles':len(source_shapes),
        'target_local_cubemap_rectangles':1,
        'source_rectangle_float32_blobs_preserved':len(LINEAGE_KEY),
        'capture_center_source_v0_float32_xyz_exact':True,
        'area_policy':'HISTORICAL_R1E_SOURCE_MOVE_LIMIT_SINGLE_GLOBAL_ENV_AREA',
        'no_EDF6_map_donor':True,
    }
