// Soldiers led by a player stay closer in combat, in EDF 4.1 missions only.
//
// A friendly soldier walks to its leader's position plus a random offset of 3 to 10 m. While it has a target, both games double
// that offset (4.1 0x2B5E48; EDF6 0x59008C, the Fencer's own state 0x566586: the factor at soldier+0x1D34, 2.0 from the setup
// 0x596B0A). A squad's members follow their leader, who follows the player, so the two offsets add up: to 20 m, in combat to 40 m.
// Without the doubling it is 20 m in combat too. This differs from EDF 4.1 on purpose (reported on mission 38, Convergence).
// Squads that no player leads keep the factor.
//
// The factor is set in the soldier's Think (0x596B50), at its call of the base Think, before the combat state reads it.
//
// The same call keeps soldiers on a mission route walking across gaps of the navigation mesh (edf41route.h).
#include "crew.h"
#include "edf41route.h"
#include "edf41squad.h"
#include "memory.h"

#include <array>
#include <atomic>
#include <mutex>

namespace crew {
namespace {
constexpr std::size_t kThinkBase=0x596BB3,kThinkBaseCall=0x596BB9,kBaseThink=0x54A000;
constexpr std::size_t kSetup=0x596B0A,kCombat=0x59008C,kFencer=0x566586;
// mov rdx,r12; mov rcx,rbx; call 0x54A000; cmp byte ptr [rbx+0x2E8],0
constexpr unsigned char kThinkBaseCode[]={0x49,0x8B,0xD4,0x48,0x8B,0xCB,0xE8,0x42,0x34,0xFB,0xFF,0x80,0xBB,0xE8,0x02,0x00,0x00,0x00};
// mov dword ptr [rdi+0x1D34],2.0f
constexpr unsigned char kSetupCode[]={0xC7,0x87,0x34,0x1D,0x00,0x00,0x00,0x00,0x00,0x40};
// movss xmm0,[rbx+0x1D34]
constexpr unsigned char kReadCode[]={0xF3,0x0F,0x10,0x83,0x34,0x1D,0x00,0x00};

using ThinkFn=void*(__fastcall*)(void* self,void* arg);

// MoveAndLook (0x5A2B50) reads the flag and the controller's direction
constexpr std::size_t kUsePathRead=0x5A2CC0,kDirectionRead=0x5A2D35;
constexpr unsigned char kUsePathCode[]={0x80,0xBB,0x54,0x1D,0x00,0x00,0x00};          // cmp byte ptr [rbx+0x1D54],0
constexpr unsigned char kDirectionCode[]={0x0F,0x10,0xB0,0x50,0x01,0x00,0x00};         // movups xmm6,[rax+0x150]
// the controller's navigator, and its state
constexpr std::size_t kNavigatorRead=0xE830F,kStateRead=0xB7CF70;
constexpr unsigned char kNavigatorCode[]={0x48,0x8B,0x8B,0xE0,0x01,0x00,0x00};         // mov rcx,[rbx+0x1E0]
constexpr unsigned char kStateCode[]={0x48,0x8D,0x81,0x90,0x01,0x00,0x00,0xC3};        // lea rax,[rcx+0x190]; ret
constexpr std::size_t kJumpMode=0x1CA0;                                               // 0x58F7E0: 0 none, 1 turns aside, 2 jumps
constexpr std::uint64_t kTraceMs=1000;
bool routes=false;

struct Walker { void* self=nullptr; std::uint64_t used=0,traced=0; edf41route::State state; };
std::mutex walkersLock;
std::array<Walker,256> walkers;
std::uint64_t walkersClock=0;

// Guarded on its own: a fault must not leave the lock held.
edf41route::Change StepGuarded(edf41route::State& state,unsigned char* self) noexcept {
    __try { return edf41route::Step(state,self); }
    __except(EXCEPTION_EXECUTE_HANDLER) { return edf41route::Change::none; }
}

// With the log on: once a second, each soldier that has to walk.
void Trace(const unsigned char* self,bool direct) noexcept {
    __try {
        const auto* const c=At<const unsigned char*>(self,edf41route::kController);
        if(!c || !edf41route::HasToWalk(self,c))return;
        const auto f=[](const unsigned char* p,std::size_t at) { return static_cast<double>(At<float>(p,at)); };
        Log("EDF41ROUTE trace %p at %.1f %.1f %.1f goal %.1f %.1f %.1f direction %.2f %.2f %.2f navigator %d uses path %d straight %d jump %d",
            self,f(self,0x90),f(self,0x94),f(self,0x98),f(c,0x50),f(c,0x54),f(c,0x58),f(c,0x150),f(c,0x154),f(c,0x158),
            edf41route::NavigatorState(c),self[edf41route::kUsePath],direct ? 1 : 0,At<int>(self,kJumpMode));
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
}

void WalkRoute(unsigned char* self) noexcept {
    edf41route::Change change;
    bool trace=false,direct=false;
    {
        const std::lock_guard<std::mutex> guard(walkersLock);
        Walker *at=nullptr,*oldest=&walkers[0];
        for(auto& w:walkers) {
            if(w.self==self) { at=&w; break; }
            if(w.used<oldest->used)oldest=&w;
        }
        if(!at) { at=oldest; *at={}; at->self=self; }
        at->used=++walkersClock;
        change=StepGuarded(at->state,self);
        direct=at->state.direct;
        const std::uint64_t now=GetTickCount64();
        if(now-at->traced>=kTraceMs) { at->traced=now; trace=true; }
    }
    static std::atomic<unsigned> traces{0};
    if(trace && traces.load()<20000) { traces.fetch_add(1); Trace(self,direct); }
    if(change==edf41route::Change::none)return;
    static std::atomic<unsigned> logs{0};
    if(logs.fetch_add(1)<64)
        Log("EDF41ROUTE soldier %p at %.0f %.0f %.0f: %s",self,static_cast<double>(At<float>(self,0x90)),static_cast<double>(At<float>(self,0x94)),
            static_cast<double>(At<float>(self,0x98)),change==edf41route::Change::straight ? "no path, walks straight" : "back to the path");
}

void* __fastcall ThinkBaseHook(void* self,void* arg) noexcept {
    void* const result=reinterpret_cast<ThinkFn>(image+kBaseThink)(self,arg);
    __try {
        if(self && IsEdf41Mission() && edf41squad::Apply(static_cast<unsigned char*>(self))) {
            static std::atomic<unsigned> logs{0};
            if(logs.fetch_add(1)<32)
                Log("EDF41SQUAD soldier %p combat spread x%.0f",self,static_cast<double>(At<float>(self,edf41squad::kCombatSpread)));
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {
        if(routes && self && IsEdf41Mission())WalkRoute(static_cast<unsigned char*>(self));
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
    return result;
}
}  // namespace

bool InstallEdf41Squad() noexcept {
    static bool tried=false,ready=false;
    if(tried)return ready;
    tried=true;
    if(!Matches(kThinkBase,kThinkBaseCode,sizeof(kThinkBaseCode)) || !Matches(kSetup,kSetupCode,sizeof(kSetupCode)) ||
       !Matches(kCombat,kReadCode,sizeof(kReadCode)) || !Matches(kFencer,kReadCode,sizeof(kReadCode))) {
        Log("EDF41SQUAD off: EDF.dll is not the known build");
        return false;
    }
    bool changed=false;
    ready=RedirectCall(image+kThinkBaseCall,image+kBaseThink,reinterpret_cast<void*>(&ThinkBaseHook),changed);
    routes=ready && Matches(kUsePathRead,kUsePathCode,sizeof(kUsePathCode)) && Matches(kDirectionRead,kDirectionCode,sizeof(kDirectionCode)) &&
        Matches(kNavigatorRead,kNavigatorCode,sizeof(kNavigatorCode)) && Matches(kStateRead,kStateCode,sizeof(kStateCode));
    Log("EDF41ROUTE soldiers on a route cross gaps of the navigation mesh: %s",routes ? "on" : "off");
    Log("EDF41SQUAD closer combat spread for squads led by a player: %s",ready ? "on" : changed ? "half patched" : "not patched");
    return ready;
}
}  // namespace crew
