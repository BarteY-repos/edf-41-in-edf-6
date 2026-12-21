# Changelog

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
