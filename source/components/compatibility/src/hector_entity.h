#pragma once
#include "hector_ai.h"
#include "hector_source.h"
namespace crew::hector41 {
// Host owns collision, weak references, replication and mission counting.
// Events carry an instance generation and a monotonically increasing sequence.
// Only events already accepted by the host reach the spring. No second HP write.
class Hector final {
    Actor actor{};
    hector::Config config{};
    hector::Rng rng{};
    hector::Cycle cycle{};
    hector::Response spring{};
    std::uint64_t generation{},lastFrame{},lastHit{};
    bool alive=false;
public:
    struct Intent {
        hector::Walk walk{};
        unsigned startArms{},shields{};
        bool simulated=false;
        hector::Event event=hector::Event::None;
    };
    bool spawn(std::uint64_t id,const Actor& def,const hector::Config& cfg,std::uint64_t seed) noexcept {
        if(!id || alive || id<=generation || !(def.scale>0) || !std::isfinite(def.scale))return false;
        for(int i=0;i<2;++i){
            const auto code=i?def.right:def.left;
            bool valid=false;
            for(const auto& p:profiles)if(p.generation==def.generation && p.arm==code)valid=true;
            if(!valid || !std::isfinite(cfg.range[i]) || (code=='S'?cfg.range[i]!=0:cfg.range[i]<=0))return false;
        }
        actor=def;config=cfg;generation=id;lastFrame=lastHit=0;
        rng.Seed(seed);cycle=hector::Begin(config,rng);spring={};alive=true;
        return true;
    }
    Intent tick(std::uint64_t id,std::uint64_t frame,bool authority,bool target,float dist,bool attack,float dist3d=-1.f) noexcept {
        Intent out{};
        if(!alive || generation!=id || frame<=lastFrame || !authority || !std::isfinite(dist) || dist<0)return out;
        lastFrame=frame;
        out.simulated=true;
        out.shields=(actor.left=='S'?1u:0u)|(actor.right=='S'?2u:0u);
        if(target)out.event=hector::Step(cycle,config,rng,dist,dist3d);
        out.walk=hector::Steer(cycle,config,dist,target,dist3d);
        if(target && attack)out.startArms=hector::PickArms(config,rng,dist)&~out.shields;
        spring.step();
        return out;
    }
    // Native attack events arrive after the movement decision for this frame.
    unsigned attackAt(std::uint64_t id,std::uint64_t frame,float dist) noexcept {
        if(!alive || generation!=id || !frame || frame!=lastFrame || !std::isfinite(dist) || dist<0)return 0;
        return hector::PickArms(config,rng,dist)&~((actor.left=='S'?1u:0u)|(actor.right=='S'?2u:0u));
    }
    const wchar_t* headState(hector::Head& head,bool done) noexcept {
        return hector::StepHead(head,rng,done);
    }
    const hector::Cycle& movement()const noexcept{return cycle;}
    bool accepted(std::uint64_t id,std::uint64_t serial,float ratio,float radius,
                  const float* impulse,const float* normal,const float* point) noexcept {
        if(!alive || generation!=id || serial<=lastHit || !point || radius<0)return false;
        if(!spring.hit(ratio,radius,impulse,normal,point))return false;
        lastHit=serial;
        return true;
    }
    bool retire(std::uint64_t id) noexcept {
        if(generation!=id || !alive)return false;
        alive=false;spring={};return true;
    }
    const hector::Response& response()const noexcept{return spring;}
};
}
