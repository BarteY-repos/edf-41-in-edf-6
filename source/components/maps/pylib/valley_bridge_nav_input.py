"""The two registered collision meshes for Valley's original bridge."""
from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from source_model_nav_geometry import OrdinaryModelPhases, mapo_replacements, ordinary_model_phases


@dataclass(frozen=True)
class ValleyBridgeCollision:
    placement: int
    collapse_children: tuple[int, ...]
    intact_triangles: np.ndarray
    wreck_triangles: np.ndarray
    phases: OrdinaryModelPhases


def original_bridge_collision(mac, mad, registered):
    """Resolve the original meshes and apply the poses used at native registration."""
    from edf41_source_mad import e41_bodies, extract_mesh_body
    from map_legacy import parse_marc_lenient
    from source_collision_lifecycle import placements

    owner = 311
    placement = next(item for item in placements(mac) if item.index == owner)
    if placement.model_hkt_request != 'sk_valleybridge1.hkt' or len(placement.collapse_children) != 24:
        raise ValueError('Original Valley bridge placement does not match the recorded lifecycle')
    _, members = parse_marc_lenient(mac)
    replacement = next(item for item in mapo_replacements(dict(members)['map.mapo']) if item.placement == owner)
    reader, bodies = e41_bodies(mad)
    phases = ordinary_model_phases(reader, bodies, placement, replacement, extract_mesh_body)
    intact, wreck = registered['world_insertion'], registered['fixed_wreck_insertion']
    if (registered['source_mac_sha256'] != sha256(mac).hexdigest()
            or registered['source_mad_sha256'] != sha256(mad).hexdigest()
            or registered['placement'] != owner or registered['original_body'] != phases.intact_model.name
            or registered['fixed_wreck_body'] != phases.fixed_wreck.name
            or wreck['mapo_resource_requested'] != phases.wreck_resource
            or not np.array_equal(intact['placement_translation'][:3], placement.position)
            or not np.array_equal(wreck['placement_translation'], intact['placement_translation'])
            or not np.array_equal(intact['placement_quaternion'], (0., 0., 0., 1.))
            or not np.array_equal(wreck['placement_quaternion'], intact['placement_quaternion'])
            or any(placement.rotation_degrees) or intact['filter_layer'] != phases.intact_layer
            or wreck['filter_layer'] != phases.wreck_layer):
        raise ValueError('The native registration readback does not match both Valley collision states')
    rotation = np.eye(3)
    return ValleyBridgeCollision(
        owner,
        placement.collapse_children,
        phases.intact_model.at_registered_pose(rotation, intact['placement_translation'][:3]),
        phases.fixed_wreck.at_registered_pose(rotation, wreck['placement_translation'][:3]),
        phases,
    )


def replace_intact_bridge(world, bridge):
    """Replace the old combined model/debris rows before the intact NAV state is baked."""
    ids = np.flatnonzero(world['owner'] == bridge.placement)
    if not len(ids) or ids[-1] - ids[0] + 1 != len(ids):
        raise ValueError('Expected one contiguous Valley bridge block in the collision input')
    start, stop = ids[0], ids[-1] + 1
    triangles = np.concatenate((world['triangles'][:start], bridge.intact_triangles, world['triangles'][stop:]))
    owners = np.concatenate((world['owner'][:start], np.full(len(bridge.intact_triangles), bridge.placement),
                             world['owner'][stop:]))
    return {**world, 'triangles': triangles, 'owner': owners}
