// Soldiers led by a player stay closer in combat, in EDF 4.1 missions only.
//
// A friendly soldier walks to its leader's position plus a random offset of 3 to 10 m. While it has a target, both games double
// that offset (4.1 0x2B5E48; EDF6 0x59008C, the Fencer's own state 0x566586: the factor at soldier+0x1D34, 2.0 from the setup
// 0x596B0A). A squad's members follow their leader, who follows the player, so the two offsets add up: to 20 m, in combat to 40 m.
// Without the doubling it is 20 m in combat too. This differs from EDF 4.1 on purpose (reported on mission 38, Convergence).
// Squads that no player leads keep the factor.
//
// The factor is set in the soldier's Think (0x596B50), at its call of the base Think, before the combat state reads it.
#include "crew.h"
#include "edf41squad.h"
#include "memory.h"

#include <atomic>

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

void* __fastcall ThinkBaseHook(void* self,void* arg) noexcept {
    void* const result=reinterpret_cast<ThinkFn>(image+kBaseThink)(self,arg);
    __try {
        if(self && IsEdf41Mission() && edf41squad::Apply(static_cast<unsigned char*>(self))) {
            static std::atomic<unsigned> logs{0};
            if(logs.fetch_add(1)<32)
                Log("EDF41SQUAD soldier %p combat spread x%.0f",self,static_cast<double>(At<float>(self,edf41squad::kCombatSpread)));
        }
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
    Log("EDF41SQUAD closer combat spread for squads led by a player: %s",ready ? "on" : changed ? "half patched" : "not patched");
    return ready;
}
}  // namespace crew
