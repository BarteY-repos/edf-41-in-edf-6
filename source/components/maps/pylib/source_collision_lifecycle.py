"""EDF4.1 MAPB damage eligibility, ordered collapse links and MAPO part routing."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath
import struct

import bigmap
import map_legacy
import sgo


@dataclass(frozen=True)
class CollisionPart:
    source_slot: int | None
    resources: tuple[tuple[int, str], ...]
    offset: tuple[float, float, float] | None = None
    quaternion: tuple[float, float, float, float] | None = None
    scale: tuple[float, float, float, float] | None = None
    model: str | None = None
    flags: tuple[int, int] | None = None


@dataclass(frozen=True)
class Placement:
    index: int
    asset: str
    position: tuple[float, float, float]
    rotation_degrees: tuple[float, float, float]
    category: int
    max_durability: float
    base_damage_eligible: bool
    collapse_children: tuple[int, ...]
    model_hkt_request: str | None
    entry_collision: CollisionPart | None
    near_parts: tuple[CollisionPart, ...]
    far_parts: tuple[CollisionPart, ...]
    animated_hkt_request: str | None = None
    fence_type: int | None = None


def _read_parts(raw, base, field, slot_table, slot_count, stride, references, reference_count, strings):
    offset, count = struct.unpack_from('<iI', raw, base + field)
    if not count:
        return ()
    start = base + offset
    if (start - references) % 4 or start < references or start + count * 4 > references + reference_count * 4:
        raise ValueError(f'MAPO parts at {base:#x} do not use the MAPO reference table')
    parts = []
    for ref in range(start, start + count * 4, 4):
        source = ref + struct.unpack_from('<i', raw, ref)[0]
        slot, remainder = divmod(source - slot_table, stride)
        if remainder or not 0 <= slot < slot_count:
            raise ValueError(f'MAPO part at {source:#x} does not use the MAPO slot table')
        resources = []
        for field in map_legacy.OBJ_STR_FIELDS:
            pointer = struct.unpack_from('<i', raw, source + field)[0]
            name = strings[source + pointer] if pointer else ''
            if name.casefold().endswith('.hkt'):
                resources.append((field, name))
        model = struct.unpack_from('<i', raw, source + 0x20)[0]
        position = struct.unpack_from('<i', raw, source + 0x0C)[0]
        rotation = struct.unpack_from('<i', raw, source + 0x08)[0]
        scale = struct.unpack_from('<i', raw, source + 0x10)[0]
        parts.append(CollisionPart(
            slot, tuple(resources),
            struct.unpack_from('<3f', raw, source + position) if position else None,
            struct.unpack_from('<4f', raw, source + rotation) if rotation else None,
            struct.unpack_from('<4f', raw, source + scale) if scale else None,
            strings[source + model] if model else None, struct.unpack_from('<BB',raw,source),
        ))
    return tuple(parts)


def placements(mac_bytes: bytes):
    """Keep parts distinct even when placements share the same collision resource."""
    _, members = map_legacy.parse_marc_lenient(mac_bytes)
    tables = dict(members)
    mb = bigmap.MapB(map_legacy.mapb_from_legacy(tables['map.mapb']))
    raw = tables['map.mapo']
    _, stride = map_legacy.mapo_layout(raw)
    entries, entry_count, far_table, far_count = struct.unpack_from('<4I', raw, 8)
    slot_table, slot_count, references, reference_count = struct.unpack_from('<4I', raw, 0x20)
    if entry_count != mb.rec_n:
        raise ValueError('Original MAPB and MAPO have different placement counts')
    strings = dict(map_legacy.pool_strings(raw))
    definitions = {}
    for definition in range(mb.def_n):
        name = mb.def_name(definition)
        default = None
        at = mb.def_off + definition * bigmap.DEF
        animated = None
        config = None
        if name.casefold().endswith(('.mdx','.mosb')):
            # Preload_Model builds the request from the MAPB definition name
            # (EDF41.exe+124C30). Preload_AnimationModel is a different path.
            pointer = struct.unpack_from('<i', mb.raw, at + 4)[0]
            if pointer:
                start = at + 4 + pointer
                config = sgo.load(data=mb.raw[start:map_legacy.sgo_extent(mb.raw, start)])
            if name.casefold().endswith('.mdx') and struct.unpack_from('<I', mb.raw, at + 0x10)[0]:
                request = str(PureWindowsPath(name).with_suffix('.hkt'))
                if isinstance(config, dict) and 'HAS_ANIMATION' in config:
                    # 122F70: def+0x0C -> 519D70 -> .hkt (9D3348), then 114380.
                    animated = request
                else:
                    default = request
        fence = config.get('FenceType') if isinstance(config,dict) else None
        definitions[definition] = name, default, animated, fence
    for index in range(mb.rec_n):
        definition = mb.def_index(index)
        category = mb.def_type(definition)
        max_durability = struct.unpack_from('<f', mb.raw, mb.def_off + definition * bigmap.DEF + 0x18)[0]
        children = tuple(bigmap.children(mb, index))
        if any(not 0 <= child < mb.rec_n for child in children):
            raise ValueError(f'MAPB placement {index} refers to an invalid collapse child')
        entry = entries + index * map_legacy.MAPO_ENT
        near = far = ()
        entry_collision = None
        # Inactive entries can contain uninitialized pointers. MAPO +8 is
        # the near-reference count. These entries are cleared by the converter.
        if struct.unpack_from('<I', raw, entry + 8)[0]:
            resource, far_pointer = struct.unpack_from('<2i', raw, entry + 0x14)
            if resource:
                name = strings[entry + resource]
                if name.casefold().endswith('.hkt'):
                    entry_collision = CollisionPart(None, ((0x14, name),))
            arguments = (slot_table, slot_count, stride, references, reference_count, strings)
            near = _read_parts(raw, entry, 4, *arguments)
            if far_pointer:
                far_index, remainder = divmod(entry + far_pointer - far_table, 12)
                if remainder or not 0 <= far_index < far_count:
                    raise ValueError(f'MAPO placement {index} refers to an invalid distant part row')
                far = _read_parts(raw, far_table + 12 * far_index, 0, *arguments)
        asset, model_hkt, animated, fence = definitions[definition]
        yield Placement(index, asset, mb.pos(index),
                        struct.unpack_from('<3f', mb.record(index), 0x10),
                        category, max_durability, max_durability > 0 and category != 3,
                        children, model_hkt, entry_collision, near, far, animated, fence)
