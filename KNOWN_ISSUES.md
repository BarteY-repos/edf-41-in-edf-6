# Known Issues (`v0.3.2-alpha`)

This list tracks confirmed bugs and limitations as of **`dev.41-s4.5`** (`2026-12-21`).

> **Reminder:** This is an **alpha**, not a beta. Expect rough edges, unverified missions, and occasional soft-locks.

---

## High / Gameplay-Affecting

### 1. Campaign — Mission 81: *Machine Squad* (Earth Eater / `UfoMother401`)
- **Deroy soft-lock:** Deroys spawned by the Earth Eater (`y = 284` vs `300`) can catch their legs on the mountain and ground simultaneously, which can soft-lock mission completion due to `Factor_AllEnemyDestroy`.
- **Missing intro voice & subtitles:** Opening voice lines and corresponding subtitles are missing at the start of the mission.
- **Active panel collisions (`UfoMother401`):** While R13 disables panel ragdolls *before* activation, active panel collisions still have unresolved issues (enemies spawning on inactive/active panels, Deroys climbing panels, flying enemies snagging, spiders falling out of bounds blocking `CLEAR`, and "boarding-like SFX" on spawns).
- **`GroupFilter` not found:** `EDF41M401 target collision filter not found; retaining source body layer 0` — still not found even at depth 3 from `*(scene + 0x68)` for both vtables (`0x17E0788` / `0x18325A8`). Shared with Mission 40 (*Starship*).

### 2. Campaign — Mission 89: *Divine* (`DragonBig401`)
- **Clipping & audio volume:** `DragonBig401` clips into terrain, buildings, and rocks; its hit sound is too loud.
- **Flame AI / state discrepancy:** In live testing (`dev.41-s4.4` / `dev.41-s4.5`), the lone living `DragonBig401` was observed breathing large green fire while alive on the ground, yet `EDF41Compatibility.log` never recorded it entering any of its 3 breath states (`27`, `8`, `12`) — needs investigation of `DragonBig401` AI/state tracking.
- **Original dragon bank:** `EDF41_EN_DRAGON.ACB` now loads cleanly (`PASS`, `type=0x41`), with zero `FlameBullet02 impact SE preset unavailable` warnings, but full live flame-breath listening verification is still pending due to the state discrepancy above.

### 3. Campaign — Mission 16: *Fortress Siege* (`Alien4LegTank301` / Four-Legged Fortress)
- Mission is playable and `CLEAR` works, **but**:
  - One-frame hatch close animation before releasing the first Hector.
  - Dropping Hectors clip through the fortress geometry.

### 4. Build Pipeline Verification Status (`v0.3.2-alpha`)
- **All 16 `.MAD` collision files** rebuild directly from EDF 4.1 CPKs with **exact byte-for-byte SHA-256 match** (`7/7 SK_*` verified on `SK_HEIGEN02.MAD` + `9/9 non-SK` verified across `IG_CAVE01`, `IG_HORNETCAVE01`, `IG_WRECKTOWN01`, `NW_UNDERGROUND01`, `NW_KASENJIKI01`, `NW_SINSUIKOUEN`, `NW_SOUKOGAI01`, `NW_HILLYCITY_LIGHT`, `NW_KOUSOUBLD01`).
- **`Light6` exterior exposure tweak** (`_tone[0] × 0.88`, 3 caves untouched): **`79/79` exact byte-for-byte SHA-256 match**.
- **Active `HUMAN`/`BIG` NAV (`.HKT`/`.NVMD` with `B`/`C` modifiers)**: `bundle_tools/build_active_nav.py`, all 6 pipeline stages (`cache_nav_profile_ir` → `read_profile_volumes` → `cache_grid` → `resolve_profile_roles` → `order_nav_sources` → `prepare_ordered_profile`), and all 3 C++ helper sources + prebuilt binaries (`source_nav_clip.dll`, `nav_boundary_walk.dll`, `nav_mcp.pyd`) are bundled. All `64/64` files match `NAV_ACTIVE_READBACK_32.json` byte for byte.
- **Remaining alpha note:** `tools/installer.py --build-all-mad --build-active-nav` has run through all stages without a break on the development PC. The bundle from that run has not been launched in EDF 6 yet, and no clean-machine run has been done.
- **Other CPUs:** active NAV from scratch needs a CPU with **AVX2**. The hash checks between its stages reject the slightly different matrix products that numpy computes on older CPUs. On CPUs with AVX2 the installer now selects the same numpy code everywhere. Weather `.RAB` files also go through the ISPC texture compressor, which was tested on one CPU only, so their hashes on other CPUs are not guaranteed.
- Active `--from-scratch` NAV splitting requires Python 3.12 x64 and the exact package versions in `requirements.txt`; both are in `runtime\` of the release ZIP.

---

## Medium / Visual, Audio & Technical

### 5. Lighting & Water (`Light6`)
- **Mission 123: *Preventing Landfall* (`SK_KAIGAN01_SUNSET`):** Distant water tone appears cooler/flatter than EDF 4.1.
- **Environment probe (`BC6H_UF16`):** Converted from `DXT1 1024×1024` to `BC6H_UF16 512×512` without full HDR reconstruction (RGB clamped `0–1`) and calibrated primarily for the `evening` preset (shared `NW_HILLYCITY_LIGHT_EVENING.RAB` also affects `M122`).
- **Bright horizon / bloom:** Some scenes still show strong sun halo/bloom differences due to EDF 6 luminance/exposure metering.

### 6. Audio & Subtitles
- Occasional unknown playback key marker (`【＊＊不明な再生キー＊＊】`) reported on `pass8-1`.
- English fallback is used for Chinese and Korean locales in some entries.
- Some cue selections for `Hector` (footsteps, impacts, death, reload, `401` variants) need further polish.
- 16 optional `_LIGHT` sound references are absent in both games.

### 7. Navigation & Collision Edge Cases
- **Multi-body `.mosb` differences (>1 mm):** `Kasenjiki` (34 HUMAN), `Kaigan` (34 HUMAN), `Kousoubld` (233 BIG / 233 HUMAN) — native body selection not confirmed.
- **Non-SK `F201` (`NW_KASENJIKI01`, `NW_SINSUIKOUEN`, `NW_SOUKOGAI01`):** No general writer rule yet for all compact leaves/spheres; minor wall precision deltas up to 5.53 mm.
- **`NW_KOUSOUBLD01`:** Destroyed building `HUMAN` holes are not filled in the same way as stock EDF 6.

### 8. Native `EDF41_Hector` Limitations
- **`ShieldAccept` architectural limit:** Blocks only direct body hits (ray opposite to impulse); does not stop projectiles passing beside the body, relocate detonation points, or block AoE/forced/zero-impulse hits.
- **SDK minor items:** `PlayerHuman()` returns `nullptr` in this build.
- **Online/Co-op:** `hectorNative::construct` currently activates only outside network sessions (`!InSession()`).

### 9. Remaining Legacy Enemy / Boss Technical Debt
- `UfoMother301/401` and `UfoRobo` still depend on stock EDF 6 base classes (`CloneObject`, `EventAnimationObject`, `UfoCarrier508`).
- `UfoSmall301`, `Ufo10`, and `UfoCarrier301/401` remain on adapters without full native migration.
- Plugin hooks, class registrations, and audio banks currently initialize globally at process startup (needs regression testing against vanilla EDF 6 and other mods).

### 10. Mod Platform `session_key` Length Limit
- `EDF41_Standalone` `version` in `bundle.json` is currently **101 characters** — exactly at Mod Platform's 127-character `session_key` limit (`id + "@" + version + "/" + pack <= 127`). Do not append suffixes without shortening the version string.

---

## Explicitly Out of Scope (Deferred)

- Full EDF 4.1 player weapon arsenal (only object/NPC/vehicle roots are converted).
- NPC vehicles (voice/icons/boarding SFX), `BMPT` floating rear-light, and `Grape` driving controls from All Forces.
- Vehicle, character, and general VFX shader changes (`map_render41` covers MDB and `LEAF41` only).
- Full Havok physical shield collision geometry for Hector 401.
