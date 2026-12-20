# EDF4.1 -> EDF6 R13 — UfoMother401 / Earth Eater panel physics lifecycle reconciliation

Date: 2026-11-08  
Status: **OFFLINE EVIDENCE-BACKED PATCH / RUNTIME PENDING / NOT R14**

## Runtime report being addressed

When an Earth Eater is already present at the beginning of a wave, ground enemies can appear on top of its panels. Other reported active-panel symptoms include enemies getting stuck on panels, Deroy legs trying to climb them, flying enemies getting caught on or below them, and spiders sometimes leaving the world.

This patch intentionally addresses only the **pre-activation physical-shell lifecycle divergence**. It does not claim to solve active-panel collision/query semantics until the source `MOTHERSHIP401_*.SHKT` bodies are compared.

## EDF4.1 source behavior recovered from the private canonical binary

The 4.1 PanelBase movement path does not create the panel's physics shell in the object constructor. Its shell builder is reached only after the panel is triggered and its fly-in delay expires. The shell builder consumes the SGO `ragdoll`; the source therefore has a real interval where the panel object/model exists but no physical shell is present in the world.

This matters for mission waves that lay out Earth Eater panels before the enemies for that wave are grounded/spawned.

## R13 divergence

R13 implements Mother401 parts with EDF6 `EventAnimationObject`. That class eagerly owns/constructs the SGO ragdoll. Before this patch a pre-positioned panel could therefore participate in physics/ground/leg queries during a lifecycle interval in which EDF4.1 had no shell at all.

Damage gating did not fix this because it only rejected damage; it did not remove the physical bodies from the EDF6 physics world.

## EDF6 native mechanism used

The private canonical EDF6 binary contains a symmetric ragdoll world switch:

- `Ragdoll::Disable` at RVA `0x6E97C0` removes each ragdoll body from the physics world and preserves the body's prior mode in the ragdoll record.
- `Ragdoll::Enable` at RVA `0x6E9840` restores each body with that saved mode.

Both functions have the guarded prolog used by the plugin. The patch does **not** invent a new collision layer/filter and does not rewrite SHKT data.

## Patch semantics

For Mother401 panel objects only:

1. Immediately after the EDF6 `EventAnimationObject` is constructed and registered, remove its ragdoll bodies from the physics world, before network attach or a first update can expose them to gameplay queries.
2. Keep the ragdoll out while the panel is untriggered or while its source fly-in delay remains positive.
3. On the exact update where `triggered && delay <= 0`, call native `Ragdoll::Enable` before panel movement, matching the source shell-creation boundary.
4. Preserve the original loaded SHKT/filter/body mode; no guessed filter is introduced.
5. Batteries are not treated as panels and retain their normal bodies.

## Offline gates

`components/compatibility/tools/audit_mother401_panel_lifecycle_r13_wip.py` checks:

- source contains the guarded native Disable/Enable RVAs;
- panel disable occurs immediately after registration and before online attach;
- the first-update fail-safe retains the no-shell state;
- restore occurs only after trigger/delay expiry;
- delayed, immediate and untriggered lifecycle state models;
- optionally, the private canonical EDF6 binary PE-RVA mapping and exact function prologs.

## Remaining active-panel work

Do not infer from this patch that active-panel collision is correct. The following remain separate until exact EDF4.1 `MOTHERSHIP401_*.SHKT` files are available:

- source panel body/filter information versus the current EDF6 EventAnimationObject body/filter;
- enemy ground-placement query masks;
- Deroy foot/leg placement queries;
- flying-enemy collision/query masks;
- spider out-of-world behavior and mission-completion recovery.

The required SHKT family is now part of the targeted `COLLECT_EDF41_R13_FIX_INPUTS` request.
