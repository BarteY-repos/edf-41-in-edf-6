#!/usr/bin/env python3
"""Interactive / CLI installer & local builder for EDF 4.1 in EDF 6 (v0.4.1-alpha)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
import tempfile
import winreg
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
sys.path.append(str(ROOT / "source" / "components" / "missions" / "tools"))
import build_pool  # noqa: E402
import mod_platform  # noqa: E402
TARGET_EDF6_DLL_SHA256 = "0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916"
BUNDLE_FOLDER = "EDF41_Standalone"
BUILD_GB = 15  # temporary build files (7.3 GB measured before assembly, plus a margin)
BUNDLE_GB = 9  # finished bundle
MAX_OUTPUT_PATH = 110  # the longest build file adds about 142 characters; Windows stops at 259

EDF41_FOLDER = "Earth Defense Force 4.1"
EDF6_FOLDER = "EARTH DEFENSE FORCE 6"
GAME_PARENTS = (  # looked up on every drive, after the Steam libraries
    r"Program Files (x86)\Steam\steamapps\common", r"SteamLibrary\steamapps\common", r"Steam\steamapps\common", "Games",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def steam_libraries() -> list[Path]:
    """Every Steam library folder on this PC."""
    roots = []
    for hive, key, name in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(hive, key) as handle:
                roots.append(Path(winreg.QueryValueEx(handle, name)[0]))
        except OSError:
            pass
    libraries = list(roots)
    for root in roots:
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        libraries += [Path(raw.replace("\\\\", "\\")) for raw in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def detect_path(folder: str, marker: str) -> Path | None:
    steam = [library / "steamapps" / "common" / folder for library in steam_libraries()]
    others = [Path(drive) / parent / folder for drive in os.listdrives() for parent in GAME_PARENTS]
    for p in [*steam, *others]:
        try:
            if (p / marker).is_file():
                return p
        except OSError:  # for example an empty card reader
            pass
    return None


def strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1].strip()
    return value


def prompt_path(game: str, default: Path | None, marker: str) -> Path:
    print()
    if default:
        print(f"{game} found: {default}")
        question = "Press Enter to use it, or drag another folder here: "
    else:
        question = f"Drag your {game} folder here (or paste its path) and press Enter: "
    while True:
        raw = strip_quotes(input(question))
        if not raw and default:
            return default
        if raw:
            p = Path(raw)
            if p.is_file():
                p = p.parent
            if (p / marker).is_file():
                return p
            print(f"  [!] {marker} is not in this folder: {p}")


def pinned_packages() -> list[tuple[str, str]]:
    lines = REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    return [tuple(line.strip().split("==")) for line in lines if "==" in line and not line.startswith("#")]


def installed_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def preflight(edf41: Path, edf6: Path, active_nav: bool = False) -> tuple[bool, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if sys.version_info[:2] != (3, 12):
        (errors if active_nav else warnings).append(
            f"Running Python {sys.version_info.major}.{sys.version_info.minor}; "
            "prebuilt nav_mcp.pyd (active NAV) requires Python 3.12 x64."
        )
    if not build_pool.has_avx2():
        warnings.append("This CPU has no AVX2: active NAV built from scratch will stop at stage 3/8 (hash check).")
    if not (edf41 / "EDF41.exe").is_file():
        errors.append(f"EDF41.exe not found in: {edf41}")
    dlc_ok = False
    try:
        sys.path.insert(0, str(ROOT / "source" / "components" / "missions" / "tools"))
        import edf41dlc  # type: ignore
        found = edf41dlc.find(str(edf41))
        if set(found) >= {"mp01", "mp02"}:
            print("  [OK] Both EDF 4.1 Mission Pack DLCs detected (mp01, mp02).")
            dlc_ok = True
        else:
            warnings.append(f"Expected DLCs mp01 & mp02, detected: {sorted(found)}")
            dlc_ok = True
    except Exception:
        pass
    if not dlc_ok:
        dlc_cpks = list((edf41 / "dlc").rglob("dlc.cpk")) if (edf41 / "dlc").is_dir() else []
        if dlc_cpks:
            print(f"  [OK] Detected {len(dlc_cpks)} DLC CPK archive(s) under dlc\\.")
        else:
            warnings.append("No DLC CPK archives detected under dlc\\ — MP1/MP2 build will fail if missing.")

    edf6_dll = edf6 / "EDF.dll"
    if not edf6_dll.is_file():
        errors.append(f"EDF.dll not found in: {edf6}")
    else:
        digest = sha256_file(edf6_dll)
        if digest != TARGET_EDF6_DLL_SHA256:
            errors.append(
                f"EDF.dll SHA-256 mismatch!\n"
                f"    Expected: {TARGET_EDF6_DLL_SHA256}\n"
                f"    Found:    {digest}"
            )
        else:
            print(f"  [OK] EDF.dll matches target Steam build (0x678CCB46).")

    platform = mod_platform.installed_version(edf6)
    if platform is None:
        warnings.append("EDF 6 Mod Platform is not installed. EDF 6 cannot load the finished bundle without it:\n"
                        f"    {mod_platform.RELEASES}")
    elif mod_platform.is_old(platform):
        warnings.append(f"EDF 6 Mod Platform is old (version: {platform}). Please update it: {mod_platform.RELEASES}")
    else:
        print(f"  [OK] EDF 6 Mod Platform {platform} is installed.")

    pip_command = f'"{sys.executable}" -m pip install -r "{REQUIREMENTS}"'
    bad_packages = []
    for name, wanted in pinned_packages():
        found = installed_version(name)
        if found == wanted:
            print(f"  [OK] Python package: {name} {found}")
        else:
            bad_packages.append(f"{name} {wanted} (found: {found or 'none'})")
    if bad_packages:
        errors.append("The build needs these exact Python package versions: " + ", ".join(bad_packages)
                      + f"\n    Run: {pip_command}")

    col_backend = ROOT / "source" / "components" / "maps" / "collision_backend" / "sk_field_collision.py"
    nav_backend = ROOT / "source" / "components" / "maps" / "nav_backend" / "fresh_navmesh_multitile_bundle.py"
    suite_nav = ROOT / "bundle_tools" / "suite_tools" / "native_map_collision.py"
    navbake_dir = ROOT / "source" / "components" / "maps" / "navbake"
    nav_helpers = ("navbake_research.dll", "source_nav_clip.dll", "nav_boundary_walk.dll", "nav_mcp.pyd")
    missing_helpers = [h for h in nav_helpers if not (navbake_dir / h).is_file()]
    if col_backend.is_file() and nav_backend.is_file() and suite_nav.is_file():
        print("  [OK] Collision backend, NAV backend, and bundled Authoring Suite tools present.")
    else:
        warnings.append("Missing collision_backend, nav_backend, or bundled suite_tools modules.")
    if not missing_helpers:
        print("  [OK] All 4 native NAV helpers present (navbake_research.dll, source_nav_clip.dll, nav_boundary_walk.dll, nav_mcp.pyd).")
    else:
        warnings.append(f"Missing native NAV helper(s) in source/components/maps/navbake/: {', '.join(missing_helpers)} (included in release ZIP).")
    speed_helpers = ("edf6_nav_clearance.dll", "edf6_nav_cluster.dll", "edf6cmpl.dll")
    missing_speed = [h for h in speed_helpers if not (navbake_dir / h).is_file()]
    print(f"  [OK] Parallel jobs: up to {build_pool.worker_count(build_pool.MAX_PROCESSES)} now "
          f"({build_pool.core_count()} CPU core(s) and free memory; EDF_BUILD_WORKERS overrides).")
    if missing_speed:
        warnings.append(f"Missing speed helper(s) in source/components/maps/navbake/: {', '.join(missing_speed)}. The result is the same, "
                        "but the build takes hours longer (included in release ZIP, or run source/components/maps/native/build_speed_helpers.cmd).")
    else:
        print("  [OK] All 3 native speed helpers present (edf6_nav_clearance.dll, edf6_nav_cluster.dll, edf6cmpl.dll).")

    prebuilt_dll = ROOT / "plugins" / "EDF41Compatibility.dll"
    has_cmake = shutil.which("cmake") is not None
    if prebuilt_dll.is_file():
        print(f"  [OK] Prebuilt EDF41Compatibility.dll found (SHA-256: {sha256_file(prebuilt_dll)[:16]}...).")
    elif has_cmake:
        print("  [OK] CMake found (EDF41Compatibility.dll will be compiled from source).")
    else:
        errors.append("Neither prebuilt plugins/EDF41Compatibility.dll nor 'cmake' was found.")

    builder = ROOT / "source" / "tools" / "build_original_147_from_install.py"
    if not builder.is_file():
        errors.append(f"Missing builder script: {builder}")

    warnings.append(
        "ALPHA NOTE: This single .bat launcher now bundles everything (147-mission builder, "
        "all 16 .MAD collision builders, Authoring Suite suite_tools, active NAV backend, "
        "and Recast navbake_research.dll)."
    )

    return len(errors) == 0, errors, warnings


def space_and_access_errors(output_root: Path, edf6: Path | None) -> list[str]:
    """Problems that would otherwise show up only at the end of a long build."""
    errors = []
    if len(str(output_root)) > MAX_OUTPUT_PATH:
        errors.append(f"The build folder path is too long ({len(str(output_root))} characters, limit {MAX_OUTPUT_PATH}): {output_root}\n"
                      "    Move the extracted installer to a shorter folder, for example C:\\EDF41_Builder.")
        return errors
    need: dict[str, int] = {}
    folders = [(output_root, BUILD_GB)] + ([(edf6 / "Mods", BUNDLE_GB)] if edf6 else [])
    for folder, gb in folders:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
        except OSError as exc:
            errors.append(f"Cannot write to {folder} ({exc.strerror}).")
            continue
        need[folder.drive] = need.get(folder.drive, 0) + gb
    for drive, gb in need.items():
        free = shutil.disk_usage(drive + "\\").free / 1024**3
        if free < gb:
            errors.append(f"Not enough free space on {drive} {free:.0f} GB free, about {gb} GB needed during the build.")
    return errors


def install_prebuilt_dll_if_requested(edf6: Path) -> None:
    prebuilt = ROOT / "plugins" / "EDF41Compatibility.dll"
    if not prebuilt.is_file():
        print("  [!] No prebuilt plugins/EDF41Compatibility.dll present in this checkout.")
        return
    bundle_dir = edf6 / "Mods" / "MissionBundles" / BUNDLE_FOLDER
    if not bundle_dir.is_dir():
        print(f"  [!] MissionBundle folder not found yet: {bundle_dir}")
        print("      Place your EDF41_Standalone MissionBundle there first.")
        return
    target = bundle_dir / "plugins" / "EDF41Compatibility.dll"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = target.with_name(f"EDF41Compatibility.dll.bak-{stamp}")
        shutil.copy2(target, backup)
        print(f"  [OK] Backed up existing DLL to: {backup.name}")
    shutil.copy2(prebuilt, target)
    print(f"  [OK] Copied EDF41Compatibility.dll -> {target}")
    print(f"       SHA-256: {sha256_file(target)}")
    print("       Reminder: ensure bundle.json runtime_plugins[0].sha256 matches this hash!")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edf41", type=Path, help="Path to EDF 4.1 installation folder")
    parser.add_argument("--edf6", type=Path, help="Path to EDF 6 installation folder")
    parser.add_argument("--output", type=Path, help="Folder for the build files (default: output\\ next to the .bat)")
    parser.add_argument("--install-to-edf6", action="store_true", help="Target EDF 6 Mods\\MissionBundles\\EDF41_Standalone")
    parser.add_argument("--preflight-only", action="store_true", help="Validate environment and paths without building")
    parser.add_argument("--build-sk-mad", action="store_true", help="Also build the 7 SK_*.MAD collision files from EDF 4.1 CPKs")
    parser.add_argument("--build-nonsk-mad", action="store_true", help="Also build the 9 non-SK *.MAD collision files from EDF 4.1 CPKs")
    parser.add_argument("--build-all-mad", action="store_true", help="Build all 16 *.MAD collision files (7 SK + 9 non-SK) from EDF 4.1 CPKs")
    parser.add_argument("--build-all-nav", action="store_true", help="Also bake HUMAN/BIG NAV (.HKT/.NVMD) using bundled Authoring Suite + Recast")
    parser.add_argument("--build-active-nav", action="store_true", help="Build active HUMAN/BIG NAV (B/C modifiers) via bundle_tools/build_active_nav.py")
    parser.add_argument("--active-nav-work", type=Path, help="Optional existing active NAV work dir (ordered22/tile25) to serialize directly")
    parser.add_argument("--update-dll-only", action="store_true", help="Only copy prebuilt EDF41Compatibility.dll into existing EDF41_Standalone")
    args = parser.parse_args()
    build_pool.pin_numpy(os.environ)  # inherited by every build step

    interactive = args.edf41 is None and args.edf6 is None
    output_root = (args.output or ROOT / "output").resolve()
    edf41 = args.edf41
    edf6 = args.edf6
    install_direct = args.install_to_edf6
    preflight_only = args.preflight_only

    if interactive:
        edf41 = prompt_path("EDF 4.1", detect_path(EDF41_FOLDER, "EDF41.exe"), "EDF41.exe")
        edf6 = prompt_path("EDF 6", detect_path(EDF6_FOLDER, "EDF.dll"), "EDF.dll")
        # No more questions: build everything and install it, unless --output asks for another place.
        install_direct = install_direct or args.output is None
        args.build_all_mad = args.build_active_nav = True
    else:
        if edf41 is None or edf6 is None:
            parser.error("Provide both --edf41 and --edf6 when running non-interactively.")

    edf41 = edf41.resolve()
    edf6 = edf6.resolve()

    target_label = f"<EDF6>\\Mods\\MissionBundles\\{BUNDLE_FOLDER}" if install_direct else str(output_root)
    print()
    print("=== Preflight Verification ===")
    print(f"  EDF 4.1: {edf41}")
    print(f"  EDF 6:   {edf6}")
    print(f"  Target:  {target_label}")
    print()

    ok, errors, warnings = preflight(edf41, edf6, args.build_active_nav)
    for w in warnings:
        print(f"  [WARN] {w}")
    for e in errors:
        print(f"  [FAIL] {e}")

    if not args.update_dll_only and not args.preflight_only:
        for e in space_and_access_errors(output_root, edf6 if install_direct else None):
            print(f"  [FAIL] {e}")
            ok = False

    if not ok:
        print()
        print("Preflight failed. Fix the items above and re-run INSTALL_EDF41_IN_EDF6.bat.")
        return 1

    if args.update_dll_only:
        print()
        print("=== Updating EDF41Compatibility.dll ===")
        install_prebuilt_dll_if_requested(edf6)
        return 0

    if preflight_only:
        print()
        print("[OK] Preflight passed! Re-run without --preflight-only to execute the source-stage build.")
        return 0

    if any(output_root.is_relative_to(p) for p in (edf41, edf6)):
        print("[FAIL] Output folder must be outside EDF 4.1 and EDF 6 game directories.")
        return 1

    platform_ok = mod_platform.ensure(edf6) if install_direct else mod_platform.installed_version(edf6) is not None

    stage_out = output_root / f"source_stage_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    output_root.mkdir(parents=True, exist_ok=True)
    builder = ROOT / "source" / "tools" / "build_original_147_from_install.py"
    cmd = [
        sys.executable, "-B", str(builder),
        "--edf41", str(edf41),
        "--edf6", str(edf6),
        "--out", str(stage_out),
    ]
    print()
    print("=== Running Source-Stage Build (147 missions) ===")
    print("  " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    print()
    res = subprocess.run(cmd, check=False)
    if res.returncode != 0:
        print(f"[FAIL] Source-stage build exited with code {res.returncode}.")
        return res.returncode

    print()
    print(f"[OK] Source-stage build completed: {stage_out}")
    sk_out = None
    nonsk_out = None
    nav_out = None
    act_work = None
    if args.build_sk_mad or args.build_all_mad:
        sk_levels = [
            "SK_CRATER01", "SK_HEIGEN02", "SK_KAIGAN01",
            "SK_SANGAKU01", "SK_SANGAKU02", "SK_STEPMOUNTAIN01", "SK_VALLEY01",
        ]
        sk_out = output_root / f"sk_mad_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        sk_script = ROOT / "bundle_tools" / "build_sk_collision_from_shfb.py"
        sk_cmd = [sys.executable, "-B", str(sk_script), "--edf41", str(edf41), "--output", str(sk_out)]
        for lvl in sk_levels:
            sk_cmd.extend(["--level", lvl])
        print()
        print("=== Building 7 SK_*.MAD Collision Files ===")
        sk_res = subprocess.run(sk_cmd, check=False)
        if sk_res.returncode != 0:
            print(f"[FAIL] SK MAD build exited with code {sk_res.returncode}.")
            return sk_res.returncode
        print(f"[OK] SK MAD build completed: {sk_out}")
    if args.build_nonsk_mad or args.build_all_mad:
        nonsk_out = output_root / f"nonsk_mad_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        nonsk_script = ROOT / "bundle_tools" / "build_nonsk_mad.py"
        nonsk_cmd = [sys.executable, "-B", str(nonsk_script), "--edf41", str(edf41), "--output", str(nonsk_out)]
        print()
        print("=== Building 9 non-SK *.MAD Collision Files ===")
        nonsk_res = subprocess.run(nonsk_cmd, check=False)
        if nonsk_res.returncode != 0:
            print(f"[FAIL] non-SK MAD build exited with code {nonsk_res.returncode}.")
            return nonsk_res.returncode
        print(f"[OK] non-SK MAD build completed: {nonsk_out}")
    if args.build_active_nav:
        nav_out = output_root / f"active_nav_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        act_script = ROOT / "bundle_tools" / "build_active_nav.py"
        if args.active_nav_work is not None:
            act_cmd = [
                sys.executable, "-B", str(act_script),
                "--edf41", str(edf41),
                "--work-dir", str(args.active_nav_work.resolve()),
                "--output", str(nav_out),
            ]
        else:
            # Stage only override/MAP/*.{MAC,MAD} for Stage 1 of active NAV (avoids double 8 GB assembly)
            act_work = output_root / f"active_nav_work_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            tmp_bundle = output_root / f".nav_input_{BUNDLE_FOLDER}"
            tmp_map = tmp_bundle / "override" / "MAP"
            if tmp_bundle.exists():
                shutil.rmtree(tmp_bundle)
            tmp_map.mkdir(parents=True)
            for mac_src in (stage_out / "MAP").glob("*.MAC"):
                shutil.copy2(mac_src, tmp_map / mac_src.name)
            sk_mac_dir = stage_out / "map_visuals" / "sk" / "MAP"
            if sk_mac_dir.is_dir():
                for mac_src in sk_mac_dir.glob("*.MAC"):
                    shutil.copy2(mac_src, tmp_map / mac_src.name)
            for mad_dir in (sk_out, nonsk_out):
                if mad_dir is not None and mad_dir.is_dir():
                    for mad_src in mad_dir.glob("*.MAD"):
                        shutil.copy2(mad_src, tmp_map / mad_src.name)
            act_cmd = [
                sys.executable, "-B", str(act_script),
                "--edf41", str(edf41),
                "--bundle-dir", str(tmp_bundle),
                "--work-dir", str(act_work),
                "--output", str(nav_out),
                "--from-scratch",
            ]
        print()
        print("=== Building Active HUMAN/BIG NAV (B/C modifiers) ===")
        act_res = subprocess.run(act_cmd, check=False)
        if args.active_nav_work is None and tmp_bundle.exists():
            shutil.rmtree(tmp_bundle, ignore_errors=True)
        if act_res.returncode != 0:
            print(f"[FAIL] Active NAV build exited with code {act_res.returncode}.")
            return act_res.returncode
        print(f"[OK] Active NAV build completed: {nav_out}")
    elif args.build_all_nav:
        nav_out = output_root / f"nav_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        nav_script = ROOT / "bundle_tools" / "build_all_nav.py"
        nav_cmd = [
            sys.executable, "-B", str(nav_script),
            "--edf41", str(edf41),
            "--source-stage", str(stage_out),
            "--output", str(nav_out),
        ]
        if sk_out is not None:
            nav_cmd.extend(["--sk-mad", str(sk_out)])
        if nonsk_out is not None:
            nav_cmd.extend(["--nonsk-mad", str(nonsk_out)])
        print()
        print("=== Baking HUMAN/BIG NAV (.HKT/.NVMD) with bundled Authoring Suite + Recast ===")
        nav_res = subprocess.run(nav_cmd, check=False)
        if nav_res.returncode != 0:
            print(f"[FAIL] NAV bake exited with code {nav_res.returncode}.")
            return nav_res.returncode
        print(f"[OK] NAV bake completed: {nav_out}")

    bundle_dest = (edf6 / "Mods" / "MissionBundles" / BUNDLE_FOLDER) if install_direct else (output_root / BUNDLE_FOLDER)
    assemble_script = ROOT / "bundle_tools" / "assemble_edf41_bundle.py"
    assemble_cmd = [
        sys.executable, "-B", str(assemble_script),
        "--source-stage", str(stage_out),
        "--edf41", str(edf41),
        "--edf6", str(edf6),
        "--output", str(bundle_dest),
    ]
    if sk_out is not None:
        assemble_cmd.extend(["--sk-mad", str(sk_out)])
    if nonsk_out is not None:
        assemble_cmd.extend(["--nonsk-mad", str(nonsk_out)])
    if nav_out is not None:
        assemble_cmd.extend(["--nav-dir", str(nav_out)])
    print()
    print("=== Assembling Playable EDF41_Standalone MissionBundle ===")
    asm_res = subprocess.run(assemble_cmd, check=False)
    if asm_res.returncode != 0:
        print(f"[FAIL] Bundle assembly exited with code {asm_res.returncode}.")
        return asm_res.returncode
    print()
    print(f"[DONE] Playable MissionBundle ready at: {bundle_dest}")
    if interactive:
        # Only folders made by this run; on an error they stay for the bug report.
        for folder in (stage_out, sk_out, nonsk_out, nav_out, act_work):
            if folder is not None and folder != bundle_dest:
                shutil.rmtree(folder, ignore_errors=True)
        print("[OK] Temporary build files removed.")
    if not platform_ok:
        print()
        print("[!] ONE STEP IS LEFT: EDF 6 Mod Platform is not installed, so EDF 6 will not show EDF 4.1 yet.")
        mod_platform.print_manual()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
