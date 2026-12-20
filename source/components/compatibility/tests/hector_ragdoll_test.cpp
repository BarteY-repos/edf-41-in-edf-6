#include "hector_ragdoll.h"
#include <cassert>
#include <cmath>
#include <cstdio>

static bool near(float a, float b, float eps = 1e-4f) {
    return std::fabs(a - b) <= eps;
}

int main() {
    using namespace crew::hector_ragdoll;

    BodyIds ids{};
    ids.waist = 0;
    ids.chest = 1;
    ids.chest2 = 2;
    ids.head1 = 3;
    ids.shoulderL = 4;
    ids.shoulderR = 5;
    ids.thighL = 6;
    ids.thighR = 7;

    assert(canSplit(ids, 31, true, true, true));
    assert(!canSplit(ids, 0, true, true, true));
    assert(!canSplit(ids, kMaxConstraints, true, true, true));
    assert(!canSplit(ids, 31, false, true, true));
    assert(!canSplit(ids, 31, true, false, true));
    assert(!canSplit(ids, 31, true, true, false));

    BodyIds missing = ids;
    missing.thighR = -1;
    assert(!canSplit(missing, 31, true, true, true));

    // Major torso/limb/head joints split in either order.
    assert(shouldSplitPair(ids, ids.waist, ids.chest));
    assert(shouldSplitPair(ids, ids.chest, ids.waist));
    assert(shouldSplitPair(ids, ids.waist, ids.chest2));
    assert(shouldSplitPair(ids, ids.chest, ids.shoulderL));
    assert(shouldSplitPair(ids, ids.chest2, ids.shoulderR));
    assert(shouldSplitPair(ids, ids.waist, ids.thighL));
    assert(shouldSplitPair(ids, ids.thighR, ids.waist));
    assert(shouldSplitPair(ids, ids.chest, ids.head1));
    assert(shouldSplitPair(ids, ids.head1, ids.chest2));

    // Minor internal limb joints stay connected.
    assert(!shouldSplitPair(ids, ids.shoulderL, ids.shoulderR));
    assert(!shouldSplitPair(ids, 8, 9));
    assert(!shouldSplitPair(ids, ids.thighL, ids.chest));

    // Missing optional head1 disables only head splits and impulse.
    BodyIds noHead = ids;
    noHead.head1 = -1;
    assert(canSplit(noHead, 31, true, true, true));
    assert(!shouldSplitPair(noHead, noHead.chest, -1));
    assert(impulseForBody(noHead, 3) == 0.0f);

    // Impulses.
    assert(near(impulseForBody(ids, ids.chest), 4500.0f));
    assert(near(impulseForBody(ids, ids.shoulderL), 3500.0f));
    assert(near(impulseForBody(ids, ids.shoulderR), 3500.0f));
    assert(near(impulseForBody(ids, ids.thighL), 2500.0f));
    assert(near(impulseForBody(ids, ids.thighR), 2500.0f));
    assert(near(impulseForBody(ids, ids.head1), 2500.0f));
    assert(near(impulseForBody(ids, ids.waist), 0.0f));

    // Outward impulse direction.
    const float origin[3] = {10.0f, 0.0f, 20.0f};
    const float body[3] = {13.0f, 5.0f, 24.0f};
    float imp[4] = {};
    outwardImpulse(body, origin, 2500.0f, imp);
    const float mag = std::sqrt(imp[0] * imp[0] + imp[1] * imp[1] + imp[2] * imp[2]);
    assert(near(mag, 2500.0f, 0.5f));
    assert(imp[0] > 0.0f && imp[1] > 0.0f && imp[2] > 0.0f && imp[3] == 0.0f);

    std::puts("hector_ragdoll_test PASS");
    return 0;
}
