#!/usr/bin/env python3
"""Build all 16 maps' HUMAN/BIG NAV (.HKT/.NVMD) using the bundled Authoring Suite tools & Recast navbake."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "source" / "components" / "missions" / "tools"))
import build_pool  # noqa: E402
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
              source_stage: Path | None = None, sk_mad: Path | None = None,
              nonsk_mad: Path | None = None, sk_collision: Path | None = None,
              sk_visuals: Path | None = None, workers: int = 4) -> None:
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
        # Pass freshly built MAD/MAC directly when available (zero stale hardcoded paths!)
        mad_cand = None
        if lvl.startswith("SK_") and sk_mad is not None and (sk_mad / f"{lvl}.MAD").is_file():
            mad_cand = sk_mad / f"{lvl}.MAD"
        elif not lvl.startswith("SK_") and nonsk_mad is not None and (nonsk_mad / f"{lvl}.MAD").is_file():
            mad_cand = nonsk_mad / f"{lvl}.MAD"
        mac_cand = None
        if source_stage is not None:
            for rel_mac in (f"MAP/{lvl}.MAC", f"map_visuals/sk/MAP/{lvl}.MAC"):
                p_mac = source_stage / rel_mac
                if p_mac.is_file():
                    mac_cand = p_mac
                    break
        if mad_cand is not None and mac_cand is not None:
            cmd.extend(["--mad-file", str(mad_cand), "--mac-file", str(mac_cand)])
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
    ap.add_argument("--source-stage", type=Path)
    ap.add_argument("--sk-mad", type=Path)
    ap.add_argument("--nonsk-mad", type=Path)
    ap.add_argument("--sk-collision", type=Path)
    ap.add_argument("--sk-visuals", type=Path)
    ap.add_argument("--workers", type=int, default=min(4, build_pool.core_count()))
    args = ap.parse_args()
    build_nav(
        args.edf41.resolve(), args.output.resolve(),
        maps=args.maps,
        source_stage=args.source_stage.resolve() if args.source_stage else None,
        sk_mad=args.sk_mad.resolve() if args.sk_mad else None,
        nonsk_mad=args.nonsk_mad.resolve() if args.nonsk_mad else None,
        sk_collision=args.sk_collision.resolve() if args.sk_collision else None,
        sk_visuals=args.sk_visuals.resolve() if args.sk_visuals else None,
        workers=args.workers,
    )
