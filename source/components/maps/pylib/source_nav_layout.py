"""Source-derived NVMD slot ordering. No terrain samples or B heights synthesized here."""
from source_nav_state import state_pair


def slot_states(asset, category, fence, has_near, permanent_part):
    """Return one slot per profile. None skips, 0 reserves, 1 or 2 activates."""
    if permanent_part and not has_near:
        raise ValueError('Permanent part without collision')
    terrain = asset.casefold().endswith(('.fmep', '.shfb'))
    reserve = terrain or (has_near and (category in (3,10) or fence == 0 or permanent_part))
    return tuple(state or (0 if reserve else None)
                 for state in state_pair(category, fence, has_near))


def plan_slots(placement_count, active, reserved_mapb):
    """Return A and a B ordinal-to-MAPB vector with None for neutral rows."""
    if type(placement_count) is not int or not 1 <= placement_count <= 65535:
        raise ValueError('Invalid placement count')
    if not isinstance(reserved_mapb,(list,tuple)):
        raise ValueError('Explicit reserved MAPB list required')
    active = tuple(active)
    all_ids = active + tuple(reserved_mapb)
    if any(type(x) is not int or not 0 <= x < placement_count for x in all_ids):
        raise ValueError('Slot outside MAPB')
    if len(set(all_ids)) != len(all_ids):
        raise ValueError('Repeated or conflicting MAPB slot')
    owners = set(active)
    links = [65535] * (max(all_ids,default=0)+1)
    records = [None]
    last_owner = max(owners,default=-1)
    for i in sorted(all_ids):
        if i > last_owner:
            break
        if i in owners:
            links[i] = len(records)
            records.append(i)
        else:
            records.append(None)
    if len(records)>65535:
        raise ValueError('B capacity exceeded')
    return tuple(links),tuple(records)

def seed_rows(links, costs):
    """Retained C entries only. These confer no role on a polygon."""
    for cost in ((0,1) if set(costs)=={1} else (0,)):
        yield (0,0,cost)
        for link in links:
            if link!=65535:
                yield (link,0,cost)


def source_slots(objects, groups):
    """Derive both source profiles from resolved near collisions only."""
    from source_model_nav_geometry import resource_key
    profiles={k:{'reserved_mapb':[], 'states':[]} for k in ('HUMAN','BIG')}
    for i,obj in enumerate(objects):
        if i!=obj.index:
            raise ValueError('Noncanonical MAPB order')
        near=permanent=False
        for stage,part,resource in groups.requests(obj):
            if stage=='far' or not groups.by_name.get(resource_key(resource)):
                continue
            near=True
            if part is not None and part.flags[0]==1:
                permanent=True
        # Water is excluded from active shape projection. A resolved water
        # collision still consumes a static slot, as in the EDF6 MDX census.
        if obj.category==10:
            water=obj.model_hkt_request or obj.animated_hkt_request
            if water and groups.by_name.get(resource_key(water)):
                near=True
        slots=slot_states(obj.asset,obj.category,obj.fence_type,near,permanent)
        for profile,value in zip(profiles.values(),slots,strict=True):
            if value==0:
                profile['reserved_mapb'].append(i)
            elif value is not None:
                profile['states'].append([i,value])
    return profiles


def verify_layout(source, report):
    """Check all submitted reservations and owners against the MAC/MAD-bound census."""
    record=report['maps'][source['map']]
    profile=record['profiles'][source['profile']]
    if (source['mac_sha256']!=record['mac_sha256'] or source['mad_sha256']!=record['mad_sha256']
            or source['placement_count']!=profile['counts']['placements']
            or source.get('reserved_mapb')!=profile['reserved_mapb']
            or sorted([[i,state] for i,state,height in source['owners']])!=profile['states']):
        raise ValueError('Active source differs from the original placement slot census')
