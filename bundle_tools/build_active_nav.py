#!/usr/bin/env python3
"""Build all 32 active HUMAN/BIG NAV (.HKT/.NVMD) pairs with B/C modifiers straight from EDF 4.1."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "source" / "components" / "maps" / "tools"
EVIDENCE = ROOT / "source" / "components" / "maps" / "evidence" / "active_nav_source_2026_12_11"
NAVBAKE = ROOT / "source" / "components" / "maps" / "navbake"
GB_PER_PROFILE = 2.5  # peak memory of the largest profiles in Stage 8
GB_PER_STAGE_JOB = 1.5  # peak memory of one map or profile in Stages 1-7
NATIVE_TILE_DLLS = ("edf6_nav_clearance.dll", "edf6_nav_cluster.dll")
sys.path.append(str(ROOT / "source" / "components" / "missions" / "tools"))
import build_pool  # noqa: E402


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
    build_pool.pin_numpy(env)
    for name in build_pool.BLAS_THREADS:
        env.setdefault(name, "1")
    if not all((NAVBAKE / name).is_file() for name in NATIVE_TILE_DLLS):
        # Without the C++ clearance, cached_nav_tiles.py can still use the boundary walk and MCP helpers.
        walk = NAVBAKE / "nav_boundary_walk.dll"
        if walk.is_file():
            env.setdefault("EDF_BOUNDARY_DLL", str(walk))
        print("[ACTIVE NAV] [WARN] edf6_nav_clearance.dll / edf6_nav_cluster.dll missing: Stage 8/8 will be many times slower", flush=True)
    return env


def _split_key(profile_key: str) -> str:
    level, profile = profile_key.rsplit("_", 1)
    return level + {"HUMAN": ".NAVMESH_H", "BIG": ".NAVMESH"}[profile]


def _run_each(commands: dict[str, list[str]], env: dict[str, str], label: str, workers: int | None, *,
              profile_env: bool = False) -> None:
    """Run one stage as independent processes; the first failures are reported after the rest has finished."""
    if not commands:
        return
    workers = min(workers or len(commands), build_pool.worker_count(len(commands), GB_PER_STAGE_JOB))
    env = {**env, "EDF_RECAST_THREADS": str(max(1, build_pool.core_count() // workers))}
    print(f"[ACTIVE NAV] {label} ({len(commands)} job(s), {workers} parallel)", flush=True)

    def one(key: str) -> tuple[str, int, float, str]:
        t0 = time.monotonic()
        res = subprocess.run(commands[key], env={**env, "EDF_NAV_PROFILE": key} if profile_env else env,
                             capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        return key, res.returncode, time.monotonic() - t0, (res.stderr or res.stdout or "").strip()[-800:]

    failures = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, fut in enumerate(as_completed([pool.submit(one, key) for key in commands]), 1):
            key, rc, dt, tail = fut.result()
            print(f"  [{label[6:9]} {done}/{len(commands)}] [{'FAIL' if rc else 'OK'}] {key} ({dt:.1f}s)", flush=True)
            if rc:
                failures.append(f"{key} (exit {rc}): {tail}")
    if failures:
        raise RuntimeError(f"{label} failed for {len(failures)} job(s): " + "; ".join(failures))


def serialize_from_ordered(edf41: Path, work_dir: Path, output: Path, *, workers: int | None = None,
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

    pending = [
        name for name in selected
        if not ((output / (_split_key(name) + ".HKT")).is_file()
                and (output / (_split_key(name) + ".NVMD")).is_file())
    ]
    if not pending:
        print(f"[ACTIVE NAV] Stage 8/8: all {len(selected)} profile(s) already exist", flush=True)
        return

    inline = r"""
import sys
from hashlib import sha256
from pathlib import Path
repo, edf41, ordered_dir, out_dir = map(Path, sys.argv[1:5])
workers = int(sys.argv[5])
name = sys.argv[6]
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

level, profile = name.rsplit("_", 1)
stem = level + {"HUMAN": ".NAVMESH_H", "BIG": ".NAVMESH"}[profile]
hkt_out = out_dir / (stem + ".HKT")
nvmd_out = out_dir / (stem + ".NVMD")
arch = ArchiveSet(edf41)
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
print(f"{stem}: HKT={len(hkt)} B ({sha256(hkt).hexdigest()[:12]}) NVMD={len(nvmd)} B ({sha256(nvmd).hexdigest()[:12]})", flush=True)
"""
    # Largest first, so that no big profile is left to run alone at the end.
    pending.sort(key=lambda name: -meta[name]["verified_counts"]["faces"])
    ser_workers = min(workers or len(pending), build_pool.worker_count(len(pending), GB_PER_PROFILE))
    inner_workers = 1 if all((NAVBAKE / name).is_file() for name in NATIVE_TILE_DLLS) else (2 if ser_workers * 2 <= build_pool.core_count() else 1)
    print(
        f"[ACTIVE NAV] Stage 8/8: Serializing {len(pending)}/{len(selected)} active profile(s) "
        f"({ser_workers} parallel process(es), inner_workers={inner_workers})",
        flush=True,
    )

    def _run_one(name: str) -> tuple[str, int, float, str]:
        t0 = time.monotonic()
        res = subprocess.run(
            [sys.executable, "-B", "-c", inline, str(ROOT), str(edf41), str(ordered_dir), str(output), str(inner_workers), name],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        msg = (res.stdout if res.returncode == 0 else (res.stderr or res.stdout) or "").strip()
        if res.returncode != 0:
            msg = msg[-800:]
        return name, res.returncode, time.monotonic() - t0, msg

    failures: list[tuple[str, int, str]] = []
    with ThreadPoolExecutor(max_workers=ser_workers) as pool:
        futs = [pool.submit(_run_one, name) for name in pending]
        done = 0
        for fut in as_completed(futs):
            name, rc, dt, msg = fut.result()
            done += 1
            if rc == 0:
                last_line = msg.splitlines()[-1] if msg else name
                print(f"  [8/8 {done}/{len(pending)}] [OK] {last_line} ({dt:.1f}s)", flush=True)
            else:
                print(f"  [8/8 {done}/{len(pending)}] [FAIL] {name} (exit {rc}, {dt:.1f}s)", flush=True)
                failures.append((name, rc, msg))
    if failures:
        details = "; ".join(f"{k} (rc={rc}): {t}" for k, rc, t in failures)
        raise RuntimeError(f"Stage 8/8 failed for {len(failures)} profile(s): {details}")


def run_from_scratch(edf41: Path, bundle_dir: Path, work_dir: Path, output: Path, *, workers: int | None = None) -> None:
    """Run all 6 active NAV stages (IR -> clip -> grid split -> graph -> roles/order -> HKT/NVMD)."""
    for dll_name in ("navbake_research.dll", "source_nav_clip.dll", "nav_boundary_walk.dll"):
        p = NAVBAKE / dll_name
        if not p.is_file():
            raise FileNotFoundError(f"Missing {p} (included in release ZIP or compile from navbake/native/).")
    try:
        import shapely  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Active NAV from scratch requires 'shapely'. Run: python -m pip install -r requirements.txt") from exc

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

    meta = json.loads((EVIDENCE / "NAV_PROFILE_VOLUMES.json").read_text(encoding="utf-8"))["profiles"]
    size = lambda key: -meta[key]["faces"]
    keys = sorted(meta, key=size)
    levels = list(dict.fromkeys(key.rsplit("_", 1)[0] for key in keys))

    def tool(name: str, *args: object) -> list[str]:
        return [sys.executable, "-B", str(TOOLS / name), *map(str, args)]

    # Every map (stages 1, 2, 6) or profile (4, 5, 7) reads and writes only its own files, so each gets a process.

    # Stage 1: Recast IR (16 maps x HUMAN/BIG)
    _run_each({level: tool("cache_nav_profile_ir.py", ROOT, edf41, bundle_dir, ir_dir, NAVBAKE, level)
               for level in levels}, env, "Stage 1/8: Recast IR", workers)

    # Stage 2: Volume & clearance clipping (source_nav_clip.dll)
    _run_each({level: tool("read_profile_volumes.py", ROOT, edf41, ir_dir, NAVBAKE / "source_nav_clip.dll", vol_dir, level)
               for level in levels}, env, "Stage 2/8: Volume clipping", workers)

    # Stage 3: Grid-rounded polygon splitting (shapely)
    _run_each({key: tool("cache_grid.py", ir_dir, vol_dir, EVIDENCE, split_dir, key) for key in keys
               if not ((split_dir / f"{key}.split.npz").is_file() and (split_dir / f"{key}.json").is_file())},
              env, "Stage 3/8: Grid polygon splitting", workers)

    # Stage 4: Validate split tile graphs & seams
    _run_each({key: tool("validate_split_graphs.py", ROOT, ir_dir, graph_dir, split_dir) for key in keys},
              env, "Stage 4/8: Split graph validation", workers, profile_env=True)

    # Stage 5: Role resolution (MAPB order + Valley 311 bridge losses)
    _run_each({key: tool("resolve_profile_roles.py", edf41, EVIDENCE, graph_dir, roles_dir, split_dir) for key in keys},
              env, "Stage 5/8: MAPB role resolution", workers, profile_env=True)

    # Stage 6: Source terrain material cost surfaces (fields22 equivalent — required for mixed maps!)
    _run_each({level: tool("read_source_cost_surfaces.py", edf41, EVIDENCE, EVIDENCE / "NAV_FIELD_DICTIONARY.json",
                           fields_dir, level) for level in levels}, env, "Stage 6/8: Source material cost surfaces", workers)

    # Stage 7: Ordered source profiles
    _run_each({key: tool("order_nav_sources.py", ROOT, ir_dir, graph_dir, roles_dir, fields_dir, ordered_dir, split_dir)
               for key in keys}, env, "Stage 7/8: Ordering active source profiles", workers, profile_env=True)

    serialize_from_ordered(edf41, work_dir, output, workers=workers)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edf41", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--work-dir", type=Path, help="Active NAV work folder (ordered22/tile25 or scratch dir)")
    ap.add_argument("--bundle-dir", type=Path, help="Bundle folder with override/MAP (required for --from-scratch)")
    ap.add_argument("--from-scratch", action="store_true", help="Run all 6 stages from EDF 4.1 CPKs")
    ap.add_argument("--workers", type=int,
                    help="Upper limit of parallel processes (default: by CPU cores and free memory)")
    ap.add_argument("--profile", dest="profiles", action="append")
    args = ap.parse_args()
    if args.workers is not None and args.workers < 1:
        ap.error("--workers must be at least 1")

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
