#include "hector_sdk.h"
#include "hector_recoil.h"
#include "hector_ragdoll.h"
#include "hector_weapons.h"
#include "hector_abi.h"
#include "hector_walk.h"
// EDF4.1 Hector's behaviour, for our own class EDF41_Hector (hector_native.inc) and for EDF6_Berserker_Large, its
// stand-in online and when our class is off (src/hector_ai.h has the rules and where they come from in
// EDF41.exe). Only an object whose SGO carries the key `edf41_hector` is touched (tools/make_edf41_objects.py writes
// it into every Hector variant); EDF6's own Berserkers go through unchanged.
//
//   edf41_hector: { ranges: [arms_l range, arms_r range], same_weapon: 0 | 1, ai: [720, 1440, 540, 720, 150, 20, 80] }
//
// The key is read through the game's own SGO accessors (the class reads its keys the same way, EDF.dll 0x34C99A):
// the object's tree is the member at +0xA8 and a handle is {tree, node index}. 0xD7480 (handle*, out*, wchar_t* key)
// is the child by name (a missing key gives tree == null), 0x53060 a node's child count, 0x52DE0 (handle*, i) the
// node index of child i, 0x52F30 a number node as float. The class never looks the key up, so it is read-only data.
//
// Hooks (EDF.dll, TimeDateStamp 0x678CCB46; each is a call site, RedirectCall verifies the callee it replaces):
//  - 0x34F2A0, the call of the base update 0x343DE0 in the Large's update (vtable 0x17ADA78 slot 5 = 0x34F280): the
//    per-frame tick of the back-off cycle, before the game's own update so this frame's walk sees it.
//  - 0x34D8D8, 0x34D955 and 0x34DA65, the calls of the walk 0x33E3B0 (MoveTo(this, &goal, a, b, speed, c): writes the
//    walk vector at +0x1290 as normalize(goal - position) * speed * clamp((dist - a) / (b / a), .., 1), nothing when
//    dist <= a, no division for a zero vector, 0x33E563 / 0x33E5DB) in the three walking states 0x34D890 (follow, the
//    fight: goal 0x3408D0 = a slot beside the target plus its lead, a = b = 0, speed 0.9..1.2 x linear_speed),
//    0x34D910 (to the point +0x4C0) and 0x34D9C0 (chase: a 1, b 20, speed 0.125), and 0x34D8FD, 0x34D96A and
//    0x34DA7A, their calls of FaceTarget 0x33E840 (the follow state faces the target, the others their goal).
//    A Hector with a target walks as 4.1's does at any distance (hector::Steer; EDF41.exe 0x2234B6..0x2238BF): it faces
//    the target (FaceHook) and its walk is along its own facing (the goal is its position +-100 along its matrix's z
//    row): forward at 1, backward at 1 in a back-off, 0 inside the stop radius (the class multiplies the walk vector
//    by MoveSpeed[0] = 6 units/s, 0x53D7CC), a = b = 0 (4.1 walks at full speed to the end). The class's own follow
//    state instead faced the target and walked to the slot beside it: the legs walked forward while the body slid
//    sideways (2026-10-18 M113: 43 % of the walking frames over 11 degrees off its facing) and one Hector walked on the
//    spot against a wall for 140 s. No target: the class's own walk.
//  - After the base update (the skeleton is built from the bones' locals at its start, 0x317B88 -> 0x1100B90, which
//    writes only the world matrices, bone record +0xB0), the arms aim as 4.1's weapons did (hector::ArmAim): the arm
//    bone's local (+0x70) becomes Rx(pitch) Ry(yaw) x the animation's, and its world and every bone below it (the guns'
//    bones, mdb.graft_rigid / graft_skinned put them there; the muzzle locators hang on the arm bone) are moved to match
//    now, so this frame's guns, muzzles and draw see it whichever comes first, the CAS's next write or the next build.
//    An arm aims while its gun battery attacks: the condition the class's own per-gun aim (0x34F900) runs under.
//    Then the weapon's own animation (SGO edf41_hector_anim, hector::StepOpenClose / StepRoll): its bones' locals from the
//    4.1 clip and the world of every bone below the arm rebuilt from its parent's. And the head player (`head` of Hector.CAS)
//    opens and closes as 4.1's head does (hector::StepHead; 0x1166FB0 finds the player, 0x116C2D0 sets its state). The
//    functions only this calls are checked by their first bytes (kAnimPrints): on another build it is all left off.
//  - 0x34FEFE (the gun loop of StartAttack(1) = 0x34FE90) and 0x34E123 (0x34E0D0): the call of the per-gun attack start
//    0x34E180(gun). An attack picks its arms once (PickArms) and the arms not picked are not started.
//  - The legs' animation (hector::PickGait / GaitRate, 4.1's 0x2220E0 / 0x2224E0): WalkingEnemyBase's walk state
//    (0x540710) and stand state (0x5405B0) set the main CAS player's state with 0x116BFC0(cas, player, state, flags)
//    at 0x540697 / 0x5406C1 / 0x5406DF / 0x540821 and its rate with 0x116DF20(cas, player, rate) at 0x5406F5 /
//    0x54083E; cas = object + 0xBD0. For a Hector the state is 4.1's for the yaw step (+0x1320), the eased velocity
//    (+0x1430, units/s, read in the body's frame: matrix rows +0x60 x, +0x80 z) and the walk vector (+0x1290 x MoveSpeed
//    +0xF94), out of the class's own state table (+0x1000 stand, +0x1004 turn_l, +0x1008 turn_r, +0x101C.. walk f b l r,
//    which the battle swaps for walk_battle_*, 0x53F230), and the rate 4.1's (v_walk_animation_speed: +0xFD4 x 60,
//    v_turn_animation_speed: +0xFD8, 0x53CFB1 / 0x53CFD1). Without it a Hector turning on the spot plays `stand`
//    (the stand state turns only past the clamp the walking states give FaceTarget) and slides round on its feet.
// The gun object is {GunBattery*, ...} with its owner at +0x10; the owner's guns are the vector of 16-byte
// {gun*, control} at +0x1AA8 (count +0x1AB8), in gun_control's order. The target is 0x30C0F0(owner) (null: none), its
// position the vec4 at +0x90 (the vec4 at *(*(+0x368)) + 0x10 when +0x378 is set), the owner's at +0x90.
#include "crew.h"
#include "hector_source.h"
#include "hector_flight.h"
#include "hector_shield.h"
#include "edf41classes.h"
#include "enemy_control.h"
#include "hector_ai.h"

#include "memory.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <unordered_map>
#include <vector>

namespace crew {
namespace edf41c { bool InstallHectorFactory() noexcept; }

namespace {
constexpr std::size_t kBaseUpdate=0x343DE0;
constexpr std::size_t kBaseUpdateSite=0x34F2A0;
constexpr std::size_t kMoveTo=0x33E3B0;
constexpr std::size_t kMoveToSites[]={0x34D8D8,0x34D955,0x34DA65};
constexpr std::size_t kFaceTarget=0x33E840;   // FaceTarget(this, &point, limit): +0x12A0 / +0x12A4 (0x33E99B)
constexpr std::size_t kFaceSites[]={0x34D8FD,0x34D96A,0x34DA7A};
constexpr std::size_t kGunStart=0x34E180;
constexpr std::size_t kGunStartSites[]={0x34FEFE,0x34E123};
constexpr std::size_t kGetTarget=0x30C0F0;
constexpr std::size_t kChildByName=0xD7480;
constexpr std::size_t kChildCount=0x53060;
constexpr std::size_t kChildIndex=0x52DE0;
constexpr std::size_t kNodeFloat=0x52F30;
constexpr std::size_t kNodeText=0x551E0;       // const wchar_t* (handle*): a string node (0x53B832 reads InterpolateNode so)
constexpr std::size_t kCasPlayerByName=0x1166FB0;  // int (CasPlayers*, const wchar_t*): -1 none (0x33D392 "additive_action")
constexpr std::size_t kCasSetState=0x116C2D0;  // bool (CasPlayers*, int player, const wchar_t* state, int)
constexpr std::size_t kCasPlayState=0x116BFC0;  // bool (CasPlayers*, int player, int state, flags): by state index
constexpr std::size_t kCasSetRate=0x116DF20;    // void (CasPlayers*, int player, float rate): player +0x100
constexpr std::size_t kGaitStateSites[]={0x540697,0x5406C1,0x5406DF,0x540821};
constexpr std::size_t kGaitRateSites[]={0x5406F5,0x54083E};
// WalkingEnemyBase's fields the gait reads (0x53D560 and the constructor 0x53CD00..0x53CFD1)
constexpr std::size_t kAxisXAt=0x60,kAxisZAt=0x80,kYawStepAt=0x1320,kEasedVelocityAt=0x1430,kWalkVectorAt=0x1290,
                      kMoveSpeedAt=0xF94,kWalkAnimAt=0xFD4,kTurnAnimAt=0xFD8;
constexpr std::size_t kGaitStateAt[]={0x1000,0x101C,0x1020,0x1024,0x1028,0x1004,0x1008};  // hector::Gait order
// material animation slots of the model component (+0x8A0): play 0x6C0200(model, slot, mode) -> 0x6DC830 (player [+0x10]
// [slot].second: active byte, mode +4, clock reset), stop 0x6C04F0(model, slot) (active byte 0); players [+0x2A8], count +0x20
constexpr std::size_t kMatPlay=0x6C0200,kMatStop=0x6C04F0,kModelAt=0x8A0,kMatPlayersAt=0x2A8,kMatCountAt=0x20;
// first bytes of the functions only the weapon / head animation calls: on any other build those stay off
struct Print { std::size_t rva; unsigned char bytes[8]; };
constexpr Print kAnimPrints[]={
    {kNodeText,{0x48,0x83,0xEC,0x28,0x4C,0x8B,0xD1,0xE8}},
    {kCasPlayerByName,{0x48,0x89,0x5C,0x24,0x08,0x48,0x83,0x79}},
    {kCasSetState,{0x48,0x89,0x5C,0x24,0x08,0x48,0x89,0x74}},
    {kChildCount,{0x48,0x8B,0x11,0x44,0x8B,0x49,0x08,0x4C}},
    {kChildIndex,{0x4C,0x8B,0x09,0x44,0x8B,0x51,0x08,0x44}},
    {kMatPlay,{0x48,0x8B,0x89,0xA8,0x02,0x00,0x00,0x48}},
    {kMatStop,{0x48,0x8B,0x81,0xA8,0x02,0x00,0x00,0x48}},
};

constexpr std::size_t kTreeAt=0xA8;          // the object's SGO tree
constexpr std::size_t kPosAt=0x90;           // vec4
constexpr std::size_t kHasTargetAt=0x4A0;    // byte
constexpr std::size_t kGunsAt=0x1AA8;        // {gun*, control*}[]
constexpr std::size_t kGunCountAt=0x1AB8;
constexpr std::size_t kGunOwnerAt=0x10;
constexpr std::size_t kSkeletonAt=0x940;     // model component +0x8A0, skeleton = model + 0xA0 (0x53B86C, 0x317B7A)
constexpr std::size_t kDestroyedAt=0x2E8;    // byte
constexpr std::size_t kBoneSize=0x110;       // bone records at [skeleton+0x10], count u64 [skeleton+0x20]
constexpr std::size_t kBoneParentAt=0x10,kBoneLocalAt=0x70,kBoneWorldAt=0xB0;
// the gun battery's attack state, as 0x34F913..0x34F94E reads it: GunControl {GunBattery*, ...}
constexpr std::size_t kBatteryFlagsAt=0x2C0,kBatteryLeftAt=0x2E0,kBatteryCountAt=0x30;
constexpr std::size_t kBatteryChargeAt=0x2E8;  // frames of charge left (0x6D547A sets it from charge.time, 0x6D556A counts down)
// the CAS players (0x53BB17: +0xBD0, main player [+0xFD0]); each player 0x160 bytes at [+0x60], count [+0x70] (0x1166FB0
// reads them so); a player's clip clock +0xE8, length +0xF0 (edf41classes ClipNow, real-run with the dragon)
constexpr std::size_t kCasAt=0xBD0,kCasPlayers=0x60,kCasPlayerCount=0x70,kCasPlayerSize=0x160,kClipTime=0xE8,kClipLength=0xF0;

struct Handle {
    void* tree;
    std::uint32_t index;
    std::uint32_t pad;
};
using ChildByNameFn=Handle*(__fastcall*)(const Handle* parent,Handle* out,const wchar_t* key);
using ChildCountFn=int(__fastcall*)(const Handle*);
using ChildIndexFn=std::uint32_t(__fastcall*)(const Handle*,std::uint32_t);
using NodeFloatFn=float(__fastcall*)(const Handle*);
using GetTargetFn=void*(__fastcall*)(void* self);
using BaseUpdateFn=std::uint64_t(__fastcall*)(void* self,void* dt);
using MoveToFn=bool(__fastcall*)(void* self,const float* goal,float a,float b,float speed,float c);
using FaceFn=void(__fastcall*)(void* self,const float* point,float limit);
using GunStartFn=void(__fastcall*)(void* gun);
using CasPlayStateFn=bool(__fastcall*)(void* cas,int player,int state,int flags);
using CasSetRateFn=void(__fastcall*)(void* cas,int player,float rate);

bool reaction=false;
bool deathRagdoll=true; // the corpse drops as its own ragdoll (ini Hector/Ragdoll)
unsigned fxMask=0; // 1 skip charge, 2 skip flash, 4 skip light, 8 original particle settings
// Registered separately from engine scene ownership. Never give the engine
// an SDK pointer as a game object. The scene shell remains the compatibility path.
hector41::Controllers controllers;
bool sdkEnabled=false;
bool shieldContacts=false;
struct Entry {
    bool native=false;
    hector41::Weapons weapons{};
    hector41::Actor identity{};
    hector41::Controllers::Link controller;
    hector41::Hector::Intent intent{};
    hector::Response response;
    int chest=-1;
    std::vector<int> upper;
    float chestBase[16]{},chestWritten[16]{},centre[3]{};
    bool chestApplied=false,centreValid=false;
    int waist=-1;
    std::vector<int> lower;
    float waistBase[16]{},waistWritten[16]{};
    bool waistApplied=false;
    unsigned poseSamples=0;
    ObjRef ref;
    bool dead=false;                 // terminal until the engine destroys the object
    bool ragdoll=false;              // the death ragdoll was activated once
    bool glowStarted=false;          // looping body material animation (slot 0, mode 2) started
    int deadFrames=0;                // frames spent dead before DeleteObject removes the corpse/ragdoll
    bool navLogged=false;            // the one-time navigation probe was logged
    bool routeSeen=false;            // the mission's AI route explorer was seen
    bool stackLogged=false;          // the follow state's caller chain was logged
    bool routeDriven=false;          // the mission's route explorer owns the movement
    hector::Unstick unstick;
    int detours=0;
    unsigned moveCalls=0,faceCalls=0,gaitOverrides=0,diagTicks=0,aimTicks=0;   // who drives the object
    edf41c::SoundHandle gatling[hector::kArms];   // the gatling fire loop per arm
    bool gatlingHeld[hector::kArms]{};
    hector::Config cfg;
    hector::Cycle cycle;
    hector::Rng rng;
    ULONGLONG last=0;
    std::uint64_t tick=0;
    std::uint64_t pickTick=~0ull;
    unsigned pickMask=0;
    hector41::Actor source{};
    bool haveTarget=false;
    float dist=0.0f;                 // horizontal distance to the target at the last tick
    float target[3]{};
    // the arms' aim (arms_l, arms_r): bone, the bones below it, the eased angles, the animation's local of the arm
    // bone and what this file last wrote there (the CAS may or may not write it again before the next build)
    bool bonesTried=false;
    int arm[hector::kArms]{-1,-1};
    int pivot[hector::kArms]{-1,-1};     // the bone the aim turns: shoulder_l1, shoulder_r1
    hector::ChestAim chestAim;
    std::vector<int> below[hector::kArms];
    hector::ArmAim aim[hector::kArms];
    float base[hector::kArms][16]{};
    float written[hector::kArms][16]{};
    bool haveWritten[hector::kArms]{};
    // the weapons' own animations (SGO edf41_hector_anim) and the head
    struct ArmAnim {
        hector::WeaponKind kind=hector::WeaponKind::None;
        std::vector<int> bone;           // skeleton index of each animated bone
        std::vector<float> clip[3];      // open, close, roll: frames, step, keys
        hector::OpenClose oc;
        hector::Barrels roll;
        int lightSlot=-1;                // the charge light's material animation slot (edf41_hector_light), -1 none
        bool lit=false;
    } anim[hector::kArms];
    bool animRead=false;
    int headPlayer=-2;                   // -2: not looked up, -1: none
    hector::Head head;
    // the weapons' charge and fire look (edf41_hector fx; tools/make_edf41_objects.py HECTOR_FX)
    struct ArmFx {
        int kind=0;                      // 0 none, 1 cannon, 2 launcher, 3 gatling
        float glow=0.0f;                 // the cannon's charge state in frames: the ball shows over its last `glow` charge frames
        float z=0.0f;                    // the muzzle on the arm bone (0, 0, z)
        float rgb[3]{};                  // 4.1's flash colour, its largest channel 1
        int flashLife=0;                 // frames
        std::uint32_t left=0;            // the battery's shots left at the last frame (a drop is a shot)
        std::uint32_t shots=0;
        unsigned flashCooldown=0;
        bool chargePlayed=false;
    } fx[hector::kArms];
    bool fxRead=false;
    // 401 shield uses its visible bone and the source convex shapes.
    bool shieldRead=false;
    bool shield[hector::kArms]{};
    int shieldBone[hector::kArms]{-1,-1};
};

std::atomic<int> animState{0};          // 0 unchecked, 1 the functions are this build's, 2 they are not: no animation

std::mutex tableLock;
std::unordered_map<const void*,Entry> table;

// 0x7A8A20(handle): the sound instance still plays. Checked before touching a held handle.
bool SoundPlaying(const edf41c::SoundHandle& handle) noexcept {
    static int known=0;   // 0 unchecked, 1 this build's, 2 not
    constexpr unsigned char print[]={0x48,0x83,0xEC,0x28,0x48,0x8B,0x41,0x08};
    if(!known) {
        known=Readable(image+0x7A8A20,sizeof(print)) && !std::memcmp(image+0x7A8A20,print,sizeof(print)) ? 1 : 2;
        if(known==2)Log("EDF41AI the code at EDF.dll+0x7A8A20 is not what this was written for: held sounds are stopped only by burst end");
    }
    return known==1 && handle.instance &&
        reinterpret_cast<bool(__fastcall*)(const edf41c::SoundHandle*)>(image+0x7A8A20)(&handle);
}
// A leaving entry gives its loops back.
void StopGatling(Entry& e,int fade) noexcept {
    for(int i=0;i<hector::kArms;++i) {
        if(e.gatling[i].instance && SoundPlaying(e.gatling[i]))edf41c::StopSound(e.gatling[i],fade);
        e.gatling[i]={};
        e.gatlingHeld[i]=false;
    }
}

// The child `key` of `parent`; false when there is none.
bool Child(const Handle& parent,const wchar_t* key,Handle& out) noexcept {
    out={nullptr,0xFFFFFFFFu,0};
    reinterpret_cast<ChildByNameFn>(image+kChildByName)(&parent,&out,key);
    return out.tree!=nullptr;
}

bool Floats(const Handle& node,float* values,int want) noexcept {
    if(reinterpret_cast<ChildCountFn>(image+kChildCount)(&node)!=want)return false;
    for(int i=0;i<want;++i) {
        Handle e{node.tree,reinterpret_cast<ChildIndexFn>(image+kChildIndex)(&node,static_cast<std::uint32_t>(i)),0};
        values[i]=reinterpret_cast<NodeFloatFn>(image+kNodeFloat)(&e);
    }
    return true;
}

bool AnimReady() noexcept {
    const int s=animState.load();
    if(s)return s==1;
    for(const Print& p:kAnimPrints)
        if(!Readable(image+p.rva,8) || std::memcmp(image+p.rva,p.bytes,8)!=0) {
            Log("EDF41AI the code at EDF.dll+0x%zX is not what this was written for: Hector's weapon and head animations are off",p.rva);
            animState=2;
            return false;
        }
    animState=1;
    return true;
}

Handle At(const Handle& node,int i) noexcept {
    return Handle{node.tree,reinterpret_cast<ChildIndexFn>(image+kChildIndex)(&node,static_cast<std::uint32_t>(i)),0};
}
int CountOf(const Handle& node) noexcept { return reinterpret_cast<ChildCountFn>(image+kChildCount)(&node); }

// The object's edf41_hector_anim (tools/make_edf41_objects.py hector_anim); an arm whose data does not fit stays None.
void ReadAnim(void* self,Entry& e,void* skel) noexcept {
    const Handle root{static_cast<char*>(self)+kTreeAt,0,0};
    Handle key{};
    if(Child(root,L"edf41_hector_light",key) && CountOf(key)==hector::kArms) {
        char* players=*reinterpret_cast<char**>(static_cast<char*>(self)+kModelAt+kMatPlayersAt);
        const std::uint32_t slots=players && Readable(players+kMatCountAt,4) ? *reinterpret_cast<const std::uint32_t*>(players+kMatCountAt) : 0u;
        for(int i=0;i<hector::kArms;++i) {
            const Handle v=At(key,i);
            const int slot=static_cast<int>(reinterpret_cast<NodeFloatFn>(image+kNodeFloat)(&v));
            e.anim[i].lightSlot=slot>=0 && static_cast<std::uint32_t>(slot)<slots ? slot : -1;
            if(slot>=0)Log("EDF41AI hector %p arm %d charge light slot %d of %u",self,i,slot,slots);
        }
    }
    if(!Child(root,L"edf41_hector_anim",key) || CountOf(key)!=hector::kArms)return;
    for(int i=0;i<hector::kArms;++i) {
        Entry::ArmAnim& a=e.anim[i];
        const Handle arm=At(key,i);
        if(CountOf(arm)!=5)continue;
        const Handle kind=At(arm,0),names=At(arm,1);
        const int k=static_cast<int>(reinterpret_cast<NodeFloatFn>(image+kNodeFloat)(&kind));
        const int nb=CountOf(names);
        if(k<1 || k>2 || nb<=0 || nb>16)continue;
        a.bone.assign(static_cast<std::size_t>(nb),-1);
        bool ok=true;
        for(int b=0;b<nb;++b) {
            const Handle n=At(names,b);
            const wchar_t* text=reinterpret_cast<const wchar_t*(__fastcall*)(const Handle*)>(image+kNodeText)(&n);
            a.bone[static_cast<std::size_t>(b)]=text ? edf41c::BoneIndex(skel,text) : -1;
            ok=ok && a.bone[static_cast<std::size_t>(b)]>=0;
        }
        for(int c=0;c<3 && ok;++c) {
            const Handle clip=At(arm,2+c);
            const int n=CountOf(clip);
            if(n<=0)continue;
            a.clip[c].resize(static_cast<std::size_t>(n));
            for(int j=0;j<n;++j) {
                const Handle v=At(clip,j);
                a.clip[c][static_cast<std::size_t>(j)]=reinterpret_cast<NodeFloatFn>(image+kNodeFloat)(&v);
            }
            const float frames=a.clip[c][0];
            if(!(frames>=1.0f) || static_cast<std::size_t>(n)!=2+static_cast<std::size_t>(frames)*static_cast<std::size_t>(nb)*hector::kKeyFloats)
                ok=false;
        }
        const bool need=k==1 ? !a.clip[0].empty() && !a.clip[1].empty() : !a.clip[2].empty();
        if(!ok || !need) {
            Log("EDF41AI hector %p arm %d: its weapon animation does not fit the model (%d bones), left still",self,i,nb);
            a=Entry::ArmAnim{};
            continue;
        }
        a.kind=static_cast<hector::WeaponKind>(k);
        Log("EDF41AI hector %p arm %d weapon animation %s, %d bones",self,i,k==1 ? "open/close" : "roll",nb);
    }
}

hector::Clip ClipOf(const std::vector<float>& v) noexcept {
    hector::Clip c;
    if(v.size()<2)return c;
    c.frames=static_cast<int>(v[0]); c.step=v[1]; c.keys=v.data()+2;
    return c;
}

// The head: 4.1's wait / open / wait / close on the CAS player `head` (Hector.CAS has it; the class never plays it).
void StepHead(void* self,Entry& e) noexcept {
    char* cas=static_cast<char*>(self)+kCasAt;
    if(!Readable(cas,kCasPlayerCount+8))return;
    const std::uint64_t players=*reinterpret_cast<const std::uint64_t*>(cas+kCasPlayerCount);
    char* array=*reinterpret_cast<char**>(cas+kCasPlayers);
    if(e.headPlayer==-2) {
        e.headPlayer=reinterpret_cast<int(__fastcall*)(void*,const wchar_t*)>(image+kCasPlayerByName)(cas,L"head");
        if(e.headPlayer>=0 && static_cast<std::uint64_t>(e.headPlayer)>=players)e.headPlayer=-1;
        Log("EDF41AI hector %p head player %d",self,e.headPlayer);
    }
    if(e.headPlayer<0 || !array)return;
    const char* p=array+static_cast<std::size_t>(e.headPlayer)*kCasPlayerSize;
    if(!Readable(p,kCasPlayerSize))return;
    const float time=*reinterpret_cast<const float*>(p+kClipTime),length=*reinterpret_cast<const float*>(p+kClipLength);
    const bool done=std::isfinite(time) && std::isfinite(length) && time+1.0f>=length;
    const wchar_t* state=nullptr;
    if(!e.controller.use([&](auto& logic,auto){state=logic.headState(e.head,done);}))
        state=hector::StepHead(e.head,e.rng,done);
    if(state)
        reinterpret_cast<bool(__fastcall*)(void*,int,const wchar_t*,int)>(image+kCasSetState)(cas,e.headPlayer,state,0);
}

// The object's edf41_hector key. false: the object is not a 4.1 Hector (or its key is malformed).
bool ReadConfig(void* self,hector::Config& cfg) noexcept {
    const Handle root{static_cast<char*>(self)+kTreeAt,0,0};
    Handle key{},ranges{},same{},ai{};
    if(!Child(root,L"edf41_hector",key))return false;
    float r[2]={},s[1]={},a[7]={};
    if(!Child(key,L"ranges",ranges) || !Floats(ranges,r,2))return false;
    if(!Child(key,L"same_weapon",same))return false;
    s[0]=reinterpret_cast<NodeFloatFn>(image+kNodeFloat)(&same);
    if(!Child(key,L"ai",ai) || !Floats(ai,a,7))return false;
    cfg.range[0]=r[0]; cfg.range[1]=r[1];
    cfg.sameWeapon=s[0]>0.5f;
    cfg.dwellBase=a[0]; cfg.dwellRand=a[1]; cfg.retreatBase=a[2]; cfg.retreatRand=a[3];
    cfg.closeIn=a[4]; cfg.stopMin=a[5]; cfg.stopMax=a[6];
    return true;
}


Entry* Find(const void* self) noexcept;

// Shield arms authored by make_edf41_objects.py.  A missing key is the normal non-shield case.
void ReadShieldConfig(void* self,Entry& e) noexcept {
    if(e.shieldRead)return;
    e.shieldRead=true;
    const Handle root{static_cast<char*>(self)+kTreeAt,0,0};
    Handle key{},arms{};
    float v[hector::kArms]{};
    if(!Child(root,L"edf41_hector",key) || !Child(key,L"shield_arms",arms) || !Floats(arms,v,hector::kArms))return;
    for(int i=0;i<hector::kArms;++i)e.shield[i]=v[i]>0.5f;
    if(e.shield[0] || e.shield[1])
        Log("EDF41AI hector %p shield geometry: arms %s%s",self,e.shield[0] ? "L" : "",e.shield[1] ? "R" : "");
}

// EDF.dll 54808A calls this before applying damage. The native slot is
// 54AA40 (true). Leave forced, ambiguous and unrelated hits untouched.
// Diagnostic only. Do not query the actor table on the early bypass path.
// The destructor runs after tableLock releases. No borrowed pointers are dereferenced there.
struct FilterAudit {
    enum Result : unsigned { forced, area, nonpositive, noBone, matrix, noVector, miss, blocked, skip };
    void* actor;
    Result result=skip;
    unsigned arms=0, bones=0, matrices=0, flags=0;
    float amount=0, radius=0, length2=0;
    ~FilterAudit() noexcept {
        if(result==skip)return;
        static std::atomic<unsigned> totals[8]{};
        static const char* const names[]={"forced","area","nonpositive","noBone","matrix","noVector","miss","blocked"};
        const unsigned n=totals[result].fetch_add(1,std::memory_order_relaxed)+1;
        if(n<=64 || n%256==0)
            Log("FILTER1 actor=%p reason=%s count=%u arms=%u bones=%u matrices=%u flags=%u amount=%.6g area=%.6g impulse2=%.6g",
                actor,names[result],n,arms,bones,matrices,flags,amount,radius,length2);
    }
};
// A blast against a Hector with a shield. true: the Hector takes the damage. Call with tableLock held.
bool BlastAccept(void* self,const Entry& e,const unsigned char* hit,FilterAudit& audit) noexcept {
    audit.result=FilterAudit::area;
    if(audit.flags&0x1000 || !Readable(hit,0x90))return true;  // 0x1000: the game itself ignores shields here
    const auto* points=*reinterpret_cast<const unsigned char* const*>(hit+0x78);
    const auto count=*reinterpret_cast<const std::size_t*>(hit+0x88);
    if(!points || !count || count>256 || !Readable(points,count*0x30))return true;
    const float* centre=reinterpret_cast<const float*>(hit+0x30);
    const float* direction=reinterpret_cast<const float*>(hit+0x40);
    float nearest2=3.4e38f;
    for(std::size_t j=0;j<count;++j){
        const auto* p=reinterpret_cast<const float*>(points+j*0x30);
        const float dx=p[0]-centre[0],dy=p[1]-centre[1],dz=p[2]-centre[2];
        nearest2=std::fmin(nearest2,dx*dx+dy*dy+dz*dz);
    }
    for(int i=0;i<hector::kArms;i++){
        float m[16];
        if(!e.shield[i] || e.shieldBone[i]<0 ||
           !edf41c::BoneMatrix(static_cast<char*>(self)+kSkeletonAt,e.shieldBone[i],m))continue;
        // In 4.1 a rocket bursts on the shield. Here the shield is no body, so the rocket goes on and bursts on the
        // Hector: with the burst on its surface, the rocket's own path (+0x40) shows that it came through the shield.
        if(shield41::blastBlocked(m,centre,points,count) ||
           (nearest2<1.f && shield41::affineBlocks(m,centre,direction))){
            audit.result=FilterAudit::blocked;
            static std::atomic<unsigned> samples{0};
            if(samples.fetch_add(1)<16)Log("EDF41AI shield blocked blast actor=%p arm=%d radius=%.3g",self,i,audit.radius);
            return false;
        }
    }
    return true;
}
bool __fastcall ShieldAccept(void* self,const void* info) noexcept {
    if(!IsEdf41ObjectScope() || !info || !Readable(info,0x64))return true;
    const auto* hit=static_cast<const unsigned char*>(info);
    FilterAudit audit{self};
    audit.flags=*reinterpret_cast<const unsigned short*>(hit+0x60);
    if(audit.flags&0x40){audit.result=FilterAudit::forced;return true;}
    audit.radius=*reinterpret_cast<const float*>(hit+0x58);
    audit.amount=*reinterpret_cast<const float*>(hit+0x50);
    if(!(audit.amount>0)){audit.result=FilterAudit::nonpositive;return true;}
    std::lock_guard<std::mutex> hold(tableLock);
    Entry* e=Find(self);
    if(!e || (!e->shield[0] && !e->shield[1]))return true;
    const float* centre=reinterpret_cast<const float*>(hit+0x30);
    if(audit.radius!=0)return BlastAccept(self,*e,hit,audit);
    const float* contact=nullptr;
    // As in edf41c::HitBody, use the sub-hit nearest the message centre.
    // Restrict this to direct damage. Never make a ray from a blast normal.
    if(shieldContacts && Readable(hit,0x90)){
        const auto* records=*reinterpret_cast<const unsigned char* const*>(hit+0x78);
        const auto count=*reinterpret_cast<const std::size_t*>(hit+0x88);
        if(records && count && count<=256 && Readable(records,count*0x30)){
            float nearest=3.4e38f;
            for(std::size_t j=0;j<count;++j){
                const auto* p=reinterpret_cast<const float*>(records+j*0x30);
                const float dx=p[0]-centre[0],dy=p[1]-centre[1],dz=p[2]-centre[2];
                const float d=dx*dx+dy*dy+dz*dz;
                if(d<nearest){nearest=d;contact=p;}
            }
        }
    }
    audit.arms=(e->shield[0]?1u:0u)|(e->shield[1]?2u:0u);
    audit.result=FilterAudit::noBone;
    auto* skeleton=static_cast<char*>(self)+kSkeletonAt;
    for(int i=0;i<hector::kArms;i++){
        if(!e->shield[i])continue;
        if(e->shieldBone[i]>=0){
            audit.bones|=1u<<i;
            if(!audit.matrices)audit.result=FilterAudit::matrix;
        }
        float m[16];
        if(e->shieldBone[i]<0 || !edf41c::BoneMatrix(skeleton,e->shieldBone[i],m))continue;
        audit.matrices|=1u<<i;
        const float* direction=reinterpret_cast<const float*>(hit+0x40);
        audit.length2=direction[0]*direction[0]+direction[1]*direction[1]+direction[2]*direction[2];
        audit.result=(audit.length2>0 && std::isfinite(audit.length2))?FilterAudit::miss:FilterAudit::noVector;
        const bool original=shield41::blocks(m,centre,direction);
        const bool extra=!original && shieldContacts &&
            (shield41::affineBlocks(m,centre,direction) ||
             (contact && shield41::affineBlocks(m,contact,direction)));
        if(original || extra){
            if(extra){
                static std::atomic<unsigned> recovered{0};
                if(recovered.fetch_add(1)<8)Log("HSDK shield recovered actor=%p arm=%d",self,i);
            }
            audit.result=FilterAudit::blocked;
            static std::atomic<unsigned> samples{0};
            if(samples.fetch_add(1)<16)Log("EDF41AI shield blocked direct hit actor=%p arm=%d",self,i);
            return false;
        }
    }
    return true;
}

// The target's position, or false when the object has none.
bool TargetOf(void* self,float* out) noexcept {
    char* me=static_cast<char*>(self);
    if(!*reinterpret_cast<std::uint8_t*>(me+kHasTargetAt))return false;
    char* t=static_cast<char*>(reinterpret_cast<GetTargetFn>(image+kGetTarget)(self));
    if(!t)return false;
    const float* p;
    if(*reinterpret_cast<void**>(t+0x378))p=reinterpret_cast<const float*>(**reinterpret_cast<char***>(t+0x368)+0x10);
    else p=reinterpret_cast<const float*>(t+kPosAt);
    out[0]=p[0]; out[1]=p[1]; out[2]=p[2];
    return true;
}

float FlatDistance(void* self,const float* target) noexcept {
    const float* me=reinterpret_cast<const float*>(static_cast<char*>(self)+kPosAt);
    const float dx=target[0]-me[0],dz=target[2]-me[2];
    return std::sqrt(dx*dx+dz*dz);
}

float Distance3D(void* self,const float* target) noexcept {
    const float* me=reinterpret_cast<const float*>(static_cast<char*>(self)+kPosAt);
    const float dx=target[0]-me[0],dy=target[1]-me[1],dz=target[2]-me[2];
    return std::sqrt(dx*dx+dy*dy+dz*dz);
}

// The entry of a 4.1 Hector, or null. Call with tableLock held.
Entry* Find(const void* self) noexcept {
    const auto it=table.find(self);
    return it==table.end() || !hector::CacheMatches(it->second.ref.ctrl,ObjRef::Of(self).ctrl,true)
        ? nullptr : &it->second;
}

constexpr std::size_t kLargeDamaged=0x343B10;
void ApplyHectorResponse(void* self,void* info);
void __fastcall HectorDamaged(void* self,void* info) {
    reinterpret_cast<void(__fastcall*)(void*,void*)>(image+kLargeDamaged)(self,info);
    ApplyHectorResponse(self,info);
}
void ApplyHectorResponse(void* self,void* info) {
    if(!IsEdf41ObjectScope() || !info || !Readable(info,0x64))return;
    std::lock_guard<std::mutex> hold(tableLock);
    Entry* e=Find(self);
    if(!e)return;
    const auto* actor=static_cast<const char*>(self);
    const auto* hit=static_cast<const char*>(info);
    const float hp=*reinterpret_cast<const float*>(actor+edf41c::kDurabilityAt);
    const float maxHp=*reinterpret_cast<const float*>(actor+edf41c::kMaxDurabilityAt);
    const float damage=*reinterpret_cast<const float*>(hit+0x50);
    if(!(hp>0 && maxHp>0 && damage>0) || actor[kDestroyedAt])return;
    if(!e->centreValid)return;
    const float radius=*reinterpret_cast<const float*>(hit+0x58);
    const float* impulse=reinterpret_cast<const float*>(hit+0x40);
    const float* normal=nullptr;
    if(Readable(hit,0x90)) {
        const auto* records=*reinterpret_cast<const char* const*>(hit+0x78);
        const auto count=*reinterpret_cast<const std::size_t*>(hit+0x88);
        if(records && count && count<=256 && Readable(records,0x30))
            normal=reinterpret_cast<const float*>(records+0x10);
    }
    float rel[3];
    for(int i=0;i<3;++i)rel[i]=reinterpret_cast<const float*>(hit+0x30)[i]-e->centre[i];
    bool accepted=e->response.hit(damage/maxHp,radius,impulse,normal,rel);
    // Some target projectiles only supply a contact normal.
    if(!accepted && radius<=1e-6f && normal) {
        const float incoming[3]={-normal[0],-normal[1],-normal[2]};
        accepted=e->response.hit(damage/maxHp,radius,incoming,nullptr,rel);
    }
    static std::atomic<unsigned> samples{0};
    if(samples.fetch_add(1)<96)Log("EDF41AI H3 hit actor=%p tick=%llu damage=%g hp=%g max=%g radius=%g input=%g,%g,%g above=%d applied=%d",
        self,e->tick,damage,hp,maxHp,radius,impulse[0],impulse[1],impulse[2],rel[1]>0?1:0,accepted?1:0);
}

// 6D28B6 copies the battery parameters. 6D331D submits the final
// (possibly modified) parameters, including the owner's weak reference.
bool traceShots=false;
bool sourceDamage=false;
void* __fastcall HectorSpawn(void* mgr,const float* matrix,void* factory,void* param) {
    using Spawn=void*(__fastcall*)(void*,const float*,void*,void*);
    const auto spawn=reinterpret_cast<Spawn>(image+0x1194280);
    static std::atomic<unsigned> serial{0};
    if(!IsEdf41Mission() || !param || !Readable(param,0xE0))
        return spawn(mgr,matrix,factory,param);
    const auto* p=static_cast<const unsigned char*>(param);
    auto* owner=*reinterpret_cast<void* const*>(p+0x38);
    bool marked=false;
    hector41::Actor actor{};
    {
        std::lock_guard<std::mutex> hold(tableLock);
        const auto it=table.find(owner);
        marked=it!=table.end() && it->second.ref.ctrl==*reinterpret_cast<void* const*>(p+0x40);
        if(marked) {
            actor=it->second.source;
            if(actor.dynamic) {
                // SetLevel 54E84D stores the script multiplier before D7AE0
                // interpolates difficulty at 54E85F. 49C already includes it.
                const auto* raw=static_cast<const unsigned char*>(owner)+edf41c::kRawLevelAt;
                float value=0;
                if(Readable(raw,sizeof(value)))std::memcpy(&value,raw,sizeof(value));
                actor=actor.bind(value);
            }
        }
    }
    if(!marked)return spawn(mgr,matrix,factory,param);
    const auto id=traceShots && serial.load()<128 ? serial.fetch_add(1)+1 : 129u;
    const auto f=[p](int i){float x;std::memcpy(&x,p+i,4);return x;};
    // Per-shot stack copy at 6D331D. EDF.dll 6D69EF speed, 6D68ED life,
    // 6D70F0 radius, 6D6AF3 size, 6D67C2 RGBA. Base +300, copy at +30.
    const char arm=actor.shot(f(0xB0),f(0xC0));
    const float damage=actor.input(arm,*reinterpret_cast<const int*>(p+0x90));
    if(damage>0.f && f(0x9C)>0.f) {
        auto* shot=static_cast<unsigned char*>(param);
        int life{};
        std::memcpy(&life,p+0x98,4);
        const auto spec=hector41::soloFlight(actor,arm,life,f(0x94),f(0xB0),f(0xC0),f(0x9C));
        if(spec.life) {
            std::memcpy(shot+0x94,&spec.speed,4);
            std::memcpy(shot+0xB0,&spec.radius,4);
            std::memcpy(shot+0xC0,&spec.size,4);
            std::memcpy(shot+0xD0,spec.rgba,16);
        }
        if(id<=128)Log("EDF41AI flight shot=%u applied=%d life=%d speed=%g",id,spec.life?1:0,life,f(0x94));
        std::memcpy(shot+0x9C,&damage,4);
        if(!spec.life && actor.generation==401 && (arm=='C' || arm=='G')) {
            const float rocket[4]={2,1,4,1},solid[4]={.5f,.5f,2,1};
            std::memcpy(shot+0xD0,arm=='C'?rocket:solid,16);
        }
    }
    if(id<=128)Log("EDF41AI H9 init shot=%u owner=%p damage=%g aux=%g,%g,%g scale=%g radius=%g size=%g team=%d b7=%u bc=%u",
        id,owner,f(0x9C),f(0xA0),f(0xA4),f(0xA8),f(0x30),f(0xB0),f(0xC0),
        *reinterpret_cast<const int*>(p+0x90),unsigned(p[0xB7]),unsigned(p[0xBC]));
    void* obj=spawn(mgr,matrix,factory,param);
    if(id<=128)Log("EDF41AI H9 spawn shot=%u object=%p factory=%p",id,obj,factory);
    return obj;
}

// Release SDK state before the native deleting destructor tears down either
// interface. Never block a teardown worker behind the update thread.
constexpr std::size_t kLargeDelete=0x34D780;
std::uint64_t __fastcall EndController(void* self,unsigned flags) noexcept {
    {
        std::unique_lock<std::mutex> lock(tableLock,std::try_to_lock);
        if(lock.owns_lock()) {
            const auto it=table.find(self);
            if(it!=table.end()) {
                StopGatling(it->second,16);
                table.erase(it);
            }
        }
        // Contended entries contain value state only. The existing identity
        // check and stale sweep handle them without dereferencing a dead actor.
    }
    return reinterpret_cast<edf41c::DtorFn>(image+kLargeDelete)(self,flags);
}
void ShutdownControllers() noexcept {
    std::lock_guard<std::mutex> lock(tableLock);
    for(auto& entry:table)StopGatling(entry.second,0);
    table.clear();
}
void StartController(void* self,Entry& e,std::uint64_t seed) noexcept {
    // Read identity from the marked SGO, independently of mission damage tables.
    // Avoid reading battery state before the first native update.
    const Handle root{static_cast<char*>(self)+kTreeAt,0,0};
    Handle key{},fx{};
    if(!Child(root,L"edf41_hector",key) || !Child(key,L"fx",fx) || CountOf(fx)!=2)return;
    const hector41::Profile* profile[2]{};
    for(int i=0;i<2;++i){
        float v[7]{};
        if(!Floats(At(fx,i),v,7) || !(v[0]>=0 && v[0]<=3))return;
        profile[i]=hector41::identify(static_cast<int>(v[0]),v[1],v[2]);
        if(!profile[i])return;
    }
    if(profile[0]->generation!=profile[1]->generation)return;
    const hector41::Actor def{profile[0]->generation,profile[0]->arm,profile[1]->arm,1.f};
    // Neutral scale is only for the controller. Damage stays in the H9 adapter.
    const bool ok=e.controller.start(controllers,{def,e.cfg,seed});
    if(ok && e.native){
        e.identity=def;
        e.weapons.configure(def,seed);
    }
    Log("HSDK actor=%p model=%d%c%c controller=%d",self,def.generation,def.left,def.right,ok?1:0);
}
// Turns a path explorer round (4.1 0x2235F6..0x223605 and 0x22366F..0x223684): its direction (EDF6 +0x30 `m_direction`,
// 4.1 +0x28; 0 toward the target, 1 away) and, when it changes, the explorer's own slot for that (EDF6 slot 2, 4.1 slot 0:
// the mesh explorer goes back to the node it came from, the others do nothing).
void TurnExplorer(unsigned char* explorer,bool away) noexcept {
    if(!Readable(explorer,0x34))return;
    int& direction=*reinterpret_cast<int*>(explorer+0x30);
    const int wanted=away ? 1 : 0;
    if(direction==wanted)return;
    direction=wanted;
    using TurnFn=void(__fastcall*)(void*);
    void* const* vtable=*reinterpret_cast<void* const* const*>(explorer);
    if(Readable(vtable,sizeof(void*)*3))reinterpret_cast<TurnFn>(vtable[2])(explorer);
}
// The cling controller asks a filter of its own (+0xC0: slot 1 the question, slot 5 whether it has one) about every contact
// (0x6DAD41) and every ground probe hit (0x6DBCCD). WalkingEnemyBase's constructor puts its own there (class at 0x17CD198,
// 0x53BC8A..0x53BCC9), which asks the object's slot 56. A Hector's also asks hector::Carries; no other robot is touched.
constexpr std::size_t kClingAt=0x1160,kClingFilterAt=0xC0,kClingFilter=0x17CD198,kClingAsk=0x541C90,kClingMove=0x6DAF80,kClingMoveSite=0x53DCE8,
                      kClingAdd=0x6DAE50,kBodyVelocity=0x11B1300;
void* clingFilter[7]{};      // the class descriptor, then slots 0..5
bool clingReady=false;
bool __fastcall ClingAsks(void* filter,void* body,const float* normal) {
    return hector::Carries(normal) && reinterpret_cast<bool(__fastcall*)(void*,void*,const float*)>(image+kClingAsk)(filter,body,normal);
}

void WalkOnGround(void* self) noexcept {
    if(!clingReady)return;
    auto** filter=reinterpret_cast<void**>(static_cast<char*>(self)+kClingAt+kClingFilterAt);
    const bool known=*filter==image+kClingFilter;
    if(known)*filter=clingFilter+1;
    static std::atomic<unsigned> seen{0};
    if(!known || seen.fetch_add(1)<4)Log("EDF41AI hector %p ground filter=%d",self,known ? 1 : 0);
}

namespace hectorWalk { bool Move(void* cling,const float* velocity) noexcept; }

// Cling's "set the velocity while attached", at WalkingEnemyBase's call. A Hector in the air keeps walking.
void __fastcall ClingMoveHook(void* control,const float* velocity) {
    if(hectorWalk::Move(control,velocity))return;
    auto* raw=static_cast<char*>(control);
    const bool ours=*reinterpret_cast<void**>(raw+kClingFilterAt)==clingFilter+1;
    if(ours && *reinterpret_cast<const int*>(raw)==0 && !raw[0x70] && *reinterpret_cast<const int*>(raw+0xB8)==0) {
        const float walk[4]={velocity[0],0.f,velocity[2],0.f};
        if(std::isfinite(walk[0]+walk[2]))
            reinterpret_cast<void(__fastcall*)(void*,const float*)>(image+kClingAdd)(control,walk);
        void* body=*reinterpret_cast<void**>(raw+0x10);
        if(body) {
            const float* real=reinterpret_cast<const float*(__fastcall*)(void*)>(image+kBodyVelocity)(body);
            float* fall=reinterpret_cast<float*>(raw+0x84);
            if(real)*fall=hector::FallSpeed(*fall,real[1]);
        }
        return;
    }
    reinterpret_cast<void(__fastcall*)(void*,const float*)>(image+kClingMove)(control,velocity);
}

bool InstallClingMove(bool& changed) noexcept {
    static const bool done=RedirectCall(image+kClingMoveSite,image+kClingMove,reinterpret_cast<void*>(&ClingMoveHook),changed);
    return done;
}

bool InstallWalkOnGround(bool& changed) noexcept {
    constexpr unsigned char add[]={0x48,0x83,0xEC,0x18,0x0F,0x10,0x89,0x20,0x01,0x00,0x00};
    constexpr unsigned char ask[]={0x48,0x8B,0x49,0x08,0x48,0x8B,0x01,0x48,0xFF,0xA0,0xC0,0x01},has[]={0xB0,0x01,0xC3};
    auto** slots=reinterpret_cast<void**>(image+kClingFilter);
    if(!Readable(slots-1,7*sizeof(void*)) || slots[1]!=image+kClingAsk || slots[5]!=image+0x541CD0 ||
       std::memcmp(image+kClingAsk,ask,sizeof(ask))!=0 || std::memcmp(image+0x541CD0,has,sizeof(has))!=0 ||
       std::memcmp(image+kClingAdd,add,sizeof(add))!=0)return false;
    std::memcpy(clingFilter,slots-1,sizeof(clingFilter));
    clingFilter[2]=reinterpret_cast<void*>(&ClingAsks);
    clingReady=InstallClingMove(changed);
    return clingReady;
}

#include "hector_walk.inc"

void Tick(void* self) noexcept {
    hector::Config cfg;
    const bool marked=ReadConfig(self,cfg);
    const ObjRef ref=ObjRef::Of(self);
    if(!marked || !ref.ctrl) {
        std::lock_guard<std::mutex> hold(tableLock);
        const auto it=table.find(self);
        if(it!=table.end()) {
            if(it->second.dead)return;   // keep a corpse's tombstone
            StopGatling(it->second,16);
            table.erase(it);
        }
        return;
    }
    auto* raw=static_cast<char*>(self);
    const bool destroyed=raw[kDestroyedAt]!=0;
    const float hp=*reinterpret_cast<const float*>(raw+edf41c::kDurabilityAt);
    const bool dead=destroyed || hp<=0.0f;
    float target[3];
    const bool controlled=!dead && EnemyControlTargetActive(self);
    const bool have=!dead && (controlled ? EnemyControlWeaponAim(self,target) : TargetOf(self,target));
    const ULONGLONG now=GetTickCount64();
    const bool localSdk=(sdkEnabled || hectorNative::isNative(self)) && !InSession();
    std::lock_guard<std::mutex> hold(tableLock);
    auto cached=table.find(self);
    if(cached!=table.end() && !hector::CacheMatches(cached->second.ref.ctrl,ref.ctrl,marked)) {
        StopGatling(cached->second,16);
        table.erase(cached);
    }
    Entry* e=Find(self);
    if(!e) {
        e=&table[self];
        e->native=hectorNative::isNative(self);
        if(!dead)WalkOnGround(self);
        e->ref=ref;
        e->cfg=cfg;
        const auto seed=reinterpret_cast<std::uintptr_t>(self)^(now*0x9E3779B97F4A7C15ull);
        e->rng.Seed(seed);   // with a controller too: the shots' scatter and the head draw from it
        if(localSdk && !dead)StartController(self,*e,seed);
        if(!dead) {
            if(!e->controller.use([&](auto& logic,auto){e->cycle=logic.movement();})){
                e->cycle=hector::Begin(cfg,e->rng);
            }
            Log("EDF41AI hector %p: ranges %.0f/%.0f same=%d ai=%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f first counter %d retreat %d stop radius %.1f",self,
                cfg.range[0],cfg.range[1],cfg.sameWeapon ? 1 : 0,cfg.dwellBase,cfg.dwellRand,cfg.retreatBase,cfg.retreatRand,cfg.closeIn,
                cfg.stopMin,cfg.stopMax,e->cycle.counter,e->cycle.retreatLeft,e->cycle.stopRadius);
        }
    }
    if(dead) {
        // The corpse keeps its entry until the engine destroys it: no controller restart,
        // no movement or facing command, and the stale sweep must not recycle it.
        if(e->controller)e->controller.reset();
        e->intent={};
        e->haveTarget=false;
        auto* command=reinterpret_cast<float*>(raw+kWalkVectorAt);
        auto* facing=reinterpret_cast<float*>(raw+0x12A0);
        command[0]=command[1]=command[2]=command[3]=0.f;
        facing[0]=facing[1]=0.f;
        e->last=now;
        return;
    }
    if(e->controller && !localSdk){
        e->controller.reset();
        e->rng.Seed(now^reinterpret_cast<std::uintptr_t>(self));
    }
    e->intent={};
    e->last=now;
    ++e->tick;
    e->haveTarget=have;
    float dist3d=0.f;
    if(have) {
        e->target[0]=target[0]; e->target[1]=target[1]; e->target[2]=target[2];
        e->dist=FlatDistance(self,target);
        dist3d=Distance3D(self,target);
    }
    if(!controlled)e->controller.use([&](auto& logic,auto id){
        e->intent=logic.tick(id,e->tick,true,have,have?e->dist:0.f,false,have?dist3d:-1.f);
        e->cycle=logic.movement();
        if(e->native && e->intent.simulated)
            e->weapons.advance(logic,id,e->tick,have,e->dist);
    });
    if(have) {
        const hector::Event ev=controlled ? hector::Event::None :
            e->controller ? e->intent.event : hector::Step(e->cycle,e->cfg,e->rng,e->dist,dist3d);
        if(ev==hector::Event::BackoffStart)
            Log("EDF41AI backoff start %p dist %.1f stop radius %.1f walks backward for %d frames",self,e->dist,e->cycle.stopRadius,e->cycle.retreatLeft+1);
        else if(ev==hector::Event::BackoffEnd)
            Log("EDF41AI backoff end %p dist %.1f next counter %d retreat %d stop radius %.1f",self,e->dist,e->cycle.counter,e->cycle.retreatLeft,e->cycle.stopRadius);
    }
    if(e->native){
        auto* command=reinterpret_cast<float*>(raw+kWalkVectorAt);
        auto* facing=reinterpret_cast<float*>(raw+0x12A0);
        command[0]=command[1]=command[2]=command[3]=0.f;
        facing[0]=facing[1]=0.f;
        const float* pos=reinterpret_cast<const float*>(raw+kPosAt);
        float goal[3]{};
        const bool fights=e->intent.simulated && have && e->dist>1.e-5f;
        auto* explorer=*reinterpret_cast<unsigned char* const*>(raw+0x4A8);
        const float* point=reinterpret_cast<const float*>(raw+0x4C0);
        const bool routePoint=explorer && *reinterpret_cast<const unsigned char*>(raw+0x4D0) &&
            std::isfinite(point[0]+point[1]+point[2]);
        const hector::Drive drive=hector::Choose(routePoint,fights,e->intent.walk,
            *reinterpret_cast<const float*>(raw+0x4B8));
        const bool walks=drive.goal!=hector::Goal::None && drive.speed>0.f;
        const float detour=e->unstick.Step(pos[0],pos[2],walks ? hector::CountedSpeed(drive.speed,hectorWalk::Asked(self)) : 0.f);
        if(e->unstick.detour==hector::kDetourFrames-1 && e->detours++<4)
            Log("EDF41AI hector %p is held at %.0f %.0f: detour %d",self,pos[0],pos[2],e->unstick.tries);
        if(explorer)TurnExplorer(explorer,drive.backward);
        const float speed=drive.backward ? -drive.speed : drive.speed;
        const bool go=drive.goal!=hector::Goal::None;
        if(drive.goal==hector::Goal::Route) {
            goal[0]=point[0]; goal[1]=point[1]; goal[2]=point[2];
            if(!e->routeDriven) {
                e->routeDriven=true;
                Log("HSDK route drives %p: the mission's explorer owns the movement (fights=%d speed=%g)",self,fights ? 1 : 0,drive.speed);
            }
        } else if(go) {
            goal[0]=target[0]; goal[1]=target[1]; goal[2]=target[2];
        }
        if(go) {
            const float dx=goal[0]-pos[0],dz=goal[2]-pos[2];
            const float bodyYaw=*reinterpret_cast<const float*>(raw+0x1444);
            const float accYaw=*reinterpret_cast<const float*>(raw+0x1454);
            const float len=std::sqrt(dx*dx+dz*dz);
            if(std::isfinite(bodyYaw) && std::isfinite(accYaw) && std::isfinite(len) && len>1.e-5f){
                // +0x12A4 is the yaw channel and +0x12A0 the pitch one: FaceTarget (0x33E840, 0x33E8D1..0x33E946)
                // computes atan2(dx, dz) - +0x1454 (target yaw accumulator), wraps to [-pi, pi] and clamps to +/-0.1.
                const float turn=(drive.faceAway ? hector::kPi : 0.f)+(walks ? detour : 0.f);
                const float yawErr=std::remainder(std::atan2(dx,dz)+turn-accYaw,2.0f*hector::kPi);
                facing[0]=0.f;
                facing[1]=(std::max)(-0.1f,(std::min)(0.1f,yawErr));
                // +0x1290 is in the body's LOCAL frame, not world space: MoveTo (0x33E3B0, 0x33E48E..0x33E4E7) rotates
                // (goal - pos) by -bodyYaw (+0x1444), and 0x53D560 (0x53D89C) rotates +0x1290 by +bodyYaw back to world.
                // Basis from 0x4CD10: xax = (cos y, 0, -sin y), zax = (sin y, 0, cos y).
                // 4.1 0x22389E..0x2238BF: along the body's own facing, forward or (backing off) backward, never sideways.
                command[0]=0.f;
                command[2]=speed;
            }
        }
    }
    // Both paths: our fresh class and the native Berserker shell, so the fields can be compared.
    if((e->tick%120)==0 && e->diagTicks<50) {
        ++e->diagTicks;
        float player[3]{};
        const bool playerOk=edf41c::NearestPlayer(reinterpret_cast<const float*>(raw+kPosAt),player);
        const auto* path=*reinterpret_cast<const unsigned char* const*>(raw+0x4A8);
        const bool pathOk=path && Readable(path,0x34);
        Log("HSDK drive %p native=%d have=%d sim=%d cmd=%g,%g yaw=%g move=%u face=%u gait=%x vel=%g,%g tgt=%p id=%d enc=%u weak=%p rvalid=%u hp=%g state=%u dist=%g tpos=%g,%g,%g player=%d,%g pos=%g,%g zax=%g,%g acc=%g,%g path=%p dir=%d node=%d pick=%p/%p speed=%g",
            self,e->native ? 1 : 0,have ? 1 : 0,e->intent.simulated ? 1 : 0,
            *reinterpret_cast<const float*>(raw+kWalkVectorAt),*reinterpret_cast<const float*>(raw+kWalkVectorAt+8),
            *reinterpret_cast<const float*>(raw+0x12A4),
            e->moveCalls,e->faceCalls,e->gaitOverrides,
            reinterpret_cast<const float*>(raw+kEasedVelocityAt)[0],reinterpret_cast<const float*>(raw+kEasedVelocityAt)[2],
            *reinterpret_cast<void* const*>(raw+0x340),*reinterpret_cast<const int*>(raw+0x338),
            *reinterpret_cast<const unsigned char*>(raw+0x4A0),*reinterpret_cast<void* const*>(raw+0x528),
            *reinterpret_cast<const unsigned char*>(raw+0x4D0),
            *reinterpret_cast<const float*>(raw+edf41c::kDurabilityAt),
            *reinterpret_cast<const unsigned char*>(raw+0x12D0),
            e->dist,e->target[0],e->target[1],e->target[2],playerOk ? 1 : 0,
            playerOk ? FlatDistance(self,player) : -1.0f,
            reinterpret_cast<const float*>(raw+kPosAt)[0],reinterpret_cast<const float*>(raw+kPosAt)[2],
            reinterpret_cast<const float*>(raw+kAxisZAt)[0],reinterpret_cast<const float*>(raw+kAxisZAt)[2],
            reinterpret_cast<const float*>(raw+0x1440)[0],reinterpret_cast<const float*>(raw+0x1440)[1],
            path,pathOk ? *reinterpret_cast<const int*>(path+0x30) : -1,pathOk ? *reinterpret_cast<const int*>(path+0x18) : -1,
            *reinterpret_cast<void* const*>(raw+0x518),*reinterpret_cast<void* const*>(raw+0x520),
            *reinterpret_cast<const float*>(raw+0x4B8));
        hectorWalk::Report(self);
    }
}

// Whether gun `i` of the owner attacks now: the class's own gate for its per-gun aim (0x34F913..0x34F94E).
bool Attacking(const void* owner,int i) noexcept {
    const char* base=static_cast<const char*>(owner);
    void* const* guns=*reinterpret_cast<void* const* const*>(base+kGunsAt);
    const std::uint64_t count=*reinterpret_cast<const std::uint64_t*>(base+kGunCountAt);
    if(!guns || count!=hector::kArms || !Readable(guns,sizeof(void*)*2*hector::kArms))return false;
    const char* control=static_cast<const char*>(guns[2*i]);
    if(!control || !Readable(control,sizeof(void*)))return false;
    const char* battery=*reinterpret_cast<const char* const*>(control);
    if(!battery || !Readable(battery,kBatteryLeftAt+4))return false;
    const std::uint32_t flags=*reinterpret_cast<const std::uint32_t*>(battery+kBatteryFlagsAt);
    const std::uint32_t left=*reinterpret_cast<const std::uint32_t*>(battery+kBatteryLeftAt);
    const std::uint32_t v=(flags&1u) && left==0 ? *reinterpret_cast<const std::uint32_t*>(battery+kBatteryCountAt) : left;
    return v!=0;
}

bool Finite16(const float* m) noexcept {
    for(int i=0;i<16;++i)
        if(!std::isfinite(m[i]))return false;
    return true;
}

// The arm's weapon pose (its own CAS clips, hector::StepOpenClose / StepRoll): the animated bones' locals, then the world of
// every bone below the arm from its parent's (the arm's world is already the aimed one). Bones come after their parents in
// the model (mdb.insert_bone); one that does not keeps the moved world.
// 301 cannon's charge light: on while the arm's battery charges, off when it fires or the attack goes (4.1 0x2259A0 mode 1,
// stopped on leaving the charge state 0x225AAB).
void StartBodyGlow(void* self,Entry& e) noexcept {
    if(!e.native || e.glowStarted)return;
    char* model=static_cast<char*>(self)+kModelAt;
    char* players=Readable(model+kMatPlayersAt,8) ? *reinterpret_cast<char**>(model+kMatPlayersAt) : nullptr;
    const auto slots=players && Readable(players+kMatCountAt,4) ? *reinterpret_cast<const std::uint32_t*>(players+kMatCountAt) : 0u;
    if(slots==0)return;
    e.glowStarted=true;
    // EDF41.exe 0x21F062: play body material_animation slot 0 in mode 2 (looping) from spawn so
    // Hectors don't stay stuck on their static bind-pose light0/light1_color (e.g. 401 blue=2.0).
    reinterpret_cast<void(__fastcall*)(void*,std::uint32_t,std::int32_t)>(image+kMatPlay)(model,0u,2);
    Log("HSDK glow start %p slots=%u",self,slots);
}

void ChargeLight(void* self,Entry& e,int i) noexcept {
    Entry::ArmAnim& a=e.anim[i];
    if(a.lightSlot<0)return;
    bool charging=e.native && e.weapons.arm[i].charge>0;
    const char* base=static_cast<const char*>(self);
    void* const* guns=e.native?nullptr:*reinterpret_cast<void* const* const*>(base+kGunsAt);
    if(guns && *reinterpret_cast<const std::uint64_t*>(base+kGunCountAt)==hector::kArms && Readable(guns,sizeof(void*)*2*hector::kArms)) {
        const char* control=static_cast<const char*>(guns[2*i]);
        const char* battery=control && Readable(control,sizeof(void*)) ? *reinterpret_cast<const char* const*>(control) : nullptr;
        if(battery && Readable(battery,kBatteryChargeAt+4))
            charging=*reinterpret_cast<const std::int32_t*>(battery+kBatteryChargeAt)>0;
    }
    char* model=static_cast<char*>(self)+kModelAt;
    if(charging && !a.lit) {
        reinterpret_cast<void(__fastcall*)(void*,std::uint32_t,std::int32_t)>(image+kMatPlay)(model,static_cast<std::uint32_t>(a.lightSlot),1);
        a.lit=true;
    } else if(!charging && a.lit) {
        reinterpret_cast<void(__fastcall*)(void*,std::uint32_t)>(image+kMatStop)(model,static_cast<std::uint32_t>(a.lightSlot));
        a.lit=false;
    }
}

void PoseWeapon(Entry& e,int i,char* recs,std::int64_t count,bool attacking) noexcept {
    Entry::ArmAnim& a=e.anim[i];
    if(a.kind==hector::WeaponKind::None)return;
    const int nb=static_cast<int>(a.bone.size());
    int which=2;
    float time=0.0f;
    if(a.kind==hector::WeaponKind::OpenClose) {
        const auto prevPhase=a.oc.phase;
        which=hector::StepOpenClose(a.oc,attacking,ClipOf(a.clip[0]).Length(),ClipOf(a.clip[1]).Length(),time);
        if(e.native && a.oc.phase!=prevPhase && e.arm[i]>=0 && e.arm[i]<count) {
            const float* armWorld=reinterpret_cast<const float*>(recs+static_cast<std::size_t>(e.arm[i])*kBoneSize+kBoneWorldAt);
            if(Finite16(armWorld)) {
                const wchar_t* cue=nullptr;
                if(a.oc.phase==hector::OpenClose::Phase::Opening)
                    cue=e.fx[i].kind==1 ? L"en_Hector_weaponCannon_open" : e.fx[i].kind==2 ? L"en_Hector_weaponLauncher_open" : nullptr;
                else if(a.oc.phase==hector::OpenClose::Phase::Closing)
                    cue=e.fx[i].kind==1 ? L"en_Hector_weaponCannon_close" : e.fx[i].kind==2 ? L"en_Hector_weaponLauncher_close" : nullptr;
                if(cue)edf41c::PlayCue(cue,armWorld+12,nullptr,{.8913f,1,1,60,50});
            }
        }
    } else
        time=hector::StepRoll(a.roll,attacking,ClipOf(a.clip[2]).Length());
    const hector::Clip clip=ClipOf(a.clip[which]);
    std::vector<int> changed;
    for(const int b:e.below[i]) {
        char* rec=recs+static_cast<std::size_t>(b)*kBoneSize;
        const std::int32_t parent=*reinterpret_cast<const std::int32_t*>(rec+kBoneParentAt);
        if(parent<0 || parent>=count || parent>=b)continue;
        int k=-1;
        for(int j=0;j<nb;++j)
            if(a.bone[static_cast<std::size_t>(j)]==b)k=j;
        const bool underChanged=std::find(changed.begin(),changed.end(),parent)!=changed.end();
        if(k<0 && !underChanged)continue;
        float local[16],world[16];
        if(k>=0) {
            float pose[hector::kKeyFloats];
            hector::SamplePose(clip,nb,k,time,which==2,pose);
            hector::PoseMatrix(pose,local);
        } else {
            std::memcpy(local,rec+kBoneLocalAt,sizeof(local));
        }
        hector::Mul4(local,reinterpret_cast<const float*>(recs+static_cast<std::size_t>(parent)*kBoneSize+kBoneWorldAt),world);
        if(!Finite16(local) || !Finite16(world))continue;
        if(k>=0)std::memcpy(rec+kBoneLocalAt,local,sizeof(local));
        std::memcpy(rec+kBoneWorldAt,world,sizeof(world));
        changed.push_back(b);
    }
}

// The world's gravity in m/s^2, read as the bullet core reads it (EDF.dll 0x231E7B..0x231E8E).
bool WorldGravity(float* out) noexcept {
    const char* system=Readable(image+0x20B2958,8) ? *reinterpret_cast<char* const*>(image+0x20B2958) : nullptr;
    if(!system || !Readable(system+0x68,8))return false;
    char* world=*reinterpret_cast<char* const*>(system+0x68);
    if(!world || !Readable(world+0x20,8))return false;
    void* const* vtable=*reinterpret_cast<void* const* const*>(world+0x20);
    if(!vtable || !Readable(vtable,8))return false;
    const float* g=reinterpret_cast<const float*(__fastcall*)(void*)>(vtable[0])(world+0x20);
    if(!g || !Readable(g,12))return false;
    std::memcpy(out,g,12);
    return std::isfinite(out[0]+out[1]+out[2]);
}
// Who fires, at the level the mission gave it.
hector41::Actor Shooter(const void* self,const Entry& e) noexcept {
    auto actor=e.source;
    if(actor.dynamic)actor=actor.bind(*reinterpret_cast<const float*>(static_cast<const char*>(self)+edf41c::kRawLevelAt));
    if(!actor.generation){
        actor=e.identity;
        actor.scale=edf41c::LevelS(self);
    }
    return actor;
}
// The launch velocity of the 301 cannon's lob from `from` to the target. false: not that weapon, or no arc.
bool PlasmaLob(const void* self,const Entry& e,int arm,const float* from,float* velocity) noexcept {
    if(!e.native || !e.haveTarget || e.weapons.arm[arm].program.code!='C')return false;
    const auto actor=Shooter(self,e);
    if(actor.generation!=301)return false;
    const auto spec=hector41::flight(301,'C',actor.scale);
    float gravity[3];
    return spec.life && WorldGravity(gravity) &&
        hector41::lob(from,e.target,spec.speed,hector41::kPlasmaGravity,gravity,velocity);
}
// The arms' aim, after the base update (see the header). Call with tableLock held.
void AimArms(void* self,Entry& e) noexcept {
    char* skel=static_cast<char*>(self)+kSkeletonAt;
    if(!Readable(skel,0x28))return;
    char* recs=*reinterpret_cast<char**>(skel+0x10);
    const std::int64_t count=*reinterpret_cast<const std::int64_t*>(skel+0x20);
    if(!recs || count<=0 || count>1024 || !Readable(recs,static_cast<std::size_t>(count)*kBoneSize))return;
    const auto parentOf=[&](std::int64_t b) { return *reinterpret_cast<const std::int32_t*>(recs+b*kBoneSize+kBoneParentAt); };
    if(!e.bonesTried) {
        e.bonesTried=true;
        if(reaction) {
            e.chest=edf41c::BoneIndex(skel,L"chest");
            if(e.chest>=0 && e.chest<count) {
                e.waist=parentOf(e.chest);
                for(int b=0;b<count;++b) {
                    auto p=parentOf(b);
                    bool inUpper=false;
                    for(int guard=0;p>=0 && p<count && guard<256;++guard,p=parentOf(p)) {
                        if(p==e.chest) { e.upper.push_back(b); inUpper=true; break; }
                    }
                    if(!inUpper && b!=e.chest && e.waist>=0 && e.waist<count) {
                        p=parentOf(b);
                        for(int guard=0;p>=0 && p<count && guard<256;++guard,p=parentOf(p)) {
                            if(p==e.waist) { e.lower.push_back(b); break; }
                        }
                    }
                }
            }
            Log("EDF41AI H3 actor=%p chest=%d children=%zu waist=%d lower=%zu",self,e.chest,e.upper.size(),e.waist,e.lower.size());
        }
        const wchar_t* names[hector::kArms]={L"arms_l",L"arms_r"};
        const wchar_t* pivots[hector::kArms]={L"shoulder_l1",L"shoulder_r1"};
        for(int i=0;i<hector::kArms;++i) {
            e.arm[i]=edf41c::BoneIndex(skel,names[i]);
            e.pivot[i]=edf41c::BoneIndex(skel,pivots[i]);
            e.below[i].clear();
            if(e.arm[i]<0)continue;
            for(std::int64_t b=0;b<count;++b) {                // every bone whose parent chain passes the shoulder
                std::int64_t p=parentOf(b);
                for(int guard=0;p>=0 && p<count && guard<256;++guard,p=parentOf(p))
                    if(p==e.pivot[i]) { e.below[i].push_back(static_cast<int>(b)); break; }
            }
            if(std::find(e.below[i].begin(),e.below[i].end(),e.arm[i])==e.below[i].end())e.pivot[i]=-1;   // not our skeleton
        }
        Log("EDF41AI hector %p arms %d on %d (%zu below) / %d on %d (%zu below)",self,e.arm[0],e.pivot[0],e.below[0].size(),
            e.arm[1],e.pivot[1],e.below[1].size());
    }
    if(!e.animRead) {
        e.animRead=true;
        if(AnimReady())ReadAnim(self,e,skel);
    }
    const bool dead=*reinterpret_cast<const std::uint8_t*>(static_cast<char*>(self)+kDestroyedAt)!=0;
    // Apply damped recoil to the waist/legs first so the legs visibly bend/compress on hit (EDF4.1).
    if(reaction && e.waist>=0 && e.waist<count) {
        char* waistRec=recs+e.waist*kBoneSize;
        const int wp=parentOf(e.waist);
        auto* wLocal=reinterpret_cast<float*>(waistRec+kBoneLocalAt);
        auto* wWorld=reinterpret_cast<float*>(waistRec+kBoneWorldAt);
        if(wp>=0 && wp<count && Finite16(wLocal) && Finite16(wWorld)) {
            const auto* rootWorld=reinterpret_cast<const float*>(recs+wp*kBoneSize+kBoneWorldAt);
            if(!e.waistApplied || std::memcmp(wLocal,e.waistWritten,64)!=0)
                std::memcpy(e.waistBase,wLocal,64);
            float wBase[16];
            hector::Mul4(e.waistBase,rootWorld,wBase);
            if(dead) {
                if(e.waistApplied)std::memcpy(wLocal,e.waistBase,64);
                e.waistApplied=false;
            } else if(Finite16(wBase) && (e.response.active || e.waistApplied)) {
                const hector::Response legResp=hector_recoil::DampWaist(e.response);
                float wPivot[3]={wBase[12],wBase[13],wBase[14]};
                float wMove[16],wTarget[16],wInv[16],wDelta[16],wInvP[16],wNext[16];
                legResp.transform(wPivot,wMove);
                hector::Mul4(wBase,wMove,wTarget);
                if(Finite16(wTarget) && hector::InverseAffine(wWorld,wInv) && hector::InverseAffine(rootWorld,wInvP)) {
                    hector::Mul4(wInv,wTarget,wDelta);
                    hector::Mul4(wTarget,wInvP,wNext);
                    if(Finite16(wDelta) && Finite16(wNext)) {
                        for(int child:e.lower)if(child>=0 && child<count) {
                            auto* m=reinterpret_cast<float*>(recs+child*kBoneSize+kBoneWorldAt);
                            float result[16];
                            hector::Mul4(m,wDelta,result);
                            if(Finite16(result))std::memcpy(m,result,64);
                        }
                        if(e.chest>=0 && e.chest<count) {
                            auto* cm=reinterpret_cast<float*>(recs+e.chest*kBoneSize+kBoneWorldAt);
                            float result[16];
                            hector::Mul4(cm,wDelta,result);
                            if(Finite16(result))std::memcpy(cm,result,64);
                            for(int child:e.upper)if(child>=0 && child<count) {
                                auto* m=reinterpret_cast<float*>(recs+child*kBoneSize+kBoneWorldAt);
                                float r2[16];
                                hector::Mul4(m,wDelta,r2);
                                if(Finite16(r2))std::memcpy(m,r2,64);
                            }
                        }
                        std::memcpy(wWorld,wTarget,64);
                        std::memcpy(wLocal,e.response.active ? wNext : e.waistBase,64);
                        std::memcpy(e.waistWritten,wLocal,64);
                        e.waistApplied=e.response.active;
                    }
                }
            }
        }
    }
    // Build the upper-body pose before arm aiming, shield geometry and muzzle FX.
    // Preserve the animated local even on frames when CAS skips the chest.
    if(reaction && e.chest>=0 && e.chest<count) {
        char* chest=recs+e.chest*kBoneSize;
        const int parent=parentOf(e.chest);
        auto* local=reinterpret_cast<float*>(chest+kBoneLocalAt);
        auto* world=reinterpret_cast<float*>(chest+kBoneWorldAt);
        e.centreValid=false;
        if(parent>=0 && parent<count && Finite16(local) && Finite16(world)) {
            const auto* waist=reinterpret_cast<const float*>(recs+parent*kBoneSize+kBoneWorldAt);
            if(!e.chestApplied || std::memcmp(local,e.chestWritten,64)!=0)
                std::memcpy(e.chestBase,local,64);
            const float* const bx=reinterpret_cast<const float*>(static_cast<char*>(self)+kAxisXAt);
            const float* const bz=reinterpret_cast<const float*>(static_cast<char*>(self)+kAxisZAt);
            const float dx=e.target[0]-world[12],dy=e.target[1]-world[13],dz=e.target[2]-world[14];
            const float to[3]={dx*bx[0]+dy*bx[1]+dz*bx[2],0.f,dx*bz[0]+dy*bz[1]+dz*bz[2]};
            e.chestAim.Step(!dead && e.native && e.haveTarget && std::isfinite(to[0]+to[2]) &&
                (e.weapons.arm[0].active() || e.weapons.arm[1].active()),to);
            const bool turned=std::fabs(e.chestAim.yaw)>1.e-4f;
            float base[16],aimed[16];
            {
                float rot[16];
                hector::AimRotation(hector::ArmAim{0.f,e.chestAim.yaw,0.f},rot);
                hector::TurnLocal(e.chestBase,rot,aimed);
            }
            hector::Mul4(aimed,waist,base);
            e.centreValid=Finite16(base) && !dead;
            std::memcpy(e.centre,base+12,12);
            if(dead) {
                if(e.chestApplied)std::memcpy(local,e.chestBase,64);
                e.chestApplied=false;
            } else if(e.centreValid && (e.response.active || turned || e.chestApplied)) {
                float move[16],target[16],inverse[16],delta[16],invParent[16],next[16];
                std::memcpy(target,base,sizeof(target));
                if(e.response.active) {
                    e.response.transform(e.centre,move);
                    hector::Mul4(base,move,target);
                }
                if(Finite16(target) && hector::InverseAffine(world,inverse) && hector::InverseAffine(waist,invParent)) {
                    hector::Mul4(inverse,target,delta);
                    hector::Mul4(target,invParent,next);
                    if(Finite16(delta) && Finite16(next)) {
                        for(int child:e.upper)if(child>=0 && child<count) {
                            auto* m=reinterpret_cast<float*>(recs+child*kBoneSize+kBoneWorldAt);
                            float result[16];
                            hector::Mul4(m,delta,result);
                            if(Finite16(result))std::memcpy(m,result,64);
                        }
                        std::memcpy(world,target,64);
                        std::memcpy(local,e.response.active?next:turned?aimed:e.chestBase,64);
                        std::memcpy(e.chestWritten,local,64);
                        e.chestApplied=e.response.active || turned;
                        if(e.response.active && e.poseSamples<8) {
                            ++e.poseSamples;
                            Log("EDF41AI H3 pose actor=%p tick=%llu shift=%g,%g,%g yaw=%g",self,e.tick,
                                world[12]-base[12],world[13]-base[13],world[14]-base[14],e.response.yaw);
                        }
                    }
                }
            }
        }
    }
    for(int i=0;i<hector::kArms;++i) {
        const int bone=e.pivot[i],weapon=e.arm[i];
        if(bone<0 || bone>=count || weapon<0 || weapon>=count)continue;
        char* rec=recs+static_cast<std::size_t>(bone)*kBoneSize;
        const std::int32_t parent=parentOf(bone);
        float cur[16];
        std::memcpy(cur,rec+kBoneLocalAt,sizeof(cur));
        if(!Finite16(cur) || parent<0 || parent>=count)continue;
        if(!(e.haveWritten[i] && std::memcmp(cur,e.written[i],sizeof(cur))==0))std::memcpy(e.base[i],cur,sizeof(cur));
        if(dead) {                                          // the ragdoll has it: leave the animation's pose
            if(e.haveWritten[i])std::memcpy(rec+kBoneLocalAt,e.base[i],sizeof(cur));
            e.haveWritten[i]=false;
            e.aim[i]=hector::ArmAim{};
            continue;
        }
        float parentWorld[16],rot[16],local[16],world[16],built[16],inv[16],move[16],held[16];
        std::memcpy(parentWorld,recs+static_cast<std::size_t>(parent)*kBoneSize+kBoneWorldAt,sizeof(parentWorld));
        std::memcpy(built,rec+kBoneWorldAt,sizeof(built));
        if(!Finite16(parentWorld) || !Finite16(built) || !hector::InverseAffine(built,inv))continue;
        // The arm as it is turned now: where the weapon is and where it points.
        const auto turn=[&]() {
            hector::AimRotation(e.aim[i],rot);
            hector::TurnLocal(e.base[i],rot,local);
            hector::Mul4(local,parentWorld,world);
            hector::Mul4(inv,world,move);                   // the arm as built -> the arm as aimed, for the bones below
        };
        turn();
        hector::Mul4(reinterpret_cast<const float*>(recs+static_cast<std::size_t>(weapon)*kBoneSize+kBoneWorldAt),move,held);
        const bool attacking=e.haveTarget && (e.native?e.weapons.arm[i].active():Attacking(self,i));
        float forward[3],to[3];
        std::memcpy(world,parentWorld,sizeof(world));
        std::memcpy(world+12,held+12,3*sizeof(float));      // the chest's axes at the weapon
        const float ahead[3]={held[12]+held[8],held[13]+held[9],held[14]+held[10]};
        hector::InFrame(world,ahead,forward);
        float aimAt[3]={e.target[0],e.target[1],e.target[2]},velocity[3];
        if(attacking && Finite16(held) && PlasmaLob(self,e,i,held+12,velocity))
            for(int k=0;k<3;++k)aimAt[k]=held[12+k]+velocity[k]*100.f;   // the barrel rises to the lob (22AA90)
        hector::InFrame(world,aimAt,to);
        hector::StepAim(e.aim[i],attacking && Finite16(held),i,forward,to);
        turn();
        if(!Finite16(world) || !Finite16(move))continue;
        for(const int b:e.below[i]) {
            float* w=reinterpret_cast<float*>(recs+static_cast<std::size_t>(b)*kBoneSize+kBoneWorldAt);
            float moved[16];
            hector::Mul4(w,move,moved);
            if(Finite16(moved))std::memcpy(w,moved,sizeof(moved));
        }
        std::memcpy(rec+kBoneWorldAt,world,sizeof(world));
        PoseWeapon(e,i,recs,count,attacking);
        std::memcpy(rec+kBoneLocalAt,local,sizeof(local));
        std::memcpy(e.written[i],local,sizeof(local));
        e.haveWritten[i]=true;
    }
}

// The gatling's firing sound as the game owns loops: one held instance per arm while the burst
// lasts, moved to the arm and stopped at the burst's end. Never one new instance per round.
void GatlingLoop(void* self,Entry& e) noexcept {
    if(!e.native)return;
    char* skel=static_cast<char*>(self)+kSkeletonAt;
    for(int i=0;i<hector::kArms;++i) {
        const auto& state=e.weapons.arm[i];
        const bool want=state.program.code=='G' && state.active();
        edf41c::SoundHandle& handle=e.gatling[i];
        if(!want) {
            if(handle.instance && SoundPlaying(handle))edf41c::StopSound(handle,20);
            handle={};
            e.gatlingHeld[i]=false;
            continue;
        }
        float m[16];
        const bool haveBone=e.arm[i]>=0 && edf41c::BoneMatrix(skel,e.arm[i],m) && Finite16(m);
        const float* at=haveBone ? m+12 : reinterpret_cast<const float*>(static_cast<char*>(self)+kPosAt);
        if(!e.gatlingHeld[i]) {
            e.gatlingHeld[i]=true;
            edf41c::PlayCue(L"en_Hector_weaponGatling_fire",at,&handle,{.7079f,1,1,50,50});
        } else if(SoundPlaying(handle)) {
            edf41c::MoveSound(handle,at);
        }
    }
}

// The MSVC x64 RTTI name of an object's class (vtable[-1] -> complete object locator -> type
// descriptor), or null. Resolves against the COL's own module base (col - pSelf) so classes in
// both EDF.dll and EDF41Compatibility.dll report their real name. Read only, every step guarded.
const char* ClassName(const void* object) noexcept {
    if(!object || !Readable(object,sizeof(void*)))return nullptr;
    const void* vt=*reinterpret_cast<void* const*>(object);
    if(!vt || !Readable(static_cast<const char*>(vt)-8,8))return nullptr;
    const void* col=*reinterpret_cast<void* const*>(static_cast<const char*>(vt)-8);
    if(!col || !Readable(col,0x18))return nullptr;
    const auto* colBytes=static_cast<const char*>(col);
    const std::uint32_t signature=*reinterpret_cast<const std::uint32_t*>(colBytes);
    const std::uint32_t td=*reinterpret_cast<const std::uint32_t*>(colBytes+0xC);
    const std::uint32_t selfRva=*reinterpret_cast<const std::uint32_t*>(colBytes+0x14);
    if(!td)return nullptr;
    const char* moduleBase=(signature==1 && selfRva) ? (colBytes-selfRva) : reinterpret_cast<const char*>(image);
    const char* p=moduleBase+td;
    if(!Readable(p,0x40))return nullptr;
    for(std::size_t at=0;at+3<0x30;++at)
        if(p[at]=='.' && p[at+1]=='?' && p[at+2]=='A')return p+at;
    return nullptr;
}

// One complete snapshot of an object, our class and the native Berserker shell alike: every
// field this bridge reads or may need when an enemy is ported to another class. Reads past
// 0x16F0 are guarded (Readable): on the native class they may belong to another allocation.
void NavProbe(void* self,Entry& e) noexcept {
    auto* raw=static_cast<char*>(self);
    auto q=[&](std::size_t off) noexcept { return Readable(raw+off,8) ? *reinterpret_cast<void* const*>(raw+off) : nullptr; };
    auto f=[&](std::size_t off) noexcept { return Readable(raw+off,4) ? *reinterpret_cast<const float*>(raw+off) : 0.0f; };
    auto i=[&](std::size_t off) noexcept { return Readable(raw+off,4) ? *reinterpret_cast<const int*>(raw+off) : 0; };
    auto u=[&](std::size_t off) noexcept { return Readable(raw+off,1) ? static_cast<unsigned>(*reinterpret_cast<const unsigned char*>(raw+off)) : 0u; };
    auto u64=[&](std::size_t off) noexcept { return Readable(raw+off,8) ? *reinterpret_cast<const unsigned long long*>(raw+off) : 0ull; };
    const void* route=q(0x4A8);
    if(route && !e.routeSeen) {
        e.routeSeen=true;
        Log("HSDK nav %p native=%d route explorer %p assigned",self,e.native ? 1 : 0,route);
    }
    if(e.navLogged)return;
    e.navLogged=true;
    int character=-1;
    for(std::size_t at=0;at+sizeof(void*)<=0x16F0;at+=sizeof(void*))
        if(*reinterpret_cast<void* const*>(raw+at)==image+0x1768428) { character=static_cast<int>(at); break; }
    const void* routeVt=route && Readable(route,8) ? *reinterpret_cast<void* const*>(route) : nullptr;
    const char* name=ClassName(raw);
    const char* routeName=route ? ClassName(route) : nullptr;
    const void* picked=q(0x518);
    const char* pickedName=picked ? ClassName(picked) : nullptr;
    Log("HSDK dump %p native=%d name=%s vtable=%p net=%p weak=%p/%p scene=%d team=%d flags=%x bits1a=%x level=%g hp=%g/%g/%g dead=%u first=%u entry=%p",
        self,e.native ? 1 : 0,name ? name : "?",q(0),q(0x120),q(0x28),q(0x30),i(0x314),i(0x318),i(0x380),i(0x1A),
        f(0x498),f(0x2F8),f(0x2F4),f(0x2F0),u(0x2E8),u(0x2E9),static_cast<const void*>(&e));
    Log("HSDK dump %p pos=%g,%g,%g axisX=%g,%g,%g axisZ=%g,%g,%g ctl=%g,%g,%g,%g ctlFlags=%x ctlScale=%g",
        self,f(0x90),f(0x94),f(0x98),f(0x60),f(0x64),f(0x68),f(0x80),f(0x84),f(0x88),
        f(0x1120+0x20),f(0x1120+0x24),f(0x1120+0x28),f(0x1120+0x2C),i(0x1120+0x30),f(0x1120+0xB0));
    Log("HSDK dump %p tgtId=%d target=%p tgtCtrl=%p ctrl=%p player=%u enc=%u route=%p routeVt=%p routeName=%s valid=%u pt=%g,%g,%g picked=%p/%p pickedName=%s weak=%p/%p squad=%p notice=%g hear=%g weight=%g pick=%g retarget=%d/%d",
        self,i(0x338),q(0x340),q(0x348),q(0x340),u(0x354),u(0x4A0),route,routeVt,routeName ? routeName : "?",u(0x4D0),
        f(0x4C0),f(0x4C4),f(0x4C8),q(0x518),q(0x520),pickedName ? pickedName : "?",q(0x528),q(0x530),q(0x548),
        f(0x470),f(0x474),f(0x478),f(0x47C),i(0x510),i(0x514));
    Log("HSDK dump %p cas=%p main=%d players=%lld walk=%g,%g,%g,%g yaw=%g pitch=%g yawStep=%g vel=%g,%g cur=%g,%g,%g tgt=%g,%g,%g state=%u states=%d,%d,%d,%d,%d,%d,%d rates=%g,%g,%g,%g",
        self,q(0xBD0),i(0xFD0),static_cast<long long>(u64(0xBD0+0x70)),
        f(0x1290),f(0x1294),f(0x1298),f(0x129C),f(0x12A0),f(0x12A4),f(0x1320),f(0x1430),f(0x1434),
        f(0x1440),f(0x1444),f(0x1448),f(0x1450),f(0x1454),f(0x1458),u(0x12D0),
        i(0x1000),i(0x101C),i(0x1020),i(0x1024),i(0x1028),i(0x1004),i(0x1008),
        f(0xF94),f(0xF9C),f(0xFA0),f(0xFD4));
    Log("HSDK dump %p ragdoll bodies=%p n=%lld cons=%p n=%lld hk=%p world=%p mode=%d nodes=%lld flash=%u timer=%d/%d at=%g",
        self,q(0xDF8),static_cast<long long>(u64(0xE00)),q(0xE18),static_cast<long long>(u64(0xE28)),
        q(0xE38),q(0xE40),i(0xE48),static_cast<long long>(u64(0xE08)),u(0x59C),i(0x5AC),i(0x5B0),f(0x5A0));
    Log("HSDK beyond %p native=%d slot7List=%p a04=%d a10=%p a18=%p a20=%p a28=%p a38=%p a68=%g a78=%lld guns=%p gunCount=%lld character=%d",
        self,e.native ? 1 : 0,q(0x488),i(0x1A04),q(0x1A10),q(0x1A18),q(0x1A20),q(0x1A28),q(0x1A38),
        f(0x1A68),static_cast<long long>(u64(0x1A78)),q(0x1AA8),static_cast<long long>(u64(0x1AB8)),character);
}

// The torso chain against the target: body, chest and both arm bones' world yaw, so the arm
// aim (which visibly works) can be compared with the torso and the body.
void AimProbe(void* self,Entry& e) noexcept {
    if(!e.native || (e.tick%120)!=0 || e.aimTicks>=50)return;
    char* skel=static_cast<char*>(self)+kSkeletonAt;
    if(!Readable(skel,0x28))return;
    char* recs=*reinterpret_cast<char**>(skel+0x10);
    const std::int64_t count=*reinterpret_cast<const std::int64_t*>(skel+0x20);
    if(!recs || count<=0 || count>1024 || !Readable(recs,static_cast<std::size_t>(count)*kBoneSize))return;
    ++e.aimTicks;
    const auto yawOf=[&](int b,int row) noexcept {
        if(b<0 || b>=count)return 0.0f;
        const float* m=reinterpret_cast<const float*>(recs+static_cast<std::size_t>(b)*kBoneSize+kBoneWorldAt);
        return std::atan2(m[row*4+0],m[row*4+2]);
    };
    const auto* z=reinterpret_cast<const float*>(static_cast<char*>(self)+kAxisZAt);
    const auto* pos=reinterpret_cast<const float*>(static_cast<char*>(self)+kPosAt);
    const float bearing=e.haveTarget ? std::atan2(e.target[0]-pos[0],e.target[2]-pos[2]) : 0.0f;
    const float* acc=reinterpret_cast<const float*>(static_cast<char*>(self)+0x1440);
    // chest forward and arms_l/arms_r barrel forward are both bone +Z (row 2)
    Log("HSDK aim %p have=%d bearing=%g body=%g chest=%g armL=%g armR=%g acc=%g,%g",
        self,e.haveTarget ? 1 : 0,bearing,std::atan2(z[0],z[2]),yawOf(e.chest,2),yawOf(e.arm[0],2),yawOf(e.arm[1],2),acc[0],acc[1]);
}

// The one corpse transition: the engine marked the object destroyed. Stops this implementation's
// loops and hands the body to its ragdoll from its live pose (no bind/A-pose reset).
void EnterDead(void* self,Entry& e) noexcept {
    if(e.dead)return;
    e.dead=true;
    StopGatling(e,20);
    if(e.controller)e.controller.reset();
    e.weapons={};
    e.intent={};
    e.haveTarget=false;
    e.response={};
    auto* raw=static_cast<char*>(self);
    auto* ragdoll=raw+0xD80;
    const auto nodes=*reinterpret_cast<const std::size_t*>(ragdoll+0x88);
    const void* world=*reinterpret_cast<void* const*>(ragdoll+0xC0);
    if(deathRagdoll && e.native && nodes && world) {
        // Sync live skeleton world matrices -> kinematic ragdoll bodies (EDF.dll 0x6ED800),
        // then reset collision layer to 6 and activate bodies as breakable pieces (EDF4.1):
        // skip the major torso/limb root constraints so arms, legs, head, chest and waist separate.
        reinterpret_cast<void(__fastcall*)(void*)>(image+0x6ED800)(ragdoll);
        reinterpret_cast<void(__fastcall*)(void*,int)>(image+0x6E9320)(ragdoll,6);
        auto* bodies=*reinterpret_cast<char* const*>(ragdoll+0x78);
        auto* cons=*reinterpret_cast<char* const*>(ragdoll+0x98);
        const auto conCount=*reinterpret_cast<const std::size_t*>(ragdoll+0xA8);
        const hector_ragdoll::BodyIds ids{
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.waist"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.chest"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.chest_"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.head_1"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.shoulder_l1"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.shoulder_r1"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.thigh_l"),
            edf41c::RagdollBody(ragdoll,L"RagDollProxys.thigh_r")
        };
        const bool hasHkWorld=Readable(world,0x60) && *reinterpret_cast<void* const*>(static_cast<const char*>(world)+0x58)!=nullptr;
        if(hector_ragdoll::canSplit(ids,conCount,bodies!=nullptr,cons!=nullptr,hasHkWorld)) {
            auto* hkWorld=*reinterpret_cast<void* const*>(static_cast<const char*>(world)+0x58);
            const auto bodyPtr=[&](int idx) noexcept -> const void* {
                return idx>=0 && static_cast<std::size_t>(idx)<nodes ? bodies+static_cast<std::size_t>(idx)*0xC0 : nullptr;
            };
            reinterpret_cast<void(__fastcall*)(void*)>(image+0xDAC5B0)(hkWorld);
            for(std::size_t i=0;i<nodes;++i)
                reinterpret_cast<void(__fastcall*)(void*,int)>(image+0x6ED480)(bodies+i*0xC0,4);
            int broken=0;
            for(std::size_t i=0;i<conCount;++i) {
                char* con=cons+i*0x20;
                const void* a=*reinterpret_cast<void* const*>(con+0x10);
                const void* b=*reinterpret_cast<void* const*>(con+0x18);
                const bool split=hector_ragdoll::shouldSplitConstraint(ids,[&](int x,int y) noexcept {
                    const void* px=bodyPtr(x);
                    const void* py=bodyPtr(y);
                    return px && py && ((a==px && b==py) || (a==py && b==px));
                });
                if(split) { ++broken; continue; }
                reinterpret_cast<void(__fastcall*)(void*)>(image+0x6E4A70)(con);
            }
            reinterpret_cast<void(__fastcall*)(void*)>(image+0xDB04B0)(hkWorld);
            // Push separated limb roots slightly outward so pieces visibly fly apart on the death explosion.
            const auto* origin=reinterpret_cast<const float*>(raw+kPosAt);
            const auto pushBody=[&](int idx) noexcept {
                const float scale=hector_ragdoll::impulseForBody(ids,idx);
                if(!(scale>0.0f) || idx<0 || static_cast<std::size_t>(idx)>=nodes)return;
                void* handle=*reinterpret_cast<void* const*>(bodies+static_cast<std::size_t>(idx)*0xC0+0x50);
                if(!handle || !Readable(static_cast<char*>(handle)+0xF0,0x18))return;
                const float* bp=reinterpret_cast<const float*(__fastcall*)(void*)>(image+0x11B15B0)(handle);
                if(!bp || !Readable(bp,12))return;
                alignas(16) float imp[4];
                hector_ragdoll::outwardImpulse(bp,origin,scale,imp);
                reinterpret_cast<void(__fastcall*)(void*,const float*)>(image+0x11B0C80)(handle,imp);
            };
            pushBody(ids.chest);
            pushBody(ids.shoulderL);
            pushBody(ids.shoulderR);
            pushBody(ids.thighL);
            pushBody(ids.thighR);
            if(ids.head1>=0)pushBody(ids.head1);
            Log("HSDK corpse %p split=%d/%zu constraints",self,broken,conCount);
        } else {
            reinterpret_cast<void(__fastcall*)(void*)>(image+0x6E40B0)(ragdoll);
        }
        e.ragdoll=true;
    }
    if(e.native) {   // the fresh class has no Berserker death FX: 4.1's Hector death is an explosion
        if(e.glowStarted && AnimReady()) {
            char* model=raw+kModelAt;
            char* players=Readable(model+kMatPlayersAt,8) ? *reinterpret_cast<char**>(model+kMatPlayersAt) : nullptr;
            const auto slots=players && Readable(players+kMatCountAt,4) ? *reinterpret_cast<const std::uint32_t*>(players+kMatCountAt) : 0u;
            // Stop the looping body glow; do NOT play slot 3 (causes magenta HDR/NaN bloom tiles on death in EDF 6).
            if(slots>0)reinterpret_cast<void(__fastcall*)(void*,std::uint32_t)>(image+kMatStop)(model,0u);
            e.glowStarted=false;
        }
        const float up[3]={0.0f,1.0f,0.0f};
        edf41c::Explosion(reinterpret_cast<const float*>(raw+kPosAt),up,3.0f);
    }
    Log("HSDK corpse %p hp=%g nodes=%zu ragdoll=%d",self,
        *reinterpret_cast<const float*>(raw+edf41c::kDurabilityAt),nodes,e.ragdoll ? 1 : 0);
}
// Called at the end of the damage slot, where the lethal hit's dead flags are already set.
void AfterDamage(void* self) noexcept {
    if(!*reinterpret_cast<unsigned char*>(static_cast<char*>(self)+kDestroyedAt))return;
    std::lock_guard<std::mutex> hold(tableLock);
    Entry* e=Find(self);
    if(e)EnterDead(self,*e);
}

// Gun `i`'s battery (gun_control's order), or null.
const char* BatteryOf(const void* owner,int i) noexcept {
    const char* base=static_cast<const char*>(owner);
    void* const* guns=*reinterpret_cast<void* const* const*>(base+kGunsAt);
    if(!guns || *reinterpret_cast<const std::uint64_t*>(base+kGunCountAt)!=hector::kArms || !Readable(guns,sizeof(void*)*2*hector::kArms))
        return nullptr;
    const char* control=static_cast<const char*>(guns[2*i]);
    const char* battery=control && Readable(control,sizeof(void*)) ? *reinterpret_cast<const char* const*>(control) : nullptr;
    return battery && Readable(battery,kBatteryChargeAt+4) ? battery : nullptr;
}

// The object's edf41_hector fx: per arm [kind, glow frames, muzzle z, r, g, b, flash frames]. An arm without it: no look.
void ReadFx(void* self,Entry& e) noexcept {
    const Handle root{static_cast<char*>(self)+kTreeAt,0,0};
    Handle key{},fx{};
    if(!Child(root,L"edf41_hector",key) || !Child(key,L"fx",fx) || CountOf(fx)!=hector::kArms)return;
    for(int i=0;i<hector::kArms;++i) {
        float v[7];
        if(!Floats(At(fx,i),v,7))continue;
        Entry::ArmFx& f=e.fx[i];
        f.kind=v[0]>=1.0f && v[0]<=3.0f ? static_cast<int>(v[0]) : 0;
        f.glow=v[1]; f.z=v[2]; f.rgb[0]=v[3]; f.rgb[1]=v[4]; f.rgb[2]=v[5];
        f.flashLife=static_cast<int>(v[6]);
        if(!e.native)if(const char* b=BatteryOf(self,i))f.left=*reinterpret_cast<const std::uint32_t*>(b+kBatteryLeftAt);
    }
    if(sourceDamage || e.native) {
        const auto arm=[&](int i){const auto& a=e.fx[i];return hector41::identify(a.kind,a.glow,a.z);};
        e.source=hector41::current(arm(0),arm(1));
        Log("EDF41AI H9 actor=%p gen=%d scale=%g dynamic=%d room=%d ratio=%g",self,e.source.generation,e.source.scale,e.source.dynamic?1:0,e.source.network?1:0,e.source.hitRatio);
    }
    Log("EDF41AI hector %p fx: arm 0 kind %d glow %.0f muzzle %.1f flash %d, arm 1 kind %d glow %.0f muzzle %.1f flash %d",self,
        e.fx[0].kind,e.fx[0].glow,e.fx[0].z,e.fx[0].flashLife,e.fx[1].kind,e.fx[1].glow,e.fx[1].z,e.fx[1].flashLife);
}

// 4.1's weapon look at each muzzle (tools/make_edf41_objects.py HECTOR_FX), after the arms are aimed (their world matrices are
// this frame's). The battery's attack state: +0x2E8 the charge frames left (0x6D547A sets it from charge.time, 0x6D556A counts
// down to the first shot), +0x2E0 the shots left of the attack (set to fire.count at the start, one less per shot): a drop
// since the last frame is a shot. The muzzle is the locator (0, 0, z) on the arm bone (tools: alias_dsgo's locators).
constexpr float kBallSize=6.0f,kBallStart=0.15f,kCannonFlash=6.0f,kLightRadius=8.0f,kBright=0.5f;
void Effects(void* self,Entry& e) noexcept {
    if(!e.fxRead) { e.fxRead=true; ReadFx(self,e); }
    char* skel=static_cast<char*>(self)+kSkeletonAt;
    char* recs=Readable(skel,0x28) ? *reinterpret_cast<char**>(skel+0x10) : nullptr;
    const std::int64_t count=recs ? *reinterpret_cast<const std::int64_t*>(skel+0x20) : 0;
    for(int i=0;i<hector::kArms;++i) {
        Entry::ArmFx& f=e.fx[i];
        const char* battery=f.kind && !e.native ? BatteryOf(self,i) : nullptr;
        if((!battery && !e.native) || !f.kind || e.arm[i]<0 || e.arm[i]>=count)continue;
        const std::int32_t charge=e.native ? e.weapons.arm[i].charge : *reinterpret_cast<const std::int32_t*>(battery+kBatteryChargeAt);
        const std::uint32_t left=e.native ? static_cast<unsigned>(e.weapons.arm[i].remaining) : *reinterpret_cast<const std::uint32_t*>(battery+kBatteryLeftAt);
        const bool shot=e.native ? e.weapons.arm[i].shot : left<f.left;
        f.left=left;
        if(f.flashCooldown)--f.flashCooldown;
        // HECTOR_FX encodes 180 charge frames on 301 and 300 on 401.
        const bool cannon401=f.kind==1 && f.glow==300.f;
        const bool ball=f.kind==1 && charge>0 && static_cast<float>(charge)<=f.glow;
        if(!ball)f.chargePlayed=false;
        if(!shot && !ball)continue;
        const float* m=reinterpret_cast<const float*>(recs+static_cast<std::size_t>(e.arm[i])*kBoneSize+kBoneWorldAt);
        if(!Finite16(m))continue;
        const float at[3]={m[12]+m[8]*f.z,m[13]+m[9]*f.z,m[14]+m[10]*f.z};
        // EDF41.exe 184050 halves the authored MuzzleFlash01 RGB (0xab66d8 = 0.5).
        // Keep the authentic blue [1,2,16]/red [16,2,2] hue across all 301/401 variants without EDF6 bloom overdrive.
        const float colour[4]={f.rgb[0]*kBright,f.rgb[1]*kBright,f.rgb[2]*kBright,0.65f};
        if(ball) {
            if(!f.chargePlayed && e.native) {
                f.chargePlayed=true;
                edf41c::PlayCue(L"en_Hector301_cannon_charge",at,nullptr,{.8913f,1,1,75,50});
            }
            // EDF 4.1 401 cannon has no charge ball particle (confirmed side-by-side in 4.1): sound + open anim only.
            if(!cannon401 && !(fxMask&1)) {   // single-frame particle (life=1) so charge frames never stack additive bloom
                const float t=1.0f-static_cast<float>(charge)/f.glow;
                const float ballCol[4]={f.rgb[0]*0.35f,f.rgb[1]*0.35f,f.rgb[2]*0.35f,0.45f};
                edf41c::Particle(at,1,kBallSize*(kBallStart+(1.0f-kBallStart)*t),ballCol,L"Particle3_k.dds",!(fxMask&8));
            }
        }
        if(!shot)continue;
        ++f.shots;
        // 401: 227DD0 plays charge audio. The flash is created at fire
        // (227F26 / 229080). 183A20 retires it on update four; 18453E
        // uses a five-unit light with half the authored RGB (18405E).
        // A single, low-energy particle per arm. The authored burst interval is
        // three updates on both generations. Never add a stencil light here.
        if(f.kind==3) {
            if(!f.flashCooldown && !(fxMask&2)) {
                const float soft[4]={.24f*f.rgb[0],.24f*f.rgb[1],.24f*f.rgb[2],.72f};
                edf41c::Particle(at,3,2.4f,soft,L"マズルフラッシュ01.dds",!(fxMask&8));
                f.flashCooldown=3;
            }
            if(f.shots==1)Log("EDF41AI H6 gatling soft actor=%p arm=%d",self,i);
            continue;
        }
        const int flashFrames=cannon401 ? 4 : (std::min)(4,(std::max)(1,f.flashLife));
        const float lightRadius=cannon401 ? 5.f : kLightRadius;
        const float light[4]={.35f*f.rgb[0],.35f*f.rgb[1],.35f*f.rgb[2],1.f};
        if(!(fxMask&2) && f.kind==1)
            edf41c::Particle(at,flashFrames,kCannonFlash,colour,L"マズルフラッシュ01.dds",!(fxMask&8));
        if(!(fxMask&4) && (f.kind==1 || f.kind==2))
            edf41c::StencilLight(at,light,lightRadius,flashFrames);
        if(cannon401 && f.shots<=2)Log("EDF41AI H4 muzzle actor=%p arm=%d kind=%d",self,i,f.kind);
        else if(!cannon401 && f.shots<=2)Log("EDF41AI hector %p arm %d shot #%u (%u left) kind %d at %.0f %.0f %.0f",self,i,f.shots,left,f.kind,at[0],at[1],at[2]);
    }
}

struct PendingRound {
    alignas(16) float matrix[16]{};
    edf41c::Bullet bullet{};
    bool ready=false;
    const wchar_t* cue=nullptr;
    edf41c::SeParams sound{};
};
// Packed SGO nodes must outlive the projectile, even across owner death.
// Values are the four floats in the actual converted bullet.custom_parameter.
struct ShotCustom {
    edf41c::SgoNode node[5]{{0,4,12}};
    ShotCustom(float a,float b,float c,float d) noexcept {
        float v[]={a,b,c,d};
        for(int i=0;i<4;i++){node[i+1].type=2;std::memcpy(&node[i+1].b,&v[i],4);}
    }
};
void PrepareRound(void* self,Entry& e,int i,PendingRound& pending) noexcept {
    const auto& state=e.weapons.arm[i];
    if(!state.shot || !e.haveTarget || !e.controller || e.arm[i]<0)return;
    const char code=state.program.code;
    const auto actor=Shooter(self,e);
    const auto spec=hector41::flight(actor.generation,code,actor.scale);
    const float amount=actor.damage(code);
    if(!spec.life || !(amount>0) || !std::isfinite(amount))return;
    float m[16];
    if(!edf41c::BoneMatrix(static_cast<char*>(self)+kSkeletonAt,e.arm[i],m) || !Finite16(m))return;
    float muzzle[3]{},dir[3]{};
    for(int k=0;k<3;++k){
        muzzle[k]=m[12+k]+m[8+k]*e.fx[i].z;
        dir[k]=m[8+k];
    }
    if(!(dir[0]*dir[0]+dir[1]*dir[1]+dir[2]*dir[2]>1.e-8f))return;
    auto& b=pending.bullet;
    b.speed=spec.speed;
    float velocity[3];
    if(PlasmaLob(self,e,i,muzzle,velocity)) {
        const float n=std::sqrt(dir[0]*dir[0]+dir[1]*dir[1]+dir[2]*dir[2]);
        const float barrel[3]={dir[0]/n,dir[1]/n,dir[2]/n};
        hector41::onBarrel(velocity,barrel,hector41::kPlasmaCone,dir);
        hector41::scatter(dir,hector41::kPlasmaSpread*e.rng.Unit(),2.f*hector::kPi*e.rng.Unit());
        b.speed=std::sqrt(velocity[0]*velocity[0]+velocity[1]*velocity[1]+velocity[2]*velocity[2]);
        b.gravity=hector41::kPlasmaGravity;
        static std::atomic<unsigned> said{0};
        if(said.fetch_add(1)<16)Log("EDF41AI plasma lob actor=%p arm=%d speed=%g->%g dir=%g,%g,%g",
            self,i,spec.speed,b.speed,dir[0],dir[1],dir[2]);
    }
    edf41c::AimMatrix(muzzle,dir,pending.matrix);
    b.factory=code=='G'?L"SolidBullet02":code=='C' && actor.generation==301?L"PlasmaBullet01":L"RocketBullet01";
    static const ShotCustom g301(.5f,1,.5f,1),g401(.25f,.5f,.25f,1),launcher(0,10,0,0),c401(0,40,0,0),plasma(0,180,0,0);   // 180 trail segments: HECTOR301_CANNON.SGO bullet_custom_param
    static const edf41c::SeParams impact{.7079f,1,1,20,30},blast{1,1,1,50,50},beam{.7943f,1,1,50,50};
    if(code=='G'){
        b.custom=actor.generation==301?g301.node:g401.node;
        pending.cue=nullptr;             // the arm's held loop plays it (GatlingLoop)
        b.hitCue=L"common_damages_impactHectorGatling";b.hitCueParams=&impact;
    }else if(code=='L'){
        b.custom=launcher.node;
        pending.cue=L"en_Hector301_beamShot";pending.sound={.7943f,2,1,50,50};
        b.hitCue=L"common_damages_explode_S";b.hitCueParams=&beam;
    }else{
        b.custom=actor.generation==301?plasma.node:c401.node;
        pending.cue=actor.generation==301?L"en_Hector301_cannon_shot":L"en_Hector_weaponCannon_shot";
        pending.sound={.8913f,1,1,75,50};
        b.hitCue=L"common_damages_cannonBomb";b.hitCueParams=&blast;
    }
    b.damage=amount;b.explosion=spec.radius;b.life=spec.life;b.size=spec.size;
    std::memcpy(b.color,spec.rgba,sizeof(b.color));
    pending.ready=Finite16(pending.matrix);
}
std::uint64_t UpdateHector(void* self,void* dt,bool native) {
    const auto base=reinterpret_cast<BaseUpdateFn>(image+(native?0x53ea50:kBaseUpdate));
    if(!IsEdf41ObjectScope())return base(self,dt);
    Tick(self);
    const std::uint64_t result=base(self,dt);
    PendingRound rounds[2];
    bool despawn=false;
    {
        std::lock_guard<std::mutex> hold(tableLock);
        if(Entry* e=Find(self)) {
            const bool destroyed=*reinterpret_cast<const std::uint8_t*>(static_cast<char*>(self)+kDestroyedAt)!=0;
            if(destroyed) {
                EnterDead(self,*e);
                if(e->native && ++e->deadFrames==600)despawn=true;   // ~10 s at 60 fps, then remove the corpse/ragdoll
            } else {
                if(reaction) e->response.step();
                AimArms(self,*e);
                AimProbe(self,*e);
                GatlingLoop(self,*e);
                NavProbe(self,*e);
                ReadShieldConfig(self,*e);
                for(int i=0;i<hector::kArms;i++)if(e->shield[i] && e->shieldBone[i]<0) {
                    e->shieldBone[i]=edf41c::BoneIndex(static_cast<char*>(self)+kSkeletonAt,
                        i?L"gun_arms_r_gun_shield":L"gun_arms_l_gun_shield");
                    static std::atomic<unsigned> seen{0};
                    if(seen.fetch_add(1)<64)Log("EDF41AI shield actor=%p arm=%d bone=%d",self,i,e->shieldBone[i]);
                }
                Effects(self,*e);
                if(native && e->native && e->intent.simulated)
                    for(int i=0;i<2;++i)PrepareRound(self,*e,i,rounds[i]);
                if(AnimReady()) {
                    StartBodyGlow(self,*e);
                    StepHead(self,*e);
                    for(int i=0;i<hector::kArms;++i)ChargeLight(self,*e,i);
                }
            }
        }
    }
    // Spawning may re-enter the damage filter, so release tableLock first.
    if(despawn) {
        Log("HSDK corpse despawn %p",self);
        edf41c::DeleteObject(self);
    }
    if(native)for(const auto& r:rounds)if(r.ready && edf41c::Fire(self,r.matrix,r.bullet) && r.cue)
        edf41c::PlayCue(r.cue,r.matrix+12,nullptr,r.sound);
    return result;
}
std::uint64_t __fastcall BaseUpdateHook(void* self,void* dt) {
    return UpdateHector(self,dt,false);
}

// These three call sites belong only to slot-7 AI follow/point/chase states;
// native pad movement and real attack/root motion use other paths. Do not let a
// stale AI call overwrite the player's native +1290 movement or +12A4 facing.
bool __fastcall MoveToHook(void* self,const float* goal,float a,float b,float speed,float c) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<MoveToFn>(image+kMoveTo)(self,goal,a,b,speed,c);
    float aim[4];
    {
        std::lock_guard<std::mutex> hold(tableLock);
        Entry* e=Find(self);
        if(e)++e->moveCalls;
        if(e && !e->dead) {
            if(EnemyControlTargetActive(self))return false;
            const hector::Walk walk=e->intent.simulated ? e->intent.walk : hector::Steer(e->cycle,e->cfg,e->dist,e->haveTarget);
            speed=walk.speed;
            if(walk.takeover) {
                // along the body's own facing (its matrix's z row, flattened), forward or backward: 4.1's walk command
                // is the local z alone (0x2238A6..0x2238BF); FaceHook turns the body to the target meanwhile
                const char* me=static_cast<char*>(self);
                const float* p=reinterpret_cast<const float*>(me+kPosAt);
                const float* z=reinterpret_cast<const float*>(me+kAxisZAt);
                const float n=std::sqrt(z[0]*z[0]+z[2]*z[2]);
                const float k=(walk.retreat ? -100.0f : 100.0f)/(n>1e-6f ? n : 1.0f);
                if(n>1e-6f) {
                    aim[0]=p[0]+z[0]*k; aim[1]=p[1]; aim[2]=p[2]+z[2]*k; aim[3]=goal[3];
                    goal=aim;
                    a=0.0f; b=0.0f;             // 4.1 walks at full speed to the end (no slow-down ramp)
                }
            }
        }
    }
    return reinterpret_cast<MoveToFn>(image+kMoveTo)(self,goal,a,b,speed,c);
}

// The walking states' FaceTarget: a Hector with a target turns to the target (4.1's heading, 0x2234B6), whichever point
// the state gives (the follow state's slot beside it, the chase state's route point).
void __fastcall FaceHook(void* self,const float* point,float limit) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<FaceFn>(image+kFaceTarget)(self,point,limit);
    float aim[4];
    {
        std::lock_guard<std::mutex> hold(tableLock);
        Entry* e=Find(self);
        if(e)++e->faceCalls;
        if(e && !e->stackLogged) {
            // The follow state has no direct callers in EDF.dll: record the real call chain once,
            // which names the dispatcher without patching it.
            e->stackLogged=true;
            void* frames[16]{};
            const unsigned short n=CaptureStackBackTrace(0,16,frames,nullptr);
            for(unsigned short i=0;i<n;++i) {
                const auto* v=static_cast<const unsigned char*>(frames[i]);
                if(v>=image+0x1000 && v<image+0x12D8000)
                    Log("HSDK stack %p native=%d [%d]=%p rva=%zx",self,e->native ? 1 : 0,int(i),frames[i],static_cast<std::size_t>(v-image));
            }
        }
        if(e && !e->dead) {
            if(EnemyControlTargetActive(self))return;
            if(e->haveTarget) {
                aim[0]=e->target[0]; aim[1]=e->target[1]; aim[2]=e->target[2]; aim[3]=point[3];
                point=aim;
            }
        }
    }
    reinterpret_cast<FaceFn>(image+kFaceTarget)(self,point,limit);
}

// 4.1's gait for the Hector at `self` now: its state index in the class's table (-1: the CAS has none) and its rate.
int GaitState(const char* self,float& rate) noexcept {
    const auto f=[self](std::size_t at) noexcept { return reinterpret_cast<const float*>(self+at); };
    const float* v=f(kEasedVelocityAt);
    const auto along=[v](const float* axis) noexcept {
        const float n=std::sqrt(axis[0]*axis[0]+axis[1]*axis[1]+axis[2]*axis[2]);
        return n>1e-6f ? (v[0]*axis[0]+v[1]*axis[1]+v[2]*axis[2])/n/60.0f : 0.0f;   // per frame, as 4.1 keeps it
    };
    const float vx=along(f(kAxisXAt)),vz=along(f(kAxisZAt));
    const float* w=f(kWalkVectorAt);
    const float command=std::sqrt(w[0]*w[0]+w[1]*w[1]+w[2]*w[2])**f(kMoveSpeedAt)/60.0f;
    const float yawStep=*f(kYawStepAt);
    if(!std::isfinite(vx) || !std::isfinite(vz) || !std::isfinite(command) || !std::isfinite(yawStep))return -1;
    const hector::Gait g=hector::PickGait(yawStep,vx,vz,command*command);
    rate=hector::GaitRate(g,yawStep,vx,vz,*f(kWalkAnimAt)*60.0f,*f(kTurnAnimAt));
    return *reinterpret_cast<const int*>(self+kGaitStateAt[static_cast<int>(g)]);
}

bool __fastcall GaitStateHook(void* cas,int which,int state,int flags) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<CasPlayStateFn>(image+kCasPlayState)(cas,which,state,flags);
    const char* self=static_cast<char*>(cas)-kCasAt;
    {
        std::lock_guard<std::mutex> hold(tableLock);
        float rate=0.0f;
        int mine=-1;
        Entry* e=Find(self);
        if(!self[kDestroyedAt] && e && (mine=GaitState(self,rate))>=0) {
            ++e->gaitOverrides;
            state=mine;
        }
    }
    return reinterpret_cast<CasPlayStateFn>(image+kCasPlayState)(cas,which,state,flags);
}

void __fastcall GaitRateHook(void* cas,int which,float rate) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<CasSetRateFn>(image+kCasSetRate)(cas,which,rate);
    const char* self=static_cast<char*>(cas)-kCasAt;
    {
        std::lock_guard<std::mutex> hold(tableLock);
        float mine=0.0f;
        if(!self[kDestroyedAt] && Find(self) && GaitState(self,mine)>=0)rate=mine;
    }
    reinterpret_cast<CasSetRateFn>(image+kCasSetRate)(cas,which,rate);
}

void __fastcall GunStartHook(void* gun) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<GunStartFn>(image+kGunStart)(gun);
    void* owner=*reinterpret_cast<void**>(static_cast<char*>(gun)+kGunOwnerAt);
    unsigned mask=hector::kArmLeft|hector::kArmRight;
    if(owner) {
        std::lock_guard<std::mutex> hold(tableLock);
        Entry* e=Find(owner);
        const char* base=static_cast<char*>(owner);
        void** guns=*reinterpret_cast<void***>(const_cast<char*>(base)+kGunsAt);
        const std::uint64_t count=*reinterpret_cast<const std::uint64_t*>(base+kGunCountAt);
        if(e && !e->dead && !EnemyControlTargetActive(owner) && e->haveTarget && count==hector::kArms && guns) {
            int index=-1;
            for(int i=0;i<hector::kArms;++i)
                if(guns[2*i]==gun)index=i;
            if(e->pickTick!=e->tick) {          // one pick per attack: the loop starts the arms in the same tick
                e->pickTick=e->tick;
                if(!e->controller.use([&](auto& logic,auto id){
                    e->pickMask=logic.attackAt(id,e->tick,e->dist);
                }))e->pickMask=hector::PickArms(e->cfg,e->rng,e->dist);
                Log("EDF41AI gate %p dist %.1f ranges %.0f/%.0f -> arms %s%s%s",owner,e->dist,e->cfg.range[0],e->cfg.range[1],
                    (e->pickMask&hector::kArmLeft) ? "L" : "",(e->pickMask&hector::kArmRight) ? "R" : "",e->pickMask ? "" : "none");
            }
            if(index>=0)mask=e->pickMask;
            if(index>=0 && !(mask&(1u<<index)))return;
        }
    }
    reinterpret_cast<GunStartFn>(image+kGunStart)(gun);
}
}  // namespace

bool InstallEdf41Ai() noexcept {
    if(!Cfg().edf41Ai) {
        Log("EDF41AI off (ini Edf41Ai=0)");
        return false;
    }
    const auto enabled=[](const wchar_t* name) noexcept {
        wchar_t value[2]{};
        if(GetEnvironmentVariableW(name,value,2)==1)return value[0]==L'1';
        return true;   // set the variable to 0 to switch the part off
    };
    wchar_t opt[3]{};
    if(GetEnvironmentVariableW(L"EDF41_HECTOR_FX_MASK",opt,3)==1 && opt[0]>=L'0' && opt[0]<=L'8')
        fxMask=unsigned(opt[0]-L'0');
    const auto flag=[](const wchar_t* name,const wchar_t* key) noexcept {
        wchar_t value[2]{};
        if(GetEnvironmentVariableW(name,value,2)==1)return value[0]==L'1';
        return GetPrivateProfileIntW(L"Hector",key,1,L".\\EDF41HectorSDK.ini")==1;   // on without the file; 0 switches it off
    };
    shieldContacts=flag(L"EDF41_HECTOR_CONTACTS",L"Contacts");
    wchar_t ragdoll[2]{};
    deathRagdoll=GetEnvironmentVariableW(L"EDF41_HECTOR_RAGDOLL",ragdoll,2)==1
        ? ragdoll[0]==L'1'
        : GetPrivateProfileIntW(L"Hector",L"Ragdoll",1,L".\\EDF41HectorSDK.ini")==1;
    if(flag(L"EDF41_HECTOR_SDK",L"Controller")){
        auto* slots=reinterpret_cast<void**>(image+0x17ADA78);
        constexpr unsigned char body[]={0x48,0x89,0x5C,0x24,0x08,0x57,0x48,0x83,0xEC,0x20,0x48,0x8B,0xF9,0x8B,0xDA};
        const bool available=controllers.install();
        sdkEnabled=available && Readable(slots,2*sizeof(void*)) && slots[1]==image+kLargeDelete &&
            Readable(image+kLargeDelete,sizeof(body)) && !std::memcmp(image+kLargeDelete,body,sizeof(body)) &&
            PatchVtableSlot(slots+1,image+kLargeDelete,reinterpret_cast<void*>(&EndController));
        if(available)edf41c::AtGameShutdown(&ShutdownControllers);
        const bool queued=available && edf41c::InstallHectorFactory();
        if(queued && flag(L"EDF41_HECTOR_NATIVE",L"Native"))
            Log("HSDK2 walking ABI ready=%d",hectorNative::arm()?1:0);
        Log("HSDK offline=%d factoryQueued=%d shell=compatibility",sdkEnabled?1:0,queued?1:0);
    }
    Log("HSDK shieldContacts=%d",shieldContacts?1:0);
    Log("HSDK deathRagdoll=%d",deathRagdoll?1:0);
    sourceDamage=enabled(L"EDF41_HECTOR_SOURCE_DAMAGE");
    if(enabled(L"EDF41_HECTOR_REACTION")) {
        auto slot=reinterpret_cast<void**>(image+0x17ADA78);
        reaction=Readable(slot,19*sizeof(void*)) && slot[5]==image+0x34F280 &&
                 PatchVtableSlot(slot+18,image+kLargeDamaged,reinterpret_cast<void*>(&HectorDamaged));
    }
    Log("EDF41AI H3 reaction=%d fxMask=%u",reaction?1:0,fxMask);
    auto* large=reinterpret_cast<void**>(image+0x17ADA78);
    const bool shieldOk=Readable(large,19*sizeof(void*)) && large[5]==image+0x34F280 &&
        large[16]==image+0x54AA40 && Readable(image+0x54AA40,3) &&
        image[0x54AA40]==0xB0 && image[0x54AA41]==1 && image[0x54AA42]==0xC3 &&
        PatchVtableSlot(large+16,image+0x54AA40,reinterpret_cast<void*>(&ShieldAccept));
    bool changed=false;
    bool ok=RedirectCall(image+kBaseUpdateSite,image+kBaseUpdate,reinterpret_cast<void*>(&BaseUpdateHook),changed);
    traceShots=enabled(L"EDF41_HECTOR_TRACE");
    if(ok) {
        const bool trace=RedirectCall(image+0x6D331D,image+0x1194280,reinterpret_cast<void*>(&HectorSpawn),changed);
        Log("EDF41AI H9 adapter=%d trace=%d source=%d",trace?1:0,traceShots?1:0,sourceDamage?1:0);
    }
    int walks=0,guns=0;
    for(const std::size_t site:kMoveToSites)
        walks+=RedirectCall(image+site,image+kMoveTo,reinterpret_cast<void*>(&MoveToHook),changed) ? 1 : 0;
    int faces=0;
    for(const std::size_t site:kFaceSites)
        faces+=RedirectCall(image+site,image+kFaceTarget,reinterpret_cast<void*>(&FaceHook),changed) ? 1 : 0;
    for(const std::size_t site:kGunStartSites)
        guns+=RedirectCall(image+site,image+kGunStart,reinterpret_cast<void*>(&GunStartHook),changed) ? 1 : 0;
    int gaits=0,rates=0;
    for(const std::size_t site:kGaitStateSites)
        gaits+=RedirectCall(image+site,image+kCasPlayState,reinterpret_cast<void*>(&GaitStateHook),changed) ? 1 : 0;
    for(const std::size_t site:kGaitRateSites)
        rates+=RedirectCall(image+site,image+kCasSetRate,reinterpret_cast<void*>(&GaitRateHook),changed) ? 1 : 0;
    Log("EDF41AI Hectors stand on ground only=%d",enabled(L"EDF41_HECTOR_GROUND") && InstallWalkOnGround(changed) ? 1 : 0);
    Log("EDF41AI Hectors on the walk controller=%d",flag(L"EDF41_HECTOR_WALK",L"Walk") && hectorWalk::Install(changed) ? 1 : 0);
    Log("EDF41AI hooked: update=%d walk=%d/3 face=%d/3 gun start=%d/2 gait state=%d/4 rate=%d/2 shield geometry=%d",ok ? 1 : 0,walks,faces,guns,
        gaits,rates,shieldOk ? 1 : 0);
    return ok && walks==3 && faces==3 && guns==2 && gaits==4 && rates==2 && shieldOk;
}
}  // namespace crew

#include "hector_native.inc"
