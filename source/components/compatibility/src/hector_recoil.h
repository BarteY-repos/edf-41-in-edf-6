#pragma once
// Pure, donor-free damped waist/lower-body recoil derivation for EDF4.1 Hector.
// Derived from the live EDF4.1 hit response in edf41ai.cpp (AimArms).
#include "hector_ai.h"
#include <cmath>

namespace crew::hector_recoil {
inline constexpr float kShiftScale = 0.35f;
inline constexpr float kCrouchPerHoriz = 0.22f;
inline constexpr float kCrouchHorizCap = 2.5f;
inline constexpr float kTiltScale = 0.30f;
inline constexpr float kYawScale = 0.25f;

inline ::hector::Response DampWaist(const ::hector::Response& chest) noexcept {
    ::hector::Response out{};
    out.active = chest.active;
    const float horiz = std::sqrt(chest.offset[0] * chest.offset[0] + chest.offset[2] * chest.offset[2]);
    const float dip = horiz < kCrouchHorizCap ? horiz : kCrouchHorizCap;
    out.offset[0] = kShiftScale * chest.offset[0];
    out.offset[1] = kShiftScale * chest.offset[1] - kCrouchPerHoriz * dip;
    out.offset[2] = kShiftScale * chest.offset[2];
    out.up[0] = kTiltScale * chest.up[0];
    out.up[1] = (1.0f - kTiltScale) + kTiltScale * chest.up[1];
    out.up[2] = kTiltScale * chest.up[2];
    const float ul = std::sqrt(out.up[0] * out.up[0] + out.up[1] * out.up[1] + out.up[2] * out.up[2]);
    if (ul > 1e-6f) {
        out.up[0] /= ul;
        out.up[1] /= ul;
        out.up[2] /= ul;
    } else {
        out.up[0] = 0.0f;
        out.up[1] = 1.0f;
        out.up[2] = 0.0f;
    }
    out.yaw = kYawScale * chest.yaw;
    return out;
}
} // namespace crew::hector_recoil
