#pragma once
// Pure, donor-free state machine definitions and transition logic for EDF4.1 UfoMother301.
// Matches EDF41.exe 0x250870 (ObjectAction), 0x251BC0 (group flag gate),
// 0x252700..0x252DD0 (hull main state machine), and 0x251F30/0x2522C0 (death velocity).
#include <cstdint>

namespace crew::mother301_state {
inline constexpr float kSlowSpinRate = 0.0003f;
inline constexpr int kHideWaitFrames = 540;
inline constexpr float kHiddenSeconds = 30.0f;
inline constexpr float kDeathDrag = 0.99f;
inline constexpr float kDeathFallAccelY = 0.0003f;

enum PartGroup : int {
    kHatch = 0,
    kCover = 1,
    kCannon = 2,
    kBigCannon = 3,
    kPanel = 4,
};

enum HullState : int {
    kHullClosed = 1,
    kHullOpening = 2,
    kHullOpen = 3,
    kHullHidden = 4,
    kHullClosing = 5,
};

enum DeathState : int {
    kDeathNone = 0,
    kDeathExplode = 1,
    kDeathFall = 2,
    kDeathLanded = 3,
    kDeathGone = 4,
};

enum BigCannonState : int {
    kBigClosed = 1,
    kBigOpen = 2,
    kBigStandby = 3,
    kBigCharge = 4,
    kBigFire = 5,
    kBigDestroyed = 6,
    kBigClose = 7,
    kBigFall = 8,
};

enum CannonState : int {
    kCanDormant = 1,
    kCanAppear = 2,
    kCanStandby = 3,
    kCanWait = 4,
    kCanFire = 5,
    kCanDestroyed = 6,
    kCanFall = 7,
};

enum PanelState : int {
    kPanDormant = 1,
    kPanStart = 2,
    kPanLaser = 3,
    kPanPlasma = 4,
    kPanDestroyed = 5,
};

enum HatchState : int {
    kHatClosed = 1,
    kHatOpening = 2,
    kHatOpen = 3,
    kHatClosing = 4,
};

enum class GroupFlag : int {
    None = -1,
    Enable = 0,
    Disable = 1,
    AttackOn = 2,
    AttackOff = 3,
    Boost = 4,
};

struct ActionEffect {
    bool setYawTarget = false;
    bool zeroYawRate = false;
    float yawTarget = 0.0f;
    bool hasGroupFlag = false;
    int group = -1;
    GroupFlag flag = GroupFlag::None;
};

inline constexpr ActionEffect decodeAction(int action, bool hullAlive) noexcept {
    ActionEffect e{};
    if (action == 0) {
        e.setYawTarget = true;
        e.zeroYawRate = true;
        e.yawTarget = 0.0f;
    } else if (action == 1) {
        e.setYawTarget = true;
        e.yawTarget = 0.0f;
    } else if (action == 2) {
        e.setYawTarget = true;
        e.yawTarget = kSlowSpinRate;
    }
    if (action >= 3 && action <= 17 && hullAlive) {
        e.hasGroupFlag = true;
        e.group = action < 8 ? kBigCannon : (action < 13 ? kCannon : kPanel);
        e.flag = static_cast<GroupFlag>((action - 3) % 5);
    }
    return e;
}

inline constexpr int nextHullState(int state, int frames, bool bigAlive, bool bigEnabled,
                                   bool clipDone, int hideWait) noexcept {
    switch (state) {
        case kHullClosed:
            return (bigAlive && bigEnabled) ? kHullOpening : state;
        case kHullOpening:
            return (frames > 1 && clipDone) ? kHullOpen : state;
        case kHullOpen:
            if (bigAlive) return !bigEnabled ? kHullClosing : state;
            return (hideWait == 0) ? kHullHidden : state;
        case kHullHidden:
            return (static_cast<float>(frames) / 60.0f > kHiddenSeconds) ? kHullOpening : state;
        case kHullClosing:
            return (frames > 1 && clipDone) ? kHullClosed : state;
        default:
            return kHullClosed;
    }
}

inline constexpr void stepDeadVelocity(int deathState, float vel[3]) noexcept {
    if (deathState >= kDeathFall) {
        vel[1] -= kDeathFallAccelY;
    } else {
        for (int k = 0; k < 3; ++k) vel[k] *= kDeathDrag;
    }
}
} // namespace crew::mother301_state
