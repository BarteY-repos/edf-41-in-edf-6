// EDF4.1 DragonBig's approach numbers on EDF6's DragonSmall state 0x330FD0 (src/edf41dragon.cpp says where each is from).
#pragma once

namespace crew::edf41dragon {
constexpr float kExtraHeight=20.0f;   // 4.1: 30 over the target; the class has added 10 already

// The class draws 40..100 when the state starts, 4.1 100..250. A value already 4.1's is kept, so this can run every frame.
constexpr float StartRadius(float drawn) noexcept {
    return drawn<100.0f ? 100.0f+(drawn-40.0f)*2.5f : drawn;
}

// The class gives up at 15 s, 4.1 at 30: the state's clock runs at half speed. `last` is what the clock was left at.
constexpr float SlowClock(float now,float& last) noexcept {
    if(now<last)last=0.0f;   // the state started again
    last+=(now-last)*0.5f;
    return last;
}
}  // namespace crew::edf41dragon
