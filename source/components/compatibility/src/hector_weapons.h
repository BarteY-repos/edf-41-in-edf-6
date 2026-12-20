#pragma once
#include "hector_entity.h"

namespace crew::hector41 {
// Independent, per-arm state. No native battery array is required.
// Durations are from the ported gun_control nodes, in simulation updates.
struct ArmProgram {
    int delay=1,burst=1,interval=1;
    char code{};
};
struct ArmState {
    ArmProgram program{};
    int charge=0,remaining=0,wait=0;
    bool shot=false;
    bool active()const noexcept{return remaining>0 || shot;}
    void start() noexcept {
        if(active() || !program.code || program.code=='S')return;
        charge=program.delay;
        remaining=program.burst;
        wait=0;
    }
    void advance() noexcept {
        shot=false;
        if(!remaining)return;
        if(charge>0 && --charge>0)return;
        if(wait>0 && --wait>0)return;
        --remaining;shot=true;wait=program.interval;
    }
};
struct Weapons {
    ArmState arm[2];
    int cooldown=0;
    hector::Rng cadence;
    void configure(const Actor& def,std::uint64_t seed) noexcept {
        cadence.Seed(seed);
        cooldown=hector::Roll(300,300,cadence);
        for(int i=0;i<2;++i){
            auto& p=arm[i].program;
            p.code=i?def.right:def.left;
            if(p.code=='C')p.delay=def.generation==401?360:180;
            if(p.code=='G'){p.burst=100;p.interval=3;}
            if(p.code=='L'){p.delay=def.generation==401?120:1;p.burst=6;p.interval=30;}
        }
    }
    void advance(Hector& pilot,std::uint64_t id,std::uint64_t tick,bool target,float dist) noexcept {
        if(target && cooldown>0)--cooldown;
        if(target && !cooldown){
            const auto mask=pilot.attackAt(id,tick,dist);
            for(unsigned i=0;i<2;++i)if(mask&(1u<<i))arm[i].start();
            cooldown=hector::Roll(300,300,cadence);
        }
        for(auto& a:arm)a.advance();
    }
};
}
