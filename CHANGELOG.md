# Changelog

## `v0.4.1-alpha` (2026-12-27)

The installer adds the EDF 6 Mod Platform by itself, soldiers find their way in more missions, and the Fortress and the Hectors are closer to EDF 4.1. The game changes need a new build.

- **Mod Platform:** if it is missing, the installer downloads the newest release, checks its SHA-256, and installs it. EDF 6 cannot load the bundle without it. Loader files it replaces are copied to `<EDF6>\Mods\_EDF41_Backups\`. A platform you already have is never changed; the installer says so if it is too old. Without internet the build still runs, and the manual steps are shown.
- **Soldiers walk down into the tunnel** in missions 6 and 32 (`NW_UNDERGROUND01`) and across the canal bank on `NW_SOUKOGAI01`. The walking mesh was cut in two by a ledge that a soldier can jump. The ledge limit is higher for soldiers on these two maps only.
- **Soldiers use the road bridge** in mission 28 (`NW_KASENJIKI01`). Its deck was missing from the walking mesh.
- Soldiers on a mission route walk straight at the next point when the game finds no path to it, instead of standing still. Only in EDF 4.1 missions.
- Some route points that the walking mesh could not reach are moved: missions 28 and 54, and `M210`.
- Mission 32: insects of the last ambush no longer end up behind the closed shutters. Two of the three groups appear at another place in the same hall, and each group is spread over 5 m instead of 1 m. This differs from EDF 4.1 on purpose.
- **Fortress:** the hatch opens once and stays open for 3 s after the last enemy, as in EDF 4.1. Before, it closed and opened again over the first enemies. The Fortress walks at EDF 4.1's speed.
- **Hector artillery** fires in a high arc with EDF 4.1's gravity and scatter. Shots no longer repeat the same scatter.
- **Hector health** follows the difficulty. Before, Hectors kept the base value.
- The EDF 4.1 classes also start when another mod has hooked the same function, for example a performance mod.
- Tested in EDF 6 by the author: the hatch, the Fortress speed, the artillery arcs, Hector health on Inferno, the start with performance mods, missions 6, 18, and 32, and the bridge of mission 28. Not tested in EDF 6: the last change of mission 28 for the case that its bridge falls early, and online play.

## `v0.4.0-alpha` (2026-12-26)

Fixes the crash while a mission loads, brings the English subtitles back, adds Japanese ones, and corrects Hectors, the ground of the 7 `SK_*` maps, and the big dragon.

- In `v0.3.0-alpha` to `v0.3.2-alpha` the installer left the routes (`map.rmpa`) of 9 maps (`IG_*` and `NW_*`) in the EDF 4.1 layout, and the tree rules (`.trb`) of 6 of them. EDF 6 cannot read this. 109 of the 147 missions use these maps, including the first mission of each pack.
- The installer now converts these files. It checks the routes of all 16 maps and all missions, and stops if one is still in the old layout.
- English subtitles for all EDF 4.1 voice lines (12,277) work again and are now included. The public versions up to `v0.3.2-alpha` showed only the line's code (for example `E002_08`) unless EDF 4.1 had a subtitle plugin. The text is a speech-to-text transcription checked against a second one, so some lines can still be wrong. Every game language except Japanese shows it in English.
- Japanese subtitles for the same 12,277 lines when the game language is Japanese. They are a speech-to-text transcription of the Japanese voices, corrected with a second pass, the other soldiers' voices, and the English text. 16 flagged lines were checked by ear against the Japanese audio clips; the rest were not all checked by ear, so some can still be wrong.
- `REPAIR_EDF41_BUNDLE.bat` fixes both in a bundle built with `v0.3.0-alpha` to `v0.3.2-alpha` in a few seconds. No new build needed. The changes below are not part of the repair: they need a new build.
- Radio lines whose name the mission puts together while it runs no longer show `%s` as the subtitle.
- Hectors use the plugin's own class `EDF41_Hector` in all 21 objects, and walk, turn, and aim in the order EDF 4.1 does. Before, they were built on EDF 6's Berserker class.
- The ground of the 7 `SK_*` maps gets its own shaders, built from the EDF 4.1 vertex data. They were missing before.
- The big dragon (*Divine* and 3 more missions) flies at its target as in EDF 4.1: 30 m above it instead of 10 m, from 100 to 250 m away instead of 40 to 100 m, and it gives up after 30 s instead of 15 s. This should keep it out of the ground and buildings more often.
- The panels of the Earth Eater (*Machine Squad* and 16 more missions) use EDF 4.1's collision layer. Before, they touched everything, also the ray Deroys use to find the ground and the movement checks of other enemies. This should stop enemies from climbing on panels or getting stuck on them.
- The guns under the Earth Eater use the same layer, as in EDF 4.1. Before, a Deroy could take a gun above it for ground and climb up to it, and explosions did not reach the guns.
- Soldiers in a squad led by a player keep their normal distance in combat, in EDF 4.1 missions only. In EDF 4.1 and EDF 6 the distance doubles in combat, so a soldier's place could be up to 40 m from the player; now it is up to 20 m. This differs from EDF 4.1 on purpose, after a report on *Convergence*.
- The big dragon also counts the time to its next attack at any distance and picks its flying points above the target, as in EDF 4.1. Before, it only counted within 200 m, so it could circle far away for minutes. While it has not fired yet, it turns back to a target it has passed.
- The big dragon attacks once per approach, and only when the target is at most 57 degrees off its nose, as in EDF 4.1. Then it circles or climbs away. Before, it could attack 4 times in a row with the target almost beside it.
- The plugin loads the bundle's own subtitles. EDF 6 reads its subtitle table only once, at the start, and never saw the one in the bundle.
- Hectors no longer drop armour pieces that belong to an EDF 6 android. They only break apart and explode, as in EDF 4.1.
- Hectors aim with the whole arm, from the shoulder, and turn the chest by half the angle, as in EDF 4.1. Before, only the weapons turned.
- A Hector that is held by a building for about 3 seconds tries to walk around it. This differs from EDF 4.1 on purpose.
- EDF 6 treats every slope that is too steep to stand on as a wall, EDF 4.1 does not. Two such walls could hold a Hector in a narrow stream bed for good (*Pincer*). This is now off for Hectors: the upright wall limit (`+0x60`) stays off during `Walk_Step`, the contact wall angle (`+0xD4`) matches 63 degrees, and the step threshold (`+0xD8`) is `0.5 * radius`.
- **Experimental (Hector capsule width):** the walking capsule is temporarily reduced from EDF 4.1's `radius=10.0` (20 m wide, 35 m high) to `radius=6.5` (13 m wide, 31.5 m high) with `from.y=6.5` so Hectors stay grounded and pass the narrowest pinch of *Pincer* (`SK_VALLEY01`, about 13.4–15 m wide at `Z=-182`). `radius=7.8` still got held there at `Z=-187..188`. Because this is narrower and lower than in EDF 4.1, Hectors may stand closer to walls or fit through tighter gaps than intended.
- Hectors no longer slide forward while they play their landing animation, and landing no longer counts as being held by an obstacle.
- The big dragon's animation sounds play again: the flame breath, its voice, steps, and wings. EDF 6 looks up their names in its own sound list, which does not have them. Its hit sound keeps EDF 4.1's pitch (`1.0`) and distance curve (`5/100/50`) at a lower volume (`0.45`) instead of sounding band-limited, and sound log lines now write UTF-8 names cleanly.
- **Genocide Cannon explosions (`RemoveLaserBullet02SkipCheck`):** removes the `LaserBullet02` explosion-skip check at `EDF.dll` RVA `0x25412F` inside `EDF41Compatibility.dll` so Genocide Cannon explosions trigger. This changes the game's code for every mission, also EDF 6's own. If another mod has changed the same place, the plugin leaves it alone and the rest still works. Credit: **KittopiaCreator** (included with the author's permission).
- Hectors move with the upright walking controller, as in EDF 4.1: they walk on slopes up to 63 degrees and keep walking while they fall. Before, they used the round body of EDF 6 crawling enemies, which lost its footing at about 45 degrees and did not walk in the air.
- Detailed plugin diagnostics (`DIAG_*`, `HSDK`, `EDF41AI`, `EDF41DEIROI`, `EDF41DRAGON`, etc.) are now **opt-in** to avoid log spam and per-line disk flushes during normal play. By default the log has only the start-up results and lines that say a part failed or is off. To enable the full log for bug reports, set `EDF41_DEBUG_LOG=1` or create `EDF41Compatibility.ini` next to the game executable with `[Debug]` and `Log=1`.
- The walking, turning, and shield code for Hectors is now on for everybody. Up to `v0.3.2-alpha` it only ran with a settings file (`EDF41HectorSDK.ini`) that the installer never created. With `Controller=0`, `Native=0`, or `Contacts=0` in that file a part can be switched off.
- The Hector shield also stops explosions, as in EDF 4.1: when the shield is between the blast and the Hector, or is the nearest part to the blast. Before, it stopped only direct hits.
- Enemy level, health, and attack for each difficulty come from EDF 4.1, for the campaign and both Mission Packs, offline and online. Before, the packs used EDF 6's numbers. The largest change is in the Mission Packs, for example Mission Pack 1 on Hard: level 44 to 70 instead of 70 to 90. Weapon drops and the online weapon and armor limits stay as in EDF 6, because players use EDF 6 equipment.
- Tested in EDF 6 by the author: missions load without the crash, English and Japanese subtitles from the bundle show, the big dragon attacks and plays its sounds (including the adjusted hit sound), Genocide Cannon explosions trigger, Hectors turn the whole arm to aim, react to hits, die, walk with the new controller, pause briefly right after landing in *Preventing Landfall* and then walk normally, pass the stream bed of *Pincer* with the experimental `radius=6.5` capsule, the Hector shield stops explosions, the `SK_*` ground looks right, and soldiers in *Convergence* follow the player.
- Not tested in EDF 6 yet: wider regression of the experimental `radius=6.5` Hector capsule across other maps, normal EDF 6 missions with the Genocide Cannon fix, armour pieces, Earth Eater panels/guns on layer 6 through `CLEAR`, and online play with the new version.

## `v0.3.2-alpha` (2026-12-22)

Install with a double-click: nothing else has to be installed for the build.

- The release ZIP has its own Python 3.12 with all packages (`runtime/`). No Python, `PATH`, pip, or internet access needed, and Python settings of the PC no longer affect the build.
- The `.bat` asks only for the two game folders. Steam libraries on every drive are found automatically; a folder can be dragged into the window.
- Free disk space and write access are checked before the build. Temporary build files are removed at the end.
- Clear message when the `.bat` is started from inside the ZIP.
- The game files produced by the build are the same as in `v0.3.1-alpha`.

## `v0.3.1-alpha` (2026-12-22)

Fixes the build on a PC with freshly installed Python packages.

- With the newest numpy, scipy, and shapely, `v0.3.0-alpha` stopped at active NAV stage 8/8 (`Changed profile`): 18 of 32 profiles failed the hash check. `requirements.txt` now lists the exact versions that give matching files.
- Preflight checks these versions before the build starts and prints the install command.
- Preflight stops if active NAV is selected and Python is not 3.12. The package command in `INSTALL.md` is now complete.
- The game files produced by the build are the same as in `v0.3.0-alpha`.

## `v0.3.0-alpha` (2026-12-21)

Much faster local build with the same output, plus fixes for the full one-click run.

### Build speed
Measured on a Ryzen 7 9800X3D (8 cores, 32 GB RAM):

| Stage | Before | `v0.3.0-alpha` |
|---|---|---|
| Source stage (models, objects, audio) | ~30.5 min | 5 min |
| 7 `SK_*.MAD` | ~13 min | 1.5 min |
| 9 non-SK `.MAD` | ~1.5 min | 20 s |
| Active NAV, stages 1–7 | ~24 min | 5.5 min |
| Active NAV, stage 8 | 1 h 26 min | 2 min 49 s |
| **Whole build** | **~3 h** | **~20 min** |

- **C++ helpers:** NAV clearance (`edf6_nav_clearance.cpp`, from EDF6 Authoring Suite), NAV clustering (`nav_cluster.cpp`), and CMPL/CRILAYLA compression (`edf6cmpl.dll`). Build script: `source/components/maps/native/build_speed_helpers.cmd`. Python fallbacks stay in place.
- **Parallel builds:** maps, weather pairs, and NAV profiles run in separate processes. The number follows physical CPU cores and free memory; `EDF_BUILD_WORKERS` overrides it.
- **`.MAD` trees:** faster AABB tree encoding with the same numbers.

### Verified output
- `64/64` active NAV files match `NAV_ACTIVE_READBACK_32.json`.
- `16/16` `.MAD` files match the reference bundle.
- `1072/1072` payload files match a build made with the previous, slow code.
- The new bundle has not been launched in EDF 6 yet.

### Fixes
- `make_edf41_objects.py`: added the missing `cas_legacy` import; appeal animations already in the new format are no longer converted twice.
- `run_mission_object_build.py`, `object_reference_reconciliation.py`: the friend appeal/talk files are now expected output instead of an error.
- `map_render41.py`: weather presets are looked up in lower case (`KeyError: 'FINE'`).
- `installer.py`: active NAV now gets the converted `SK_*.MAC` maps instead of the raw EDF 4.1 ones.
- `installer.py`: no more `SyntaxError` on Python older than 3.12; a warning says that active NAV needs Python 3.12 x64.
- Preflight and the `.bat` now also ask for `texture2ddecoder` and `ispc_texcomp`.
- Every CPU with AVX2 now runs the same numpy matrix code, instead of whatever numpy picks for the CPU model. Without AVX2 the numbers differ slightly and the hash check in active NAV stage 3/8 stops the build; preflight now warns about such CPUs.
- `build_active_nav.py --work-dir <work> --output <same folder>` continues an interrupted stage 8 and skips finished profiles.

## `v0.2.0-alpha` (2026-12-21)

Consolidated alpha release replacing `v0.1.0-alpha`–`v0.1.2-alpha`.

### Highlights
- **Complete collision & active NAV backends preserved in-repo:**
  - `source/components/maps/collision_backend/` (34 files: non-SK `r219` HAVOK 2020 MAD writer + recovered `sk_field_collision.py`, `build_edf41_source_only_mad_sk.py`, `material_palette_sk.py`, `mesh_compound_serializer_sk.py`).
  - `source/components/maps/nav_backend/` (34 files: `fresh_navmesh_*` backend with updated active-NAV `fresh_navmesh_multitile.py` & `fresh_navmesh_multitile_bundle.py`).
  - `bundle_tools/audit_source_nav_recast_full_sk.py` (16-map Recast baker script).
- **All 16 `.MAD` collision files — exact byte-for-byte SHA-256 match (`--build-all-mad`):**
  - **7 `SK_*.MAD`** (`bundle_tools/build_sk_collision_from_shfb.py`): live-verified exact byte-for-byte SHA-256 match on `SK_HEIGEN02.MAD` (`1D1CE7D346B57C805270467A798179B4670B95684B9AC980DCFBCB8302C27C84`, 144,699,480 bytes, 2,000,000 triangles).
  - **9 non-SK `*.MAD`** (`bundle_tools/build_nonsk_mad.py` + `bundle_tools/nonsk_mad_recipes.json`): **9/9 exact byte-for-byte SHA-256 match** after separating `precision_shared_mesh_names` vs `full_precision_shared_mesh_names` / `island_shared_mesh_names` (`IG_CAVE01`, `IG_HORNETCAVE01`, `IG_WRECKTOWN01`, `NW_UNDERGROUND01`, `NW_KASENJIKI01`, `NW_SINSUIKOUEN`, `NW_SOUKOGAI01`, `NW_HILLYCITY_LIGHT`, `NW_KOUSOUBLD01`).
- **Active `HUMAN`/`BIG` NAV (`.HKT`/`.NVMD` with `B`/`C` modifiers) & zero stale paths:**
  - Removed all stale `R325_WIP80_ALT`, `collision_r195b_replay`, `reference_r338`, and `upstream_nav_2026_12_10` paths across all 11 active scripts.
  - Bundled `source/components/maps/navbake/native/{source_nav_clip.cpp,nav_boundary_walk.cpp,nav_mcp.cpp}` + `navbake/pylib/` (6 modules) and shipped their prebuilt DLL/PYDs in the release ZIP.
  - Added `bundle_tools/build_active_nav.py` and `--build-active-nav` / `--active-nav-work` flags in `tools/installer.py`.
  - Live-verified exact byte-for-byte SHA-256 match on `SK_VALLEY01` (`HUMAN` & `BIG` `.HKT`/`.NVMD`).
- **Complete MissionBundle assembler (`bundle_tools/assemble_edf41_bundle.py`):**
  - Added `rabpool.unpack(...)`, `make_edf41_objects.complete_stock(...)`, `Light6` exterior exposure patch (**`79/79` exact byte-for-byte SHA-256 match**), `EDF41_EN_DRAGON.ACB` copied straight from EDF 4.1, `plugins/EDF41Compatibility.dll` (`dev.41-s4.5`), and valid `bundle.json` (`version` = `0.2.0-alpha-s4.5`).
- **One-click installer (`INSTALL_EDF41_IN_EDF6.bat` + `tools/installer.py`):**
  - Proper EDF 4.1 DLC detection (`dlc/*/dlc.cpk`).
  - Checks `Pillow`, `numpy`, `scipy`, optional `shapely`, EDF 6 `EDF.dll` SHA-256 (`0x678CCB46`), collision/NAV backends, and `cmake` / prebuilt `EDF41Compatibility.dll`.
  - Supports `--build-sk-mad`, `--build-nonsk-mad`, `--build-all-mad`, `--preflight-only`, and `--update-dll-only`.
- **147-mission source pipeline & compatibility plugin (`dev.41-s4.5`):**
  - `98` Campaign + `26` DLC1 + `23` DLC2 (offline + online metadata), `Light6` exposure update, NPC join/appeal animation fix, `EDF41_EN_DRAGON.ACB` bank loading (`PASS`, `type=0x41`).
  - `10/10` modular C++ unit tests PASS (`/std:c++17 /O2 /W4 /WX`).
  - Confirmed working in-game: Campaign **M16 *Fortress Siege***, **M19 *Breaking Through***, **M40 *Starship***, **M76 *Giant Ship***, **M86 *Fallen Flagship***.
- **Documentation & credits:**
  - Updated `README.md`, `INSTALL.md`, `KNOWN_ISSUES.md`, `UNTESTED.md`, `CREDITS.md` (featuring **哈吉千歳 / `hajisensai`** + full additional thanks), and `NOTICE.md`.
  - Fixed release-notes formatting (no escaped backtick corruption).

- **Complete self-contained collision, Authoring Suite & Recast NAV stack:**
  - Bundled `bundle_tools/suite_tools/` (26 Authoring Suite Python modules for `native_map_collision`).
  - Bundled `source/components/maps/navbake/` (`navbake.cpp`, open-source `third_party/recastnavigation/`, `ORIGINAL_NAV_INPUTS_16_V2.json`), plus prebuilt `navbake_research.dll` in the release ZIP.
  - Added `bundle_tools/build_all_nav.py` and `--build-all-nav` flag in `tools/installer.py`.

### Remaining Alpha Gaps
- See [KNOWN_ISSUES.md](KNOWN_ISSUES.md) and [UNTESTED.md](UNTESTED.md) for the full list.
