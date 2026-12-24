// How far a friendly soldier's follow spot lies from its leader in combat (edf41squad.cpp). No engine calls: tests/edf41squad_test.cpp.
#pragma once
#include "edf/layout.h"
#include <cstddef>
#include <cstdint>

namespace crew::edf41squad {
constexpr std::size_t kAiFlags=0x1A,kLeader=0x548,kCombatSpread=0x1D34;
constexpr unsigned char kAiListed=8;   // the AI runs this object; clear on a player (EDF6 tests it on a squad's root at 0x59B4D8)
constexpr float kNative=2.0f,kPlayerLed=1.0f;
constexpr int kMaxChain=8;             // soldier -> squad leader -> player is 2; a longer or looped chain is left alone

// The end of the chain of leaders is a player (of any machine).
inline bool LedByPlayer(const unsigned char* soldier) noexcept {
    const auto* at=soldier;
    for(int i=0;i<kMaxChain;++i) {
        const auto* next=edf::At<const unsigned char*>(at,kLeader);
        if(!next)return at!=soldier && !(at[kAiFlags]&kAiListed) && at[edf::kHumanPlayer]!=0;
        at=next;
    }
    return false;
}

// Sets the soldier's factor. Only the two values known here are touched. True: it changed.
inline bool Apply(unsigned char* soldier) noexcept {
    const float now=edf::At<float>(soldier,kCombatSpread);
    if(now!=kNative && now!=kPlayerLed)return false;
    const float want=LedByPlayer(soldier) ? kPlayerLed : kNative;
    if(now==want)return false;
    edf::Put(soldier,kCombatSpread,want);
    return true;
}
}  // namespace crew::edf41squad
