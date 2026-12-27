# Installation Guide (`v0.4.1-alpha`)

> **Important:** Because this is an **alpha**, read [KNOWN_ISSUES.md](KNOWN_ISSUES.md) and [NOTICE.md](NOTICE.md) before installing. Back up your EDF 6 saves and any existing `Mods/MissionBundles/EDF41_Standalone` folder first.

## Requirements

1. **Operating System:** Windows 10/11 (x64).
2. **Legitimate Game Installations:**
   - **Earth Defense Force 4.1: The Shadow of New Despair** (Steam, with **Mission Pack 1** and **Mission Pack 2** DLCs).
   - **Earth Defense Force 6** (Steam) matching target `EDF.dll` SHA-256:
     `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916` (`TimeDateStamp 0x678CCB46`).
3. **[EDF 6 Mod Platform](https://github.com/BarteY-repos/EDF6-Mod-Platform/releases/latest)** (required, `1.2.4` or newer): it loads the bundle. The installer installs the newest release if it is missing, and copies the loader files it replaces to `<EDF6>\Mods\_EDF41_Backups\`. It does not touch your mods or saves, and it does not update a platform you already have. See the [README](README.md#required-edf-6-mod-platform) for the manual steps.
   - Do **not** keep two copies of `EDF41_Standalone` in `Mods/MissionBundles/`.
   - **All Forces is NOT required** at runtime.
4. **CPU with AVX2** (needed for active NAV).
5. **Free disk space:** about 15 GB on the drive with the extracted installer (temporary) and 9 GB on the EDF 6 drive. The installer checks this first.

Python is **not** required: the release ZIP has its own Python 3.12 with the exact packages in `runtime\`. It does not change your system or an installed Python, and the build needs no internet access. Only the download of a missing Mod Platform does.

---

## Option A — Single `.bat` Launcher (Recommended)

1. Extract `edf-41-in-edf-6-v0.4.1-alpha-installer.zip` to a folder **outside** your EDF 4.1 and EDF 6 directories (for example, `C:\EDF41_Builder\`).
2. Double-click **`INSTALL_EDF41_IN_EDF6.bat`**.
3. Confirm the EDF 4.1 folder, then the EDF 6 folder. If the installer finds a game, press Enter. If not, drag the game folder into the window (or paste its path) and press Enter.
4. The installer checks both games and the free space, builds everything, and installs the bundle to `<EDF6>\Mods\MissionBundles\EDF41_Standalone`. Temporary build files are removed at the end. An older bundle is moved to `<EDF6>\Mods\_EDF41_Backups\`, about 7 GB per copy; delete old copies yourself.

To build without installing, start `INSTALL_EDF41_IN_EDF6.bat --output "D:\EDF41_Output"` from a command window.

---

## Option B — Command-Line Usage

With the release ZIP, write `runtime\python.exe` instead of `python`.

From a git checkout, install **Python 3.12 x64** and run `python -m pip install -r requirements.txt`. The versions are exact on purpose: with newer numpy, scipy, and shapely the active NAV hash checks stop the build. `tools/make_portable_python.py` builds the `runtime\` folder of the release ZIP. **CMake** and **Visual Studio Build Tools 2022 (x64, C++)** are needed only to compile the DLLs yourself.

```bat
:: Preflight check only (no files modified)
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --preflight-only

:: Full source-stage build (147 missions, metadata, weather, scenes, objects, audio, shaders, DLL) + all 16 .MAD collision files
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --build-all-mad --output ".\output"

:: Build only the 7 SK_*.MAD files
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --build-sk-mad --output ".\output"

:: Build only the 9 non-SK *.MAD files
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --build-nonsk-mad --output ".\output"

:: Also bake HUMAN/BIG NAV (.HKT/.NVMD) using the bundled Authoring Suite + Recast navbake
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --build-all-mad --build-all-nav --output ".\output"

:: Serialize active HUMAN/BIG NAV (.HKT/.NVMD) from a prepared active NAV work directory
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --build-active-nav --active-nav-work "<WORK_DIR>" --output ".\output"

:: Update only the prebuilt EDF41Compatibility.dll inside an existing EDF41_Standalone bundle
python tools\installer.py --edf41 "C:\Program Files (x86)\Steam\steamapps\common\Earth Defense Force 4.1" --edf6 "C:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 6" --update-dll-only
```

---

## Building `EDF41Compatibility.dll` Manually

```powershell
cmake -S source\components\compatibility -B build-msvc -A x64
cmake --build build-msvc --config Release --target EDF41Compatibility
```

To run the 12 offline modular C++ unit tests (`/std:c++17 /O2 /W4 /WX`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File source\components\compatibility\tools\run_modular_tests.ps1
```

### Mod Platform Version Length Constraint

Mod Platform enforces `len(id + "@" + version + "/" + pack) <= 127`. For `id = "edf41-standalone"` and `pack = "campaign"`, **`version` in `bundle.json` must be at most 101 characters**. Exceeding this causes a startup error (`MissionBundle session identity length invalid`).

---

## Troubleshooting

- **EDF 6 crashes while a mission loads, or subtitles show codes such as `E002_08`:** bundles built with `v0.3.0-alpha` to `v0.3.2-alpha` have 9 map files that EDF 6 cannot read and no subtitle text for EDF 4.1 voice lines. Close the game, start `REPAIR_EDF41_BUNDLE.bat`, and give your EDF 6 folder. The old files are kept in `<EDF6>\Mods\_EDF41_Backups\`.
- **`EDF.dll SHA-256 mismatch`:** Your EDF 6 version does not match Steam build `0x678CCB46`. Update/verify EDF 6 via Steam.
- **`The build needs these exact Python package versions`:** This appears only in a git checkout. Run the command shown by the installer. If other programs use the same Python with newer packages, create a separate environment first: `python -m venv .venv`, then `.venv\Scripts\activate`, and start the `.bat` from that window.
- **`The build folder path is too long`:** Move the extracted installer to a short folder such as `C:\EDF41_Builder`.
- **Two `EDF41_Standalone` bundles installed:** Remove any older copy from `<EDF6>\Mods\MissionBundles\` before launching.
- **Active NAV (`.HKT`/`.NVMD`) note:** `bundle_tools/suite_tools/` (Authoring Suite modules), `source/components/maps/nav_backend/`, `source/components/maps/navbake/` (Recast C++ source + `source_nav_clip.cpp` / `nav_boundary_walk.cpp` / `nav_mcp.cpp` + `ORIGINAL_NAV_INPUTS_16_V2.json`), and `bundle_tools/build_active_nav.py` are all bundled in git with zero stale hardcoded paths. Prebuilt `navbake_research.dll`, `source_nav_clip.dll`, `nav_boundary_walk.dll`, and `nav_mcp.pyd` (Python 3.12 x64) are shipped in the release ZIP alongside `EDF41Compatibility.dll`.
- **Build speed:** `edf6_nav_clearance.dll`, `edf6_nav_cluster.dll`, and `edf6cmpl.dll` in `source/components/maps/navbake/` replace slow Python loops and give the same bytes. They are in the release ZIP; from a git checkout, build them with `source/components/maps/native/build_speed_helpers.cmd` (Visual Studio Build Tools). Without them the build is much slower, and preflight prints a warning.
- **CPU:** active NAV from scratch needs AVX2 (preflight warns if it is missing).
- **Parallel jobs:** maps, weather files, and NAV profiles are built in separate processes: one per physical CPU core, fewer when free memory is low (1.5–3 GB per job). The number changes only the time, not the output. To set it yourself, run `set EDF_BUILD_WORKERS=2` before the installer (`1` = one at a time).
- **Logs:** Runtime plugin logs are written to `<EDF6>\EDF41Compatibility.log`. By default the plugin writes only start-up results and errors. For a bug report, turn on the full log: create a text file `<EDF6>\EDF41Compatibility.ini` with the two lines below, start the game, and repeat the problem. Delete the file afterwards. Setting the environment variable `EDF41_DEBUG_LOG=1` does the same.

  ```ini
  [Debug]
  Log=1
  ```
