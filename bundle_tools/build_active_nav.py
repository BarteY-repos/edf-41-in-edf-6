#!/usr/bin/env python3
"""Build all 32 active HUMAN/BIG NAV (.HKT/.NVMD) pairs with B/C modifiers straight from EDF 4.1."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "source" / "components" / "maps" / "tools"
EVIDENCE = ROOT / "source" / "components" / "maps" / "evidence" / "active_nav_source_2026_12_11"
NAVBAKE = ROOT / "source" / "components" / "maps" / "navbake"


def _env(extra_paths: list[Path]) -> dict[str, str]:
    env = os.environ.copy()
    paths = [str(p) for p in extra_paths] + [
        str(TOOLS),
        str(ROOT / "source" / "components" / "maps" / "pylib"),
        str(ROOT / "source" / "components" / "maps" / "nav_backend"),
        str(ROOT / "source" / "components" / "maps" / "collision_backend"),
        str(ROOT / "source" / "components" / "maps" / "navbake" / "pylib"),
        str(ROOT / "source" / "components" / "missions" / "tools"),
        str(ROOT / "source" / "components" / "missions" / "pylib"),
        str(ROOT / "bundle_tools"),
        str(ROOT / "bundle_tools" / "suite_tools"),
    ]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def _run(cmd: list[str], env: dict[str, str], label: str) -> None:
    print(f"[ACTIVE NAV] {label}", flush=True)
    res = subprocess.run(cmd, env=env, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"{label} failed (exit code {res.returncode})")


def _split_key(profile_key: str) -> str:
    level, profile = profile_key.rsplit("_", 1)
    return level + {"HUMAN": ".NAVMESH_H", "BIG": ".NAVMESH"}[profile]


def serialize_from_ordered(edf41: Path, work_dir: Path, output: Path, *, workers: int = 4,
                           profiles: list[str] | None = None) -> None:
    """Serialize active HKT/NVMD pairs from an ordered/tile work dir using repo nav_backend."""
    ordered_dir = work_dir / "ordered22" if (work_dir / "ordered22").is_dir() else work_dir / "ordered"
    tile_cache = work_dir / "tile25" if (work_dir / "tile25").is_dir() else work_dir / "tiles"
    if not ordered_dir.is_dir():
        raise FileNotFoundError(f"Missing ordered profiles folder: {ordered_dir}")

    env = _env([NAVBAKE])
    if tile_cache.is_dir():
        env["EDF_TILE_CACHE"] = str(tile_cache)
    output.mkdir(parents=True, exist_ok=True)

    meta = json.loads((EVIDENCE / "NAV_ORDERED_PROFILES.json").read_text(encoding="utf-8"))["profiles"]
    selected = profiles if profiles else sorted(meta)

    inline = r"""
import json, os, sys
from hashlib import sha256
from pathlib import Path
repo, edf41, ordered_dir, out_dir = map(Path, sys.argv[1:5])
workers = int(sys.argv[5])
selected = sys.argv[6:]
sys.path[:0] = [
    str(repo / "source/components/maps/tools"),
    str(repo / "source/components/maps/pylib"),
    str(repo / "source/components/maps/nav_backend"),
    str(repo / "source/components/maps/collision_backend"),
    str(repo / "source/components/maps/navbake"),
    str(repo / "source/components/missions/tools"),
    str(repo / "source/components/missions/pylib"),
]
from build_raw_edf41_missions import ArchiveSet
from prepare_ordered_profile import prepare
from fresh_navmesh_multitile_bundle import build_multitile_bundle

arch = ArchiveSet(edf41)
for name in selected:
    level, profile = name.rsplit("_", 1)
    stem = level + {"HUMAN": ".NAVMESH_H", "BIG": ".NAVMESH"}[profile]
    hkt_out = out_dir / (stem + ".HKT")
    nvmd_out = out_dir / (stem + ".NVMD")
    if hkt_out.is_file() and nvmd_out.is_file():
        print(f"  [skip] {stem} already exists", flush=True)
        continue
    top, plan, proof = prepare(repo, arch, ordered_dir, name, workers)
    hkt, nvmd, _ = build_multitile_bundle(
        top.tiles, top.seams,
        placement_count=plan.placement_count,
        navmesh_variant="high" if profile == "HUMAN" else "low",
        native_neutral_c=False,
        active=plan,
    )
    hkt_out.write_bytes(hkt)
    nvmd_out.write_bytes(nvmd)
    print(f"  [OK] {stem}: HKT={len(hkt)} B ({sha256(hkt).hexdigest()[:12]}) NVMD={len(nvmd)} B ({sha256(nvmd).hexdigest()[:12]})", flush=True)
"""
    cmd = [sys.executable, "-B", "-c", inline, str(ROOT), str(edf41), str(ordered_dir), str(output), str(workers), *selected]
    _run(cmd, env, f"Serializing {len(selected)} active HUMAN/BIG profile(s)")


def run_from_scratch(edf41: Path, bundle_dir: Path, work_dir: Path, output: Path, *, workers: int = 4) -> None:
    """Run all 6 active NAV stages (IR -> clip -> grid split -> graph -> roles/order -> HKT/NVMD)."""
    for dll_name in ("navbake_research.dll", "source_nav_clip.dll", "nav_boundary_walk.dll"):
        p = NAVBAKE / dll_name
        if not p.is_file():
            raise FileNotFoundError(f"Missing {p} (included in release ZIP or compile from navbake/native/).")
    try:
        import shapely  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Active NAV from scratch requires 'shapely'. Run: python -m pip install shapely") from exc

    env = _env([NAVBAKE])
    work_dir.mkdir(parents=True, exist_ok=True)
    ir_dir = work_dir / "ir"
    vol_dir = work_dir / "volumes"
    split_dir = work_dir / "split"
    graph_dir = work_dir / "graph"
    roles_dir = work_dir / "roles"
    fields_dir = work_dir / "fields"
    ordered_dir = work_dir / "ordered"
    for d in (ir_dir, vol_dir, split_dir, graph_dir, roles_dir, fields_dir, ordered_dir):
        d.mkdir(exist_ok=True)

    # Stage 1: Recast IR (16 maps x HUMAN/BIG)
    _run([sys.executable, "-B", str(TOOLS / "cache_nav_profile_ir.py"),
          str(ROOT), str(edf41), str(bundle_dir), str(ir_dir), str(NAVBAKE)], env, "Stage 1/8: Recast IR")

    # Stage 2: Volume & clearance clipping (source_nav_clip.dll)
    _run([sys.executable, "-B", str(TOOLS / "read_profile_volumes.py"),
          str(ROOT), str(edf41), str(ir_dir), str(NAVBAKE / "source_nav_clip.dll"), str(vol_dir)],
         env, "Stage 2/8: Volume clipping")

    # Stage 3: Grid-rounded polygon splitting (shapely)
    meta = json.loads((EVIDENCE / "NAV_PROFILE_VOLUMES.json").read_text(encoding="utf-8"))["profiles"]
    _run([sys.executable, "-B", str(TOOLS / "cache_grid.py"),
          str(ir_dir), str(vol_dir), str(EVIDENCE), str(split_dir), *sorted(meta)],
         env, "Stage 3/8: Grid polygon splitting")

    # Stage 4: Validate split tile graphs & seams
    _run([sys.executable, "-B", str(TOOLS / "validate_split_graphs.py"),
          str(ROOT), str(ir_dir), str(graph_dir), str(split_dir)],
         env, "Stage 4/8: Split graph validation")

    # Stage 5: Role resolution (MAPB order + Valley 311 bridge losses)
    _run([sys.executable, "-B", str(TOOLS / "resolve_profile_roles.py"),
          str(edf41), str(EVIDENCE), str(graph_dir), str(roles_dir), str(split_dir)],
         env, "Stage 5/8: MAPB role resolution")

    # Stage 6: Source terrain material cost surfaces (fields22 equivalent — required for mixed maps!)
    _run([sys.executable, "-B", str(TOOLS / "read_source_cost_surfaces.py"),
          str(edf41), str(EVIDENCE), str(EVIDENCE / "NAV_FIELD_DICTIONARY.json"), str(fields_dir)],
         env, "Stage 6/8: Source material cost surfaces")

    # Stage 7: Ordered source profiles
    _run([sys.executable, "-B", str(TOOLS / "order_nav_sources.py"),
          str(ROOT), str(ir_dir), str(graph_dir), str(roles_dir), str(fields_dir), str(ordered_dir), str(split_dir)],
         env, "Stage 7/8: Ordering active source profiles")

    # Stage 8: Serialize 32 active HKT/NVMD pairs
    serialize_from_ordered(edf41, work_dir, output, workers=workers)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edf41", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--work-dir", type=Path, help="Active NAV work folder (ordered22/tile25 or scratch dir)")
    ap.add_argument("--bundle-dir", type=Path, help="Bundle folder with override/MAP (required for --from-scratch)")
    ap.add_argument("--from-scratch", action="store_true", help="Run all 6 stages from EDF 4.1 CPKs")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--profile", dest="profiles", action="append")
    args = ap.parse_args()

    if args.from_scratch:
        if args.bundle_dir is None or args.work_dir is None:
            ap.error("--from-scratch requires --bundle-dir and --work-dir")
        run_from_scratch(args.edf41.resolve(), args.bundle_dir.resolve(), args.work_dir.resolve(), args.output.resolve(), workers=args.workers)
    else:
        if args.work_dir is None:
            ap.error("Provide --work-dir (or use --from-scratch)")
        serialize_from_ordered(args.edf41.resolve(), args.work_dir.resolve(), args.output.resolve(), workers=args.workers, profiles=args.profiles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
