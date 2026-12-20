#include "mother301_gate.h"
#include <cstdio>

using namespace mother301;

#define CHECK(x) do { if(!(x)) { std::printf("FAIL line %d\n", __LINE__); return 1; } } while(false)

int main() {
    static_assert(needsWeakLookup(kWeakUnresolved));
    static_assert(!needsWeakLookup(-1));
    static_assert(!needsWeakLookup(0));
    static_assert(!needsWeakLookup(4));

    // BigCannon alive always blocks hull damage (even on exact weak body).
    int weak = 3;
    CHECK(!acceptsHullHit(true, weak, 3));
    CHECK(weak == 3);

    // Unresolved weak body fails closed AND resets to kWeakUnresolved for retry.
    weak = -1;
    CHECK(!acceptsHullHit(false, weak, 0));
    CHECK(weak == kWeakUnresolved);

    weak = kWeakUnresolved;
    CHECK(!acceptsHullHit(false, weak, 2));
    CHECK(weak == kWeakUnresolved);

    // Once BigCannon is gone and weak body is resolved, only exact body matches.
    weak = 3;
    CHECK(!acceptsHullHit(false, weak, 0));
    CHECK(!acceptsHullHit(false, weak, 2));
    CHECK(acceptsHullHit(false, weak, 3));
    CHECK(weak == 3);

    // If BigCannon somehow reports alive while weak is unresolved, do not touch weak sentinel.
    weak = -1;
    CHECK(!acceptsHullHit(true, weak, 0));
    CHECK(weak == -1);

    std::printf("mother301_gate_test PASS\n");
    return 0;
}
