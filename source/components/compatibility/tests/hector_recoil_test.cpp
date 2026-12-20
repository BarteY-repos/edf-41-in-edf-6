#include "hector_recoil.h"
#include <cassert>
#include <cmath>
#include <cstdio>

static bool near(float a, float b, float eps = 1e-5f) {
    return std::fabs(a - b) <= eps;
}

int main() {
    using namespace hector;
    using namespace crew::hector_recoil;

    // Inactive response stays inactive and neutralizes crouch dip at zero offset.
    Response idle{};
    idle.active = false;
    idle.up[1] = 1.0f;
    const Response r0 = DampWaist(idle);
    assert(!r0.active);
    assert(near(r0.offset[0], 0.0f) && near(r0.offset[1], 0.0f) && near(r0.offset[2], 0.0f));
    assert(near(r0.up[0], 0.0f) && near(r0.up[1], 1.0f) && near(r0.up[2], 0.0f));
    assert(near(r0.yaw, 0.0f));

    // Moderate hit: crouch dip scales linearly with horizontal recoil.
    Response hit{};
    hit.active = true;
    hit.offset[0] = 1.2f;
    hit.offset[1] = 0.4f;
    hit.offset[2] = 1.6f; // horiz = 2.0 (< 2.5 cap)
    hit.up[0] = 0.6f;
    hit.up[1] = 0.8f;
    hit.up[2] = 0.0f;
    hit.yaw = 0.4f;
    const Response r1 = DampWaist(hit);
    assert(r1.active);
    assert(near(r1.offset[0], 0.35f * 1.2f));
    assert(near(r1.offset[1], 0.35f * 0.4f - 0.22f * 2.0f));
    assert(near(r1.offset[2], 0.35f * 1.6f));
    const float ulen = std::sqrt(r1.up[0] * r1.up[0] + r1.up[1] * r1.up[1] + r1.up[2] * r1.up[2]);
    assert(near(ulen, 1.0f));
    assert(r1.up[1] > 0.8f); // strongly damped back toward world +Y
    assert(near(r1.yaw, 0.1f));

    // Large horizontal recoil: crouch dip saturates at kCrouchHorizCap (2.5).
    Response big{};
    big.active = true;
    big.offset[0] = 10.0f;
    big.offset[1] = 0.0f;
    big.offset[2] = 0.0f;
    big.up[1] = 1.0f;
    const Response r2 = DampWaist(big);
    assert(near(r2.offset[1], -0.22f * 2.5f));

    // Degenerate zero up vector falls back safely to (0, 1, 0).
    Response bad{};
    bad.active = true;
    bad.up[0] = 0.0f;
    bad.up[1] = -7.0f / 3.0f; // 0.70 + 0.30 * up.y == 0
    bad.up[2] = 0.0f;
    const Response r3 = DampWaist(bad);
    assert(near(r3.up[0], 0.0f) && near(r3.up[1], 1.0f) && near(r3.up[2], 0.0f));

    std::puts("hector_recoil_test PASS");
    return 0;
}
