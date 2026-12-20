# Changelog

## `v0.1.0-alpha` (2026-12-21)

First public **alpha** snapshot of **EDF 4.1 in EDF 6** (source tree, installer launcher, documentation, known issues, untested list, and credits).

### Highlights
- **147-mission source pipeline** (`98` Campaign + `26` DLC1 + `23` DLC2, offline & online metadata).
- **Compatibility plugin (`EDF41Compatibility.dll`, reference build `dev.41-s4.5`, SHA-256 `e5e2231f20a9a0e0e42495bcc9369fa3ecd20e9cbaa3d415450678950c069e6f`):**
  - Modularized clean headers with **10/10 MSVC unit tests PASS** (`/std:c++17 /O2 /W4 /WX`):
    `mother301_state_test`, `mother301_parts_test`, `mother301_gate_test`, `mother401_panel_test`, `mother401_layout_test`, `mother401_gen_test`, `fortress_entity_test`, `hector_recoil_test`, `hector_ragdoll_test`, `test_authoring_scope`.
  - Authoring Suite object-scope separation (`IsEdf41ObjectScope()` vs `IsEdf41Mission()`).
  - Native `EDF41_Hector` across all 21 variants (`301`/`401`) on solo path, recoil damping, ragdoll constraint split, Gatling audio loop, HDR/bloom fixes.
  - Original `EDF41_EN_DRAGON.ACB` bank loading (`PASS`, `type=0x41`, zero missing impact SE warnings).
  - Confirmed working runs on: Campaign **M16 *Fortress Siege***, **M19 *Breaking Through***, **M40 *Starship***, **M76 *Giant Ship***, **M86 *Fallen Flagship***.
- **Lighting & animation updates:**
  - `Light6` exterior exposure adjustment (`_tone[0] × 0.88` on 79 exterior `.MAE` files, 3 caves untouched) and `LEAF41` foliage shader.
  - NPC join/appeal animation fix (`CANM`/`MAB`/`*_talk.sgo`).
- **One-click `.bat` installer & docs:**
  - Added `INSTALL_EDF41_IN_EDF6.bat` + `tools/installer.py` (auto-detects Steam paths, supports optional direct MissionBundle install into EDF 6, preflight checks).
  - Added `README.md`, `INSTALL.md`, `KNOWN_ISSUES.md`, `UNTESTED.md`, `CREDITS.md`, `NOTICE.md`.

### Known Alpha Limitations
- See [KNOWN_ISSUES.md](KNOWN_ISSUES.md) and [UNTESTED.md](UNTESTED.md).
- Full automatic regeneration of the 16-map `.MAD` collision files and 32-pair active `HUMAN`/`BIG` NAV files is not yet wired into the single `.bat` script.
- Online/co-op (2 clients) is completely untested.
