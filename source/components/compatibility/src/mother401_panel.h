// Pure, donorless panel lifecycle, layer-policy, and hit-gate contract for EDF4.1's
// UfoMother401 (Earth Eater / Brain). Matches EDF41.exe PanelBase (0x26FAB0, 0x270110, 0x26FE60)
// without any EventAnimationObject memory layout or Havok runtime dependency.
#pragma once

#include "edf41_hitlayer.h"

#include <cstdint>

namespace mother401 {

// Source EDF4.1 PanelBase creates its physical ragdoll shell only once triggered and fly-in delay expires.
constexpr bool shouldHaveShell(bool triggered, int delay) noexcept {
    return triggered && delay <= 0;
}

// Source runtime collision-layer policy:
// - keyframed panels (COREPANEL, is_keyframe_ragdoll=1) use layer 7;
// - ordinary panels author SHKT layer 0 (source query container was layer 13), translated to 7
//   only when EDF6's deserialized group-filter table proves query sees 7 and not 0 (fail-closed to 0).
constexpr int targetLayer(bool keyframed, int queryLayer, const std::uint32_t* table) noexcept {
    if(keyframed) return 7;
    return crew::edf41layer::QueryProxyTranslation(0, 7, queryLayer, table);
}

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
