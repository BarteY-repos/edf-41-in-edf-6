#!/usr/bin/env python3
"""Rebuild all 9 non-SK EDF 4.1 -> EDF 6 MAD collision files straight from EDF 4.1 CPKs."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "source/components/missions/tools"),
    str(ROOT / "source/components/missions/pylib"),
    str(ROOT / "source/components/maps/pylib"),
    str(ROOT / "source/components/maps/collision_backend"),
]

from build_raw_edf41_missions import ArchiveSet  # noqa: E402
import build_pool  # noqa: E402
from build_edf41_source_only_mad import DEFAULT_SCHEMA, build  # noqa: E402


def _build_level(edf41: Path, output: Path, level: str, rec: dict) -> str:
    source = ArchiveSet(edf41)
    inputs = output / "inputs"
    raw = inputs / f"{level}.MAD"
    raw.write_bytes(source.read(f"MAP/{level}.MAD"))
    dst = output / f"{level}.MAD"
    rep = output / f"{level}_BUILD.json"
    if dst.exists():
        dst.unlink()
    prec = frozenset(rec["precision_shared_mesh_names"])
    full_prec = frozenset(rec.get("full_precision_shared_mesh_names", rec["precision_shared_mesh_names"]))
    island_prec = frozenset(rec.get("island_shared_mesh_names", full_prec))
    oriented = {k: tuple(v) for k, v in rec["oriented_faces"].items()} if rec["oriented_faces"] else None
    print(f"[non-SK MAD] {level}: prec={len(prec)} full={len(full_prec)} island={len(island_prec)} oriented_bodies={len(oriented or {})}", flush=True)
    build(
        raw, DEFAULT_SCHEMA, dst, rep,
        precision_shared_mesh_names=prec,
        full_precision_shared_mesh_names=full_prec,
        island_shared_mesh_names=island_prec,
        direct_oriented_faces=oriented,
        direct_native_bvh=bool(rec.get("native_bvh", True)),
    )
    digest = sha256(dst.read_bytes()).hexdigest()
    print(f"  -> {dst.stat().st_size} bytes, SHA-256={digest}", flush=True)
    return digest


def build_nonsk(edf41: Path, output: Path, levels: list[str] | None = None) -> dict[str, str]:
    recipes = json.loads((Path(__file__).resolve().parent / "nonsk_mad_recipes.json").read_text(encoding="utf-8"))
    selected = levels if levels else list(recipes.keys())
    unknown = [m for m in selected if m not in recipes]
    if unknown:
        raise ValueError(f"Unknown non-SK map(s): {unknown}")

    output.mkdir(parents=True, exist_ok=True)
    inputs = output / "inputs"
    inputs.mkdir(exist_ok=True)
    jobs = [(edf41, output, level, recipes[level]) for level in selected]
    return dict(zip(selected, build_pool.run(_build_level, jobs), strict=True))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edf41", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--level", action="append")
    args = ap.parse_args()
    build_nonsk(args.edf41.resolve(), args.output.resolve(), args.level)
