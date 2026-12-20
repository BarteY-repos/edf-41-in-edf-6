// EDF4.1 mission-only AngelScript compatibility command.
//
// Source BVM native 3025 is MultiplyObjectHealth(Object,float): it changes only
// CURRENT durability, not max durability.  EDF6 has no equivalent public mission
// helper, so register one global AngelScript command when EDF builds a script
// engine.  We chain the stock bulk-registration call instead of patching inside
// it, so MissionCommandExtension may independently extend that stock routine.
#include "crew.h"
#include "memory.h"
#include "edf41classes.h"
#include <Windows.h>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <xmmintrin.h>

namespace crew {
namespace {
constexpr std::size_t kRegistrationCallSite=0x1DD8BD;
constexpr std::size_t kBulkRegistration=0x1E31F0;
constexpr std::size_t kObjectResolver=0x19E420;
constexpr std::size_t kRegisterGlobalFunctionVtable=0x48;
constexpr unsigned kAngelScriptCallCdeclObjLastLike=2;
constexpr char kDeclaration[]="void EDF41_MultiplyObjectHealth(const ::Object& in, float )";

using BulkRegisterFn=void(__fastcall*)(void*,void*,void*);
using RegisterGlobalFunctionFn=int(__fastcall*)(void*,const char*,const void*,unsigned,void*);

struct ResolvedObject {
    void* object=nullptr;
    void* control=nullptr;
};
static_assert(sizeof(ResolvedObject)==16);

// Mirrors MSVC shared_ptr release used by EDF itself and by the retained
// Mother401 implementation: release strong ownership, then its implicit weak
// ownership if the strong count reached zero.
void ReleaseResolved(ResolvedObject& r) noexcept {
    void* const control=r.control;
    r.object=nullptr;r.control=nullptr;
    if(!control || !Readable(control,16,true))return;
    auto* uses=reinterpret_cast<std::atomic<std::int32_t>*>(static_cast<unsigned char*>(control)+8);
    void* const* const vt=*reinterpret_cast<void* const* const*>(control);
    if(!vt || !Readable(vt,2*sizeof(void*)))return;
    if(uses->fetch_sub(1,std::memory_order_acq_rel)==1) {
        reinterpret_cast<void(__fastcall*)(void*)>(vt[0])(control);
        auto* weak=reinterpret_cast<std::atomic<std::int32_t>*>(static_cast<unsigned char*>(control)+0xC);
        if(weak->fetch_sub(1,std::memory_order_acq_rel)==1)
            reinterpret_cast<void(__fastcall*)(void*)>(vt[1])(control);
    }
}

// Native AngelScript ABI at EDF6's RegisterGlobalFunction call convention:
// the first script argument for `const ::Object& in` is in RDX and the second
// float argument is in XMM2.  RCX is an AngelScript hidden/ABI value and is not
// part of the script declaration.
extern "C" void __fastcall EDF41_MultiplyObjectHealth_Native(
    void*,const void* wrapper,float percent) noexcept {
    if(!image || !wrapper || !IsEdf41ObjectScope())return;
    ResolvedObject resolved{};
    __try {
        reinterpret_cast<void(__fastcall*)(const void*,ResolvedObject*)>(image+kObjectResolver)(wrapper,&resolved);
        auto* object=static_cast<unsigned char*>(resolved.object);
        if(object && Readable(object+edf41c::kMaxDurabilityAt,sizeof(float)) &&
           Readable(object+edf41c::kDurabilityAt,sizeof(float),true)) {
            // Keep SSE MINSS semantics used by the original BVM native: this is
            // not SetObjectDurability and deliberately leaves max HP untouched.
            const __m128 current=_mm_load_ss(reinterpret_cast<const float*>(object+edf41c::kDurabilityAt));
            const __m128 maxhp=_mm_load_ss(reinterpret_cast<const float*>(object+edf41c::kMaxDurabilityAt));
            const __m128 scale=_mm_set_ss(percent/100.0f);
            const __m128 next=_mm_min_ss(_mm_mul_ss(current,scale),maxhp);
            _mm_store_ss(reinterpret_cast<float*>(object+edf41c::kDurabilityAt),next);
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) {
        Log("MissionCmd3025 resolver/update raised an exception");
    }
    ReleaseResolved(resolved);
}

bool Register3025(void* engine,void* auxiliary) noexcept {
    if(!engine || !Readable(engine,sizeof(void*)))return false;
    void* const* const vt=*reinterpret_cast<void* const* const*>(engine);
    if(!vt || !Readable(static_cast<const unsigned char*>(static_cast<const void*>(vt))+kRegisterGlobalFunctionVtable,sizeof(void*)))return false;
    const auto fn=reinterpret_cast<RegisterGlobalFunctionFn>(vt[kRegisterGlobalFunctionVtable/sizeof(void*)]);
    if(!fn)return false;

    // EDF6/AngelScript asSFuncPtr-compatible wire object used by the stock
    // registrar: native function pointer at +0, flag byte 3 at +0x20.
    alignas(16) unsigned char function[0x28]{};
    const auto native=reinterpret_cast<void*>(&EDF41_MultiplyObjectHealth_Native);
    std::memcpy(function,&native,sizeof(native));
    function[0x20]=3;
    const int result=fn(engine,kDeclaration,function,kAngelScriptCallCdeclObjLastLike,auxiliary);
    Log("MissionCmd3025 RegisterGlobalFunction result=%d",result);
    return result>=0;
}

void __fastcall BulkRegistrationHook(void* engine,void* auxiliary,void* third) noexcept {
    // Preserve every stock registration first. Any independent patch (including
    // MissionCommandExtension) inside the stock routine therefore still runs.
    reinterpret_cast<BulkRegisterFn>(image+kBulkRegistration)(engine,auxiliary,third);
    if(!Register3025(engine,auxiliary))
        Log("MissionCmd3025 registration FAILED for engine %p",engine);
}
} // namespace

bool InstallEdf41MissionCommands() noexcept {
    if(!image)return false;
    bool changed=false;
    const bool ok=RedirectCall(image+kRegistrationCallSite,image+kBulkRegistration,
                               reinterpret_cast<void*>(&BulkRegistrationHook),changed);
    Log("MissionCmd3025 chain %s changed=%d",ok?"PASS":"FAIL",changed?1:0);
    return ok;
}
} // namespace crew
