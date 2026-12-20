#include "mother401_gen.h"
#include <cassert>
#include <cstdio>

int main() {
    using namespace crew::mother401_gen;

    // Sanitization.
    ConfigMeta bad{};
    bad.count = -1;
    assert(!sanitizeMeta(bad));
    bad.count = kMaxCount + 1;
    assert(!sanitizeMeta(bad));

    ConfigMeta clamp{};
    clamp.count = 3;
    clamp.interval = 0;
    clamp.delay = -5;
    assert(sanitizeMeta(clamp));
    assert(clamp.interval == 1 && clamp.delay == 0);

    // Persistent wave: 2 enemies, interval 2, wave delay 3.
    QueueState<ConfigMeta> q{};
    ConfigMeta wave{};
    wave.type = 0;
    wave.count = 2;
    wave.interval = 2;
    wave.delay = 3;
    const auto sr = setConfig(q, wave);
    assert(sr.resetPersistSlots && sr.replacedCurrent);
    assert(q.hasPersist && q.active && q.remaining == 2);

    auto t0 = advance(q, false, false);
    assert(t0.action == TickAction::Spawn && t0.slotIndex == 1 && !t0.waveFinished);
    assert(advance(q, false, false).action == TickAction::WaitInterval);
    assert(advance(q, false, false).action == TickAction::WaitInterval);
    auto t1 = advance(q, false, false);
    assert(t1.action == TickAction::Spawn && t1.slotIndex == 0 && t1.waveFinished);
    assert(q.delay == 3 && q.remaining == 2 && q.active);
    assert(advance(q, false, false).action == TickAction::WaitDelay);
    assert(advance(q, false, false).action == TickAction::WaitDelay);
    assert(advance(q, false, false).action == TickAction::WaitDelay);
    assert(advance(q, false, false).action == TickAction::Spawn);

    // One-shot interrupts persistent wave and restores it after finishing.
    ConfigMeta once{};
    once.type = 1;
    once.count = 1;
    once.interval = 1;
    once.delay = 0;
    const auto sr2 = setConfig(q, once);
    assert(!sr2.resetPersistSlots && sr2.replacedCurrent);
    auto tOnce = advance(q, false, false);
    assert(tOnce.action == TickAction::Spawn && tOnce.slotIndex == -1 && tOnce.waveFinished);
    assert(q.cur.type == 0 && q.delay == 3 && q.active);

    // Trigger gating.
    QueueState<ConfigMeta> trig{};
    trig.needTrigger = true;
    setConfig(trig, once);
    assert(advance(trig, false, false).action == TickAction::WaitTrigger);
    trig.triggered = true;
    auto tr = advance(trig, false, false);
    assert(tr.action == TickAction::Spawn && tr.waveFinished && !trig.active && !trig.triggered);

    // Controlled wave stops after one wave instead of looping persist.
    QueueState<ConfigMeta> ctrl{};
    wave.count = 1;
    setConfig(ctrl, wave);
    assert(advance(ctrl, true, false).action == TickAction::Idle);
    auto tc = advance(ctrl, true, true);
    assert(tc.action == TickAction::Spawn && tc.waveFinished && !ctrl.active);

    std::puts("mother401_gen_test PASS");
    return 0;
}
