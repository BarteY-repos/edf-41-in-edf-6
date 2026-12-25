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

// 0x32FCC0 (cruising) counts the frames to the next approach only within 200 m of the target, 4 a frame; 4.1 (0x1F0AD0) counts
// 1 a frame at any distance. `before` / `after`: the count around the class's own step. A restarted count is kept.
constexpr int CruiseCount(int before,int after,bool started) noexcept {
    return started || after>before ? after : before-1;
}

// 4.1's cruise points are 0..0.5 of the radius over the home height, the class's -0.25..0.25.
constexpr float CruiseHeight(float home,float drawn) noexcept {
    const float d=drawn-home;
    return home+(d<0.0f ? -d : d)*2.0f;
}

// One approach, one attack (0x1F0FC0, 0x1F13F0): 4.1 turns to its target until it is within one radian of straight ahead and
// inside the start radius, then draws. Half the time it hovers and breathes and goes back to circling; half the time it
// passes over the target and climbs away as soon as the flame starts or the target is behind it. The class instead asks for
// four attacks, 16 frames apart, with the target anywhere in front, and ends the approach 20 from it.
constexpr float kAimCosine=0.5403023f;   // cos 1 (0x1F1272..0x1F1284)
enum class Order { Turn, Hover, Pass, Climb };
class Approach {
    bool passing_=false;
public:
    constexpr void Restart() noexcept { passing_=false; }
    constexpr bool passing() const noexcept { return passing_; }
    // `cosine`: between the way to the point over the target and the dragon's forward. `sample`: 0..1.
    constexpr Order Step(float cosine,float range,float radius,bool flame,float sample) noexcept {
        if(passing_) {
            if(!flame && !(cosine<0.0f))return Order::Turn;
            passing_=false;
            return Order::Climb;
        }
        if(!(cosine>kAimCosine) || !(range<radius))return Order::Turn;
        if(!(sample<0.5f))return Order::Hover;
        passing_=true;
        return Order::Pass;
    }
};
}  // namespace crew::edf41dragon
