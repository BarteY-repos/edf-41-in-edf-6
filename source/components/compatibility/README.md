# EDF41Compatibility R9 — mission-only source checkpoint

Status: **offline source/link closure PASS; Windows/EDF6 runtime pending**.

R9 replaces R7 as the compatibility authority for the EDF4.1 MissionBundle. It keeps the same functional mission scope but fixes build/package defects found by a full offline compile audit.

## What changed from R7

- `crew.h` now has an `EDF41_COMPAT_MISSION_ONLY` guard around unrelated full-All-Forces core/debug/map module includes. The compatibility CMake target defines this flag.
- `edf41missioncmd.cpp` explicitly qualifies `edf41c::kDurabilityAt` and `edf41c::kMaxDurabilityAt`; the R7 form relied on accidental transitive namespace pollution.
- the development-only Mother401 `Edf41DevShoot` tick is a no-op in mission-only builds, removing the unrelated `VisitEnemiesOf` / full `heli.cpp` link dependency. Shipping defaults already keep that debug feature off.
- source/common/include content is pruned from 386 files to the **59-file compiler-derived runtime closure**. `legacymap.cpp`, debug-spawn/catalog source, vehicle crew, unrelated PVP/UI modules and other dead files are no longer shipped.
- `pylib/bvm41.py` is retained only so the included BEFORE binary audit is self-contained.

## Offline gates

- full 18 translation units: **18/18 syntax PASS** using a controlled WinAPI compile shim;
- all 18 objects linked together: **0 unresolved internal `crew::` / `edf41c::` symbols**;
- pure C++ regressions: **7/7 PASS**;
- BEFORE native audit against canonical EDF.dll: **PASS**;
- mission command 3025 audit against canonical EDF.dll: **PASS**;
- CMake configure on the pruned tree: **PASS**.

Canonical EDF.dll SHA-256: `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916`.

## Windows build

Run:

`BUILD_WINDOWS.cmd <EDF6 game root>`

This verifies the target EDF.dll first, then builds x64 Release with CMake/MSVC. A real MSVC link and EDF6 runtime execution remain required before runtime qualification.

## Scope

R9 is still one bundle-owned compatibility DLL: mission-required EDF4.1 enemy/boss behavior, BEFORE support, sound/runtime compatibility, EDF41NET and the exact current-HP-only `EDF41_MultiplyObjectHealth` command. Maps use the separate strict source-only Maps R4 path; there is no legacy-map runtime hook in this build.
