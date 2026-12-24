// EDF6's Deiroi falling state casts its landing ray against a null physics world: the state function 0x321FA0 (Deiroi vtable
// 0x17AA668, reached from 0x31ED90 when the walker is airborne) builds a ray from last frame's position to this frame's and calls
// the old Havok world raycast 0xA954F0 with `xor ecx,ecx` as the world (0x3220F8); 0xA95599 then reads [0 + 0xC0] and the game
// crashes. EDF6's own missions never drop a Deiroi into that state; EDF4.1's M412 (Deiroi401L / 401S spawned in the air by the
// 401 mothership's generators) does, every run, with or without the plugin's 4.1 classes (docs/edf41-ufomother401.md, 2026-10-15).
// The call is redirected: with a world the stock function runs; without one the same ray is cast through EDF6's map ray (edf41c::
// GroundHit, 0x11A7EE0) and the result block is filled as 0xA954F0 fills it for the caller: +0x10 the hit fraction along the ray,
// +0x50 non-null on a hit (0x32221E only tests it; a hit switches the walker to its landing state 0x321490).
//
// The watch (WatchTick, vtable slot 0 = the update 0x31ED90): writes where every EDF4.1 Deiroi is once a second and says so when
// one stops being updated, with its last place and health. It changes nothing; it is there to find Deiroi that vanish.
#include "crew.h"
#include "edf41classes.h"
#include "memory.h"

#include <atomic>
#include <cmath>
#include <cstring>
#include <mutex>
#include <unordered_map>

namespace crew {
namespace {
constexpr std::size_t kCallSite=0x3220FA;      // call 0xA954F0, after `xor ecx,ecx` at 0x3220F8
constexpr std::size_t kWorldRay=0xA954F0;
constexpr unsigned char kSiteBytes[7]={0x33,0xC9,0xE8,0xF1,0x33,0x77,0x00};
constexpr unsigned char kRayBytes[8]={0x48,0x89,0x5C,0x24,0x08,0x48,0x89,0x6C};
using RayFn=void(__fastcall*)(void*,const float*,char*);
char hitMarker;

constexpr std::size_t kVtable=0x17AA668,kUpdate=0x31ED90;
constexpr std::size_t kPosAt=0x90,kHpAt=0x2F8,kDeadAt=0x2E8,kFallingAt=0x1600;
using UpdateFn=void(__fastcall*)(void*,void*);
struct Seen { ULONGLONG first=0,last=0,said=0; float pos[3]{},hp=0.0f; bool dead=false,falling=false; };
UpdateFn nextUpdate=nullptr;
std::mutex watchLock;
std::unordered_map<const void*,Seen> watched;
int watchLines=0;
constexpr int kWatchLines=3000;

void Tell(const void* self,const Seen& d,const char* what) noexcept {
    if(watchLines++<kWatchLines)
        Log("EDF41DEIROI %p %s: pos %.0f %.0f %.0f hp %.0f%s%s age %.1f s",self,what,d.pos[0],d.pos[1],d.pos[2],d.hp,
            d.dead ? " dead" : "",d.falling ? " falling" : "",static_cast<double>(d.last-d.first)/1000.0);
}

void __fastcall WatchTick(void* self,void* arg) {
    if(IsEdf41ObjectScope()) {
        const char* me=static_cast<const char*>(self);
        const ULONGLONG now=GetTickCount64();
        std::lock_guard<std::mutex> hold(watchLock);
        for(auto i=watched.begin();i!=watched.end();) {
            if(now-i->second.last<=3000) { ++i; continue; }
            Tell(i->first,i->second,"is gone, last seen");
            i=watched.erase(i);
        }
        Seen& d=watched[self];
        const bool fresh=!d.first;
        if(fresh)d.first=now;
        d.last=now;
        std::memcpy(d.pos,me+kPosAt,12);
        std::memcpy(&d.hp,me+kHpAt,4);
        const bool dead=me[kDeadAt]!=0,falling=me[kFallingAt]!=0;
        if(fresh || dead!=d.dead || falling!=d.falling || now-d.said>=1000) {
            d.dead=dead; d.falling=falling; d.said=now;
            Tell(self,d,fresh ? "first update" : "track");
        }
    }
    nextUpdate(self,arg);
}

bool InstallWatch() noexcept {
    void** slot=reinterpret_cast<void**>(image+kVtable);
    if(!Readable(slot,8) || *slot!=image+kUpdate)return false;
    nextUpdate=reinterpret_cast<UpdateFn>(image+kUpdate);
    return PatchVtableSlot(slot,image+kUpdate,reinterpret_cast<void*>(&WatchTick));
}

void __fastcall FallRay(void* world,const float* in,char* out) {
    if(world || !IsEdf41ObjectScope()) { reinterpret_cast<RayFn>(image+kWorldRay)(world,in,out); return; }
    if(!in || !out || !Readable(in,32) || !Readable(out,0x58))return;
    const float* from=in;
    const float* to=in+4;
    float hit[3];
    if(!edf41c::GroundHit(from,to,hit))return;   // no hit: the block keeps the caller's "nothing" (fraction 1, null)
    const float d[3]={to[0]-from[0],to[1]-from[1],to[2]-from[2]};
    const float len=std::sqrt(d[0]*d[0]+d[1]*d[1]+d[2]*d[2]);
    const float h[3]={hit[0]-from[0],hit[1]-from[1],hit[2]-from[2]};
    float f=len>1e-5f ? std::sqrt(h[0]*h[0]+h[1]*h[1]+h[2]*h[2])/len : 0.0f;
    f=std::fmax(0.0f,std::fmin(1.0f,f));
    std::memcpy(out+0x10,&f,4);
    char* marker=&hitMarker;
    std::memcpy(out+0x50,&marker,8);
    static std::atomic<int> said{0};
    if(said.fetch_add(1)<6)Log("EDF41DEIROI a falling Deiroi's landing ray (no Havok world) cast through the map ray: hit %.1f %.1f %.1f, fraction %.3f",
                               hit[0],hit[1],hit[2],f);
}

// DeroyGeneratorFix replaces the same call before MissionBundle initialization.
// Recognize its complete instruction stream and all relocations without calling it.
bool ExistingGeneratorFix() noexcept {
    const auto* site=image+kCallSite;
    if(site[-2]!=0x33 || site[-1]!=0xc9 || site[0]!=0xe9)return false;
    auto target=[](const unsigned char* disp) {
        std::int32_t delta;
        std::memcpy(&delta,disp,4);
        return reinterpret_cast<std::uintptr_t>(disp)+4+delta;
    };
    const auto base=reinterpret_cast<std::uintptr_t>(image);
    if(!Readable(image+0x3220E5,5) || image[0x3220E5]!=0xe8 ||
       target(image+0x3220E6)!=base+0x10602B)return false;
    const auto addr=target(site+1);
    const auto* code=reinterpret_cast<const unsigned char*>(addr);
    constexpr std::size_t length=195;
    if(!Readable(code,length))return false;
    struct Ref { std::size_t offset; std::uintptr_t expected; };
    const Ref refs[]={
        {3,base+0x1768B78},
        {10,addr-0xA0},
        {27,base+0x1F82A30},
        {53,base+0x1768DD0},
        {154,base+0x20B2958},
        {170,addr-0xA0},
        {175,base+0x11A7EE0},
        {182,addr-0x94},
        {191,base+0x3220FF},
    };
    unsigned char normalized[length];
    std::memcpy(normalized,code,length);
    for(const auto& ref:refs) {
        if(target(code+ref.offset)!=ref.expected)return false;
        std::memset(normalized+ref.offset,0,4);
    }
    std::uint32_t hash=2166136261u;
    for(auto byte:normalized)hash=(hash^byte)*16777619u;
    return hash==0x6480c1c1u;
}

// Mod Platform GuardFile wraps a bundle jump in slot comparisons. Only
// redirect its replay of the original ray call. Never touch the owner path.
unsigned char* ScopedRayReplay() noexcept {
    const auto* site=image+kCallSite;
    if(site[-2]!=0x33 || site[-1]!=0xc9 || site[0]!=0xe9)return nullptr;
    auto dest=[](const unsigned char* disp) {
        std::int32_t delta;
        std::memcpy(&delta,disp,4);
        return reinterpret_cast<std::uintptr_t>(disp)+4+delta;
    };
    auto* guard=reinterpret_cast<unsigned char*>(dest(site+1));
    if(!Readable(guard,12) || std::memcmp(guard,"\x9c\x50\x48\xb8",4))return nullptr;
    std::uintptr_t cell;
    std::memcpy(&cell,guard+4,8);
    if(!Readable(reinterpret_cast<void*>(cell),4))return nullptr;
    auto* replay=guard+12;
    int last=2;
    while(Readable(replay,12) && replay[0]==0x81 && replay[1]==0x38) {
        int slot;
        std::memcpy(&slot,replay+2,4);
        if(slot<=last || slot>99 || replay[6]!=0x0f || replay[7]!=0x84)return nullptr;
        last=slot;
        replay+=12;
    }
    if(last==2 || !Readable(replay,19) ||
       std::memcmp(replay,"\x58\x9d\xe8",3) ||
       dest(replay+3)!=reinterpret_cast<std::uintptr_t>(image+kWorldRay) ||
       replay[7]!=0xe9 || dest(replay+8)!=reinterpret_cast<std::uintptr_t>(site+5) ||
       std::memcmp(replay+12,"\x58\x9d\xe9",3))return nullptr;
    for(auto* cmp=guard+12;cmp<replay;cmp+=12)
        if(dest(cmp+8)!=reinterpret_cast<std::uintptr_t>(replay+12))return nullptr;
    return replay+2;
}
}  // namespace

bool InstallEdf41Deiroi() noexcept {
    Log("EDF41DEIROI watch %s",InstallWatch() ? "on" : "NOT hooked");   // a log only: the install does not depend on it
    if(!Readable(image+kCallSite-2,7) || !Readable(image+kWorldRay,8)
       || std::memcmp(image+kWorldRay,kRayBytes,8)!=0) {
        Log("EDF41DEIROI the falling state's ray call is not what this was written for: not hooked");
        return false;
    }
    if(std::memcmp(image+kCallSite-2,kSiteBytes,7)!=0) {
        if(auto* replay=ScopedRayReplay()) {
            bool changed=false;
            const bool ok=RedirectCall(replay,image+kWorldRay,reinterpret_cast<void*>(&FallRay),changed);
            Log("EDF41DEIROI scoped replay %s, owner branch preserved",ok?"PASS":"FAIL");
            return ok && changed;
        }
        if(!ExistingGeneratorFix()) {
            Log("EDF41DEIROI unknown landing ray modification, opcode %02X",unsigned(image[kCallSite]));
            return false;
        }
        Log("EDF41DEIROI existing DeroyGeneratorFix verified, keeping its landing ray");
        return true;
    }
    bool changed=false;
    const bool ok=RedirectCall(image+kCallSite,image+kWorldRay,reinterpret_cast<void*>(&FallRay),changed);
    Log("EDF41DEIROI falling Deiroi's null-world landing ray %s",ok ? "redirected to the map ray" : "NOT hooked");
    return ok;
}
}  // namespace crew
