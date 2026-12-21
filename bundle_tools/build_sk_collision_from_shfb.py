"""Rebuild SK MAD bodies and the original full-resolution field from local CPKs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.extend(str(root / path) for path in (
    "source/components/missions/tools", "source/components/missions/pylib",
    "source/components/maps/pylib", "source/components/maps/collision_backend",
))

from build_raw_edf41_missions import ArchiveSet, ORIGINAL_MAP_FAMILIES

import bigmap
import build_pool
from build_edf41_source_only_mad_sk import build, DEFAULT_SCHEMA
import map_legacy
from sk_field_collision import SkFieldCollision
import sk_map


def _build_level(edf41, output, level):
    source = ArchiveSet(edf41)
    inputs = output / "inputs"
    target = output / f"{level}.MAD"
    report = output / f"{level}_BUILD.json"
    source_mac = source.read(f"MAP/{level}.MAC")
    mac = bigmap.Marc.parse(map_legacy.mac_from_legacy(source_mac, scene_sgos="edf6"))
    shfb = sk_map.find_shfb(mac)
    mapb = mac.get("map.mapb")
    origin = sk_map.field_origin(mapb, shfb)
    piece = sk_map.piece_of(level)
    data = mac.get(shfb)
    field = SkFieldCollision.from_shfb(f"{piece}.{piece}", origin, data)
    original = inputs / f"{level}.MAD"
    original.write_bytes(source.read(f"MAP/{level}.MAD"))
    print(f"{level}: terrain {field.heights.shape}, tiles {field.mesh_count}, "
          f"surfaces {field.material_codes}", flush=True)
    result = build(original, DEFAULT_SCHEMA, target, report, source_sk_field=field)
    result.update(
        source_shfb_sha256=sha256(data).hexdigest(),
        source_mac_sha256=sha256(source_mac).hexdigest(),
        terrain_step_m=field.cell,
        terrain_quad_diagonal="B_C",
        terrain_material_codes=field.material_codes,
        terrain_samples=field.heights.size,
        terrain_triangles=field.materials.size * 2,
        edf6_map_asset_inputs=[],
    )
    report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{level}: {target.stat().st_size} bytes", flush=True)


def build_sk(edf41, output, levels):
    if output.exists() and not output.is_dir():
        raise ValueError("the isolated build output is not a directory")
    output.mkdir(exist_ok=True)
    inputs = output / "inputs"
    inputs.mkdir(exist_ok=True)
    for level in levels:
        if not level.startswith("SK_") or level not in ORIGINAL_MAP_FAMILIES:
            raise ValueError(f"{level}: unknown original SK map")
        target = output / f"{level}.MAD"
        report = output / f"{level}_BUILD.json"
        if target.exists() or report.exists():
            raise ValueError(f"{level}: choose a fresh target path")
    for _ in build_pool.run(_build_level, [(edf41, output, level) for level in levels]):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edf41", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--level", required=True, action="append")
    args = parser.parse_args()
    build_sk(args.edf41, args.output, args.level)
