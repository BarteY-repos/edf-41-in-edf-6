# Installation Guide (`v0.1.0-alpha`)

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
4. **Build Tools (for building from your own EDF 4.1 files):**
   - **Python 3.10+** (x64, `python` in `PATH`)
   - Python packages:
     ```bat
     python -m pip install Pillow numpy
     ```
   - **CMake** + **Visual Studio Build Tools 2022 (x64, C++ desktop workload)** — required only if building `EDF41Compatibility.dll` from source (a prebuilt DLL is included in the release ZIP for convenience).

---

## Option A — Single `.bat` Launcher (Recommended)

1. Extract the release package to a folder **outside** your EDF 4.1 and EDF 6 directories (for example, `C:\EDF41_Builder\`).
2. Double-click **`INSTALL_EDF41_IN_EDF6.bat`**.
3. Follow the prompts:
   - **EDF 4.1 install directory:** Press Enter to accept auto-detected path, or paste your full path (e.g. `D:\SteamLibrary\steamapps\common\Earth Defense Force 4.1`).
   - **EDF 6 install directory:** Press Enter to accept auto-detected path, or paste your full path (e.g. `H:\Games\EARTH DEFENSE FORCE 6`).
   - **Install directly into EDF 6?**
     - `Y` — writes/installs the `EDF41_Standalone` MissionBundle directly into `<EDF6>\Mods\MissionBundles\EDF41_Standalone` (backing up any existing folder first).
     - `N` — builds into `.\output\EDF41_Standalone` so you can inspect or copy it manually later.
4. Choose mode:
   - **Preflight check** (fast validation of paths, `EDF.dll` SHA-256, Python packages, and DLCs — writes nothing).
   - **Full source-stage build** (runs `source\tools\build_original_147_from_install.py` against your own EDF 4.1 and EDF 6 installations).

---

## Option B — Command-Line Usage

From the repository / extracted folder:

```bat
:: Preflight check only (no files modified)
python tools\installer.py --edf41 "D:\SteamLibrary\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --preflight-only

:: Build source stage to .\output\source_stage
python tools\installer.py --edf41 "D:\SteamLibrary\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --output ".\output"

:: Build and install directly into EDF 6 Mods\MissionBundles\EDF41_Standalone
python tools\installer.py --edf41 "D:\SteamLibrary\steamapps\common\Earth Defense Force 4.1" --edf6 "H:\Games\EARTH DEFENSE FORCE 6" --install-to-edf6
```

---

## Important Note About Collision & Active NAV in `v0.1.0-alpha`

Running `source/tools/build_original_147_from_install.py` locally generates:
- All **147 mission scripts** (98 campaign + 26 DLC1 + 23 DLC2, offline + online metadata)
- Map scenes (`.MAC`), weather (`.MAE`/`.RAB`), SK visuals, non-SK models
- Objects (`R6`) and audio banks (`R5`, including `EDF41_WEAPON_SE.ACB`, EN/JA voices, `EDF41_EN_DRAGON.ACB`)
- Dedicated `map_render41` shaders
- `EDF41Compatibility.dll` (via CMake/MSVC)

In `v0.1.0-alpha`, **16-map `.MAD` collision files and 32-pair active `HUMAN`/`BIG` NAV (`.HKT`/`.NVMD`) files** are **not** yet regenerated automatically from scratch inside the single `.bat` script — if you are assembling the complete `MissionBundle` from scratch via `bundle_tools/build_standalone_missionbundle.py`, you must supply those locally built collision/NAV directories. We are working to automate the full end-to-end collision + NAV rebuild in a future release.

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
- **`Missing DLC (mp01 / mp02)`:** Both EDF 4.1 Mission Pack 1 and Mission Pack 2 are required for the 147-mission roster.
- **`Missing Pillow / numpy`:** Run `python -m pip install Pillow numpy`.
- **Two `EDF41_Standalone` bundles installed:** Remove any older copy from `<EDF6>\Mods\MissionBundles\` before launching.
- **Logs:** Runtime plugin logs are written to `<EDF6>\EDF41Compatibility.log`.
