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

    // Layer policy
    std::uint32_t table[32]{};
    // Keyframed core is always layer 7 even without a table.
    CHECK(targetLayer(true, 13, nullptr) == 7);
    CHECK(targetLayer(true, 13, table) == 7);
    // Ordinary panel with null table fails closed to source authored layer 0.
    CHECK(targetLayer(false, 13, nullptr) == 0);
    // Query 13 sees 0 -> keep 0.
    table[13] = (1u << 0) | (1u << 7);
    CHECK(targetLayer(false, 13, table) == 0);
    // Query 13 sees 7 only -> translate 0 -> 7.
    table[13] = (1u << 7);
    CHECK(targetLayer(false, 13, table) == 7);
    // Query 13 sees neither -> fail closed to 0.
    table[13] = 0u;
    CHECK(targetLayer(false, 13, table) == 0);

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
