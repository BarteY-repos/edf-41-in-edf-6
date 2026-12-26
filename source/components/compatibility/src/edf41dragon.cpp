// EDF4.1's giant dragon (DragonBig401) on EDF6's DragonSmall: what the class cannot be told through its SGO
// (tools/make_edf41_objects.py DRAGON_*, jobs/4bf89026/tmp/dragon41/NOTES.md, the bullet API: tmp/bulletapi/NOTES.md).
// Only an object whose SGO carries the key `edf41_dragon` is touched; EDF6's own dragons go through unchanged.
//
//  - The flame. 4.1's DragonBig breathes FlameBullet02, one a frame, from the MAB locator 発射口 (+Z, a random cone of
//    0.2 rad) between the MAB events 火炎開始 and 火炎終了 of its attack clips (EDF41.exe 0x1ee7c0 / 0x1ee7e0 / 0x1ed530);
//    EDF6's class registers no such event and fires FlameBullet01 fireballs (0x33AE30). edf41_dragon lists each attack
//    state with the clip times of the two events; each frame the main CAS player is in one of them inside its window,
//    one FlameBullet02 is spawned the way the game's own guns spawn theirs (0x6D05C0: an InitParam 0x1001D0, its team
//    owner+0x314 at +0x90, the owner's weak_ptr at +0x38, then 0x1194280(mgr, matrix, factory, param)). The bullet's numbers
//    are edf41_flame's ([factory, [0, [kv...], custom]]: speed, life, size, hit stop, colour) and its custom parameter
//    (dragon_flame_bullet_param, copied once into memory of the plugin's own: the bullet keeps a pointer to it); the damage
//    is 4.1's, level x 0.00375 (0x1ed3e3..0x1ed474; level = [+0x49C], as the class's own init 0x334660 reads it).
//  - The glide pass. In a glide, the class fires a fireball volley (0x3359CA -> 0x33AE30); 4.1 chooses at the approach,
//    half the time a pass over the target breathing (fly_glide_attack), half the time a hover breathing (fly_attack:
//    EDF41 0x1f0fc0). The approach below draws; the call at 0x3359CA then plays a pass, fly_glide_attack on the main player
//    (and glide again once it ends), or enters the class's own fly_attack state (0x33A320, as the call next to it does).
//  - The pass-by SE. 4.1 does not play `ドラゴン大通過` at glide entry. In the fly_glide_attack update (EDF41
//    0x1F13F0), after resolving the live target and adding +30 to target Y, it advances to the pass-by callback when either
//    the source flame-active byte (+0xF20, set/cleared by 火炎開始/火炎終了 at 0x1EE7C0/0x1EE7E0) is set, or
//    dot((target+Y30)-dragon.position, dragon.forward) < 0. Helper 0x1F02A0 reads that target point for steering but never
//    writes it. The callback 0x1F1580 then plays source se_table[3]. R16 reproduces that one-shot event directly from
//    the already recovered MAB flame windows and the target/transform fields; target DragonSmall slot 8 remains untouched.
//  - The approach (edf41dragon_approach.h). DragonBig flies at a point 30 over its target, starts the attack 100..250 from it
//    and gives up after 30 s (EDF41 0x1F0FC0: 0x1F1133, 0x1F107B / 0x1F1083, 0x1F1150); the class is the small dragon's, 10
//    over it, 40..100, 15 s (0x330FD0: 0x3310DF, 0x331040 / 0x331048, 0x33110F), which takes the giant into the ground and
//    the buildings. The steering call at 0x3310FF gets 4.1's point; the point is the caller's own, so its distance tests use it.
//  - The ranges: 4.1 wanders to points up to 500 from home (0x1f0122) where the class picks within 100 (the calls at
//    0x334A21 / 0x334A57 of 0x33AC10, radius in xmm2), stays on the ground to fight a target within 500 (EDF41 0x1efd83;
//    the class writes 100 to [+0x1C70], 0x3346B0) and recovers from an attack with a factor 1.0 (0x1f000c; the class's
//    [+0x1CA0] = 10 / s + 0.5).
//
// Keys are read the way the class reads its own (classic SGO): 0x528A0(&object+0xA0, name) gives the 12-byte node
// {type (0 array, 1 int, 2 float), count, value or offset of the first child from the node} or null.
// EDF.dll TimeDateStamp 0x678CCB46.
#include "crew.h"
#include "edf41_animation_sounds.h"
#include "edf41classes.h"
#include "edf41dragon_approach.h"
#include "edf41dragon_wake.h"
#include "dragon_breath.h"
#include "enemy_control_native.h"
#include "enemy_control_weapon_aim.h"
#include "memory.h"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <unordered_map>
#include <vector>

namespace crew {
namespace {
constexpr std::size_t kVtable=0x17ABA40;
constexpr std::size_t kSlotDelete=1,kSlotTick=7;
constexpr std::size_t kDelete=0x32FBA0;
constexpr std::size_t kTick=0x334930;
constexpr std::size_t kCruise=0x33AC10;
constexpr std::size_t kCruiseSites[]={0x334A21,0x334A57};
constexpr std::size_t kFireball=0x33AE30;
constexpr std::size_t kGlideFireSite=0x3359CA;
constexpr std::size_t kSteer=0x32FF90,kApproachSteerSite=0x3310FF;
constexpr std::size_t kApproachRadiusAt=0x1CAC,kApproachClockAt=0x1C18;   // the start radius; a pointer to the state's seconds
constexpr std::size_t kCruiseStep=0x32FCC0,kCruiseStepSite=0x330F8A;   // (self) -> true: the approach starts
constexpr std::size_t kApproachCountAt=0x1CA4,kApproachShotsAt=0x1CB0;   // frames to the next approach; shots left in this one
constexpr std::size_t kFlightMachineAt=0x1C10,kCircleState=0x330EA0,kClimbState=0x3312A0,kAttackRequestAt=0xFF1;
constexpr std::size_t kIsState=0x333AF0,kGlideState=0x33A3D0;   // (state machine, {fn, 0}*) -> bool
constexpr float kApproachTime=15.0f;             // the class's limit on its clock (0x33110F)
constexpr std::size_t kHomeAt=0x1C40,kCruisePointAt=0x1C50,kForwardAt=0x80;
constexpr std::size_t kBodySetState=0x3389E0;   // (state machine, {fn, 0}*, 0)
constexpr std::size_t kHoverAttackState=0x33A320;
constexpr std::size_t kBodyMachineAt=0x1CD0;
constexpr std::size_t kKeyNode=0x528A0;
constexpr std::size_t kStateByName=0x11664F0;    // (cas, player, name, 1) -> state or -1
constexpr std::size_t kPlayState=0x116BFC0;      // (cas, player, state, 0)
constexpr std::size_t kLocatorMatrix=0x6BB5A0;   // (locator handle*, out 4x4)
constexpr std::size_t kFactoryByName=0x1195C50;
constexpr std::size_t kParamCtor=0x1001D0,kParamDtor=0x100C90,kWeakAssign=0x6CEBB0,kSpawn=0x1194280;
constexpr std::size_t kBulletMgr=0x20B2958;

constexpr std::size_t kSgoAt=0xA0;
constexpr std::size_t kCasAt=0x960,kMainPlayerAt=0x5E4;
// A CAS player: +0xF0 the clip length, +0xE8 its play time (the CAS update 0x1165B40 adds the frame's advance at +0xF4, which
// 0x116DFD0 accumulates as dt x the speed at +0x100, then clears it; 0x116BFC0
// zeroes it on a new clip), +0x104 the state.
constexpr std::size_t kPlayers=0x60,kPlayerSize=0x160,kPlayerLength=0xF0,kPlayerTime=0xE8,kPlayerState=0x104;
constexpr std::size_t kSkeletonAt=0x6D0;         // the model +0x630 (0x32E795), its skeleton +0xA0
constexpr std::size_t kMuzzleAt=0x1798;          // the locator 発射口 (0x32E78B)
constexpr std::size_t kGlideStateAt=0x1514;
constexpr std::size_t kLevelAt=0x49C,kHpAt=0x2F8,kTeamAt=0x314,kWeakAt=0x28;
constexpr std::size_t kGroundRadiusAt=0x1C70,kCooldownFactorAt=0x1CA0;
constexpr std::size_t kPosAt=0x90;               // vec4 (edf41ai.cpp)
// The class's target (0x30C0F0: locks the weak pointer at +0x518 / +0x520, reads it, releases: a raw pointer good for this
// frame, or null) and where it is, as the class reads it before its ground-radius test (0x3318F5..0x331928): +0x90, or,
// when +0x378 is set, [[+0x368]] + 0x10.
constexpr std::size_t kTargetOf=0x30C0F0,kTargetBodyAt=0x378,kTargetBodyPosAt=0x368;
constexpr std::uint32_t kTrackEvery=300,kTrackLines=120;   // the track log: every 5 s, the first 10 minutes
// The knock-down state (edf41dragon_wake.h): the CAS states it plays (fly_damage_large, then down), the state machine's
// clock (a pointer at +0x1CD8 to seconds in the state, read so by 0x339729), the ragdoll (+0xB10) and its rest sum
// (0x6EB150: sum of mass x (|v| + |w|) over its bodies).
constexpr std::size_t kKnockStateAt=0x1540,kDownStateAt=0x1548,kStateClockAt=0x1CD8,kRagdollAt=0xB10;
constexpr std::size_t kRestSum=0x6EB150;
constexpr std::uint32_t kKnockEvery=60,kKnockLines=240;   // the knock-down log: every 1 s while down, 240 lines a dragon
// InitParam (0x1E0 bytes): speed +0x94, life +0x98 (int), damage +0x9C, direct hits pass friends +0xB7, size +0xC0,
// hit stop +0xCC, colour +0xD0, custom variant +0xE8 (tag u16 at +0xF8, 1 = an SGO node), seed +0x1A0.
constexpr std::size_t kParamSize=0x1E0;
// DragonSmall parses its native `se_table` into a vector at +0x1B18.  On the canonical EDF6 build the vector is
// {?, pointer +8, capacity +0x10, size +0x18}; each SePreset is 0x80 bytes (0x7B3310 shifts the element index by 7).
// We do not replace the vector or its lifetime.  For marked DragonBig401 only, after the stock constructor has parsed it,
// source-meaningful native-timed roles are reconciled in place. EDF4.1 DragonBig has no hurt-roar se_table role at all:
// canonical source code references its five-entry table only for hit/death/blood/pass/flame-impact. DragonSmall slot 0
// is a donor-only hurt roar and its native damage path remains live, so marked DragonBig receives a valid silent target
// SePreset in slot 0. Target slots 1/2/3 retain exact source hit/death/blood. Pass-by and ragdoll-contact are separate
// source event surfaces handled below; donor fireball/bite slots 4/6/7/8 are not rewritten without reachability proof.
constexpr std::size_t kSeTableVectorAt=0x1B18,kSeTablePointerAt=kSeTableVectorAt+0x08,
                      kSeTableCapacityAt=kSeTableVectorAt+0x10,kSeTableSizeAt=kSeTableVectorAt+0x18;
constexpr std::size_t kSePresetSize=0x80,kDragonSmallSeCount=9;
constexpr std::size_t kSeTableCtorSite=0x32E7AB,kSeTableParser=0x7B3310;
// DragonSmall's common actor base owns the native ragdoll-contact component at object+0xD00.  Its SePreset is the
// component's +0x10 (object+0xD10).  The stock constructor initialises that preset, parses `ragdoll_contact`, then builds
// and registers the component against the already-created ragdoll.  DragonBig401's source and donor contact numbers are
// exactly the same (2000, 0.5, 10, 120), so R15 changes only the sound preset in-place after construction.
constexpr std::size_t kContactCompAt=0xD00,kContactSeAt=0xD10;
constexpr std::size_t kContactPresetCtorSite=0x4A68D3,kContactKeySite=0x4A7E72,kContactBuildSite=0x4A7E8F;
constexpr float kCruiseRadius=500.0f,kGroundRadius=500.0f,kCooldownFactor=1.0f,kCone=0.2f;
using edf41dragon::Window;

struct Node {
    std::int32_t type;
    std::int32_t count;
    std::int32_t value;
};
struct Handle {
    void* sgo;
};
using TickFn=std::uint64_t(__fastcall*)(void*,void*);
using TargetOfFn=char*(__fastcall*)(void*);
using RestSumFn=float(__fastcall*)(void*);
using CruiseFn=void(__fastcall*)(void*,void*,float);
using CruiseStepFn=bool(__fastcall*)(void*);
using FireballFn=void(__fastcall*)(void*);
using SteerFn=void(__fastcall*)(void*,float*,float,float,bool,float);
using KeyNodeFn=const Node*(__fastcall*)(void*,const wchar_t*);
using StateByNameFn=int(__fastcall*)(void*,int,const wchar_t*,bool);
using PlayStateFn=bool(__fastcall*)(void*,int,int,int);
using SetStateFn=void(__fastcall*)(void*,const void*,int);
using LocatorMatrixFn=void*(__fastcall*)(void*,float*);
using FactoryByNameFn=void*(__fastcall*)(void*,const wchar_t*);
using ParamCtorFn=void*(__fastcall*)(void*);
using ParamDtorFn=void(__fastcall*)(void*);
using WeakAssignFn=void*(__fastcall*)(void*,const void*);
using SpawnFn=void*(__fastcall*)(void*,const float*,void*,void*);

struct Dragon : edf41dragon::DragonBreath {
    bool marked=false,ok=false;
    bool sourceNativeAudio=false,sourceContactAudio=false;
    float speed=2.0f,size=4.0f,hitStop=0.95f,color[4]={10.0f,10.0f,10.0f,1.0f};
    std::int32_t life=360;
    const Node* custom=nullptr;
    std::uint64_t rng=0;
    std::uint64_t shots=0;
    ULONGLONG seen=0;
    int lastState=-2;
    int logged=0;
    unsigned probe=0;
    std::uint32_t knockTicks=0,knockLogged=0;
    std::uint32_t ticks=0;
    float approachClock=0.0f;
    edf41dragon::Approach approach;
    bool wantPass=false;                 // what the attack request of this frame is
    int approachLogged=0;
    int soundLogged=0;
    // The sounds of its animations. EDF6 looks their names up in its own SEPRESET, which has none of them: it plays nothing.
    std::vector<edf41sound::SoundClip> soundClips;
    edf41sound::Timeline soundTime;
    edf41sound::Channels<edf41c::SoundHandle> soundChannels;
};
void StopSounds(Dragon& d,int fade) noexcept {
    d.soundChannels.StopAll(fade,[](edf41c::SoundHandle& sound,int frames) { edf41c::StopSound(sound,frames); });
    d.soundTime.Reset();
}

TickFn nextTick=nullptr;
std::mutex lock;
std::unordered_map<const void*,Dragon> dragons;
std::vector<std::vector<Node>> customCopies;   // never freed: a bullet keeps a pointer into one

const Node* Key(void* self,const wchar_t* name) noexcept {
    return reinterpret_cast<KeyNodeFn>(image+kKeyNode)(static_cast<char*>(self)+kSgoAt,name);
}
const Node* Child(const Node* array,int i) noexcept {
    return reinterpret_cast<const Node*>(reinterpret_cast<const char*>(array)+array->value)+i;
}
float Number(const Node* n) noexcept {
    if(n->type==2) {
        float f;
        std::memcpy(&f,&n->value,4);
        return f;
    }
    return static_cast<float>(n->value);
}
bool IsArray(const Node* n,int count) noexcept { return n && n->type==0 && n->count==count; }

// The subtree at `src` (numbers and arrays only) laid out in `out` from `at`, each array's children together after it.
bool CopyInto(const Node* src,std::vector<Node>& out,std::size_t at) noexcept {
    out[at]=*src;
    if(src->type==1 || src->type==2)return true;
    if(src->type!=0 || src->count<0 || src->count>16)return false;
    const std::size_t first=out.size();
    out.resize(first+static_cast<std::size_t>(src->count));
    out[at].value=static_cast<std::int32_t>((first-at)*sizeof(Node));
    for(int i=0;i<src->count;++i)
        if(!CopyInto(Child(src,i),out,first+static_cast<std::size_t>(i)))return false;
    return true;
}

const Node* CopyOf(const Node* src) noexcept {
    std::vector<Node> copy(1);
    copy.reserve(64);
    if(!CopyInto(src,copy,0))return nullptr;
    customCopies.push_back(std::move(copy));
    return customCopies.back().data();
}

bool TargetSeTableLayout() noexcept {
    // Exact-build guards for the constructor seam that looks up `se_table` and passes self+0x1B18 to the 0x80-byte
    // SePreset-vector parser, plus the parser itself.  A mismatch disables only this audio substitution.
    static constexpr unsigned char ctorPrint[8]={0x48,0x8D,0x15,0x9E,0xD6,0x47,0x01,0x48};
    static constexpr unsigned char parserPrint[8]={0x48,0x89,0x5C,0x24,0x18,0x55,0x56,0x57};
    return image && Readable(image+kSeTableCtorSite,sizeof(ctorPrint)) &&
        std::memcmp(image+kSeTableCtorSite,ctorPrint,sizeof(ctorPrint))==0 &&
        Readable(image+kSeTableParser,sizeof(parserPrint)) &&
        std::memcmp(image+kSeTableParser,parserPrint,sizeof(parserPrint))==0;
}

bool TargetContactLayout() noexcept {
    // Exact-build guards for the common actor base: initialise object+0xD10 as a SePreset, look up the
    // `ragdoll_contact` SGO key, then build the native contact component at object+0xD00.  A mismatch leaves the
    // stock DragonSmall contact component completely untouched.
    static constexpr unsigned char presetPrint[8]={0x48,0x8D,0x8F,0x10,0x0D,0x00,0x00,0xE8};
    static constexpr unsigned char keyPrint[8]={0x4C,0x8D,0x05,0x3F,0x1A,0x30,0x01,0x48};
    static constexpr unsigned char buildPrint[8]={0x48,0x8D,0x8F,0x00,0x0D,0x00,0x00,0xE8};
    return image && Readable(image+kContactPresetCtorSite,sizeof(presetPrint)) &&
        std::memcmp(image+kContactPresetCtorSite,presetPrint,sizeof(presetPrint))==0 &&
        Readable(image+kContactKeySite,sizeof(keyPrint)) &&
        std::memcmp(image+kContactKeySite,keyPrint,sizeof(keyPrint))==0 &&
        Readable(image+kContactBuildSite,sizeof(buildPrint)) &&
        std::memcmp(image+kContactBuildSite,buildPrint,sizeof(buildPrint))==0;
}

bool PatchSourceContactSound(void* self,Dragon& d) noexcept {
    if(!TargetContactLayout()) {
        if(d.logged<220) {
            ++d.logged;
            Log("EDF41DRAGON %p DragonSmall ragdoll-contact layout fingerprint mismatch; source contact sound not patched",self);
        }
        return false;
    }
    char* me=static_cast<char*>(self);
    if(!Readable(me+kContactCompAt,0xA0) || !Readable(me+kContactSeAt,kSePresetSize))return false;
    alignas(16) unsigned char contact[kSePresetSize];
    // FillSePreset initialises only the temporary record.  The live donor component remains byte-for-byte unchanged on
    // any metadata/bank failure; copy only after the exact source preset has resolved successfully.
    if(!edf41c::FillSePreset(contact,self,L"ドラゴン大衝突")) {
        if(d.logged<220) {
            ++d.logged;
            Log("EDF41DRAGON %p source ragdoll-contact SE metadata/cue unavailable; donor contact preset kept",self);
        }
        return false;
    }
    std::memcpy(me+kContactSeAt,contact,kSePresetSize);
    Log("EDF41DRAGON %p source ragdoll-contact SE patched in native component at +0x%zX; physics/quake/cooldown unchanged",self,kContactCompAt);
    return true;
}

bool PatchSourceNativeSounds(void* self,Dragon& d) noexcept {
    if(!TargetSeTableLayout()) {
        if(d.logged<220) {
            ++d.logged;
            Log("EDF41DRAGON %p DragonSmall se_table layout fingerprint mismatch; source hit/death/blood audio not patched",self);
        }
        return false;
    }
    char* me=static_cast<char*>(self);
    if(!Readable(me+kSeTablePointerAt,sizeof(void*)) || !Readable(me+kSeTableCapacityAt,sizeof(std::uint64_t)) ||
       !Readable(me+kSeTableSizeAt,sizeof(std::uint64_t)))return false;
    unsigned char* entries=*reinterpret_cast<unsigned char**>(me+kSeTablePointerAt);
    const std::uint64_t capacity=*reinterpret_cast<const std::uint64_t*>(me+kSeTableCapacityAt);
    const std::uint64_t size=*reinterpret_cast<const std::uint64_t*>(me+kSeTableSizeAt);
    // This bridge is intentionally exact-build/exact-class: the donor currently has nine roles.  Do not reinterpret a
    // changed table by position merely because the first four entries happen to be readable.
    if(!entries || size!=kDragonSmallSeCount || capacity<size || capacity>64 ||
       !Readable(entries,kDragonSmallSeCount*kSePresetSize)) {
        if(d.logged<220) {
            ++d.logged;
            Log("EDF41DRAGON %p unexpected DragonSmall se_table pointer/count (ptr %p size %llu capacity %llu); source native-timed audio not patched",
                self,entries,static_cast<unsigned long long>(size),static_cast<unsigned long long>(capacity));
        }
        return false;
    }
    alignas(16) unsigned char silent[kSePresetSize],hit[kSePresetSize],death[kSePresetSize],blood[kSePresetSize];
    const bool haveSilent=edf41c::InitSilentSePreset(silent);
    const bool haveHit=edf41c::FillSePreset(hit,self,L"ドラゴン大ヒットエフェクト");
    const bool haveDeath=edf41c::FillSePreset(death,self,L"ドラゴン大ｖ死亡大");
    const bool haveBlood=edf41c::FillSePreset(blood,self,L"敵共通血しぶき大");
    if(!haveSilent || !haveHit || !haveDeath || !haveBlood) {
        if(d.logged<220) {
            ++d.logged;
            Log("EDF41DRAGON %p source native-timed SE unavailable (silent %d hit %d death %d blood %d); donor table kept atomically",
                self,haveSilent ? 1 : 0,haveHit ? 1 : 0,haveDeath ? 1 : 0,haveBlood ? 1 : 0);
        }
        return false;
    }
    // 4.1's loudness for the hit (volume 1.0, pitch 1.0, distances 5 / 100 / 50) is too loud in EDF6: it plays the hit
    // sound for weaker hits too (0x3323D0: from 0.01, 4.1 0x1EDBD0: from 0.1). Keep 4.1's natural pitch and distance/cull
    // curve (pitch 1.06 and cull 6.0 sounded muffled / band-limited) and only lower the volume cleanly.
    const float volume=0.45f,pitch=1.0f,distances[3]={5.0f,100.0f,50.0f};
    std::memcpy(hit+0x74,&volume,4);
    std::memcpy(hit+0x70,&pitch,4);
    std::memcpy(hit+0x10,distances,12);
    std::memcpy(entries+0*kSePresetSize,silent,kSePresetSize);
    std::memcpy(entries+1*kSePresetSize,hit,kSePresetSize);
    std::memcpy(entries+2*kSePresetSize,death,kSePresetSize);
    std::memcpy(entries+3*kSePresetSize,blood,kSePresetSize);
    Log("EDF41DRAGON %p source native-timed SE patched atomically: donor hurt slot 0 silenced; hit/death/blood -> slots 1/2/3",self);
    return true;
}

// The object's configuration: its windows (CAS states resolved), the flame's numbers. false: not a 4.1 dragon (or a
// key is malformed: then it is left as the class makes it).
bool Configure(void* self,Dragon& d) noexcept {
    const Node* windows=Key(self,L"edf41_dragon");
    const Node* flame=Key(self,L"edf41_flame");
    if(!windows || windows->type!=0 || !flame || !IsArray(flame,2))return false;
    char* me=static_cast<char*>(self);
    void* cas=me+kCasAt;
    const int mainPlayer=*reinterpret_cast<int*>(me+kMainPlayerAt);
    const auto byName=reinterpret_cast<StateByNameFn>(image+kStateByName);
    for(int i=0;i<windows->count && d.windowCount<d.capacity;++i) {
        const Node* w=Child(windows,i);
        const Node* s=IsArray(w,3) ? Child(w,0) : nullptr;
        if(!s || s->type!=3 || s->count<=0 || s->count>=64)return false;
        wchar_t name[64]{};   // a string node: count characters at node + value, not NUL-ended
        std::memcpy(name,reinterpret_cast<const char*>(s)+s->value,static_cast<std::size_t>(s->count)*sizeof(wchar_t));
        Window& out=d.windows[d.windowCount++];
        out.state=byName(cas,mainPlayer,name,true);
        out.from=Number(Child(w,1));
        out.to=Number(Child(w,2));
    }
    d.glideAttack=byName(cas,mainPlayer,L"fly_glide_attack",true);
    const Node* body=Child(flame,1);
    if(!IsArray(body,3))return false;
    const Node* kv=Child(body,1);
    if(!kv || kv->type!=0 || kv->count%2)return false;
    for(int i=0;i+1<kv->count;i+=2) {
        const int id=Child(kv,i)->value;
        const Node* v=Child(kv,i+1);
        if(id==0)d.speed=Number(v);
        else if(id==1)d.life=static_cast<std::int32_t>(Number(v));
        else if(id==8)d.size=Number(v);
        else if(id==11)d.hitStop=Number(v);
        else if(id==12 && IsArray(v,4))
            for(int c=0;c<4;++c)d.color[c]=Number(Child(v,c));
    }
    d.custom=CopyOf(Child(body,2));
    if(!d.custom)return false;
    d.sourceNativeAudio=PatchSourceNativeSounds(self,d);
    d.sourceContactAudio=PatchSourceContactSound(self,d);
    const bool sounds=edf41sound::ReadSoundEvents(edf41c::Key(self,L"edf41_sound_events"),
        [&](const wchar_t* state) { return byName(cas,mainPlayer,state,true); },d.soundClips);
    Log("EDF41DRAGON %p sounds of its animations: %s, %d clips",self,sounds ? "on" : "missing in the object",static_cast<int>(d.soundClips.size()));
    return true;
}

float Uniform(std::uint64_t& rng) noexcept {
    rng=rng*6364136223846793005ull+1442695040888963407ull;
    return static_cast<float>((rng>>40)&0xFFFFFF)/16777216.0f;
}

// One FlameBullet02 from the muzzle, along its +Z turned by a random angle up to kCone.
void Breathe(char* self,Dragon& d) noexcept {
    void* mgr=*reinterpret_cast<void**>(image+kBulletMgr);
    void* factory=mgr ? reinterpret_cast<FactoryByNameFn>(image+kFactoryByName)(mgr,L"FlameBullet02") : nullptr;
    if(!factory) {
        if(d.logged<220) { ++d.logged; Log("EDF41DRAGON %p no FlameBullet02 factory (mgr %p)",self,mgr); }
        return;
    }
    alignas(16) float muzzle[16];
    reinterpret_cast<LocatorMatrixFn>(image+kLocatorMatrix)(self+kMuzzleAt,muzzle);
    EnemyControlAimMatrix(self,muzzle); // accepted control point before the original cone RNG; uncontrolled keeps the native locator
    const float* x=muzzle;
    const float* y=muzzle+4;
    const float* z=muzzle+8;
    const float tilt=kCone*Uniform(d.rng),spin=6.2831853f*Uniform(d.rng);
    const float a=std::sin(tilt)*std::cos(spin),b=std::sin(tilt)*std::sin(spin),c=std::cos(tilt);
    float f[3]={z[0]*c+x[0]*a+y[0]*b,z[1]*c+x[1]*a+y[1]*b,z[2]*c+x[2]*a+y[2]*b};
    const float fl=std::sqrt(f[0]*f[0]+f[1]*f[1]+f[2]*f[2]);
    if(fl<1e-6f) {
        if(d.logged<220) { ++d.logged; Log("EDF41DRAGON %p muzzle has no direction",self); }
        return;
    }
    f[0]/=fl; f[1]/=fl; f[2]/=fl;
    float r[3]={f[2],0.0f,-f[0]};
    float rl=std::sqrt(r[0]*r[0]+r[2]*r[2]);
    if(rl<1e-4f) { r[0]=1.0f; r[2]=0.0f; rl=1.0f; }
    r[0]/=rl; r[2]/=rl;
    const float u[3]={f[1]*r[2]-f[2]*r[1],f[2]*r[0]-f[0]*r[2],f[0]*r[1]-f[1]*r[0]};
    alignas(16) const float m[16]={r[0],r[1],r[2],0.0f,u[0],u[1],u[2],0.0f,f[0],f[1],f[2],0.0f,
                                   muzzle[12],muzzle[13],muzzle[14],1.0f};
    alignas(16) unsigned char param[kParamSize];
    reinterpret_cast<ParamCtorFn>(image+kParamCtor)(param);
    const float damage=d.damage(*reinterpret_cast<float*>(self+kLevelAt));
    std::memcpy(param+0x94,&d.speed,4);
    std::memcpy(param+0x98,&d.life,4);
    std::memcpy(param+0x9C,&damage,4);
    std::memcpy(param+0xC0,&d.size,4);
    std::memcpy(param+0xCC,&d.hitStop,4);
    std::memcpy(param+0xD0,d.color,16);
    // EDF4.1 DragonBig's fifth source se_table entry is the FlameBullet02 impact preset.  The converted object carries
    // its exact source SEPRESET row in `edf41_se`; resolve that row to the resident TIKYUU4_EN_DRAGON cue here instead
    // of borrowing DragonSmall/Gray flame audio.  FillSePreset leaves a valid silent preset when source metadata/cue
    // resolution is unavailable, so failure is bounded to sound and never changes projectile gameplay.
    if(!edf41c::FillSePreset(param+0x100,self,L"ドラゴン炎のブレス着弾") && d.logged<220) {
        ++d.logged;
        Log("EDF41DRAGON %p source FlameBullet02 impact SE preset unavailable",self);
    }
    param[0xB7]=1;
    std::memcpy(param+0x90,self+kTeamAt,4);
    reinterpret_cast<WeakAssignFn>(image+kWeakAssign)(param+0x38,self+kWeakAt);
    const void* custom=d.custom;
    const std::uint16_t tag=1;
    std::memcpy(param+0xE8,&custom,8);
    std::memcpy(param+0xF8,&tag,2);
    const std::uint32_t seed=static_cast<std::uint32_t>(Uniform(d.rng)*65535.0f);
    std::memcpy(param+0x1A0,&seed,4);
    reinterpret_cast<SpawnFn>(image+kSpawn)(mgr,m,factory,param);
    reinterpret_cast<ParamDtorFn>(image+kParamDtor)(param);
    if(d.shots++==0)Log("EDF41DRAGON %p first flame: speed %.2f life %d damage %.3f size %.1f",self,d.speed,d.life,damage,d.size);
}

// The entry of `self` (a new one configured), or null when it is not a 4.1 dragon. Call with `lock` held.
Dragon* Find(void* self) noexcept {
    const ULONGLONG now=GetTickCount64();
    auto it=dragons.find(self);
    if(it!=dragons.end() && now-it->second.seen>5000)StopSounds(it->second,0), dragons.erase(it), it=dragons.end();
    if(it==dragons.end()) {
        Dragon d;
        d.marked=Key(self,L"edf41_dragon")!=nullptr;
        if(d.marked) {
            d.ok=Configure(self,d);
            d.rng=reinterpret_cast<std::uintptr_t>(self)^(now*0x9E3779B97F4A7C15ull);
            Log("EDF41DRAGON %p configured=%d windows=%d (%d %.1f..%.1f, %d %.1f..%.1f, %d %.1f..%.1f) glide attack state %d",self,
                d.ok ? 1 : 0,d.windowCount,d.windows[0].state,d.windows[0].from,d.windows[0].to,d.windows[1].state,d.windows[1].from,
                d.windows[1].to,d.windows[2].state,d.windows[2].from,d.windows[2].to,d.glideAttack);
        }
        it=dragons.emplace(self,d).first;
        if(dragons.size()>256)
            for(auto j=dragons.begin();j!=dragons.end();)
                if(j->first!=self && now-j->second.seen>5000)StopSounds(j->second,0), j=dragons.erase(j);
                else ++j;
    }
    it->second.seen=now;
    return it->second.marked && it->second.ok ? &it->second : nullptr;
}

char* MainPlayer(char* self) noexcept {
    const int index=*reinterpret_cast<int*>(self+kMainPlayerAt);
    char* players=*reinterpret_cast<char**>(self+kCasAt+kPlayers);
    return index<0 || !players ? nullptr : players+static_cast<std::size_t>(index)*kPlayerSize;
}

void TickSounds(char* me,Dragon& d,int state,float time) noexcept {
    const auto stop=[](edf41c::SoundHandle& sound,int fade) { edf41c::StopSound(sound,fade); };
    d.soundTime.Step(state,time,d.soundClips,[&](const edf41sound::SoundKey& event) {
        if(event.kind==1) { d.soundChannels.StopOne(event.channel,16,stop); return; }
        if(event.kind!=0 || event.name.empty())return;
        float at[3],matrix[16];
        std::memcpy(at,me+kPosAt,12);
        const int bone=event.node.empty() ? -1 : edf41c::BoneIndex(me+kSkeletonAt,event.node.c_str());
        if(edf41c::BoneMatrix(me+kSkeletonAt,bone,matrix))std::memcpy(at,matrix+12,12);
        const bool played=d.soundChannels.Start(event.channel,[&](edf41c::SoundHandle* sound) {
            return edf41c::PlaySe(me,event.name.c_str(),at,sound);
        },stop);
        if(d.soundLogged<40) {
            ++d.soundLogged;
            char nameUtf8[256]{};
            const int n=WideCharToMultiByte(CP_UTF8,0,event.name.c_str(),-1,nameUtf8,static_cast<int>(sizeof(nameUtf8)),nullptr,nullptr);
            if(n<=0)std::snprintf(nameUtf8,sizeof(nameUtf8),"(utf8-err)");
            Log("EDF41DRAGON %p sound %s at %.1f of state %d, bone %d, channel %d: %s",static_cast<void*>(me),nameUtf8,
                event.time,state,bone,event.channel,played ? "played" : "NOT played");
        }
    },[&] { d.soundChannels.StopAll(16,stop); });
}

// Post-AI work belongs to the real action lifecycle: flame windows, the
// glide clip's completion, damage recovery and bookkeeping continue under player
// input. Only the native autonomous tick is omitted by ControlledTick.
std::uint64_t TickMaintenance(void* self,std::uint64_t r) {
    std::lock_guard<std::mutex> hold(lock);
    Dragon* d=Find(self);
    if(!d)return r;
    char* me=static_cast<char*>(self);
    *reinterpret_cast<float*>(me+kGroundRadiusAt)=kGroundRadius;
    *reinterpret_cast<float*>(me+kCooldownFactorAt)=kCooldownFactor;
    char* clip=MainPlayer(me);
    if(!clip)return r;
    const int state=*reinterpret_cast<int*>(clip+kPlayerState);
    const float time=*reinterpret_cast<float*>(clip+kPlayerTime);
    if(state!=d->lastState && d->logged<200) {   // the first states each dragon plays (the windows' indices above)
        ++d->logged;
        Log("EDF41DRAGON %p state %d -> %d (length %.1f)",self,d->lastState,state,*reinterpret_cast<float*>(clip+kPlayerLength));
    }
    d->lastState=state;
    TickSounds(me,*d,state,time);
    const bool knocked=state>=0 && (state==*reinterpret_cast<int*>(me+kKnockStateAt) || state==*reinterpret_cast<int*>(me+kDownStateAt));
    if(!knocked)d->knockTicks=0;
    else if(d->knockTicks++%kKnockEvery==0 && d->knockLogged<kKnockLines) {   // why it stays down (edf41dragon_wake.h)
        ++d->knockLogged;
        const float* clock=*reinterpret_cast<const float* const*>(me+kStateClockAt);
        const float settle=reinterpret_cast<RestSumFn>(image+kRestSum)(me+kRagdollAt);
        const float seconds=clock ? *clock : -1.0f;
        Log("EDF41DRAGON %p knocked down: state %d clock %.1f s rest sum %.0f (under %.0f gets up) -> %s; 4.1 would %s",self,
            state,seconds,settle,edf41dragon::kSettled,edf41dragon::WakeName(edf41dragon::WakeReason(seconds,settle)),
            edf41dragon::Wakes41(seconds,settle) ? "get up" : "stay down");
    }
    if(++d->ticks%kTrackEvery==0 && d->ticks/kTrackEvery<=kTrackLines) {   // where it flies (does it close on the fight?)
        const float* pos=reinterpret_cast<const float*>(me+kPosAt);
        const char* target=reinterpret_cast<TargetOfFn>(image+kTargetOf)(me);
        float range=-1.0f;   // -1: no target
        if(target) {
            const float* at=*reinterpret_cast<const void* const*>(target+kTargetBodyAt)
                ? reinterpret_cast<const float*>(**reinterpret_cast<char* const* const*>(target+kTargetBodyPosAt)+0x10)
                : reinterpret_cast<const float*>(target+kPosAt);
            const float dx=at[0]-pos[0],dy=at[1]-pos[1],dz=at[2]-pos[2];
            range=std::sqrt(dx*dx+dy*dy+dz*dz);
        }
        Log("EDF41DRAGON %p track: pos %.0f %.0f %.0f state %d time %.0f hp %.0f target %p range %.0f",self,pos[0],pos[1],
            pos[2],state,time,*reinterpret_cast<float*>(me+kHpAt),static_cast<const void*>(target),range);
    }
    // EDF4.1 0x1F13F0 -> 0x1F1580: source `ドラゴン大通過` is a one-shot pass event, not DragonSmall's
    // glide-entry slot 8. A valid target is required first. While the source flame flag is active the callback is
    // selected immediately; otherwise the target point (+30 Y) must have crossed behind the dragon's forward plane.
    if(d->pending(state)) {
        const char* target=reinterpret_cast<TargetOfFn>(image+kTargetOf)(me);
        if(target) {
            const float* at=*reinterpret_cast<const void* const*>(target+kTargetBodyAt)
                ? reinterpret_cast<const float*>(**reinterpret_cast<char* const* const*>(target+kTargetBodyPosAt)+0x10)
                : reinterpret_cast<const float*>(target+kPosAt);
            const bool flameActive=d->active(state,time);
            const float* pos=reinterpret_cast<const float*>(me+kPosAt);
            const float* forward=reinterpret_cast<const float*>(me+0x80);
            const float dx=at[0]-pos[0],dy=(at[1]+30.0f)-pos[1],dz=at[2]-pos[2];
            const float dot=dx*forward[0]+dy*forward[1]+dz*forward[2];
            if(d->consumeSound(state,flameActive,dot)) {
                const bool played=edf41c::PlaySe(self,L"ドラゴン大通過",pos,nullptr);
                Log("EDF41DRAGON %p source pass-by SE fired: reason=%s dot=%.2f played=%d",self,
                    flameActive ? "flame-active" : "target-plane-crossed",dot,played ? 1 : 0);
            }
        }
    }
    if(d->passing(state) && d->finish(state,time,*reinterpret_cast<float*>(clip+kPlayerLength))) {
        reinterpret_cast<PlayStateFn>(image+kPlayState)(me+kCasAt,*reinterpret_cast<int*>(me+kMainPlayerAt),
                                                        *reinterpret_cast<int*>(me+kGlideStateAt),0);
    }
    const bool alive=*reinterpret_cast<float*>(me+kHpAt)>0.0f;
    for(int i=0;i<d->windowCount;++i) {
        const Window& w=d->windows[i];
        if(w.state>=0 && state==w.state && d->logged<240 && (++d->probe%20)==0) {
            ++d->logged;
            Log("EDF41DRAGON %p attack state %d time %.1f window %.1f..%.1f hp %.0f",self,state,time,w.from,w.to,
                *reinterpret_cast<float*>(me+kHpAt));
        }
        if(alive && w.contains(state,time)) {
            Breathe(me,*d);
            break;
        }
    }
    return r;
}

std::uint64_t __fastcall TickHook(void* self,void* arg) {
    if(!IsEdf41ObjectScope())return nextTick(self,arg);
    return TickMaintenance(self,nextTick(self,arg));
}
// The object goes away: a sound it holds (the breath) would play on.
void* __fastcall DeleteHook(void* self,unsigned flags) {
    {
        std::lock_guard<std::mutex> hold(lock);
        const auto it=dragons.find(self);
        if(it!=dragons.end()) {
            StopSounds(it->second,16);
            dragons.erase(it);
        }
    }
    return reinterpret_cast<void*(__fastcall*)(void*,unsigned)>(image+kDelete)(self,flags);
}
void ShutdownSounds() noexcept {
    std::lock_guard<std::mutex> hold(lock);
    for(auto& entry:dragons)StopSounds(entry.second,0);
}
std::uint64_t __fastcall ControlledTick(void* self,void*) {
    return TickMaintenance(self,0);
}
bool OwnsControlledTick(const void* current) noexcept {
    const auto* slot=reinterpret_cast<void* const*>(image+kVtable)+kSlotTick;
    return current==reinterpret_cast<const void*>(&TickHook) && nextTick==reinterpret_cast<TickFn>(image+kTick) &&
        Readable(slot,sizeof(*slot)) && *slot==reinterpret_cast<const void*>(&TickHook);
}

bool ControlledSeed(void* self,std::uint64_t seed) noexcept {
    std::lock_guard<std::mutex> hold(lock);
    if(Dragon* dragon=Find(self))dragon->rng=seed;
    return true; // ordinary unmarked DragonSmall keeps its original RNG path
}

void __fastcall CruiseHook(void* self,void* out,float radius) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<CruiseFn>(image+kCruise)(self,out,radius);
    bool ours=false;
    {
        std::lock_guard<std::mutex> hold(lock);
        ours=Find(self)!=nullptr;
    }
    reinterpret_cast<CruiseFn>(image+kCruise)(self,out,ours ? kCruiseRadius : radius);
    if(!ours)return;
    char* me=static_cast<char*>(self);
    float* point=reinterpret_cast<float*>(me+kCruisePointAt);
    point[1]=edf41dragon::CruiseHeight(reinterpret_cast<const float*>(me+kHomeAt)[1],point[1]);
}

// Cruising: the frames to the next approach count as in 4.1 (edf41dragon_approach.h).
bool __fastcall CruiseStepHook(void* self) {
    int* count=reinterpret_cast<int*>(static_cast<char*>(self)+kApproachCountAt);
    const int before=*count;
    const bool started=reinterpret_cast<CruiseStepFn>(image+kCruiseStep)(self);
    if(!IsEdf41ObjectScope())return started;
    std::lock_guard<std::mutex> hold(lock);
    if(Find(self))*count=edf41dragon::CruiseCount(before,*count,started);
    return started;
}

void SetState(char* machine,std::size_t fn) {
    struct { void* fn; std::uint64_t adj; } state{image+fn,0};
    reinterpret_cast<SetStateFn>(image+kBodySetState)(machine,&state,0);
}
bool Gliding(char* me) {
    struct { void* fn; std::uint64_t adj; } state{image+kGlideState,0};
    return reinterpret_cast<bool(__fastcall*)(void*,void*)>(image+kIsState)(me+kBodyMachineAt,&state);
}

// The approach (0x330FD0) as 4.1 has it (edf41dragon_approach.h): the giant's own height, start radius and patience, and one
// attack. The class's own part of the state is left with its clock only: no shots, and a target that is always ahead.
void __fastcall ApproachSteerHook(void* self,float* point,float a,float b,bool c,float e) {
    char* me=static_cast<char*>(self);
    bool ours=false;
    if(IsEdf41ObjectScope()) {
        std::lock_guard<std::mutex> hold(lock);
        if(Dragon* d=Find(self)) {
            ours=true;
            float* radius=reinterpret_cast<float*>(me+kApproachRadiusAt);
            const float before=*radius;
            *radius=edf41dragon::StartRadius(before);
            point[1]+=edf41dragon::kExtraHeight;
            if(float* clock=*reinterpret_cast<float**>(me+kApproachClockAt)) {
                if(*clock<d->approachClock)d->approach.Restart();
                *clock=edf41dragon::SlowClock(*clock,d->approachClock);
            }
            if(before!=*radius) {
                d->approach.Restart();
                if(d->approachLogged<8) {
                    ++d->approachLogged;
                    const float* pos=reinterpret_cast<const float*>(me+kPosAt);
                    Log("EDF41DRAGON %p approach: from y %.0f to y %.0f (30 over the target), start radius %.0f -> %.0f",self,pos[1],
                        point[1],before,*radius);
                }
            }
        }
    }
    reinterpret_cast<SteerFn>(image+kSteer)(self,point,a,b,c,e);
    if(!ours)return;
    const float* pos=reinterpret_cast<const float*>(me+kPosAt);
    const float* ahead=reinterpret_cast<const float*>(me+kForwardAt);
    const float way[3]={point[0]-pos[0],point[1]-pos[1],point[2]-pos[2]};
    const float range=std::sqrt(way[0]*way[0]+way[1]*way[1]+way[2]*way[2]);
    const float cosine=range>1e-3f ? (way[0]*ahead[0]+way[1]*ahead[1]+way[2]*ahead[2])/range : 1.0f;
    const float* clock=*reinterpret_cast<const float* const*>(me+kApproachClockAt);
    const bool late=clock && *clock>kApproachTime;      // the class goes back to circling by itself
    const bool gliding=Gliding(me);
    auto order=edf41dragon::Order::Turn;
    if(!late) {
        std::lock_guard<std::mutex> hold(lock);
        if(Dragon* d=Find(self)) {
            const char* clip=MainPlayer(me);
            const bool flame=clip && d->active(*reinterpret_cast<const int*>(clip+kPlayerState),*reinterpret_cast<const float*>(clip+kPlayerTime));
            order=d->approach.Step(cosine,range,*reinterpret_cast<const float*>(me+kApproachRadiusAt),flame,Uniform(d->rng));
            d->wantPass=order==edf41dragon::Order::Pass;
            if(order!=edf41dragon::Order::Turn && d->logged<220) {
                ++d->logged;
                Log("EDF41DRAGON %p %s: range %.0f, %.0f degrees off, gliding=%d",self,order==edf41dragon::Order::Pass ? "pass" :
                    order==edf41dragon::Order::Hover ? "hover" : "climb",range,std::acos(std::fmax(-1.0f,std::fmin(1.0f,cosine)))*57.29578f,
                    gliding ? 1 : 0);
            }
        }
    }
    *reinterpret_cast<int*>(me+kApproachShotsAt)=0;
    for(int k=0;k<3;++k)point[k]=pos[k]+ahead[k]*1000.0f;
    // 4.1 takes the pass's request in a glide only (0x1EE68D), the hover's in any flight; the flight path is the same either way.
    if(order==edf41dragon::Order::Hover || (order==edf41dragon::Order::Pass && gliding))me[kAttackRequestAt]=1;
    if(order==edf41dragon::Order::Hover)SetState(me+kFlightMachineAt,kCircleState);
    else if(order==edf41dragon::Order::Climb)SetState(me+kFlightMachineAt,kClimbState);
}

void __fastcall GlideFireHook(void* self) {
    if(!IsEdf41ObjectScope())return reinterpret_cast<FireballFn>(image+kFireball)(self);
    char* me=static_cast<char*>(self);
    bool pass=false;
    {
        std::lock_guard<std::mutex> hold(lock);
        Dragon* d=Find(self);
        if(!d) {
            reinterpret_cast<FireballFn>(image+kFireball)(self);
            return;
        }
        char* clip=MainPlayer(me);
        if(clip && *reinterpret_cast<int*>(clip+kPlayerState)==d->glideAttack)return;   // a pass under way
        pass=d->wantPass && d->start(0.0f);
        d->wantPass=false;
        if(pass) {
            reinterpret_cast<PlayStateFn>(image+kPlayState)(me+kCasAt,*reinterpret_cast<int*>(me+kMainPlayerAt),
                                                            d->glideAttack,0);
        }
    }
    if(!pass)SetState(me+kBodyMachineAt,kHoverAttackState);
}
}  // namespace

bool InstallEdf41Dragon() noexcept {
    if(!Cfg().edf41Ai) {
        Log("EDF41DRAGON off (ini Edf41Ai=0)");
        return false;
    }
    void** vtable=reinterpret_cast<void**>(image+kVtable);
    void* const tick=vtable[kSlotTick];
    if(tick!=image+kTick) {
        Log("EDF41DRAGON DragonSmall vtable slot 7 is %p, not EDF+%zX: not hooked",tick,kTick);
        return false;
    }
    nextTick=reinterpret_cast<TickFn>(tick);
    const bool t=PatchVtableSlot(vtable+kSlotTick,tick,reinterpret_cast<void*>(&TickHook));
    const bool ends=PatchVtableSlot(vtable+kSlotDelete,image+kDelete,reinterpret_cast<void*>(&DeleteHook));
    edf41c::AtGameShutdown(&ShutdownSounds);
    // MissionBundle scope: player Enemy Control is unrelated to EDF4.1 mission playback.
    // Keep the native 4.1 dragon behavior hooks, but do not register a controllable-enemy extension.
    const bool control=true;
    bool changed=false;
    int cruise=0;
    for(const std::size_t site:kCruiseSites)
        cruise+=RedirectCall(image+site,image+kCruise,reinterpret_cast<void*>(&CruiseHook),changed) ? 1 : 0;
    const bool glide=RedirectCall(image+kGlideFireSite,image+kFireball,reinterpret_cast<void*>(&GlideFireHook),changed);
    const bool approach=RedirectCall(image+kApproachSteerSite,image+kSteer,reinterpret_cast<void*>(&ApproachSteerHook),changed);
    const bool step=RedirectCall(image+kCruiseStepSite,image+kCruiseStep,reinterpret_cast<void*>(&CruiseStepHook),changed);
    Log("EDF41DRAGON hooked: tick=%d delete=%d cruise=%d/2 step=%d glide fire=%d approach=%d (MissionBundle Enemy Control disabled)",t ? 1 : 0,ends ? 1 : 0,cruise,step ? 1 : 0,
        glide ? 1 : 0,approach ? 1 : 0);
    return t && cruise==2 && step && glide && approach;
}
}  // namespace crew
