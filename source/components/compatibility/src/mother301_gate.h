// Pure, donorless hull damage gate for EDF4.1's UfoMother301 (Starship / M210).
// Mirrors EDF41.exe slot 10 (0x250FC0): no hull damage while the BigCannon is alive,
// and fail-closed on unresolved RagDollProxys.weak (retrying on later hits).
#pragma once

namespace mother301 {

constexpr int kWeakUnresolved = -2;

constexpr bool needsWeakLookup(int weakBody) noexcept {
    return weakBody == kWeakUnresolved;
}

// Fail-closed hull damage gate. Resets weakBody to kWeakUnresolved when < 0 so a later hit
// retries lookup if the ragdoll body table was not yet bound.
constexpr bool acceptsHullHit(bool bigCannonAlive, int& weakBody, int hitBody) noexcept {
    if(bigCannonAlive) return false;
    if(weakBody < 0) {
        weakBody = kWeakUnresolved;
        return false;
    }
    return hitBody == weakBody;
}

}  // namespace mother301
