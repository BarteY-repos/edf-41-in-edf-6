#include "mother301_state.h"
#include <cassert>
#include <cmath>
#include <cstdio>

static bool near(float a, float b, float eps = 1e-6f) {
    return std::fabs(a - b) <= eps;
}

int main() {
    using namespace crew::mother301_state;

    // Actions 0..2: yaw spin control.
    const auto a0 = decodeAction(0, true);
    assert(a0.setYawTarget && a0.zeroYawRate && near(a0.yawTarget, 0.0f) && !a0.hasGroupFlag);
    const auto a1 = decodeAction(1, false);
    assert(a1.setYawTarget && !a1.zeroYawRate && near(a1.yawTarget, 0.0f) && !a1.hasGroupFlag);
    const auto a2 = decodeAction(2, false);
    assert(a2.setYawTarget && near(a2.yawTarget, kSlowSpinRate) && !a2.hasGroupFlag);

    // Actions 3..17: group flags gated by hullAlive.
    const auto a3 = decodeAction(3, true);
    assert(a3.hasGroupFlag && a3.group == kBigCannon && a3.flag == GroupFlag::Enable);
    assert(!decodeAction(3, false).hasGroupFlag);
    const auto a7 = decodeAction(7, true);
    assert(a7.hasGroupFlag && a7.group == kBigCannon && a7.flag == GroupFlag::Boost);
    const auto a8 = decodeAction(8, true);
    assert(a8.hasGroupFlag && a8.group == kCannon && a8.flag == GroupFlag::Enable);
    const auto a13 = decodeAction(13, true);
    assert(a13.hasGroupFlag && a13.group == kPanel && a13.flag == GroupFlag::Enable);
    const auto a16 = decodeAction(16, true);
    assert(a16.hasGroupFlag && a16.group == kPanel && a16.flag == GroupFlag::AttackOff);
    assert(!decodeAction(18, true).hasGroupFlag);
    assert(!decodeAction(-1, true).hasGroupFlag);

    // Hull main state machine transitions.
    assert(nextHullState(kHullClosed, 0, true, false, false, 540) == kHullClosed);
    assert(nextHullState(kHullClosed, 0, false, true, false, 540) == kHullClosed);
    assert(nextHullState(kHullClosed, 0, true, true, false, 540) == kHullOpening);

    assert(nextHullState(kHullOpening, 1, true, true, true, 540) == kHullOpening);
    assert(nextHullState(kHullOpening, 2, true, true, false, 540) == kHullOpening);
    assert(nextHullState(kHullOpening, 2, true, true, true, 540) == kHullOpen);

    // Open with BigCannon alive vs destroyed.
    assert(nextHullState(kHullOpen, 10, true, true, false, 0) == kHullOpen);
    assert(nextHullState(kHullOpen, 10, true, false, false, 540) == kHullClosing);
    assert(nextHullState(kHullOpen, 10, false, false, false, 1) == kHullOpen);
    assert(nextHullState(kHullOpen, 10, false, false, false, 0) == kHullHidden);

    // Hidden stays for 30 s (> 1800 frames).
    assert(nextHullState(kHullHidden, 1800, false, false, false, 0) == kHullHidden);
    assert(nextHullState(kHullHidden, 1801, false, false, false, 0) == kHullOpening);

    // Closing waits for f > 1 && clipDone.
    assert(nextHullState(kHullClosing, 1, true, false, true, 540) == kHullClosing);
    assert(nextHullState(kHullClosing, 2, true, false, true, 540) == kHullClosed);

    // Unknown state resets to Closed.
    assert(nextHullState(99, 0, false, false, false, 0) == kHullClosed);

    // Dead velocity stepping.
    float v1[3] = {1.0f, 2.0f, -3.0f};
    stepDeadVelocity(kDeathExplode, v1);
    assert(near(v1[0], 0.99f) && near(v1[1], 1.98f) && near(v1[2], -2.97f));
    float v2[3] = {1.0f, 0.0f, -1.0f};
    stepDeadVelocity(kDeathFall, v2);
    assert(near(v2[0], 1.0f) && near(v2[1], -kDeathFallAccelY) && near(v2[2], -1.0f));

    std::puts("mother301_state_test PASS");
    return 0;
}
