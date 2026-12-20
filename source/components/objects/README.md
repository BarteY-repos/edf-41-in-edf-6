# EDF4.1 -> EDF6 MissionBundle — Mission Objects R6 / R256 pilot

Date: 2026-11-01
Status: **MISSION OBJECT SOURCE CLOSURE PASS; TWO-MISSION R256 SUBSET PLAN PASS; USER-OWNED GAME BUILD + EDF6 RUNTIME PENDING**

R6 replaces the idea of redistributing preconverted `edf41port/objects/` payloads with a source-only build from the user's own EDF4.1 and EDF6 installations.

## Exact scope

- 114 mission-used object roots in frozen `reference/MISSION_OBJECT_CLOSURE.json`
- 333 unique logical dependency files
  - 280 under `OBJECT/`
  - 48 under `WEAPON/EDF41_NPC/`
  - 5 under `WEAPON/EDF41_VEHICLE/` for three fidelity vehicles (402/403/404)
- 0 player-weapon resources
- 0 playable-class model packages added as standalone port content
- unrelated vehicles/outfits/test-range objects are excluded; the five specifically
  audited fidelity-vehicle weapon resources are allowed

The 48 `WEAPON/EDF41_NPC/` files are mission NPC equipment/animation/model
dependencies. The other five are independently constrained to explicit 402/403/404
fidelity vehicles. Every other WEAPON path fails closed.

## Build

```bat
RUN_MISSION_OBJECT_BUILD.cmd "D:\Path\Earth Defense Force 4.1" "D:\Path\EARTH DEFENSE FORCE 6" "D:\EDF41_OBJECT_OUTPUT"
```

The wrapper calls the exact audited All Forces `make_edf41_objects.py` with a 114-root allowlist, then fails closed unless:

1. the generated object set is exactly the 111-reference set;
2. every object's class and dependency path set matches the reference;
3. the frozen logical file closure is exactly 333 files, plus the separately
   reachability-validated Shield Hector child delta;
4. all 53 WEAPON dependencies remain within the two explicit NPC/fidelity scopes;
5. inherited logical-file SHA-256 hashes match the audited reference registry,
   except exact R68 source-authorized deltas validated with pinned hashes and
   separate semantic gates;
6. no mission root is skipped.

## Two-original-mission pilot (R256)

`tools/build_two_pilot_object_subset_r256.py` reuses the same R6 converter
and the same seat/weapon-value semantic gates as the full build. The real
M146/M304 R246 source-AC census selects exactly **20/114 roots** and **75/333
logical files**: 40 OBJECT, 32 NPC weapons, 3 fidelity-vehicle weapons.

Run `--mode plan` first with both original compiled ACs, the frozen closure and
the R246 report. The result is counts/hashes only; it neither needs installed
game archives nor writes any object payload. Run `--mode build` only on the
owner's machine with `--edf41`, `--edf6` and the frozen
`reference/ALL_FORCES_OBJECTS_REFERENCE.json` to generate the real subset.
The output directory must not exist beforehand (create-only). Unknown, skipped,
extra or hash-drifted generated resources block packing. This source-only
checkpoint **does not claim the real R256 build has run**, does not qualify
the five separate EDF6 stock SGO byte references, audio, active NAV or gameplay,
and is not an installable MissionBundle.

This also guards against game/update drift rather than silently producing a different port.

## Runtime/plugin boundary

The assets generated here rely on the Compatibility R3 behavior/factories for EDF4.1-specific classes and fixes. This checkpoint does not claim EDF6 runtime or multiplayer PASS.

## Redistribution boundary

No converted object/model/animation/collision game payload is included. `reference/ALL_FORCES_OBJECTS_REFERENCE.json` contains only dependency/hash metadata. The audited All Forces source archive has no root license file; this source checkpoint is for project continuation/review and is not a public-license declaration.
