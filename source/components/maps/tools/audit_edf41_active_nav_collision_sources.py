"""Census exact intact and destroyed model collision routes in all original maps."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys


def audit(args):
    p = args.project
    sys.path[:0] = [str(p / 'source/components/missions/tools'), str(p / 'source/components/missions/pylib'),
                    str(p / 'source/components/maps/pylib'), str(p / 'reference_r338/components/maps/backend')]
    from bigmap import DEF, MapB
    from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES
    from edf41_source_mad import e41_bodies
    from map_legacy import mapb_from_legacy, parse_marc_lenient
    from source_collision_lifecycle import placements
    from source_model_nav_geometry import broken_model, resource_key

    installed = ArchiveSet(args.edf41)
    maps = {}
    totals = Counter()
    for level in sorted(ORIGINAL_MAP_FAMILIES):
        mac, mad = (installed.read(f'MAP/{level}.{ext}') for ext in ('MAC', 'MAD'))
        _, members = parse_marc_lenient(mac)
        mapb = MapB(mapb_from_legacy(dict(members)['map.mapb']))
        _, bodies = e41_bodies(mad)
        names = defaultdict(list)
        for body in bodies:
            names[body.name.partition('.')[0].casefold()].append(body.name)
        counts = Counter()
        missing_models = Counter()
        broken_models = Counter()
        for placement in placements(mac):
            if not placement.base_damage_eligible:
                # This check applies to normal damage through the model's
                # base HP. Script and collapse links can still activate cases.
                continue
            counts['base_damage_eligible'] += 1
            if placement.model_hkt_request:
                hits = names[resource_key(placement.model_hkt_request)]
                states = ('no_exact_body', 'one_exact_body', 'multiple_exact_bodies')
                counts['ordinary_model_' + states[min(2, len(hits))]] += 1
                if len(hits) != 1:
                    missing_models[placement.asset] += 1
            else:
                counts['no_ordinary_model_request'] += 1
            destroyed = broken_model(mapb, placement.index, DEF)
            if not destroyed:
                continue
            counts['with_destroyed_model'] += 1
            path = resource_key(destroyed)
            count = len(names[path])
            counts['destroyed_model_' + ('no_exact_body' if not count else 'exact_body')] += 1
            if placement.entry_collision:
                resource = placement.entry_collision.resources[0][1]
                counts['destroyed_model_exact_mapo_entry' if resource_key(resource) == path
                       else 'destroyed_model_different_mapo_entry'] += 1
            else:
                counts['destroyed_model_no_mapo_entry'] += 1
            broken_models[(destroyed, count)] += 1
        totals.update(counts)
        maps[level] = {
            'source_mac_sha256': sha256(mac).hexdigest(),
            'source_mad_sha256': sha256(mad).hexdigest(),
            'counts': dict(counts),
            'ordinary_names_without_unique_body': dict(missing_models),
            'destroyed_model_counts': [{'name': name, 'exact_source_bodies': bodies, 'placements': n}
                                       for (name, bodies), n in sorted(broken_models.items())],
        }
    return {'scope': 'ORIGINAL_EDF41_MODEL_COLLISION_ROUTES_FOR_BASE_DAMAGE_ELIGIBLE_PLACEMENTS',
            'maps': maps, 'totals': dict(totals), 'active_nav_generated': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf41', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2)
        out.write('\n')
    print(json.dumps(result['totals'], indent=2))
