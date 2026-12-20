"""Verify authored terrain contacts from the actual serialized Havok bodies."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

root = Path(__file__).resolve().parents[1]
sys.path.extend(str(root / path) for path in (
    "source/components/missions/tools", "source/components/missions/pylib",
    "source/components/maps/pylib", "source/components/maps/collision_backend",
))
from build_raw_edf41_missions import ArchiveSet

import bigmap
import hkcms
from hktag import Tag
import map_legacy
import numpy as np
from sk_field_collision import SkFieldCollision
import sk_map


def palette_names(tag, name):
    _, start, count = tag.item(tag.u32(tag.item(1)[1]))
    matches = [
        tag.item(tag.u32(at + 8))[1] for at in range(start, start + count * 12, 12)
        if tag.cstr(tag.u32(at)) == name and tag.cstr(tag.u32(at + 4)) == "hknpMaterialPalette"
    ]
    palette, = matches
    _, start, count = tag.item(tag.u32(palette + tag.offset("hknpMaterialPalette", "entries")))
    names = []
    descriptor_type = "hknpMaterialDescriptor"
    for at in range(start, start + count * tag.size(descriptor_type), tag.size(descriptor_type)):
        _, referenced, _ = tag.item(tag.u32(at + tag.offset(descriptor_type, "material")))
        embedded = referenced + tag.offset("hknpRefMaterial", "material")
        names.append(tag.cstr(tag.u32(embedded + tag.offset("hknpMaterial", "name"))))
    return tuple(names)


def material_tags(cms, tag):
    _, start, count = tag.item(tag.u32(cms.data_at + tag.offset("hknpCompressedMeshShapeTree",
                                                                "primitiveDataRuns")))
    runs = list(struct.iter_unpack("<HBB", tag.b[start:start + 4 * count]))
    values = []
    for section in cms.sections:
        kind = "hkcdStaticMeshTree::Section"
        first = tag.u32(section.at + tag.offset(kind, "firstDataRunIndex"))
        count = tag.b[section.at + tag.offset(kind, "numDataRuns")]
        tags = np.full(section.num_prims, -1, dtype=int)
        for value, at, size in runs[first:first + count]:
            if at + size > len(tags) or size == 0 or np.any(tags[at:at + size] != -1):
                raise ValueError("Invalid terrain primitive material run")
            tags[at:at + size] = value
        if (tags < 0).any():
            raise ValueError("Unassigned terrain primitive material")
        prim = cms.prims[section.first_prim:section.first_prim + section.num_prims]
        values.extend(np.repeat(tags, 1 + (prim[:, 2] != prim[:, 3])))
    return np.asarray(values, dtype=int)


def verify(game, output, level):
    source = ArchiveSet(game)
    mac = bigmap.Marc.parse(map_legacy.mac_from_legacy(source.read(f"MAP/{level}.MAC"), scene_sgos="edf6"))
    shfb = sk_map.find_shfb(mac)
    piece = sk_map.piece_of(level)
    origin = sk_map.field_origin(mac.get("map.mapb"), shfb)
    field = SkFieldCollision.from_shfb(f"{piece}.{piece}", origin, mac.get(shfb))
    data = (output / f"{level}.MAD").read_bytes()
    hkt = bigmap.Marc.parse(data).get("collision.hkt")
    tag = Tag(hkt)
    shape = hkcms.bodies(tag)[field.name]
    ground = hkcms.Compound(tag, hkt, shape)
    if len(ground.instances) != field.mesh_count or palette_names(tag, field.name) != field.palette.configs:
        raise ValueError("Terrain bodies or surface class configs differ")
    seen = np.zeros((*field.materials.shape, 2), dtype=np.uint8)
    error_max = 0.0
    sampled_tags = np.asarray(field.material_codes, dtype=np.int16)
    for mesh in ground.instances:
        faces = mesh.triangles()
        material = sampled_tags[material_tags(mesh, tag)]
        ix = np.rint((faces[:, :, 0] - origin[0]) / field.cell[0]).astype(int)
        iy = np.rint((faces[:, :, 2] - origin[2]) / field.cell[1]).astype(int)
        if np.any(ix < 0) or np.any(iy < 0) or np.any(iy >= field.heights.shape[0]) or np.any(ix >= field.heights.shape[1]):
            raise ValueError("Target terrain primitive is outside known source samples")
        c0, r0 = ix.min(axis=1), iy.min(axis=1)
        dx, dz = ix - c0[:, None], iy - r0[:, None]
        corner = np.sort(dx + 2 * dz, axis=1)
        first = (corner == (0, 1, 2)).all(axis=1)
        second = (corner == (1, 2, 3)).all(axis=1)
        if not (first | second).all() or np.any(dx > 1) or np.any(dz > 1):
            raise ValueError("Target terrain changed the original B--C triangle set")
        if (np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])[:, 1] <= 0).any():
            raise ValueError("Target terrain ground has a reversed face")
        np.add.at(seen, (r0, c0, second.astype(int)), 1)
        if not np.array_equal(material, field.materials[r0, c0]):
            raise ValueError("Target primitive material differs from original game material lookup")
        expected = np.stack((origin[0] + ix * field.cell[0], field.heights[iy, ix] + origin[1],
                             origin[2] + iy * field.cell[1]), axis=-1)
        error_max = max(error_max, float(np.max(np.abs(faces - expected))))
    if not (seen == 1).all() or error_max > 0.0001:
        raise ValueError(f"Missing, duplicate or displaced source triangles: coordinate delta {error_max} m")
    return {"map": level, "sha256": sha256(data).hexdigest(), "triangles": seen.size,
            "surface_classes": field.material_codes, "maximum_coordinate_delta_m": error_max,
            "map_asset_inputs_from_edf6": [], "game_runtime_checked": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edf41", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--level", required=True, action="append")
    args = parser.parse_args()
    for level in args.level:
        status = verify(args.edf41, args.output, level)
        (args.output / f"{level}_READBACK.json").write_text(json.dumps(status, indent=2) + "\n",
                                                          encoding="utf-8")
        print(json.dumps(status), flush=True)
