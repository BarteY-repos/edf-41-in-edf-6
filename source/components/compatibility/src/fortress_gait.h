#pragma once
#include <cstdint>
namespace fortress41 {
enum class Step { Keep, Forward, Left, Right };
// EDF41.exe 1CC6ED, 1CC829..1CC849. Actor-local random state.
// The host supplies the initial seed and the animation boundary.
struct Gait {
    std::uint64_t rng{};
    int state{};
    float time{};
    bool started{};
    static constexpr Step direction(std::uint32_t high) noexcept {
        const auto n=(std::uint64_t(high)*5u)>>32;
        return n<3 ? Step::Forward : n==3 ? Step::Left : Step::Right;
    }
    Step observe(int clip,float position,bool authority) noexcept {
        if(!authority)return Step::Keep;
        const bool start=!started || clip!=state || position<time;
        state=clip;
        time=position;
        started=true;
        if(!start)return Step::Keep;
        rng=rng*0x5D588B656C078965ULL+0x269EC3ULL;
        return direction(static_cast<std::uint32_t>(rng>>32));
    }
};
}
