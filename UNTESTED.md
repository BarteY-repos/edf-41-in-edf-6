# Untested & Unverified Items (`v0.4.1-alpha`)

This document tracks every area identified during development (Sessions **S1–S8** and execution ledger **B00–B16**) that has **not yet been confirmed in live EDF 6 gameplay**.

---

## 1. Missions & Campaign Progression (`B09`, `B13`)
- **Full 147-mission playthrough:** Static call analysis (`CAMPAIGN_CALLS_147.json`, 64,591 calls) does **not** prove AngelScript compilation, overloads, spawn timing, or `CLEAR` conditions in-game.
- **9 online-only missions added to offline:** `M410`, `M407`, `M504`, `M512`, `M302`, `M310`, `M204`, `M208`, `M209`.
- **Unlock & save progression:** Unlocking Mission 2 after clearing `M190`, starting DLC1 (`M710`) and DLC2 (`M709`), and saving/reloading progress across all 3 packs.
- **Confirmed runs so far on `dev.41-s4.5`:** Campaign M16 (*Fortress Siege*), M19 (*Breaking Through*), M40 (*Starship*), M76 (*Giant Ship*), M86 (*Fallen Flagship*).

## 2. Enemies & Bosses (S1 & S4, `B11`)
- **Hector `401` variants:** Detailed in-game evaluation of `401SS` (`M203`), `401CS/LS/SC/SG`, weapon `open`/`close`/`roll` animations, and Gatling loop on `401` variants.
- **Hector damage scaling & projectile flight (`R8` / `R9` / `Flight1`):**
  - `R8` (18 pairs in `M119`, `M131`, `M411`, `M509`, `M506` with `+0x498`) — no final HP loss measurement yet.
  - `R9` (7 pairs in `M512`, `M208` solo) — no final HP loss measurement yet.
  - `Flight1` — visual/damage evaluation of color, speed, radius, size solo.
  - Gatling muzzle flashes (`R7`) — close/far, multiple Hectors, bright/dark maps.
  - `PlasmaBullet01` explosion position edge case.
- **Hector shield (`Shield1`):** Verify in Campaign M55 (`M121 Pincer`) that removing the physical proxy eliminated jitter/floating/blocking; check historic Shield Bearer airstrike vulnerability (`R13`).
- **`DragonBig401` (`Dragon1`) & `SmallDragon`:** `EDF41_EN_DRAGON.ACB` animation sounds and adjusted hit sound are confirmed OK in game; `SmallDragon` hit-reaction ragdoll still needs a pass.
- **`DragonBig401` approach (`v0.4.0-alpha`):** confirmed attacking cleanly in game; longer playtests across all 4 dragon missions are still welcome.
- **Hector shield against explosions (`v0.4.0-alpha`):** confirmed in game by the author.
- **`EDF41_Hector` class in all 21 Hector objects (`v0.4.0-alpha`):** walking, aiming, M14 start pause (3–4 s then normal), and M55 stream bed (`radius=6.5` experimental) confirmed in game; watch for tighter wall clearance or unintended gaps on other maps.
- **Earth Eater panels and guns on layer 6 (`v0.4.0-alpha`, `M412` and 16 more missions):** bullets and explosions still damage the panels and guns, enemies no longer climb or snag on them, and the mission reaches `CLEAR`.
- **Closer squads in combat (`v0.4.0-alpha`, `M206` and every mission with soldiers to recruit):** Rangers and Fencers led by the player stay near the player while fighting and still shoot; also online.
- **`Genocide Cannon`:** explosion trigger confirmed fixed in game (`RemoveLaserBullet02SkipCheck`, credit: `KittopiaCreator`); broader visual/AoE check on Mothership still open. The fix is also active in normal EDF 6 missions, which have not been checked with it.
- **DLC insects & special enemies:** `GiantBeeQueen02`, `Nephila02L/03L`, and `Deiroi` (`M412` regression through `CLEAR`).
- **`UfoMother301`:** Verify all 16 exhaust vent emitters in gameplay and clean shutdown.

## 3. Navigation, Collision & Allies (S5, `B01`, `B03`, `B04`, `B05`, `B06`, `B10`)
- **Destructible bridge in `SK_VALLEY01` (`MAPB 311`, Campaign M43 `M501 Crossing`):** Offline emulator shows upper path severed and lower path open after destruction, but live NPC behavior (turn around vs detour vs fall) is not yet measured.
- **Active `B`/`C` modifiers across all 16 maps:** 32/32 `HKT`/`NVMD` pairs built (7,493 tiles, 36,772 active `B`), but AI behavior has **not** been tested on all 16 maps. Cost classes (`0/1/2`) on 6 mixed maps are custom approximations following EDF 6 conventions.
- **Caves / underground maps (`IG_CAVE01`, `IG_HORNETCAVE01`, `NW_UNDERGROUND01`):** Re-check historic reports of NPCs getting stuck.
- **`SK_*` ground shaders (`v0.4.0-alpha`):** ground texture, light, and shadows on the 7 `SK_*` maps.
- **Steep SK terrain collision & contact materials (`B03`):** `SK_SANGAKU01/02`, `SK_STEPMOUNTAIN01`, `SK_HEIGEN02`.
- **Soldiers' routes (`v0.4.1-alpha`):** the last changes to *Mission 28* (points next to the ramp, for the case that the bridge falls early) have not been played. The other maps with bridges have not been checked for missing decks.
- **Mod Platform installation (`v0.4.1-alpha`):** tested with a local server and real platform files, not yet on a player's PC.
- **Allies (`B10`):** Squad spread, Ranger/Wing Diver recruitment, NPC capsule spawn in `M304`, and building snags.

## 4. Lighting, Weather, Foliage & Water (S3, `B02`)
- **81 weather profiles (`MAE`/`RAB`):** Visual pass across all 81 profiles (including `SK_SANGAKU02_EVENING` M302, `SK_SANGAKU02_FINE` M407, `SK_VALLEY01_CLOUDY2` M310).
- **A/B lighting & shader comparisons:**
  - `Light6 Soft` (`SK_STEPMOUNTAIN01_FINE.MAE`, `M008` / `M410`) and isolated `no-sun` / `no-halo` / `no-bloom` captures.
  - `Grass` palette variant (`M008`, `M306`, `M410`, `M517`, `M518`, DLC2 `M301`).
  - `Shore` / `Waves` water variants (`M120`, `M123`, `M411`, DLC2 `M508`, `NW_SINSUIKOUEN`).
  - `no-spec` on asphalt/bark across maps.
  - `E41MAPS_` material shaders (glass, windows, `Simple_Clip`, `Field_Basic`).
  - `Light5_SK` (mode 44, 7 SK maps / 38 missions) in-game verification & performance.
  - Two `material=-1` meshes in HillyCity.
  - Palm tree `LOD0` foliage disappearance check on maps with `sk_ptree007_11m_shuro`.

## 5. Audio (S6)
- Systematic in-game verification of `EDF41_WEAPON_SE.ACB` and EN/JA voice banks (`AWB` + `_LIST.AWE`) for playback, volume levels, and dialogue timing.
- Dynamically constructed sound cue names (not covered by static path audits).

## 6. Plugin Isolation, Clean Environment & Rebuild (S7, `B14`, `B15`)
- Regression testing on **vanilla EDF 6 missions** and alongside **other EDF 6 mods** (since hooks/classes/audio register globally at startup).
- Clean test on a machine **without** `All Forces` ever installed.
- Launching a bundle from the full automated build in EDF 6. The build itself, including collision and NAV, runs through and its files match the reference hashes.
- Authoring Suite smoke test placing `UFOMOTHER301.SGO`, `HECTOR301CC.SGO`, or `DRAGONBIG401.SGO` in a test `MissionBundle` / `runtime_test_kit`.

## 7. Multiplayer / Co-op (S8, `B12`, `B13`)
- **Zero 2-client online tests** have been performed on the current `RC1.x+` MissionBundle.
- Native networking for `EDF41_Hector` (`edf41net` / ownership / `hector_flight.h`).
- `R9` flag `EDF41_HECTOR_ROOM_TEST=1` (default OFF) in a live room.
- `Fort1` (`Decides` offline vs online `+0x1970`), `UfoMother301/401`, and `UfoRobo` in a real 2-player room.
- **Difficulty balance (`B12`, `v0.4.0-alpha`):** the packs now carry EDF 4.1's enemy levels, health, and attack. How it plays with EDF 6 weapons and armor is not tested, offline or online.

## 8. Execution Ledger Snapshot (`B00–B16`, reference `2026-12-13`)
- `DONE`: `B00`
- `IN_PROGRESS`: `B01`, `B02`, `B03`, `B04`, `B05`, `B07`
- `NOT_STARTED`: `B06`, `B08`, `B09`, `B10`, `B11`, `B12`, `B13`, `B14`, `B15`, `B16`
