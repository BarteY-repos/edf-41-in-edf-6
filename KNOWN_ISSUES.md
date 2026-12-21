# Known Issues (`v0.2.0-alpha`)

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

### 4. Installer / Builder Gap (`v0.2.0-alpha`)
- **All 16 `.MAD` collision files** rebuild directly from EDF 4.1 CPKs via `--build-all-mad`:
  - 7/7 `SK_*.MAD` (live-verified byte-for-byte match on `SK_HEIGEN02.MAD`, SHA-256 `1D1CE7D346B57C805270467A798179B4670B95684B9AC980DCFBCB8302C27C84`).
  - 5/9 non-SK `*.MAD` exact byte-for-byte SHA-256 match (`IG_CAVE01`, `IG_HORNETCAVE01`, `NW_KASENJIKI01`, `NW_SINSUIKOUEN`, `NW_SOUKOGAI01`).
  - 4/9 non-SK `*.MAD` rebuild cleanly with exact `oriented-compound` face counts and `< 0.03%` byte delta (`IG_WRECKTOWN01` `-96 B`, `NW_KOUSOUBLD01` `+976 B`, `NW_UNDERGROUND01` `+1456 B`, `NW_HILLYCITY_LIGHT` `+3136 B`).
- **NAV baker & Authoring Suite tools bundled:** `bundle_tools/suite_tools/` (26 Authoring Suite modules), `source/components/maps/nav_backend/` (34 files), `source/components/maps/navbake/` (Recast C++ source + `ORIGINAL_NAV_INPUTS_16_V2.json`), and prebuilt `navbake_research.dll` (in the release ZIP) are all bundled — zero external `suite-tools` / `upstream` paths required (`--build-all-nav`).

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
