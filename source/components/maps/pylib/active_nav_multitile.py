"""Only explicit, per-profile EDF4.1 owners and final ordered triangles may reach the active writer."""
from dataclasses import dataclass
from hashlib import sha256
import math
import struct
from active_nvmd_face_bindings import FaceBinding, NO_MODIFIER, plan_face_bindings


def tile_key(tile):
    """Fingerprint vertex IDs, positions and oriented face loops in actual IR order."""
    ir = tile.ir
    h = sha256(struct.pack('<III', tile.uid, len(ir.vertices), len(ir.faces)))
    for v in ir.vertices:
        h.update(struct.pack('<3d', *v))
    for f in ir.faces:
        h.update(struct.pack('<I', len(f.vertices)))
        h.update(struct.pack('<%dI' % len(f.vertices), *f.vertices))
    return h.hexdigest()


@dataclass(frozen=True)
class BoundSource:
    placement_count: int
    a_links: tuple
    b_records: tuple
    rows: tuple
    tile_keys: tuple
    indices: tuple


def bind_source(source, map_name, suffix, placement_count, tiles):
    if suffix not in ('NAVMESH_H','NAVMESH'):
        raise ValueError('Unknown NAV profile')
    profile = 'HUMAN' if suffix == 'NAVMESH_H' else 'BIG'
    if (source['map'] != map_name or source['profile'] != profile
            or source['placement_count'] != placement_count or not 0 < placement_count <= NO_MODIFIER
            or not tiles or len(source['tiles']) != len(tiles)):
        raise ValueError('Active source does not describe this map, placement table and profile')
    if 'reserved_mapb' not in source:
        raise ValueError('Missing source reservation list for native A/B layout')
    links, records = plan_owners(placement_count, source['owners'], source['reserved_mapb'])
    if profile=='BIG' and any(state==2 for state,_ in records):
        raise ValueError('BIG cannot register HUMAN-only low obstacles')
    deck=source.get('_verified_deck',frozenset())
    if map_name=='SK_VALLEY01' and (not isinstance(deck,frozenset) or not deck):
        raise ValueError('Apply Valley geometry evidence before binding')
    keys, faces, counts = [], [], []
    for tile, spec in zip(tiles,source['tiles'],strict=True):
        key = tile_key(tile)
        if (tile.uid != spec['uid'] or key != spec['ordered_ir_sha256'] or not tile.ir.faces
                or len(tile.ir.faces) != len(spec['faces'])):
            raise ValueError(f'Stale, partial or reordered tile {tile.uid}')
        keys.append(key)
        counts.append(len(tile.ir.faces))
        for row in spec['faces']:
            if not isinstance(row,(tuple,list)) or len(row) != 3:
                raise ValueError('Each final face needs both owners and an explicit cost class')
            faces.append(FaceBinding(*row))
    if len(set(keys)) != len(tiles) or len({t.uid for t in tiles}) != len(tiles):
        raise ValueError('Duplicate tile')
    # Retained (unreferenced) rows also use MAPB ordinals, never external B indices.
    retained = [FaceBinding(*row) for row in source['retained_faces']]
    from source_nav_layout import seed_rows
    seeds = seed_rows(links,{face.cost_class for face in faces})
    plan = plan_face_bindings(links,records,faces+retained,retained_rows=seeds)
    # Only referenced faces participate. Unused native seed rows can have other pairs.
    cursor=0
    for tile,count in zip(tiles,counts):
        for local in range(count):
            s,o,_=plan.rows[plan.face_indices[cursor]]
            cursor+=1
            pair=records[s][0],records[o][0]
            is_deck=map_name=='SK_VALLEY01' and (tile.uid,local) in deck
            if map_name=='SK_VALLEY01' and faces[cursor-1].support==311 and not is_deck:
                raise ValueError('Bridge support outside verified lost deck')
            if is_deck and faces[cursor-1].support!=311:
                raise ValueError('Missing bridge support')
            validate_live_pair(profile,pair,is_deck)
    start, indices = 0, []
    for count in counts:
        indices.append(plan.face_indices[start:start+count])
        start += count
    return BoundSource(placement_count,tuple(links),tuple(records),plan.rows,tuple(keys),tuple(indices))


def plan_owners(placement_count, owners, reserved_mapb):
    """Allocate active slots and source-derived neutral holes in MAPB order."""
    from source_nav_layout import plan_slots
    values = {}
    for placement, state, value in owners:
        if (type(placement) is not int or placement in values
                or type(state) is not int or state not in (1, 2)
                or type(value) not in (float, int) or not math.isfinite(value) or abs(value) > 3.4028234663852886e38):
            raise ValueError('Duplicate or invalid MAPB owner, B state or height')
        values[placement] = (state, struct.unpack('<f', struct.pack('<f', value))[0])
    links, indices = plan_slots(placement_count,values,reserved_mapb)
    records = tuple((0,0.) if i is None else values[i] for i in indices)
    return links,records


def bind_valley_support(source, report):
    """Apply only the demonstrated losses. Protect the entire lower crossing from owner 311."""
    if source['map'] != 'SK_VALLEY01' or report['map'] != source['map']:
        raise ValueError('Wrong map for bridge evidence')
    check = report['variants'][source['profile']]['geometry_check']
    if (check['pass_geometry'] is not True or check['lost_support_owner'] != 311
            or check['lower_protected_from_owner'] != 311
            or check['upper_crossing_after_excluding_proven_lost_support']
            or not check['upper_crossing_existing_edges']
            or not check['lower_crossing_existing_edges_clear_of_both_bridge_meshes']):
        raise ValueError('Bridge geometry did not verify')
    tiles = source['tiles']
    if [[t['uid'],len(t['faces']),t['ordered_ir_sha256']] for t in tiles] != check['tile_order']:
        raise ValueError('Bridge evidence is stale for this final mesh')
    lost = set(map(tuple,check['lost_support']))
    bottom = set(map(tuple,check['lower_crossing_existing_edges_clear_of_both_bridge_meshes']))
    if lost & bottom or not lost.intersection(map(tuple,check['upper_crossing_existing_edges'])):
        raise ValueError('Inconsistent crossing evidence')
    copied = [{**t,'faces':list(t['faces'])} for t in tiles]
    by_uid = {t['uid']:t['faces'] for t in copied}
    for uid, index in lost | bottom:
        if uid not in by_uid or not 0 <= index < len(by_uid[uid]):
            raise ValueError('Unknown bridge face')
        rows = by_uid[uid]
        support, obstruction, cost = rows[index]
        if (uid,index) in lost:
            if support not in ('bridge_pending',311) or obstruction == 311:
                raise ValueError('Lost deck support conflicts with another classification')
            rows[index] = (311,obstruction,cost)
        elif 311 in (support,obstruction):
            raise ValueError('The bridge cannot gate the dry lower passage')
    return {**source,'tiles':copied,'_verified_deck':frozenset(lost)}




def validate_live_pair(profile,pair,is_deck=False):
    # NAV_COST_AND_ROLE_VALIDATION, 100 original EDF6 worlds.
    if profile=='HUMAN' and pair in ((0,0),(1,0),(0,2),(1,2)):return
    if profile=='BIG' and pair in ((0,0),(0,1)):return
    # Requested dynamic Valley deck, still requires a BIG runtime check.
    if profile=='BIG' and is_deck and pair==(1,0):return
    raise ValueError(f'Unsupported EDF6 live C roles for {profile}: {pair}')
