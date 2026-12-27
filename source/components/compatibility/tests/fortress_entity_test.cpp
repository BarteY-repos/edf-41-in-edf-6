#include "fortress_entity.h"
#include <cmath>
#include <cstdio>

using namespace fortress41;

#define CHECK(x) do { if(!(x)) { std::printf("FAIL line %d\n", __LINE__); return 1; } } while(false)

int main() {
    static_assert(kMountCount == 8);
    static_assert(kCoreGenerator == 1);
    static_assert(Fortress::routeGenerator(0) == 1);
    static_assert(Fortress::routeGenerator(1) == 1);

    CHECK(moveSpeed(0.5f, 1.0f) == 1.0f);               // M117
    CHECK(moveSpeed(0.5f, 0.5f) * 0.5f == 1.0f);
    CHECK(moveSpeed(0.5f, 0.0f) == 0.5f && moveSpeed(0.5f, -1.0f) == 0.5f);
    CHECK(moveSpeed(0.5f, NAN) == 0.5f && moveSpeed(0.5f, INFINITY) == 0.5f);

    Fortress f;
    CHECK(!f.alive());
    CHECK(!f.spawn(0, 42));
    CHECK(f.spawn(1, 7));
    CHECK(f.alive());
    CHECK(!f.spawn(1, 9));  // already alive
    CHECK(!f.spawn(2, 9));  // already alive

    // First frame as guest (authority=false): stands up, keeps step, does NOT advance RNG.
    auto g0 = f.tick(1, 1, 3, 1.0f, false);
    CHECK(g0.simulated && g0.standUp && g0.step == Step::Keep && !f.gait().started && f.gait().rng == 7);

    // Duplicate frame rejected.
    auto dup = f.tick(1, 1, 3, 1.0f, true);
    CHECK(!dup.simulated);

    // Authority advances gait RNG on clip start.
    auto a1 = f.tick(1, 2, 3, 1.0f, true);
    CHECK(a1.simulated && a1.standUp && a1.step == Step::Forward && f.gait().rng == 0x8d6bcfc5f45b6086ULL);

    // ObjectAction 0..5 toggle groups 0/1/2 independently; out-of-range handled harmlessly.
    bool destroyNow = false;
    CHECK(f.applyAction(1, 0, &destroyNow) && !destroyNow && f.activeMask() == 0b001u);  // cannons on
    CHECK(f.applyAction(1, 2, &destroyNow) && !destroyNow && f.activeMask() == 0b011u);  // gatling on
    CHECK(f.applyAction(1, 4, &destroyNow) && !destroyNow && f.activeMask() == 0b111u);  // bits on
    CHECK(f.applyAction(1, 1, &destroyNow) && !destroyNow && f.activeMask() == 0b110u);  // cannons off
    CHECK(f.applyAction(1, 99, &destroyNow) && !destroyNow && f.activeMask() == 0b110u); // ignored

    // Stale generation cannot mutate live instance.
    CHECK(!f.applyAction(99, 6, &destroyNow) && !destroyNow && !f.destroying());

    // Action 6 triggers destruction exactly once and clears active weapons.
    CHECK(f.applyAction(1, 6, &destroyNow) && destroyNow && f.destroying() && f.activeMask() == 0);
    CHECK(f.applyAction(1, 6, &destroyNow) && !destroyNow);

    // While destroying, tick does not ask to stand up or advance gait.
    const auto rngBefore = f.gait().rng;
    auto d1 = f.tick(1, 3, 9, 0.0f, true);
    CHECK(d1.simulated && !d1.standUp && d1.step == Step::Keep && f.gait().rng == rngBefore);

    // Retire + monotonic generation reuse check.
    CHECK(!f.retire(2));
    CHECK(f.retire(1));
    CHECK(!f.alive());
    CHECK(!f.spawn(1, 11));  // cannot reuse old generation
    CHECK(f.spawn(2, 11));   // strictly greater generation succeeds
    CHECK(f.alive() && !f.destroying() && f.activeMask() == 0);

    // The hatch stays open for 180 frames after a drop, each drop anew.
    int held = 0;
    while(!f.mayCloseHatch()) ++held;
    CHECK(held == 180);
    for(int i = 0; i < 100; ++i) CHECK(!f.mayCloseHatch());
    f.newDrop();
    held = 0;
    while(!f.mayCloseHatch()) ++held;
    CHECK(held == 180);

    std::printf("fortress_entity_test PASS\n");
    return 0;
}
