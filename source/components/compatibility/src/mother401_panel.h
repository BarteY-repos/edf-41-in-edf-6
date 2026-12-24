// Pure, donorless panel lifecycle, layer-policy, and hit-gate contract for EDF4.1's
// UfoMother401 (Earth Eater / Brain). Matches EDF41.exe PanelBase (0x26FAB0, 0x270110, 0x26FE60)
// without any EventAnimationObject memory layout or Havok runtime dependency.
#pragma once

#include <cstdint>

namespace mother401 {

// Source EDF4.1 PanelBase creates its physical ragdoll shell only once triggered and fly-in delay expires.
constexpr bool shouldHaveShell(bool triggered, int delay) noexcept {
    return triggered && delay <= 0;
}

// The collision layer of a panel's ragdoll bodies while the game runs: 6 from the ragdoll loader (4.1 0x333FB0), 7 for a keyframed
// one (the core, is_keyframe_ragdoll=1, 0x26FC43). The layer 0 in the SHKT files is overwritten by the loader.
constexpr int panelLayer(bool keyframed) noexcept { return keyframed ? 7 : 6; }

struct HitQuery {
    bool isPanel          = true;
    bool noDamage         = false;
    bool vanishing        = false;
    bool killed           = false;
    bool batteryInactive  = false;  // sGbDestroyed / sGbFall
    bool triggered        = false;
    int  delay            = 0;
    bool wholeHits        = false;  // FinalCannon01 / FinalGenerator / batteries
    int  weakBody         = -1;     // < 0 means unresolved or none (fail-closed)
    int  hitBody          = -1;
};

// Pure equivalent of EDF4.1 PanelBase::AcceptDamage (slot 10, 0x26FE60).
constexpr bool acceptsHit(const HitQuery& q) noexcept {
    if(q.noDamage || q.vanishing || q.killed || q.batteryInactive) return false;
    if(q.isPanel && !shouldHaveShell(q.triggered, q.delay)) return false;
    if(q.wholeHits) return true;
    if(q.weakBody < 0) return false;
    return q.hitBody == q.weakBody;
}

constexpr bool canTarget(bool wholeHits, int weakBody, bool isPanel, bool triggered, int delay) noexcept {
    return (wholeHits || weakBody >= 0) && (!isPanel || shouldHaveShell(triggered, delay));
}

}  // namespace mother401
