#!/usr/bin/env python3
"""Repair an EDF41_Standalone bundle built with v0.3.0 to v0.3.2, without a new build.

Fixes the crash while a mission loads (routes and tree rules inside 9 map files), adds the missing English subtitles
of the EDF 4.1 voice lines (5 voice tables) and the lines that soldiers say in their own voice (30 missions). The old files are kept in Mods\\_EDF41_Backups.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "bundle_tools")]
from installer import BUNDLE_FOLDER, EDF6_FOLDER, detect_path, prompt_path  # noqa: E402
import captions  # noqa: E402
import map_members  # noqa: E402


def find_bundle(edf6: Path) -> Path | None:
    """The EDF 4.1 bundle, also when its folder was renamed."""
    bundles = edf6 / "Mods" / "MissionBundles"
    found = []
    for manifest in bundles.glob("*/bundle.json"):
        try:
            if json.loads(manifest.read_text(encoding="utf-8-sig")).get("id") == "edf41-standalone":
                found.append(manifest.parent)
        except (OSError, ValueError, AttributeError):
            pass
    if len(found) > 1:
        print(f"[FAIL] More than one EDF 4.1 bundle is installed. Keep only {BUNDLE_FOLDER}:")
        for path in found:
            print(f"  {path}")
        return None
    if not found:
        print(f"[FAIL] No EDF 4.1 bundle found in {bundles}. Build it first with the installer.")
        return None
    return found[0]


def game_running() -> bool:
    tasks = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EDF6.exe", "/NH"], capture_output=True, check=False)
    return b"edf6.exe" in tasks.stdout.lower()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edf6", type=Path, help="Path to EDF 6 installation folder")
    args = parser.parse_args()
    edf6 = (args.edf6 or prompt_path("EDF 6", detect_path(EDF6_FOLDER, "EDF.dll"), "EDF.dll")).resolve()
    print()
    bundle = find_bundle(edf6)
    if bundle is None:
        return 1
    print(f"Bundle: {bundle}")
    override = bundle / "override"
    try:
        # Everything is converted and checked before the first file is replaced.
        changed = {Path("override/MAP") / name: data for name, data in map_members.convert_maps(override / "MAP").items()}
        tables = captions.fill_tables(override / "MISSION", captions.wildcard_cues(bundle))
        changed |= {Path("override/MISSION") / name: data for name, data in tables.items()}
        changed |= captions.fix_missions(bundle)
        if changed:
            if game_running():
                print("[FAIL] EDF 6 is running. Close the game and start this file again.")
                return 1
            backup = edf6 / "Mods" / "_EDF41_Backups" / f"repair-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            for rel in changed:
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bundle / rel, backup / rel)
            print(f"  [OK] Old files copied to: {backup}")
            for rel, data in changed.items():
                map_members.replace_file(bundle / rel, data)
                if rel.parts[0] == "override":
                    print(f"  [OK] Fixed {rel.name}")
            missions_fixed = sum(rel.name == "MISSION.AC" for rel in changed)
            if missions_fixed:
                print(f"  [OK] Fixed the voice lines of {missions_fixed} mission(s)")
        maps, missions = map_members.check_bundle_routes(bundle)
    except (OSError, ValueError) as exc:
        print(f"[FAIL] {exc}")
        return 1
    print(f"  [OK] Checked {maps} maps and {missions} mission route files.")
    print(f"[DONE] {len(changed)} file(s) fixed." if changed else "[DONE] Nothing to fix: this bundle already has the fix.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
