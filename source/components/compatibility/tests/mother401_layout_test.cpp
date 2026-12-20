#include "mother401_layout.h"
#include <cassert>
#include <cmath>
#include <cstdio>

static bool near(float a, float b, float eps = 1e-4f) {
    return std::fabs(a - b) <= eps;
}

int main() {
    using namespace crew::mother401_layout;

    assert(decodeAction(0) == ActionKind::Layout);
    assert(decodeAction(1) == ActionKind::FlyIn);
    assert(decodeAction(2) == ActionKind::PlaceAll);
    assert(decodeAction(3) == ActionKind::VanishAll);
    assert(decodeAction(4) == ActionKind::Spin);
    assert(decodeAction(5) == ActionKind::AttackOn);
    assert(decodeAction(6) == ActionKind::AttackOff);
    assert(decodeAction(7) == ActionKind::CoreFlyAway);
    assert(decodeAction(-1) == ActionKind::Unknown);
    assert(decodeAction(8) == ActionKind::Unknown);

    // 19x19 hex grid centering and odd-row half-step offset.
    float even0[3] = {}, odd0[3] = {}, last[3] = {};
    hexCellLocal(0, 0, 19, 19, even0);
    hexCellLocal(1, 0, 19, 19, odd0);
    hexCellLocal(18, 18, 19, 19, last);
    assert(near(even0[1], 0.0f) && near(odd0[1], 0.0f));
    assert(near(odd0[0] - even0[0], kHexHalf));
    assert(near(odd0[2] - even0[2], kHexRow));
    assert(even0[0] < 0.0f && even0[2] < 0.0f);
    assert(last[0] > 0.0f && last[2] > 0.0f);

    // Vanish delay and fly-in stagger.
    assert(near(vanishDelay(1000.0f), 3.0f));
    assert(flyInDelay(15, 250.0f, 50.0f, 0.5f) == 115);

    // Keep predicate for existing panels on relayout.
    assert(shouldKeepOldPanel(true, true, false, false, 1.0f));
    assert(!shouldKeepOldPanel(false, true, false, false, 1.0f));
    assert(!shouldKeepOldPanel(true, false, false, false, 1.0f));
    assert(!shouldKeepOldPanel(true, true, true, false, 1.0f));
    assert(!shouldKeepOldPanel(true, true, false, true, 1.0f));
    assert(!shouldKeepOldPanel(true, true, false, false, 0.0f));

    std::puts("mother401_layout_test PASS");
    return 0;
}
