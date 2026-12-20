# EDF4.1 -> EDF6 R13 Shield Hector physics proxy implementation WIP — 2026-11-15

Status: **OFFLINE/STATIC PASS — EDF6 RUNTIME PENDING — NOT R14**

## Authority boundary

Product/source authority remains `EDF41_FULL_MISSIONBUNDLE_R10_HF3_2026-11-02_SOURCE_ONLY.zip`, SHA-256 `d2cfee7b70d9d6d47ed03ccce89e3e190e7df95d5c1159d2d7c6bb9cf6032825`.

Friendly Gameplay Fidelity parent remains R13, SHA-256 `ac2b73c2381a0c6b04651c5adeb70875d84d5c4647d682c1b3c7108506fa1691`.

This implementation is a source WIP over `EDF41_R13_NAV_COLLISION_RECON_WIP_R2_2026-11-08_SOURCE_ONLY.zip`, SHA-256 `3e5c95fcdf888ee1e8154e05fcfb3c84ff3b370998cb4435b467cda35d7d66f3`. It is not a runtime-qualified release.

## Problem closed offline

R13 preserved the Shield Hector visible shield mesh but discarded the EDF4.1 shield child/ragdoll and lowered the shield arm into an ordinary gun-battery entry. The retained source reconstruction established that `HECTOR401_SHIELD.SGO` owns `RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT` and that the shield ragdoll is the missing physical contract.

## Implemented contract

### Builder

`components/objects/tools/make_edf41_objects.py` now:

- creates `OBJECT/HECTOR401_SHIELD_PROXY.SGO` from the converted source `OBJECT/HECTOR401_SHIELD.SGO`;
- preserves the source SGO members, including its source animation-model/ragdoll reference, while changing only the runtime class identity to `EDF41HectorShieldProxy`;
- emits an `edf41_hector/shield_arms` marker only for explicit `Hector401_Shield` arms;
- emits an `app:/Object/HECTOR401_SHIELD_PROXY.SGO` dependency so normal object closure/pruning retains the proxy SGO and its source dependencies;
- keeps non-shield Hector variants unchanged.

### Runtime plugin

`components/compatibility/src/edf41ai.cpp` now:

- registers a plugin-owned `EDF41HectorShieldProxy` derived from the existing EventAnimationObject runtime surface;
- creates one hidden proxy per shield arm, including two for the dual-shield variant;
- loads the source-backed proxy SGO rather than substituting donor shield geometry;
- marks the proxy non-targetable, non-counted, non-HP-bearing and invulnerable as a child physics surface rather than an independent enemy;
- rejects ordinary damage through its Accept hook;
- synchronizes the proxy object transform from the reconstructed final `arms_l` / `arms_r` world matrix after Hector arm aiming/animation has been applied;
- keeps the duplicate proxy visual hidden while leaving its separate source ragdoll available to physics;
- tracks the owner by weak reference and deletes the proxy with the owning Hector lifecycle.

No shield collision layer, subsystem, no-collide group, damage multiplier or geometry was guessed in this patch.

## Offline gates

`components/compatibility/tools/audit_hector_shield_proxy_r13_wip.py`:

- **18/18 PASS**;
- validates all five Shield-Hector variants and expected proxy counts (1/1/1/1/2);
- validates source ragdoll-path retention in a pure builder micro-test;
- validates that only class identity changes in the synthetic source-SGO micro-test;
- validates plugin factory, per-arm marker, matrix synchronization, target/HP suppression, hidden presentation and owner lifecycle hooks.

Additional qualification:

- existing Mother401 lifecycle audit: **10 PASS** in this environment; the private EDF6 binary-RVA guard is skipped because no private `EDF.dll` was supplied to this Linux container;
- Python compileall for compatibility/object tools: PASS;
- `edf41ai.cpp` Clang C++17 syntax-only check: PASS using project include paths and a minimal local WinAPI declaration stub. This checks C++ syntax/type consistency only; it is **not** a Windows/MSVC link or ABI qualification.

## Runtime gates still required

Do not call this shield implementation runtime-qualified until EDF6 proves at least:

1. shield proxies spawn only for the five intended Shield-Hector variants and at the correct arm count;
2. proxy physics follows the visible shield without persistent one-frame transform lag;
3. source legacy SHKT is accepted on the target runtime through this EventAnimationObject-derived child path;
4. hits are blocked by the shield surface while the proxy itself is not independently targetable/damageable/countable;
5. proxy is removed cleanly on Hector death/despawn/restart;
6. no regression occurs for ordinary Hector301/401 variants.

If runtime exposes an active collision-layer/query mismatch, diagnose that exact path before changing source SHKT filter semantics.
