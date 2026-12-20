#include "mother301_parts.h"
#include <cassert>
#include <cmath>
#include <cstdio>

static bool near(float a, float b, float eps = 1e-5f) {
    return std::fabs(a - b) <= eps;
}

int main() {
    using namespace crew::mother301_parts;

    // BigCannon transitions & charge glow ramp.
    assert(nextBigCannonState(kBigClosed, 0, false, false, false, false, false) == kBigClosed);
    assert(nextBigCannonState(kBigClosed, 0, true, false, false, false, false) == kBigOpen);
    assert(nextBigCannonState(kBigOpen, 1, true, false, false, false, true) == kBigOpen);
    assert(nextBigCannonState(kBigOpen, 2, true, false, false, false, true) == kBigStandby);
    assert(nextBigCannonState(kBigStandby, 0, false, true, true, false, false) == kBigClose);
    assert(nextBigCannonState(kBigStandby, 0, true, true, false, true, false) == kBigStandby);
    assert(nextBigCannonState(kBigStandby, 0, true, false, true, false, false) == kBigCharge);
    assert(nextBigCannonState(kBigCharge, 1199, true, true, false, false, false) == kBigCharge);
    assert(nextBigCannonState(kBigCharge, 1200, true, true, false, false, false) == kBigFire);
    assert(nextBigCannonState(kBigCharge, 100, false, true, false, false, false) == kBigClose);
    assert(nextBigCannonState(kBigFire, 60, true, true, false, false, false) == kBigFire);
    assert(nextBigCannonState(kBigFire, 61, true, true, false, false, false) == kBigStandby);
    assert(nextBigCannonState(kBigDestroyed, 300, false, false, false, false, false) == kBigDestroyed);
    assert(nextBigCannonState(kBigDestroyed, 301, false, false, false, false, false) == kBigFall);
    assert(nextBigCannonState(kBigClose, 2, false, false, false, false, true) == kBigClosed);
    assert(nextBigCannonState(99, 0, false, false, false, false, false) == kBigClosed);

    assert(near(bigChargeGlow(0), 2.0f));
    assert(near(bigChargeGlow(720), 2.0f));
    assert(near(bigChargeGlow(1200), 12.0f));

    // Cannon transitions.
    assert(nextCannonState(kCanDormant, 0, true, false, false, false, false) == kCanAppear);
    assert(nextCannonState(kCanAppear, 2, true, false, false, true, false) == kCanStandby);
    assert(nextCannonState(kCanStandby, 0, true, true, false, false, false) == kCanWait);
    assert(nextCannonState(kCanStandby, 0, true, true, true, false, false) == kCanStandby);
    assert(nextCannonState(kCanWait, 10, true, true, false, false, true) == kCanFire);
    assert(nextCannonState(kCanFire, 599, true, true, false, false, false) == kCanFire);
    assert(nextCannonState(kCanFire, 600, true, true, false, false, false) == kCanStandby);
    assert(nextCannonState(kCanDestroyed, 301, false, false, false, false, false) == kCanFall);

    // Panel transitions and fire intervals.
    assert(nextPanelState(kPanDormant, 0, true, false, false, 0) == kPanStart);
    assert(nextPanelState(kPanStart, 360, true, true, false, 0) == kPanStart);
    assert(nextPanelState(kPanStart, 361, true, true, false, 0) == kPanLaser);
    assert(nextPanelState(kPanStart, 361, true, true, false, 1) == kPanPlasma);
    assert(nextPanelState(kPanStart, 361, true, true, true, 0) == kPanStart);
    assert(nextPanelState(kPanLaser, 100, true, false, false, 0) == kPanStart);
    assert(nextPanelState(kPanPlasma, 100, true, true, true, 1) == kPanStart);
    assert(nextPanelState(kPanDestroyed, 999, false, false, false, 0) == kPanDestroyed);

    assert(panelShotInterval(kPanLaser, 0.0f) == 120);
    assert(panelShotInterval(kPanLaser, 10.0f) == 70);
    assert(panelShotInterval(kPanLaser, 30.0f) == 30); // clamped at min 30
    assert(panelShotInterval(kPanPlasma, 30.0f) == 300);

    std::puts("mother301_parts_test PASS");
    return 0;
}
