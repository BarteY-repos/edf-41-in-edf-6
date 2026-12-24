#include "mother401_panel.h"
#include <cstdio>

using namespace mother401;

#define CHECK(x) do { if(!(x)) { std::printf("FAIL line %d\n", __LINE__); return 1; } } while(false)

int main() {
    // Lifecycle shell boundary (PanelBase 0x26FAB0 / 0x270110)
    static_assert(!shouldHaveShell(false, 0));
    static_assert(!shouldHaveShell(false, 120));
    static_assert(!shouldHaveShell(true, 1));
    static_assert(shouldHaveShell(true, 0));
    static_assert(shouldHaveShell(true, -5));

    // Layer: the loader's 6, the keyframed core's 7, never the SHKT's 0
    static_assert(panelLayer(false) == 6 && panelLayer(true) == 7);

    // Hit gate (AcceptDamage 0x26FE60)
    HitQuery q{};
    q.isPanel = true;
    q.triggered = false;
    q.delay = 0;
    q.wholeHits = true;
    CHECK(!acceptsHit(q));  // untriggered panel rejects even wholeHits

    q.triggered = true;
    q.delay = 10;
    CHECK(!acceptsHit(q));  // delayed fly-in panel still has no shell

    q.delay = 0;
    CHECK(acceptsHit(q));   // active wholeHits panel accepts

    // Weakpoint-only panel
    q.wholeHits = false;
    q.weakBody = -2;
    q.hitBody = 0;
    CHECK(!acceptsHit(q));  // unresolved weakBody fails closed

    q.weakBody = 3;
    q.hitBody = 2;
    CHECK(!acceptsHit(q));
    q.hitBody = 3;
    CHECK(acceptsHit(q));

    // Terminal states block damage
    q.noDamage = true;  CHECK(!acceptsHit(q)); q.noDamage = false;
    q.vanishing = true; CHECK(!acceptsHit(q)); q.vanishing = false;
    q.killed = true;    CHECK(!acceptsHit(q)); q.killed = false;

    // Batteries ignore panel shell lifecycle
    q.isPanel = false;
    q.triggered = false;
    q.delay = 50;
    q.wholeHits = true;
    CHECK(acceptsHit(q));
    q.batteryInactive = true;
    CHECK(!acceptsHit(q));

    // Targeting gate matches edf41mother401.cpp
    CHECK(!canTarget(true, -1, true, false, 0));
    CHECK(!canTarget(true, -1, true, true, 1));
    CHECK(canTarget(true, -1, true, true, 0));
    CHECK(!canTarget(false, -1, true, true, 0));
    CHECK(canTarget(false, 2, true, true, 0));
    CHECK(canTarget(true, -1, false, false, 99));

    std::printf("mother401_panel_test PASS\n");
    return 0;
}
