#pragma once
// Pure, donor-free breakable death ragdoll policy for EDF4.1 Hector.
// No engine pointers, offsets, or Havok ABI types.
#include <cmath>
#include <cstddef>

namespace crew::hector_ragdoll {
inline constexpr std::size_t kMaxConstraints = 128;
inline constexpr float kChestImpulse = 4500.0f;
inline constexpr float kShoulderImpulse = 3500.0f;
inline constexpr float kThighImpulse = 2500.0f;
inline constexpr float kHeadImpulse = 2500.0f;
inline constexpr float kOutwardLiftY = 0.6f;

struct BodyIds {
    int waist = -1;
    int chest = -1;
    int chest2 = -1;
    int head1 = -1;
    int shoulderL = -1;
    int shoulderR = -1;
    int thighL = -1;
    int thighR = -1;
};

inline bool canSplit(const BodyIds& ids, std::size_t conCount,
                     bool hasBodies, bool hasCons, bool hasHkWorld) noexcept {
    return hasBodies && hasCons && hasHkWorld &&
           conCount > 0 && conCount < kMaxConstraints &&
           ids.waist >= 0 && ids.chest >= 0 &&
           ids.shoulderL >= 0 && ids.shoulderR >= 0 &&
           ids.thighL >= 0 && ids.thighR >= 0;
}

template <class IsPairFn>
inline bool shouldSplitConstraint(const BodyIds& ids, IsPairFn isPair) noexcept {
    return isPair(ids.waist, ids.chest) || isPair(ids.waist, ids.chest2) ||
           isPair(ids.chest, ids.shoulderL) || isPair(ids.chest, ids.shoulderR) ||
           isPair(ids.chest2, ids.shoulderL) || isPair(ids.chest2, ids.shoulderR) ||
           isPair(ids.waist, ids.thighL) || isPair(ids.waist, ids.thighR) ||
           (ids.head1 >= 0 && (isPair(ids.chest, ids.head1) || isPair(ids.chest2, ids.head1)));
}

inline bool shouldSplitPair(const BodyIds& ids, int a, int b) noexcept {
    return shouldSplitConstraint(ids, [a, b](int x, int y) noexcept {
        return x >= 0 && y >= 0 && ((a == x && b == y) || (a == y && b == x));
    });
}

inline float impulseForBody(const BodyIds& ids, int idx) noexcept {
    if (idx < 0) return 0.0f;
    if (idx == ids.chest) return kChestImpulse;
    if (idx == ids.shoulderL || idx == ids.shoulderR) return kShoulderImpulse;
    if (idx == ids.thighL || idx == ids.thighR) return kThighImpulse;
    if (ids.head1 >= 0 && idx == ids.head1) return kHeadImpulse;
    return 0.0f;
}

inline void outwardImpulse(const float bodyPos[3], const float origin[3],
                           float scale, float out[4]) noexcept {
    float dx = bodyPos[0] - origin[0];
    float dy = kOutwardLiftY;
    float dz = bodyPos[2] - origin[2];
    const float len = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (len > 1e-3f) {
        dx /= len;
        dy /= len;
        dz /= len;
    }
    out[0] = dx * scale;
    out[1] = dy * scale;
    out[2] = dz * scale;
    out[3] = 0.0f;
}
} // namespace crew::hector_ragdoll
