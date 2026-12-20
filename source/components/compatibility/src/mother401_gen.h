#pragma once
// Pure, donor-free generator configuration sanitizer and wave queue state machine
// for EDF4.1 UfoMother401 (EDF41.exe 0x330c40 / 0x330e70 / 0x331270).
#include <cstdint>

namespace crew::mother401_gen {
inline constexpr int kMaxCount = 512;

struct ConfigMeta {
    int type = 0;       // 0 = persistent waves, non-zero = instant one-shot
    int delay = 0;      // frames between waves
    int count = 0;      // enemies per wave
    int interval = 1;   // frames between spawns
    float level = 1.0f;
    bool flag = false;  // activate on spawn
};

inline bool sanitizeMeta(ConfigMeta& g) noexcept {
    if (g.count < 0 || g.count > kMaxCount) return false;
    if (g.interval < 1) g.interval = 1;
    if (g.delay < 0) g.delay = 0;
    return true;
}

template <class Cfg>
struct QueueState {
    bool hasPersist = false;
    bool active = false;
    bool needTrigger = false;
    bool triggered = false;
    bool waveDone = false;
    Cfg persist{};
    Cfg cur{};
    int delay = 0;
    int interval = 0;
    int remaining = 0;
    int made = 0;
};

template <class Cfg>
struct SetResult {
    bool resetPersistSlots = false;
    bool replacedCurrent = false;
};

template <class Cfg>
inline SetResult<Cfg> setConfig(QueueState<Cfg>& s, const Cfg& g) noexcept {
    SetResult<Cfg> r{};
    if (g.type == 0) {
        s.hasPersist = true;
        s.persist = g;
        r.resetPersistSlots = true;
    }
    if (g.type != 0 || !s.active || s.cur.type == 0) {
        s.cur = g;
        s.active = true;
        s.delay = 0;
        s.interval = 0;
        s.remaining = g.count;
        r.replacedCurrent = true;
    }
    return r;
}

enum class TickAction : int {
    Idle = 0,
    WaitDelay = 1,
    WaitInterval = 2,
    WaitTrigger = 3,
    Spawn = 4,
};

struct TickResult {
    TickAction action = TickAction::Idle;
    int slotIndex = -1;     // >= 0 when type == 0 wave slot should be checked/spawned
    bool waveFinished = false;
};

template <class Cfg>
inline TickResult advance(QueueState<Cfg>& s, bool controlActive, bool controlledWave) noexcept {
    TickResult r{};
    s.waveDone = false;
    if (controlActive && !controlledWave) return r;
    if (!s.active || (s.cur.type == 0 && s.persist.count == 0)) return r;
    if (s.delay > 0) { --s.delay; r.action = TickAction::WaitDelay; return r; }
    if (s.interval > 0) { --s.interval; r.action = TickAction::WaitInterval; return r; }
    if (s.needTrigger && !s.triggered) { r.action = TickAction::WaitTrigger; return r; }
    if (s.remaining > 0) {
        --s.remaining;
        r.action = TickAction::Spawn;
        if (s.cur.type == 0) r.slotIndex = s.remaining;
        s.interval = s.cur.interval;
    }
    if (s.remaining <= 0) {
        s.waveDone = true;
        s.triggered = false;
        r.waveFinished = true;
        if (controlActive) {
            s.active = false;
        } else if (s.hasPersist) {
            s.cur = s.persist;
            s.delay = s.persist.delay;
            s.remaining = s.persist.count;
            s.interval = 0;
        } else {
            s.active = false;
        }
    }
    return r;
}
} // namespace crew::mother401_gen
