"""Read EDF4.1 model collision geometry by exact resource identity."""
from dataclasses import dataclass
from pathlib import PureWindowsPath
import struct

import numpy as np


@dataclass(frozen=True)
class ModelCollision:
    name: str
    body_id: int
    shape_id: int
    body_matrix: np.ndarray
    local_faces: np.ndarray

    def at_registered_pose(self, rotation, translation):
        """Place the shape using the world pose supplied to Havok registration."""
        return self.local_faces @ rotation.T + translation


@dataclass(frozen=True)
class MapoReplacement:
    placement: int
    model: str | None
    collision: str | None


@dataclass(frozen=True)
class OrdinaryModelPhases:
    placement: int
    intact_model: ModelCollision
    intact_resource: str
    intact_layer: int
    fixed_wreck: ModelCollision
    wreck_resource: str
    wreck_layer: int


def ordinary_model_phases(reader, bodies, placement, replacement, extract_mesh_body):
    """Resolve the single-body Preload_Model/FixedCrashModel path from original inputs."""
    intact = placement.model_hkt_request
    wreck = replacement.collision
    if (replacement.placement != placement.index or not placement.base_damage_eligible or not intact or not wreck
            or replacement.model is None or resource_key(replacement.model) != resource_key(wreck)
            or placement.category == 10):
        raise ValueError(f'MAPB record {placement.index} does not use this original model lifecycle')
    return OrdinaryModelPhases(
        placement.index, direct_mesh(reader, bodies, intact, extract_mesh_body), intact,
        17 if placement.category in (2, 4, 5, 6) else 13,
        direct_mesh(reader, bodies, wreck, extract_mesh_body), wreck, 16,
    )


def mapo_replacements(raw):
    """Read MAPO entry +0x10/+0x14 for model and structure placements."""
    from map_legacy import MAPO_ENT, mapo_layout, pool_strings

    mapo_layout(raw)
    entries, count = struct.unpack_from('<2I', raw, 8)
    if entries + count * MAPO_ENT > len(raw):
        raise ValueError('MAPO placement table overruns the file')
    strings = dict(pool_strings(raw))
    for ordinal in range(count):
        entry = entries + ordinal * MAPO_ENT
        parts, model, collision = struct.unpack_from('<I4xii', raw, entry + 8)
        if not parts or not (model or collision):
            continue
        yield MapoReplacement(ordinal, strings[entry + model] if model else None,
                              strings[entry + collision] if collision else None)


def broken_model(mapb, ordinal, definition_stride):
    """Return the MAPB definition's destroyed-model path, when present."""
    at = mapb.def_off + mapb.def_index(ordinal) * definition_stride + 0x14
    offset = struct.unpack_from('<i', mapb.raw, at)[0]
    if not offset:
        return None
    position = at + offset
    if position < 0 or position % 2:
        raise ValueError(f'MAPB record {ordinal} has an invalid destroyed-model pointer')
    end = next((i for i in range(position, len(mapb.raw) - 1, 2)
                if mapb.raw[i:i + 2] == b'\x00\x00'), None)
    if end is None:
        raise ValueError(f'MAPB record {ordinal} has an unterminated destroyed-model name')
    return mapb.raw[position:end].decode('utf-16-le', errors='strict')


def crash_holder_type(mapb, definition, definition_stride):
    """Read the SGO setting used by EDF41.exe+109BD0 in the destruction path."""
    from map_legacy import sgo_extent
    import sgo

    field = mapb.def_off + definition * definition_stride + 4
    offset = struct.unpack_from('<i', mapb.raw, field)[0]
    if not offset:
        return None
    start = field + offset
    settings = sgo.load(data=mapb.raw[start:sgo_extent(mapb.raw, start)])
    value = settings.get('CrashHolderType') if isinstance(settings, dict) else None
    if value is not None and type(value) is not int:
        raise ValueError(f'MAPB definition {definition} has a non-integer CrashHolderType')
    return value


def resource_key(name):
    return PureWindowsPath(name).stem.casefold()


def direct_mesh(reader, bodies, resource, extract_mesh_body):
    """Resolve one direct original Havok triangle mesh. Ambiguity is an error."""
    matches = matching_bodies(bodies, resource)
    if len(matches) != 1:
        raise ValueError(f'{resource} has {len(matches)} exact original collision bodies')
    body, = matches
    return _mesh(reader, body, extract_mesh_body)


def matching_bodies(bodies, resource):
    """Keep all original bodies for an exact HKT resource, in their original order."""
    name = resource_key(resource)
    return tuple(body for body in bodies if body.name.partition('.')[0].casefold() == name)


def direct_mesh_group(reader, bodies, resource, extract_mesh_body):
    """Decode every direct mesh in one source resource without flattening its identities."""
    matches = matching_bodies(bodies, resource)
    if not matches:
        raise ValueError(f'{resource} has no exact original collision bodies')
    return tuple(_mesh(reader, body, extract_mesh_body) for body in matches)


def _mesh(reader, body, extract_mesh_body):
    mesh = extract_mesh_body(reader, body)
    faces = np.asarray(mesh.vertices)[np.asarray(mesh.triangles)]
    motion = reader.objects[body.body_id].values['motion'].values
    matrix = np.asarray(motion['motionState'].values['transform'], dtype=float).reshape((4, 4))
    if (not np.isfinite(matrix).all() or not np.isfinite(faces).all()
            or not np.array_equal(matrix[:, 3], (0., 0., 0., 1.))
            or not np.allclose(matrix[:3, :3] @ matrix[:3, :3].T, np.eye(3), atol=1e-5, rtol=0)):
        raise ValueError(f'{body.name} has invalid geometry or a non-rigid source transform')
    return ModelCollision(body.name, body.body_id, body.shape_id, matrix, faces)
