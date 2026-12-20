# EDF4.1 -> EDF6 R13 Functionality WIP R4 — Shield Hector closure integration

Date: 2026-11-15  
Status: **OFFLINE/STATIC PASS — RUNTIME PENDING — NOT R14**

## Problem found after R3

R3 implemented the missing source-backed Shield Hector physics proxy, but the final mission-object builder still treated the historical `MISSION_OBJECT_CLOSURE.json` as an immutable exact 114-object / 333-logical-file *final* set. A correct real build would therefore reject the new proxy SGO and source shield ragdoll/dependency graph as closure drift before the MissionBundle could be produced.

## R4 contract

The historical reference remains frozen and unchanged:

- 114 mission object roots;
- 333 historical logical files.

R4 adds one narrowly authorized functionality delta rather than editing that reference:

- only `HECTOR401CS`, `HECTOR401LS`, `HECTOR401SC`, `HECTOR401SG`, and `HECTOR401SS` may extend their per-root dependency set;
- the extension must be exactly the generated closure reachable from `OBJECT/HECTOR401_SHIELD_PROXY.SGO` through `app:/` references;
- every dependency reached from the proxy must remain under `OBJECT/`;
- the proxy class must be exactly `EDF41HectorShieldProxy`;
- the proxy must directly retain `OBJECT/RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT`;
- every Shield-Hector root must carry `edf41_hector.shield_arms` and reference exactly the proxy SGO;
- every non-Shield root retains its exact historical dependency-file set;
- any unrelated extra logical file is rejected;
- player/non-approved weapon escape remains rejected.

The five changed Shield-Hector root SGOs are semantic-gated instead of compared to their pre-R3 historical hashes. Existing historical files that are merely reused by the proxy remain hash-gated. Newly source-reachable proxy files have no historical output hash by definition and are accepted only through the semantic closure above.

## Bundle/report integration

`OBJECT_BUILD_SUMMARY.json` advances to `EDF41_MISSION_OBJECT_BUILD_R7_V1` and reports both:

- `base_logical_file_count = 333`;
- dynamic `logical_file_count = 333 + shield_hector_proxy_delta.added_logical_file_count`.

`validate_bundle.py` no longer hardcodes 333 as the final post-feature count. It requires the frozen base count, a PASS Shield-Hector delta with five roots, an OBJECT-only added-file set containing the proxy SGO, and exact arithmetic between the base and final counts.

The full synthetic bundle models the authorized delta independently of the real retail dependency count. The real object builder derives and validates the exact added closure from user-owned EDF4.1 source at build time.

## Offline gates

- Shield proxy implementation audit: **18/18 PASS**.
- Shield closure positive/negative audit: **6/6 PASS**.
- Friendly gameplay fidelity audit: **18/18 PASS**.
- Earth Eater pre-activation lifecycle audit: **10 PASS** (private EDF6 binary guard skipped in this Linux environment).
- Full-scale synthetic MissionBundle: **PASS**, 138 missions, four BEFORE scenes, 16 maps, 114 objects, frozen base 333 plus authorized Shield delta.
- Inherited harness regression suite: positive PASS, **13/13 negative cases PASS_REJECTED**.
- Python compileall: PASS.
- `edf41ai.cpp` C++17 syntax-only gate: PASS with a minimal non-Windows WinAPI declaration stub; this is not an MSVC/ABI/runtime qualification.

## Scope decisions from the functionality pass

- Grape / All Forces vehicle-control contamination is not in the mission-only compatibility DLL build/install surface and Grape/BMPT are not in the active 138-mission object closure. They are not current MissionBundle blockers.
- DragonBig401 currently has a functioning small-dragon-role audio fallback. Exact `ドラゴン大*` cue/bank parity remains fidelity work, not a proven mission blocker.
- Earth Eater active-panel query/filter semantics and Genocide contact/area/effect behavior require runtime evidence before another source patch is justified.

## Next gate

The highest-value next step is real Windows/MSVC + EDF6 runtime qualification of this functionality lineage, beginning with Shield Hector and representative mission progression/restart. Historical R1D byte-exact recovery is not a prerequisite unless runtime demonstrates an actual NAV defect.
