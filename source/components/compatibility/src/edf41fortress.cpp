// EDF4.1's four-legged fortress (Alien4LegTank301) on EDF6's MovingFortress: what the class cannot be told through its
// SGO (tools/make_edf41_objects.py FORTRESS_*, jobs/4bf89026/tmp/fortress41/NOTES.md). Only an object whose SGO carries
// the key `edf41_fortress` is touched; EDF6's own fortresses (E510) go through unchanged.
//
//  - It stands from the start. The class spawns lying down (mode 0: the state `ground`, no AI) and stands up only on a
//    script command (0x1000000D sub 0 / 2) or a controller (EDF.dll 0x4C6293..0x4C634D, update 0x4C67E0); 4.1's fortress
//    has no such phase and 4.1's mission scripts send no such command. Each frame, before the class's update, the target
//    mode [+0x1A88] is set to 1 (what sub-command 0 does): the class then plays wakeup (4.1's stand) and runs its AI.
//  - The mission's drop goes to the core generator. 4.1's fortress has one ObjectGenerator, at the belly hatch over its
//    core (4.1 +0x1040). MovingFortress has two and picks one by a field of the message: 0x20100 (a drop setting) by the
//    int at +0x48 of its body (0x4C64AA, unchecked), 0x20103 (get the generator) by the int at +0 (0x4C6352, < 2). Only
//    generators[1] opens the core hatch (0x4CAA20 -> 0x4CA980 sets the core-open flag [+0xE68] the hit filter 0x4C6650
//    asks), so a drop on generators[0] would leave the core shut and the fortress unkillable. For a 4.1 fortress the index
//    is 1 while the class handles the message, then the body is put back as it was (the sender owns it).
//  - It wanders as 4.1's does. 4.1 picks each step (one whole clip) at random when its gait is idle and it is clear of the
//    map's edge: walk 3 in 5, turn left (its turn_l, the class's walk_fwd_l) 1 in 5, turn right 1 in 5 (4.1 0x1cc845,
//    r = rand(5): 0..2 walk, 3 turn_l, 4 turn_r). The class steers away from the edge the same way (0x4CBC00) and otherwise
//    takes the step's sideways input from [+0x1970] (0x4C3244: 0 / 1 left, 3 / 4 right, anything else straight), which only
//    its network sync writes (0x4C41D2 / 0x4C9D72): offline it never changes. When the main player starts a new clip the
//    next step is drawn as 4.1 draws it and written there (2 straight, 0 left, 3 right).
//    Only this optional step choice follows Edf41Ai; standing and the script message contract are required even with it off.
//  - The belly hatch opens once and stays open. MovingFortress plays `open`, then `open_state` while it drops (0x4CAB10);
//    4.1 has no clip for the second (0x1CBE00 plays nothing: the player rests on the last frame of `hatch_open`), and the
//    converter's alias of it to `open` shut the hatch and opened it again over the first enemies. The state index
//    [+0x1560] becomes -1, which the class's play call 0x116BFC0 takes as "play nothing". After the drop the class closes
//    at once (the call at 0x4CABC0); 4.1 waits 3 s first (0x1CBEA2), and the core is open to fire for as long.
//  - The script's ObjectAction (0x1000000D) means what it means to 4.1 (src/edf41fortress_action.h): 0..5 switch one part
//    group on / off through the class's own 0x4CA7E0, 6 destroys it through the class's own death (0x4CB6D0: HP 0, the
//    dead flags, the destroy state; what ApplyDamage + slot 18 0x4C60E0 do when the HP runs out). None of it reaches the
//    class's table, whose 1 spawns rubble at a locator 4.1's model has not: M117 sends ObjectAction(1) about two minutes
//    after the Ufo301 wave the fortress drops is cleared, and EDF.dll crashed at 0x4C3A30 every time
//    (docs/feedback-2026-10-18-edf41-m16-crash.md).
//
// The key is read the way the class reads its own (classic SGO): 0x528A0(&object+0xA0, name) gives the node or null.
// Hooks: MovingFortress's vtable 0x17C6900, slot 4 (update 0x4C67E0) and slot 9 (messages 0x4C6240), EDF.dll
// TimeDateStamp 0x678CCB46.
#include "crew.h"
#include "edf41fortress_action.h"
#include "fortress_entity.h"
#include "fortress_gait.h"
#include "edf41net.h"
#include "memory.h"

#include <atomic>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <unordered_map>

namespace crew {
namespace {
constexpr std::size_t kVtable=0x17C6900;
constexpr std::size_t kSlotUpdate=4;
constexpr std::size_t kSlotMessage=9;
constexpr std::size_t kUpdate=0x4C67E0;
constexpr std::size_t kMessage=0x4C6240;
constexpr std::size_t kKeyNode=0x528A0;     // (sgo handle*, key) -> node* or null
constexpr std::size_t kSgoAt=0xA0;
constexpr std::size_t kRouteAt=0x4A8,kRouteSpeedAt=0x28;   // the AI route explorer (null: none) and its speed
constexpr std::size_t kMoveSpeedAt=0x4B8;                  // SetAiMoveSpeed
constexpr std::size_t kTargetModeAt=0x1A88;
constexpr std::size_t kModeAt=0x1A8C;
constexpr std::uint32_t kMsgAction=0x1000000D;  // ObjectAction (native 3200); data: the int action
constexpr std::size_t kPartsSwitch=0x4CA7E0;     // (this, group mask, on): every part whose mask matches (the class's 3 / 4)
constexpr std::size_t kDie=0x4CB6D0;             // (this): once (guard [+0xE69]) HP 0, [+0x2E8] dead, destroy state 0x4CAE70
constexpr std::size_t kHatchHoldClipAt=0x1560;   // int: core_hatch's `open_state`; read at 0x4CAB3E only
constexpr std::size_t kHatchMachineAt=0x1810;    // the core hatch's state machine
constexpr std::size_t kHatchCloseSite=0x4CABC0;  // call kHatchEnter(&machine, {close state}, 0)
constexpr std::size_t kHatchEnter=0x4CA110;
constexpr std::uint32_t kMsgDrop=0x20100;
constexpr std::uint32_t kMsgGenerator=0x20103;
constexpr std::size_t kDropIndexAt=0x48;
constexpr int kCoreGenerator=fortress41::kCoreGenerator;
constexpr std::size_t kStepChoiceAt=0x1970;  // int: 0 / 1 left, 3 / 4 right, other straight (0x4C3244)
constexpr std::size_t kCasAt=0x910;          // the CAS controller (0x4CB5C4); players at *(+0x60), 0x160 each
constexpr std::size_t kMainPlayerAt=0x14D0;  // int: the main player's index
constexpr std::size_t kPlayers=0x60,kPlayerSize=0x160,kPlayerState=0x104;
constexpr std::size_t kPlayerTime=0xE8;      // the clip time (the CAS update 0x1165B40 adds the advance at +0xF4; a new clip zeroes it)
constexpr int kStraight=2,kLeft=0,kRight=3;

using UpdateFn=std::uint64_t(__fastcall*)(void* self,void* dt);
using MessageFn=bool(__fastcall*)(void* self,std::uint32_t msg,void* data);
using KeyNodeFn=void*(__fastcall*)(void* sgo,const wchar_t* key);
using PartsSwitchFn=void(__fastcall*)(void* self,unsigned mask,int on);
using HatchEnterFn=void(__fastcall*)(void* machine,void* state,void* arg);
using DieFn=void(__fastcall*)(void* self);

UpdateFn nextUpdate=nullptr;
MessageFn nextMessage=nullptr;
void* lastStood=nullptr;

struct EntitySlot {
    fortress41::Fortress entity{};
    std::uint64_t id=0;
    std::uint64_t frame=0;
    ULONGLONG seen=0;
};
std::mutex entityLock;
std::unordered_map<const void*,EntitySlot> entities;
std::uint64_t nextGeneration=1;

EntitySlot& EnsureSlot(const void* self,ULONGLONG now) noexcept {
    auto& slot=entities[self];
    if(!slot.entity.alive() || now-slot.seen>5000) {
        if(slot.entity.alive())slot.entity.retire(slot.id);
        slot.id=nextGeneration++;
        slot.frame=0;
        const std::uint64_t seed=reinterpret_cast<std::uintptr_t>(self)^(now*0x9E3779B97F4A7C15ull);
        slot.entity.spawn(slot.id,seed);
    }
    slot.seen=now;
    if(entities.size()>64)
        for(auto it=entities.begin();it!=entities.end();)
            it=now-it->second.seen>5000 ? entities.erase(it) : std::next(it);
    return slot;
}

// A new clip on the main player: the next step drawn via fortress41::Fortress.
// The player is read the way 0x116BBE0 reads it.
void TickEntity(char* self,bool wantWander) noexcept {
    const bool authority=wantWander && edf41net::Decides(self);
    int state=-1;
    float time=0.0f;
    bool haveClip=false;
    if(authority) {
        const int index=*reinterpret_cast<int*>(self+kMainPlayerAt);
        char* players=*reinterpret_cast<char**>(self+kCasAt+kPlayers);
        if(index>=0 && players) {
            char* clip=players+static_cast<std::size_t>(index)*kPlayerSize;
            state=*reinterpret_cast<int*>(clip+kPlayerState);
            time=*reinterpret_cast<float*>(clip+kPlayerTime);
            haveClip=true;
        }
    }
    const ULONGLONG now=GetTickCount64();
    std::lock_guard<std::mutex> hold(entityLock);
    auto& slot=EnsureSlot(self,now);
    const auto intent=slot.entity.tick(slot.id,++slot.frame,state,time,authority && haveClip);
    if(!intent.simulated)return;
    if(intent.standUp) {
        int* target=reinterpret_cast<int*>(self+kTargetModeAt);
        if(*target==0) {
            *target=1;
            if(self!=lastStood) {
                lastStood=self;
                Log("EDF41FORTRESS %p stands up (mode %d -> 1)",self,*reinterpret_cast<int*>(self+kModeAt));
            }
        }
    }
    if(wantWander && authority && haveClip && intent.step!=fortress41::Step::Keep) {
        *reinterpret_cast<int*>(self+kStepChoiceAt)=
            intent.step==fortress41::Step::Left ? kLeft :
            intent.step==fortress41::Step::Right ? kRight : kStraight;
    }
}

bool Marked(void* self) noexcept {
    return reinterpret_cast<KeyNodeFn>(image+kKeyNode)(static_cast<char*>(self)+kSgoAt,L"edf41_fortress")!=nullptr;
}

// 4.1's fortress ignores the script's walk speed (fortress_entity.h moveSpeed).
void KeepWalkRate(char* self) noexcept {
    const char* route=*reinterpret_cast<char* const*>(self+kRouteAt);
    const float routeSpeed=route ? *reinterpret_cast<const float*>(route+kRouteSpeedAt) : 1.0f;
    float& speed=*reinterpret_cast<float*>(self+kMoveSpeedAt);
    const float wanted=fortress41::moveSpeed(speed,routeSpeed);
    if(wanted==speed)return;
    static std::atomic<unsigned> said{0};
    if(said.fetch_add(1)<16)Log("EDF41FORTRESS %p walk rate: script %g x route %g -> 1",self,speed,routeSpeed);
    speed=wanted;
}

// The end of a drop: 4.1 leaves the hatch open for 3 s more. Asked again each frame until it closes.
void __fastcall HatchCloseHook(void* machine,void* state,void* arg) {
    void* self=static_cast<char*>(machine)-kHatchMachineAt;
    if(IsEdf41ObjectScope() && Marked(self)) {
        std::lock_guard<std::mutex> hold(entityLock);
        if(!EnsureSlot(self,GetTickCount64()).entity.mayCloseHatch())return;
    }
    reinterpret_cast<HatchEnterFn>(image+kHatchEnter)(machine,state,arg);
}

std::uint64_t __fastcall UpdateHook(void* self,void* dt) {
    if(!IsEdf41ObjectScope())return nextUpdate(self,dt);
    if(Marked(self)) {
        TickEntity(static_cast<char*>(self),Cfg().edf41Ai);
        KeepWalkRate(static_cast<char*>(self));
        int& holdClip=*reinterpret_cast<int*>(static_cast<char*>(self)+kHatchHoldClipAt);
        if(holdClip!=-1) {
            Log("EDF41FORTRESS %p hatch: rests open, no second opening (clip %d -> -1)",self,holdClip);
            holdClip=-1;
        }
    }
    return nextUpdate(self,dt);
}

// 4.1's ObjectAction on a 4.1 fortress (edf41fortress_action.h / fortress_entity.h);
// 4.1 answers every action as handled (slot 6 returns 1).
bool Edf41Action(void* self,int action) noexcept {
    bool destroyNow=false;
    {
        const ULONGLONG now=GetTickCount64();
        std::lock_guard<std::mutex> hold(entityLock);
        auto& slot=EnsureSlot(self,now);
        slot.entity.applyAction(slot.id,action,&destroyNow);
    }
    const fortress41::Action a=fortress41::FromEdf41(action);
    Log("EDF41FORTRESS %p ObjectAction %d (%s)",self,action,fortress41::Name(action));
    switch(a.kind) {
        case fortress41::Kind::Parts: reinterpret_cast<PartsSwitchFn>(image+kPartsSwitch)(self,a.groupMask,a.on ? 1 : 0); break;
        case fortress41::Kind::Destroy:
            if(destroyNow)reinterpret_cast<DieFn>(image+kDie)(self);
            break;
        case fortress41::Kind::Nothing: break;
    }
    return true;
}

bool __fastcall MessageHook(void* self,std::uint32_t msg,void* data) {
    if(!IsEdf41ObjectScope())return nextMessage(self,msg,data);
    if(msg==kMsgAction && data && Marked(self))return Edf41Action(self,*static_cast<const int*>(data));
    int* index=nullptr;
    if(data && (msg==kMsgDrop || msg==kMsgGenerator) && Marked(self))
        index=reinterpret_cast<int*>(static_cast<char*>(data)+(msg==kMsgDrop ? kDropIndexAt : 0));
    if(!index)return nextMessage(self,msg,data);
    const int was=*index;
    const int routed=fortress41::Fortress::routeGenerator(was);
    Log("EDF41FORTRESS %p message %X generator %d -> %d",self,msg,was,routed);
    *index=routed;
    if(msg==kMsgDrop) {
        std::lock_guard<std::mutex> hold(entityLock);
        EnsureSlot(self,GetTickCount64()).entity.newDrop();
    }
    const bool handled=nextMessage(self,msg,data);
    *index=was;
    return handled;
}
}  // namespace

bool InstallEdf41Fortress() noexcept {
    // Edf41Ai can turn off the extra wandering AI, not the converted object's required message / standing contract.
    // Otherwise ObjectAction(1) reaches MovingFortress's rubble spawn again and M117 still crashes with Edf41Ai=0.
    void** vtable=reinterpret_cast<void**>(image+kVtable);
    void* const update=vtable[kSlotUpdate];
    void* const message=vtable[kSlotMessage];
    if(update!=image+kUpdate || message!=image+kMessage) {
        Log("EDF41FORTRESS MovingFortress vtable is not EDF.dll's (update %p, messages %p): not hooked",update,message);
        return false;
    }
    // The two class functions 4.1's actions run on (edf41fortress_action.h): their first bytes in EDF.dll 0x678CCB46.
    static constexpr unsigned char kPartsSwitchHead[8]={0x48,0x89,0x5C,0x24,0x08,0x48,0x89,0x6C};
    static constexpr unsigned char kDieHead[8]={0x40,0x53,0x48,0x83,0xEC,0x30,0x80,0xB9};
    if(!Readable(image+kPartsSwitch,8) || std::memcmp(image+kPartsSwitch,kPartsSwitchHead,8)!=0 ||
       !Readable(image+kDie,8) || std::memcmp(image+kDie,kDieHead,8)!=0) {
        Log("EDF41FORTRESS the class's parts switch / death are not EDF.dll's: not hooked");
        return false;
    }
    nextUpdate=reinterpret_cast<UpdateFn>(update);
    nextMessage=reinterpret_cast<MessageFn>(message);
    const bool u=PatchVtableSlot(vtable+kSlotUpdate,update,reinterpret_cast<void*>(&UpdateHook));
    const bool m=PatchVtableSlot(vtable+kSlotMessage,message,reinterpret_cast<void*>(&MessageHook));
    bool changed=false;
    const bool h=RedirectCall(image+kHatchCloseSite,image+kHatchEnter,reinterpret_cast<void*>(&HatchCloseHook),changed);
    Log("EDF41FORTRESS hooked: update=%d messages=%d hatch=%d wander=%d",u ? 1 : 0,m ? 1 : 0,h ? 1 : 0,Cfg().edf41Ai ? 1 : 0);
    return u && m;
}
}  // namespace crew
