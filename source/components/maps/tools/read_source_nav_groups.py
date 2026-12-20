"""Produce source-local support candidates for complete loaded groups, separate from activation."""
from collections import Counter
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


def run(p,game):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                          'source/components/maps/pylib','reference_r338/components/maps/backend')]
    from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES
    from source_collision_lifecycle import placements
    from source_nav_groups import SourceGroups
    from edf41_source_mad import e41_bodies
    from source_nav_state import state_pair
    pinned = json.loads((p/'upstream_nav_2026_12_10/ORIGINAL_NAV_INPUTS_16_V2.json').read_text())['maps']
    archives=ArchiveSet(game)
    maps, totals = {}, Counter()
    for name in sorted(ORIGINAL_MAP_FAMILIES):
        mac,mad = [archives.read('MAP/'+name+'.'+ext) for ext in ('MAC','MAD')]
        hashes = {k+'_sha256':sha256(v).hexdigest() for k,v in [('mac',mac),('mad',mad)]}
        if any(pinned[name][k] != v for k,v in hashes.items()):
            raise ValueError('Unrecognized original ' + name)
        groups = SourceGroups(*e41_bodies(mad))
        stats, rows, absent, errors = Counter(), {}, Counter(), Counter()
        states = {'HUMAN':[], 'BIG':[]}
        uncertain = {'HUMAN':[], 'BIG':[]}
        for obj in placements(mac):
            stats['placements']+=1
            if not (obj.model_hkt_request or obj.animated_hkt_request or obj.asset.lower().endswith('.mosb')):
                stats['outside_routes_'+Path(obj.asset).suffix]+=1
                continue
            tag = 'mdx' if obj.model_hkt_request else 'animated' if obj.animated_hkt_request else 'mosb'
            stats[tag]+=1
            try:
                requested=list(groups.resolve(obj))
            except (ValueError, KeyError) as err:
                errors[str(err)]+=1
                stats['unresolved_geometry']+=1
                continue
            tops, floors, multiple, missing = {}, {}, [], []
            for stage,part,resource,values in requested:
                stats[stage+'_requests']+=1
                if not values:
                    absent[resource]+=1
                    stats[stage+'_absent']+=1
                    missing.append(resource)
                    continue
                stats[stage+'_resolved']+=1
                stats[stage+'_body_instances']+=len(values)
                if len(values)>1:
                    stats[stage+'_multiple']+=1
                    multiple.append([stage,part.source_slot if part else None,resource,values])
                top = max(v[2] for v in values)
                tops[stage] = max(tops.get(stage,top),top)
                lower = min(v[2] for v in values)
                floors[stage] = max(floors.get(stage,lower),lower)
            if not tops:
                stats[tag+'_without_group']+=1
                continue
            stats[tag+'_with_height']+=1
            if obj.base_damage_eligible:
                stats[tag+'_damage_with_height']+=1
            if missing:
                stats[tag+'_partial']+=1
            if multiple:
                stats[tag+'_multi_owner']+=1
            if 'near' in tops and 'far' in tops and abs(tops['near']-tops['far'])>0.001:
                stats['near_far_differ_gt_mm']+=1
            if obj.fence_type is not None:
                stats['explicit_fence_type']+=1
            phase = {'mdx':'model','animated':'animated','mosb':'near'}[tag]
            near = tops.get(phase)
            pair = state_pair(obj.category,obj.fence_type,near is not None)
            for profile,state in zip(('HUMAN','BIG'),pair,strict=True):
                if state:
                    states[profile].append([obj.index,state,near])
                    stats[f'{profile}_state_{state}']+=1
                    if multiple:
                        stats[profile+'_multi_resource']+=1
                        if near-floors[phase]>0.001:
                            stats[profile+'_depends_on_body_choice_gt_mm']+=1
                            uncertain[profile].append([obj.index,floors[phase],near])
                        else:
                            stats[profile+'_body_choice_invariant_mm']+=1
            rows[obj.index]=[tops, multiple, sorted(set(missing))]
        print(name,stats['unresolved_geometry'],errors.most_common(5),flush=True)
        if errors:
            raise ValueError(f'Cannot resolve all group shapes for {name}: {errors}')
        totals.update(stats)
        maps[name]={**hashes,'counts':dict(stats),'absent':dict(absent),'errors':dict(errors),'by_mapb':rows,'candidate_owners':states,'choice_sensitive':uncertain}
    if set(maps)!=set(pinned) or len(maps)!=16:
        raise ValueError('Original roster mismatch')
    return {'scope':'EDF41_GROUP_SUPPORT_CANDIDATES_ONLY','profiles':['HUMAN','BIG'],
            'row_schema':['tops_m_by_stage','multi_body_groups_stage_slot_resource_bodyID_shapeID_top','absent_requests'],
            'production_ready':False,'state_policy':'EDF6 native getter fallback verified, profile mapping calibrated on stock EDF6','counts':dict(totals),'maps':maps}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('project','edf41','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    args = parser.parse_args()
    result=run(args.project,args.edf41)
    print(result['counts'])
    with args.output.open('x',encoding='utf8') as out:
        json.dump(result,out,separators=(',',':'),allow_nan=False)
        out.write('\n')

