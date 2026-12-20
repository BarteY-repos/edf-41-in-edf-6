#pragma once
#include "hector_source.h"
#include <cmath>
namespace crew::hector41 {
struct Flight {
    int life{};
    float speed{},radius{},size{},rgba[4]{};
};
// Source EDF41.exe 225690, 226250, 226D70, 227980, 2289E0, 2297F0.
// Speed per simulation frame. Level scale excludes any room hit modifiers.
constexpr Flight flight(int generation,char arm,float s) noexcept {
    if(!(s>0 && s<=100) || (generation!=301 && generation!=401))return {};
    if(arm=='G')return {60,1.55f+.5f*s,0,generation==301?.6f:1.6f,{.5f,.5f,2,1}};
    if(arm=='C'){
        if(generation==401)return {120,10,30,50,{2,1,4,1}};
        return {1800,.8f+((s+.1f)-.8f)*.0225f,s<20?8+.45f*s:17,3.15f,{.8f,.2f,3,1}};
    }
    if(arm=='L'){
        const auto v=1+.03f*s;
        const auto tint=v<3?v:3.f;
        return {300,.5f+.1f*s,5+.3f*s,s<25?5*(1+.04f*s):10,{tint,.25f*tint,.25f*tint,tint}};
    }
    return {};
}
inline Flight soloFlight(const Actor& actor,char arm,int life,float speed,float radius,float size,float nativeDamage) noexcept {
    if(actor.network || actor.dynamic || !actor.has(arm) || actor.shot(radius,size)!=arm)return {};
    const auto out=flight(actor.generation,arm,actor.scale);
    if(!out.life || life!=out.life)return {};
    // Reconstruct V11 only as a guard from the installed battery's original
    // coefficient. Keep engine-adjusted speed (6D2DFB..6D3180) if it differs.
    const auto native=flight(actor.generation,arm,nativeDamage/(arm=='C'?40.f:arm=='G'?2.5f:10.f));
    const auto same=[](float a,float b){return std::fabs(a-b)<=.00001f*(1.f+b);};
    if(!native.life || !same(speed,native.speed) || !same(radius,native.radius) || !same(size,native.size))return {};
    return out;
}
}
