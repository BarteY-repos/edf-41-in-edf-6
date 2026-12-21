#!/usr/bin/env python3
"""Build all 16 maps' HUMAN/BIG NAV (.HKT/.NVMD) using the bundled Authoring Suite tools & Recast navbake."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ALL_16_MAPS = (
    "NW_HILLYCITY_LIGHT",
    "IG_HORNETCAVE01",
    "IG_WRECKTOWN01",
    "IG_CAVE01",
    "NW_UNDERGROUND01",
    "NW_KOUSOUBLD01",
    "NW_KASENJIKI01",
    "NW_SINSUIKOUEN",
    "NW_SOUKOGAI01",
    "SK_CRATER01",
    "SK_HEIGEN02",
    "SK_KAIGAN01",
    "SK_SANGAKU01",
    "SK_SANGAKU02",
    "SK_STEPMOUNTAIN01",
    "SK_VALLEY01",
)


def build_nav(edf41: Path, output: Path, *, maps: list[str] | None = None,
              sk_collision: Path | None = None, sk_visuals: Path | None = None,
              workers: int = 4) -> None:
    suite_tools = ROOT / "bundle_tools" / "suite_tools"
    navbake_dir = ROOT / "source" / "components" / "maps" / "navbake"
    navbake_dll = navbake_dir / "navbake_research.dll"
    baker = ROOT / "bundle_tools" / "audit_source_nav_recast_full_sk.py"

    if not navbake_dll.is_file():
        raise FileNotFoundError(
            f"Missing {navbake_dll}. Download the release ZIP or compile "
            "source/components/maps/navbake/native/navbake.cpp against third_party/recastnavigation."
        )

    selected = maps if maps else list(ALL_16_MAPS)
    unknown = [m for m in selected if m not in ALL_16_MAPS]
    if unknown:
        raise ValueError(f"Unknown map(s): {unknown}")

    output.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    py_paths = [
        str(suite_tools),
        str(ROOT / "source" / "components" / "maps" / "nav_backend"),
        str(ROOT / "source" / "components" / "maps" / "collision_backend"),
        str(ROOT / "source" / "components" / "maps" / "pylib"),
        str(ROOT / "source" / "components" / "missions" / "pylib"),
        str(ROOT / "source" / "components" / "missions" / "tools"),
    ]
    if env.get("PYTHONPATH"):
        py_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(py_paths)

    for lvl in selected:
        map_out = output / lvl
        rep = map_out / f"{lvl}_NAV_READBACK.json"
        ser_dir = map_out / "pairs"
        if rep.exists():
            print(f"[skip] {lvl}: report already exists ({rep})", flush=True)
            continue
        map_out.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable, "-B", str(baker),
            "--edf41", str(edf41),
            "--suite-tools", str(suite_tools),
            "--upstream", str(navbake_dir),
            "--output", str(rep),
            "--serialize-dir", str(ser_dir),
            "--workers", str(workers),
            "--map", lvl,
        ]
        if lvl.startswith("SK_") and sk_collision is not None and sk_visuals is not None:
            cmd.extend(["--full-sk-collision", str(sk_collision), "--full-sk-visuals", str(sk_visuals)])
        print(f"[NAV] Baking {lvl} (HUMAN + BIG)...", flush=True)
        res = subprocess.run(cmd, env=env, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"NAV bake failed for {lvl} (exit code {res.returncode})")
        print(f"[OK] {lvl} -> {ser_dir}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edf41", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--map", dest="maps", action="append")
    ap.add_argument("--sk-collision", type=Path)
    ap.add_argument("--sk-visuals", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    build_nav(
        args.edf41.resolve(), args.output.resolve(),
        maps=args.maps,
        sk_collision=args.sk_collision.resolve() if args.sk_collision else None,
        sk_visuals=args.sk_visuals.resolve() if args.sk_visuals else None,
        workers=args.workers,
    )
