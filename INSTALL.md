# Installation Guide (`v0.3.1-alpha`)

> **Important:** Because this is an **alpha**, read [KNOWN_ISSUES.md](KNOWN_ISSUES.md) and [NOTICE.md](NOTICE.md) before installing. Back up your EDF 6 saves and any existing `Mods/MissionBundles/EDF41_Standalone` folder first.

## Requirements

1. **Operating System:** Windows 10/11 (x64).
2. **Legitimate Game Installations:**
   - **Earth Defense Force 4.1: The Shadow of New Despair** (Steam, with **Mission Pack 1** and **Mission Pack 2** DLCs).
   - **Earth Defense Force 6** (Steam) matching target `EDF.dll` SHA-256:
     `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916` (`TimeDateStamp 0x678CCB46`).
3. **Mod Loader:** EDF 6 Mod Platform supporting `legacy_import` and `runtime_plugins` in `bundle.json`.
   - Do **not** keep two copies of `EDF41_Standalone` in `Mods/MissionBundles/`.
   - **All Forces is NOT required** at runtime.
4. **Build Tools:**
   - **Python 3.12 x64**, with `python` in `PATH`. The prebuilt `nav_mcp.pyd` helper works only with this version.
   - Python packages:
     ```bat
     python -m pip install -r requirements.txt
     ```
     Run it in the extracted installer folder. The versions are exact on purpose: with newer numpy, scipy, and shapely the active NAV hash checks stop the build.
   - **CMake** + **Visual Studio Build Tools 2022 (x64, C++ desktop workload)** — required only if compiling `EDF41Compatibility.dll` or the native NAV helpers from source (prebuilt `EDF41Compatibility.dll`, `navbake_research.dll`, `source_nav_clip.dll`, `nav_boundary_walk.dll`, `nav_mcp.pyd`, and the speed helpers `edf6_nav_clearance.dll`, `edf6_nav_cluster.dll`, `edf6cmpl.dll` are included in the release ZIP).

---

## Option A — Single `.bat` Launcher (Recommended)

1. Extract `edf-41-in-edf-6-v0.3.1-alpha-installer.zip` to a folder **outside** your EDF 4.1 and EDF 6 directories (for example, `C:\EDF41_Builder\`).
2. Double-click **`INSTALL_EDF41_IN_EDF6.bat`**.
3. Follow the prompts:
   - **EDF 4.1 install directory:** Press Enter to accept auto-detected path, or paste your full path (e.g. `D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1`).
   - **Install directly into EDF 6?**
     - `Y` — targets `<EDF6>\Mods\MissionBundles\EDF41_Standalone`.
     - `N` — outputs to `.\output\`.
   - **EDF 6 install directory:** Press Enter to accept auto-detected path, or paste your full path (e.g. `H:\Games\EARTH DEFENSE FORCE 6`).
   - **Preflight check only first?** Recommended for your first run (`Y`). Re-run and answer `N` to execute the full source-stage + 16-map `.MAD` collision build.

---

## Option B — Command-Line Usage

```bat
:: Preflight check only (no files modified)
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --preflight-only

:: Full source-stage build (147 missions, metadata, weather, scenes, objects, audio, shaders, DLL) + all 16 .MAD collision files
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --build-all-mad --output ".\output"

:: Build only the 7 SK_*.MAD files
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --build-sk-mad --output ".\output"

:: Build only the 9 non-SK *.MAD files
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --build-nonsk-mad --output ".\output"

:: Also bake HUMAN/BIG NAV (.HKT/.NVMD) using the bundled Authoring Suite + Recast navbake
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --build-all-mad --build-all-nav --output ".\output"

:: Serialize active HUMAN/BIG NAV (.HKT/.NVMD) from a prepared active NAV work directory
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --build-active-nav --active-nav-work "<WORK_DIR>" --output ".\output"

:: Update only the prebuilt EDF41Compatibility.dll inside an existing EDF41_Standalone bundle
python tools\installer.py --edf41 "D:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --update-dll-only
```

---

## Building `EDF41Compatibility.dll` Manually

```powershell
cmake -S source\components\compatibility -B build-msvc -A x64
cmake --build build-msvc --config Release --target EDF41Compatibility
```

To run the 10 offline modular C++ unit tests (`/std:c++17 /O2 /W4 /WX`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File source\components\compatibility\tools\run_modular_tests.ps1
```

### Mod Platform Version Length Constraint

Mod Platform enforces `len(id + "@" + version + "/" + pack) <= 127`. For `id = "edf41-standalone"` and `pack = "campaign"`, **`version` in `bundle.json` must be at most 101 characters**. Exceeding this causes a startup error (`MissionBundle session identity length invalid`).

---

## Troubleshooting

- **`EDF.dll SHA-256 mismatch`:** Your EDF 6 version does not match Steam build `0x678CCB46`. Update/verify EDF 6 via Steam.
- **`The build needs these exact Python package versions`:** Run the command shown by the installer. If other programs use the same Python with newer packages, create a separate environment first: `python -m venv .venv`, then `.venv\Scripts\activate`, and start the `.bat` from that window.
- **Two `EDF41_Standalone` bundles installed:** Remove any older copy from `<EDF6>\Mods\MissionBundles\` before launching.
- **Active NAV (`.HKT`/`.NVMD`) note:** `bundle_tools/suite_tools/` (Authoring Suite modules), `source/components/maps/nav_backend/`, `source/components/maps/navbake/` (Recast C++ source + `source_nav_clip.cpp` / `nav_boundary_walk.cpp` / `nav_mcp.cpp` + `ORIGINAL_NAV_INPUTS_16_V2.json`), and `bundle_tools/build_active_nav.py` are all bundled in git with zero stale hardcoded paths. Prebuilt `navbake_research.dll`, `source_nav_clip.dll`, `nav_boundary_walk.dll`, and `nav_mcp.pyd` (Python 3.12 x64) are shipped in the release ZIP alongside `EDF41Compatibility.dll`.
- **Build speed:** `edf6_nav_clearance.dll`, `edf6_nav_cluster.dll`, and `edf6cmpl.dll` in `source/components/maps/navbake/` replace slow Python loops and give the same bytes. They are in the release ZIP; from a git checkout, build them with `source/components/maps/native/build_speed_helpers.cmd` (Visual Studio Build Tools). Without them the build is much slower, and preflight prints a warning.
- **CPU:** active NAV from scratch needs AVX2 (preflight warns if it is missing).
- **Parallel jobs:** maps, weather files, and NAV profiles are built in separate processes: one per physical CPU core, fewer when free memory is low (1.5–3 GB per job). The number changes only the time, not the output. To set it yourself, run `set EDF_BUILD_WORKERS=2` before the installer (`1` = one at a time).
- **Logs:** Runtime plugin logs are written to `<EDF6>\EDF41Compatibility.log`.
