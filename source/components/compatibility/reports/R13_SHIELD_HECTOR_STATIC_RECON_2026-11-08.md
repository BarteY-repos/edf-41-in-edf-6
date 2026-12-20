# EDF4.1 -> EDF6 R13 — Shield Hector static reconciliation

Date: 2026-11-08  
Status: **ROOT CAUSE CONFIRMED OFFLINE / IMPLEMENTATION PENDING / NOT R14**

## Reported regression

Shield Hector displays its shield but the shield does not function.

## Current R13 construction

`components/objects/tools/make_edf41_objects.py` maps `Hector401_Shield` to a Hector weapon entry whose bullet type is `none`, but the generic Hector lowering still allocates a normal Berserker gun-battery slot. `hector_fire()` then supplies the slot with a stock solid-bullet donor at a zero damage coefficient.

The shield mesh is grafted into the shared Hector body model, so the visual shield can be present, but no shield physics object is instantiated.

## EDF4.1 source contract

The source `HECTOR401_SHIELD.SGO` is not a gun with an inert projectile. It names:

- `xgs_scene_object_class = Hector401_Shield`;
- its own animation model `Hector401Shield`;
- its own ragdoll `RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT`.

The retained legacy SHKT has two rigid bodies:

- `RagDollProxys.gun_arms`;
- `RagDollProxys.gun_shield`.

The source filter information also distinguishes those two bodies and gives the shield its own subsystem/no-collide relationship. The source class constructor follows the Hector weapon-object path and consumes the weapon SGO ragdoll.

Therefore the physical shield is a **separate weapon child/ragdoll contract**, not a property of the projectile and not merely the visible shield mesh.

## Important format result

The maintained object SHKT tooling confirms that EDF6 retains the legacy Havok-2014 reader used by the EDF4.1 port. Legacy object ragdolls are intentionally shipped as their original SHKT bytes; they do not need to be converted to hknp merely because the game is EDF6.

That makes the narrow compatibility target practical: preserve the source shield SHKT/body semantics and recreate the missing child-object lifecycle rather than approximating the shield with an EDF6 barrier.

## Safe implementation direction

The preferred implementation is a hidden physics child/proxy for each shield arm:

1. Keep the current grafted shield mesh on the Hector body for presentation and existing arm animation.
2. Build a small port-owned proxy SGO from the source shield model/ragdoll and a plugin-owned EventAnimationObject-derived class.
3. Spawn one proxy only for an arm whose source weapon is `Hector401_Shield`.
4. Before the proxy's stock update, set its object transform from that arm's already-reconstructed current world bone matrix so its legacy ragdoll follows the animated/aimed shield.
5. Make the proxy non-targetable/non-counted and reject ordinary damage to the proxy object itself; it exists to reproduce the source shield collision body, not as another enemy.
6. Delete the proxy when its owning Hector is gone. Scope all behavior to the explicit `edf41_hector` marker; vanilla EDF6 Berserkers remain untouched.

Do **not** merge the shield ragdoll into the main Hector body without new evidence, and do not replace it with a guessed EDF6 barrier geometry/filter.

## Remaining implementation gates

Before promotion:

- produce the proxy SGO/CAS closure without losing the source legacy SHKT;
- static-check every shield variant (`CS`, `LS`, `SC`, `SG`, `SS`) gets exactly the expected arm proxy count;
- verify proxy/body transforms against the current arm-bone world matrices after aim/open/roll processing;
- ensure the proxy cannot become a mission kill/target or take HP independently;
- Windows build;
- runtime: shield blocks as in 4.1, non-shield Hector variants unchanged, death/removal/restart clean, online later as a separate gate.
