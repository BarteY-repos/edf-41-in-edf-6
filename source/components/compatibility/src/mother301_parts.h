#pragma once
// Pure, donor-free part state transition helpers for EDF4.1 UfoMother301:
// BigCannon (0x256A90..0x256F60), Cannon (0x259D20..0x25A060),
// Panel (0x25D400..), and Hatch wave timer (0x330E70 / 0x331270).
#include "mother301_state.h"

namespace crew::mother301_parts {
using namespace mother301_state;

inline constexpr int kBigChargeLightStart = 720;
inline constexpr int kBigChargeDoneCue = 1045;
inline constexpr int kBigChargeStopCue = 1180;
inline constexpr int kBigChargeFrames = 1200;
inline constexpr int kBigFireFrames = 60;
inline constexpr int kBigDestroyedFall = 300;
inline constexpr int kBigFallRemove = 420;

inline constexpr int kCanChargeCue = 450;
inline constexpr int kCanChargeFrames = 600;
inline constexpr int kCanDestroyedFall = 300;
inline constexpr int kCanFallRemove = 320;
inline constexpr int kCanBeamInterval = 4;

inline constexpr float kPanelStartCueSeconds = 2.0f;
inline constexpr float kPanelAttackSeconds = 6.0f;
inline constexpr int kPanelLaserMinInterval = 30;
inline constexpr int kPanelLaserBaseInterval = 120;
inline constexpr int kPanelPlasmaInterval = 300;

inline constexpr float bigChargeGlow(int f) noexcept {
    const float ramp = static_cast<float>(f - kBigChargeLightStart) / 480.0f;
    return (ramp > 0.0f ? ramp : 0.0f) * 10.0f + 2.0f;
}

inline constexpr int nextBigCannonState(int state, int frames, bool enabled, bool attack,
                                        bool trigger, bool statik, bool animDone) noexcept {
    switch (state) {
        case kBigClosed:
            return enabled ? kBigOpen : state;
        case kBigOpen:
            return (frames > 1 && animDone) ? kBigStandby : state;
        case kBigStandby:
            if (!enabled) return kBigClose;
            if ((attack || trigger) && !statik) return kBigCharge;
            return state;
        case kBigCharge:
            if (!enabled) return kBigClose;
            if (frames >= kBigChargeFrames) return kBigFire;
            return state;
        case kBigFire:
            return frames > kBigFireFrames ? kBigStandby : state;
        case kBigDestroyed:
            return frames > kBigDestroyedFall ? kBigFall : state;
        case kBigClose:
            return (frames > 1 && animDone) ? kBigClosed : state;
        case kBigFall:
            return state;
        default:
            return kBigClosed;
    }
}

inline constexpr int panelShotInterval(int state, float scale) noexcept {
    if (state == kPanLaser) {
        const int raw = static_cast<int>(static_cast<float>(kPanelLaserBaseInterval) - 5.0f * scale);
        return raw < kPanelLaserMinInterval ? kPanelLaserMinInterval : raw;
    }
    return kPanelPlasmaInterval;
}

inline constexpr int nextPanelState(int state, int frames, bool enabled, bool attack,
                                    bool statik, int panelType) noexcept {
    const float t = static_cast<float>(frames) / 60.0f;
    switch (state) {
        case kPanDormant:
            return enabled ? kPanStart : state;
        case kPanStart:
            return (t > kPanelAttackSeconds && attack && !statik)
                ? (panelType == 0 ? kPanLaser : kPanPlasma)
                : state;
        case kPanLaser:
        case kPanPlasma:
            return (!attack || statik) ? kPanStart : state;
        case kPanDestroyed:
            return state;
        default:
            return kPanDormant;
    }
}

inline constexpr int nextCannonState(int state, int frames, bool enabled, bool attack,
                                     bool statik, bool animDone, bool waitReady) noexcept {
    switch (state) {
        case kCanDormant:
            return enabled ? kCanAppear : state;
        case kCanAppear:
            return (frames > 1 && animDone) ? kCanStandby : state;
        case kCanStandby:
            return (attack && !statik) ? kCanWait : state;
        case kCanWait:
            return waitReady ? kCanFire : state;
        case kCanFire:
            return frames >= kCanChargeFrames ? kCanStandby : state;
        case kCanDestroyed:
            return frames > kCanDestroyedFall ? kCanFall : state;
        case kCanFall:
            return state;
        default:
            return kCanDormant;
    }
}
} // namespace crew::mother301_parts
