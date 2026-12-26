# EDF 4.1 in EDF 6

> **Status: `v0.4.0-alpha` — Early Alpha (NOT Beta, NOT fully playable yet!)**
>
> This is an **alpha research/developer release** so you can run the local builder, inspect the complete source tree (including collision & active NAV backends), and follow development. It still has known soft-locks, missing mission voice/subtitle lines, visual/audio rough edges, and many untested missions. **If you want a polished playthrough, please wait for a later beta release.**

**EDF 4.1 in EDF 6** ports the **Earth Defense Force 4.1** campaign (98 missions), **Mission Pack 1 / DLC1** (26 missions), and **Mission Pack 2 / DLC2** (23 missions) — **147 missions total** — into **Earth Defense Force 6** as a standalone `MissionBundle` (`EDF41_Standalone`) accompanied by a dedicated compatibility plugin (`EDF41Compatibility.dll`).

> **No game assets are included in this repository or release.** You must own legitimate PC copies of **Earth Defense Force 4.1: The Shadow of New Despair** (with DLC1 & DLC2) and **Earth Defense Force 6**. All game assets are converted locally from your own installations.

---

## Required: EDF 6 Mod Platform

**EDF 6 cannot load this port without the [EDF 6 Mod Platform](https://github.com/BarteY-repos/EDF6-Mod-Platform/releases/latest) (`1.2.4` or newer).** With an older mod loader, or with none, the game starts but EDF 4.1 does not show up. The `v0.4.0-alpha` installer does not install it for you.

1. Close EDF 6.
2. Download `EDF6-Mod-Platform-...-win-x64.zip` from the [newest release](https://github.com/BarteY-repos/EDF6-Mod-Platform/releases/latest).
3. Extract it into the EDF 6 folder, next to `EDF6.exe`. Replace files if Windows asks. Afterwards `winmm.dll`, `Mods\Plugins\Patcher.dll`, and `Mods\.edf6ml\EDF6MLCore.dll` must exist there.

It is a drop-in replacement for the older way of installing mods (`winmm.dll` and `Patcher.dll`): your `Mods` folder and saves stay as they are, and loose files, plugins, and Patcher patches keep loading from the same folders. Back up the old loader files first. If you use the standalone MPPP or HAKKEN runtime DLLs, remove them: the platform has its own version of both.

## Quick Start (One-Click `.bat`)

Install the [EDF 6 Mod Platform](#required-edf-6-mod-platform) first if you do not have it.

1. Download **`edf-41-in-edf-6-v0.4.0-alpha-installer.zip`** from **Releases**.
2. Extract the whole ZIP to a folder **outside** your EDF 4.1 and EDF 6 game folders.
3. Double-click **`INSTALL_EDF41_IN_EDF6.bat`**.
4. Confirm the two game folders. Steam installs are found automatically: press Enter. Otherwise drag the game folder into the window and press Enter.
5. Wait. The finished bundle is installed to `<EDF6>\Mods\MissionBundles\EDF41_Standalone\`; a previous copy is moved to `<EDF6>\Mods\_EDF41_Backups\`.

You do not need to install Python or anything else for the build: the ZIP has its own Python in `runtime\`.

The launcher runs:
   - **Preflight checks** (EDF 4.1 + MP1/MP2 DLCs, EDF 6 `EDF.dll` SHA-256 `0x678CCB46`, free disk space, bundled Python packages, collision & NAV backends, `cmake` or prebuilt `EDF41Compatibility.dll`).
   - **147-mission source-stage build** (`source/tools/build_original_147_from_install.py`) — missions, metadata, weather, map scenes, visuals, objects (`R6`), audio (`R5`), `map_render41` shaders, and `EDF41Compatibility.dll`.
   - **All 16 `.MAD` collision files** (`--build-all-mad`):
     - 7 `SK_*.MAD` via `bundle_tools/build_sk_collision_from_shfb.py` (live-verified exact byte-for-byte SHA-256 match on `SK_HEIGEN02.MAD`)
     - 9 non-SK `*.MAD` via `bundle_tools/build_nonsk_mad.py` + `nonsk_mad_recipes.json` (**9/9 exact byte-for-byte SHA-256 match — 16/16 total!**)
   - **Active `HUMAN`/`BIG` NAV (`.HKT`/`.NVMD` with `B`/`C` modifiers)** via `bundle_tools/build_active_nav.py` (`--build-active-nav` / `--build-all-nav`) — uses bundled Authoring Suite `suite_tools`, Recast `navbake_research.dll`, and C++ helpers (`source_nav_clip.dll`, `nav_boundary_walk.dll`, `nav_mcp.pyd`). **64/64 `.HKT`/`.NVMD` files match the reference hashes byte for byte.**
   - **Complete MissionBundle assembly** via `bundle_tools/assemble_edf41_bundle.py`: `rabpool.unpack`, `complete_stock`, `Light6` exposure tweak (**`79/79` exact byte-for-byte SHA-256 match**), `EDF41_EN_DRAGON.ACB` copied from EDF 4.1, `plugins/EDF41Compatibility.dll` (`dev.41-s4.5`), and valid `bundle.json` (`version` = `0.4.0-alpha-s4.5`).

A full build took about **20 minutes** on an 8-core Ryzen 7 9800X3D with 32 GB RAM (`v0.2.0-alpha`: about 3 hours). The number of parallel jobs follows your CPU cores and free memory, so slower PCs need longer.

See [INSTALL.md](INSTALL.md) for CLI flags, prerequisites, and troubleshooting.

---

## Current Alpha State (`v0.4.0-alpha`)

Reference runtime build tested locally:
- **Bundle version:** `0.4.0-alpha-s4.5`
- **Plugin:** `plugins/EDF41Compatibility.dll` (`864,256` bytes, SHA-256 `e180492679171581fdcb018f13b6ce1ea924b8dbaaceba6b53c8402284fb9d39`)
- **Target `EDF.dll` SHA-256:** `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916` (`TimeDateStamp 0x678CCB46`)
- **Modular C++ unit tests:** `12/12 PASS` (`/std:c++17 /O2 /W4 /WX`)

### Confirmed working in-game
- **Campaign — Mission 16: *Fortress Siege***: Playable through `CLEAR` (minor 1-frame hatch close & Hector clipping bugs).
- **Campaign — Mission 19: *Breaking Through***: Native `EDF41_Hector` (recoil damping, ragdoll constraint split `6/31`, Gatling audio loop, HDR/bloom fixes).
- **Campaign — Mission 40: *Starship***: Mothership phase progression (`hideWait = 9 s`), `BigCannon` FX aligned with `EDF41.exe`.
- **Campaign — Mission 76: *Giant Ship***: Argo ship phase, robot phase, aiming, death/ragdoll.
- **Campaign — Mission 86: *Fallen Flagship***: Brain / Core departure and hull destruction.
- **Core subsystems verified in earlier passes:**
  - Native `EDF41_Hector` controller across all 21 variants (`301` and `401`) on solo path
  - `Light6` exterior exposure tweak (`_tone[0] × 0.88` on 79 exterior `.MAE` files, 3 caves untouched) and `LEAF41` foliage shader
  - NPC join/appeal animation fix (`CANM`/`MAB`/`*_talk.sgo`)
  - Original `EDF41_EN_DRAGON.ACB` bank loading cleanly (`PASS`, `type=0x41`)
  - Shield-bearer camera crash fix, dark cave lighting fix, tank clipping fix in `M515`, Air Raider radio, stability/long-exit fixes (`S2`)

### Remaining Alpha Gaps
- **Known bugs:** See [KNOWN_ISSUES.md](KNOWN_ISSUES.md) (Mission 81 *Machine Squad* Deroy soft-lock + panel collisions + missing intro voice/subtitles; Mission 89 *Divine* `DragonBig401` clipping; Mission 16 *Fortress Siege* 1-frame hatch & Hector clipping).
- **Untested items:** See [UNTESTED.md](UNTESTED.md) (most of the 147 missions, online/co-op 2-client testing, full DLC1/DLC2 playthroughs, active NAV across all 16 maps, full audio cue audit).

---

## Documentation

| Document | Contents |
|---|---|
| [INSTALL.md](INSTALL.md) | Requirements, one-click `.bat` installer usage, CLI options, manual build |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Confirmed bugs and technical limitations in `v0.4.0-alpha` |
| [UNTESTED.md](UNTESTED.md) | Missions, systems, and features not yet verified in-game |
| [CREDITS.md](CREDITS.md) | Special thanks to **哈吉千歳 (`hajisensai`)** & additional contributors |
| [NOTICE.md](NOTICE.md) | Upstream license status & no-game-assets redistribution policy |
| [CHANGELOG.md](CHANGELOG.md) | Release notes for `v0.4.0-alpha` |

---

## Huge Thanks to 哈吉千歳 (`hajisensai`)

This project exists first and foremost because of the extraordinary reverse-engineering work and code published by **哈吉千歳 (`hajisensai`)** in [`hajisensai/edf6-all-forces`](https://github.com/hajisensai/edf6-all-forces). Our compatibility runtime, EDF 4.1 format understanding, and porting approach are built heavily upon that foundation. Thank you for making so much of EDF 6's internals understandable to the community!

For the full list of contributors and community projects whose research, tools, and documentation made this possible, see [CREDITS.md](CREDITS.md).
