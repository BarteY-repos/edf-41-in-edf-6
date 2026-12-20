"""Reconcile MAPO destruction resources and every original Havok body they name."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import sys


def audit(args):
    p = args.project
    sys.path[:0] = [str(p / 'source/components/missions/tools'), str(p / 'source/components/missions/pylib'),
                    str(p / 'source/components/maps/pylib'), str(p / 'reference_r338/components/maps/backend')]
    from bigmap import DEF, MapB, Marc
    from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES
    from edf41_source_mad import e41_bodies, extract_mesh_body
    from hkcms import bodies as edf6_bodies
    from hktag import Tag
    from map_legacy import mapb_from_legacy, parse_marc_lenient
    from source_collision_lifecycle import placements
    from source_model_nav_geometry import (crash_holder_type, direct_mesh_group, mapo_replacements,
                                           ordinary_model_phases, resource_key)

    installed = ArchiveSet(args.edf41)
    override = args.bundle / 'Mods/MissionBundles/EDF41_Standalone/override/MAP'
    maps = {}
    totals = Counter()
    for level in sorted(ORIGINAL_MAP_FAMILIES):
        source_mac, source_mad = (installed.read(f'MAP/{level}.{ext}') for ext in ('MAC', 'MAD'))
        _, sections = parse_marc_lenient(source_mac)
        members = dict(sections)
        replacements = list(mapo_replacements(members['map.mapo']))
        target_mac = (override / f'{level}.MAC').read_bytes()
        if replacements != list(mapo_replacements(Marc.parse(target_mac).get('map.mapo'))):
            raise ValueError(f'{level}: conversion changed the MAPO model/collision phase binding')
        counts = Counter()
        result = {'source_mac_sha256': sha256(source_mac).hexdigest(),
                  'source_mad_sha256': sha256(source_mad).hexdigest(),
                  'candidate_mac_sha256': sha256(target_mac).hexdigest(),
                  'counts': counts, 'multiple_body_resources': {}, 'crash_holder_setting_by_asset_type': {},
                  'ordinary_model_phase_layers': Counter()}
        maps[level] = result
        if not replacements:
            continue
        rows = list(placements(source_mac))
        mapb = MapB(mapb_from_legacy(members['map.mapb']))
        settings = {}
        reader, raw_bodies = e41_bodies(source_mad)
        by_resource = defaultdict(list)
        for body in raw_bodies:
            by_resource[body.name.partition('.')[0].casefold()].append(body)
        target_mad = (override / f'{level}.MAD').read_bytes()
        candidate = {name.casefold() for name in edf6_bodies(Tag(Marc.parse(target_mad).get('collision.hkt')))}
        result['candidate_mad_sha256'] = sha256(target_mad).hexdigest()
        for repl in replacements:
            row = rows[repl.placement]
            asset_type = PureWindowsPath(row.asset).suffix
            counts['phased_mapo_entries'] += 1
            counts[asset_type] += 1
            definition = mapb.def_index(row.index)
            if definition not in settings:
                settings[definition] = crash_holder_type(mapb, definition, DEF)
            setting = settings[definition]
            asset_settings = result['crash_holder_setting_by_asset_type'].setdefault(asset_type, Counter())
            asset_settings['absent' if setting is None else str(setting)] += 1
            if row.entry_collision is None or repl.collision != row.entry_collision.resources[0][1]:
                raise ValueError(f'{level}/{row.index}: body route disagrees with the MAPO reader')
            resource = resource_key(repl.collision)
            if repl.model is None or resource_key(repl.model) != resource:
                raise ValueError(f'{level}/{row.index}: replacement has a divergent model and collision name')
            exact = by_resource[resource]
            if not exact:
                raise ValueError(f'{level}/{row.index}: original MAD lacks {repl.collision}')
            absent = sorted(body.name for body in exact if body.name.casefold() not in candidate)
            if absent:
                raise ValueError(f'{level}/{row.index}: conversion dropped replacement bodies {absent}')
            counts['source_bodies_preserved_by_name'] += len(exact)
            if row.model_hkt_request:
                bodies = by_resource[resource_key(row.model_hkt_request)]
                inputs = tuple(bodies) + tuple(exact)
                phases = ordinary_model_phases(reader, inputs, row, repl, extract_mesh_body)
                if phases.intact_model.name.casefold() not in candidate:
                    raise ValueError(f'{level}/{row.index}: conversion dropped the intact model collision')
                counts['ordinary_model_both_shapes_decoded'] += 1
                counts['ordinary_model_intact_triangles'] += len(phases.intact_model.local_faces)
                counts['ordinary_model_wreck_triangles'] += len(phases.fixed_wreck.local_faces)
                result['ordinary_model_phase_layers'][f'{phases.intact_layer}->{phases.wreck_layer}'] += 1
            if len(exact) == 1:
                counts['single_body_placements'] += 1
                continue
            counts['multiple_body_placements'] += 1
            groups = result['multiple_body_resources']
            if repl.collision not in groups:
                meshes = direct_mesh_group(reader, exact, repl.collision, extract_mesh_body)
                groups[repl.collision] = {'placements': [], 'bodies': [
                    {'name': body.name, 'original_body_id': body.body_id, 'original_shape_id': body.shape_id,
                     'original_shape_class': body.shape_class, 'triangles': len(mesh.local_faces),
                     'stored_translation': mesh.body_matrix[3, :3].tolist()}
                    for body, mesh in zip(exact, meshes, strict=True)]}
            groups[repl.collision]['placements'].append(row.index)
        totals.update(counts)
        print(level, dict(counts), flush=True)
    return {'scope': 'EXACT_MAPO_REPLACEMENT_RESOURCES_AND_ORIGINAL_MAD_BODY_GROUPS',
            'totals': dict(totals), 'maps': maps, 'active_nav_generated': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'edf41', 'bundle', 'output'):
        parser.add_argument(f'--{arg}', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write('\n')
    print(json.dumps(result['totals'], indent=2))
