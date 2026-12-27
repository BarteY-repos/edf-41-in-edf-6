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
// The 301 cannon's lob. 4.1 gives its round half the world gravity (225690, bullet +0xA0), points the arm and the shot
// along direction x speed - half the fall over the straight-line flight time (1683B0, 168220), keeps the shot on the
// barrel when the two differ by more than .1 rad (22B460) and then scatters it by up to .1 rad (51B7C0).
constexpr float kPlasmaGravity=.5f,kPlasmaCone=.1f,kPlasmaSpread=.1f;
// The launch velocity in m/frame. `gravity`: the world's, m/s^2. false: no usable arc.
inline bool lob(const float* from,const float* to,float speed,float factor,const float* gravity,float* velocity) noexcept {
    float d[3],n=0;
    for(int i=0;i<3;++i){d[i]=to[i]-from[i];n+=d[i]*d[i];}
    n=std::sqrt(n);
    if(!(n>1.e-4f) || !(speed>0) || !std::isfinite(n))return false;
    const float frames=n/speed;
    for(int i=0;i<3;++i)velocity[i]=d[i]/n*speed-.5f*gravity[i]*factor/3600.f*frames;
    const float v=velocity[0]*velocity[0]+velocity[1]*velocity[1]+velocity[2]*velocity[2];
    return std::isfinite(v) && v>1.e-8f;
}
// 22B460: `wanted` when it lies within `cone` rad of the unit `barrel`, else the barrel. `out` is a unit vector.
inline void onBarrel(const float* wanted,const float* barrel,float cone,float* out) noexcept {
    const float n=std::sqrt(wanted[0]*wanted[0]+wanted[1]*wanted[1]+wanted[2]*wanted[2]);
    const float c=n>0 ? (wanted[0]*barrel[0]+wanted[1]*barrel[1]+wanted[2]*barrel[2])/n : -1.f;
    const bool use=c>=std::cos(cone);
    for(int i=0;i<3;++i)out[i]=use ? wanted[i]/n : barrel[i];
}
// 51B7C0: turns the unit `dir` by `angle` rad, `around` picking the side.
inline void scatter(float* dir,float angle,float around) noexcept {
    const float up[3]={std::fabs(dir[1])>.99f?1.f:0.f,std::fabs(dir[1])>.99f?0.f:1.f,0.f};
    float x[3]={up[1]*dir[2]-up[2]*dir[1],up[2]*dir[0]-up[0]*dir[2],up[0]*dir[1]-up[1]*dir[0]};
    const float n=std::sqrt(x[0]*x[0]+x[1]*x[1]+x[2]*x[2]);
    for(float& v:x)v/=n;
    const float y[3]={dir[1]*x[2]-dir[2]*x[1],dir[2]*x[0]-dir[0]*x[2],dir[0]*x[1]-dir[1]*x[0]};
    const float s=std::sin(angle),c=std::cos(angle),ca=std::cos(around),sa=std::sin(around);
    for(int i=0;i<3;++i)dir[i]=dir[i]*c+(x[i]*ca+y[i]*sa)*s;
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
