// EDF4.1 Hector's attack behaviour that EDF6's Berserker keys cannot say (src/edf41ai.cpp hooks the game with it,
// tools/hector_ai_check.cpp checks it offline). No game, no Windows. Source: EDF41.exe, class Hector (vtable 0xA987E0;
// jobs/4bf89026/tmp/behav_hector/NOTES.md and hector_all.txt there): weapon pick 0x223B10, the AI 0x223470, the phase
// reset 0x223970.
//  - Weapon pick (every 300 + rand(300) frames; EDF6's gun_attack interval in the object's data): the arms whose
//    hector_weapon_range is greater than the horizontal (x, z) distance to the target are the candidates. None: nothing
//    fires. One: that arm. Both: if rand(2) == 0 or the two arms hold the same weapon class (typeid equal) both fire,
//    otherwise one of them, chosen by another rand(2).
//  - Back-off cycle: a counter starts at dwellBase + rand(dwellRand) frames and counts down only while the target is
//    within `near` (150) units, by 2 a frame inside the stop radius (stopMin + rand * (stopMax - stopMin), drawn again
//    every cycle) and by 1 outside it. At zero the Hector walks backward facing the target for retreatBase +
//    rand(retreatRand) frames, then the cycle starts again. Inside `near` it walks up to the target in a straight line
//    and stands inside the stop radius.
//  - Speed (0x223470 / 0x2216F0): the walk command is the object's +0x278 (1.0, GameObjectBase's default, 0x28D0EF),
//    -1 of it backing off (0x2237FF loads -1 into xmm7; 0x2238BB multiplies the same command by it); the local velocity
//    eases 10 % a frame to 0.1 x the command, x 60 per second (0x2218D0, 0x221A31, 0x221B30): 6 units/s both ways,
//    everywhere (no slower battle walk). EDF6's
//    MoveTo (0x33E3B0) makes the walk vector |speed| long and the class scales it by WalkingEnemyBase.MoveSpeed[0] = 6
//    (0x53D7CC); the class's own speeds are 0.125 in the chase state (0x34DA46) and 0.9..1.2 x linear_speed following,
//    so Steer gives the speed 4.1 has.
//  - Weapon aim (class Hector_WeaponBase, 0x22ADF0 with 0x22AA90): from the start of an attack (0x2259D8, +0xF2 = 1) to
//    its end (0x229FFB) the whole arm turns to the target. hector_weapon names two bones: the weapon hangs on the first
//    (arms_l), the turn goes to the second (shoulder_l1: 0x222050 multiplies its local by the weapon's quaternion +0xE0).
//    The turn is roll (z), pitch (x), yaw (y) in the chest's frame. Each frame the weapon's own direction is compared
//    with the way to the target and the difference is added; pitch is held in [-pi/2, 0.4 pi]; the arm on side 1 (arms_r,
//    hector_weapon's third field) gives up (back to 0) past a yaw of -0.6 pi and stops at 0.7 pi, side 0 the mirror; the
//    roll is -0.6 of the yaw, outwards only. All ease 10 % a frame (0x22AFCA), out of an attack they shrink 5 % (0x22B001).
//  - The chest (0x221E40) turns by half the angle to the target while a weapon attacks and 120 frames after, 10 % a frame.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace hector {
constexpr int kArms=2;
constexpr unsigned kArmLeft=1u,kArmRight=2u;       // PickArms' mask: arms_l is gun_control's entry 0

// An address alone is not an instance: the game's weak-this control block changes on respawn/reuse.
// A missing Hector marker must also invalidate state, even if the control block still matches.
constexpr bool CacheMatches(const void* cachedControl,const void* liveControl,bool marked) noexcept {
    return marked && liveControl && cachedControl==liveControl;
}

// hector_ai_setting [720, 1440, 540, 720, 150, 20, 80] of the 4.1 object, and what each arm holds.
struct Config {
    float range[kArms]{};       // hector_weapon_range of arms_l, arms_r
    bool sameWeapon=false;      // both arms hold the same weapon class
    float dwellBase=720.0f,dwellRand=1440.0f;
    float retreatBase=540.0f,retreatRand=720.0f;
    float closeIn=150.0f;
    float stopMin=20.0f,stopMax=80.0f;
};

// A small xorshift: the cycle needs rand(n), not a particular sequence.
struct Rng {
    std::uint64_t s=0x9E3779B97F4A7C15ull;
    void Seed(std::uint64_t v) noexcept { s=v ? v : 0x9E3779B97F4A7C15ull; for(int i=0;i<4;++i)Next(); }
    std::uint64_t Next() noexcept {
        s^=s<<13; s^=s>>7; s^=s<<17;
        return s;
    }
    float Unit() noexcept { return static_cast<float>(Next()>>40)/16777216.0f; }                 // [0, 1)
    int Below(int n) noexcept { return n<=1 ? 0 : static_cast<int>(Next()>>33)%n; }               // [0, n)
};

enum class Phase { Approach, Retreat };
enum class Event { None, BackoffStart, BackoffEnd };

struct Cycle {
    Phase phase=Phase::Approach;
    int counter=0;              // +0x15F8: frames left of the advance dwell (EDF41.exe 0x2235E4 / 0x22363A)
    int retreatLeft=0;          // +0x15F4: frames left of the back-off, drawn at cycle reset (0x223651 / 0x223A40)
    float stopRadius=50.0f;     // +0x1600: drawn from [stopMin, stopMax) in 10000 steps (0x223AE3..0x223B03)
};

inline int Roll(float base,float spread,Rng& rng) noexcept { return static_cast<int>(base)+rng.Below(static_cast<int>(spread)); }

// The cycle's start / reset (EDF41.exe 0x223970): rolls dwell (+0x15F8), retreat (+0x15F4), and stop radius (+0x1600) up front.
inline Cycle Begin(const Config& c,Rng& rng) noexcept {
    Cycle y;
    y.phase=Phase::Approach;
    y.counter=Roll(c.dwellBase,c.dwellRand,rng);
    y.retreatLeft=Roll(c.retreatBase,c.retreatRand,rng);
    y.stopRadius=c.stopMin+static_cast<float>(rng.Below(10000))*0.0001f*(c.stopMax-c.stopMin);
    return y;
}

// One frame with the target `dist` away horizontally and optionally `dist3d` in 3D (EDF41.exe 0x223575..0x2236D6).
// When +0x15F8 > 0: decrement by 1 if horiz dist < closeIn (0x2235E4) and by 1 if 3D dist < stopRadius (0x22363A);
// retreating stays false. When +0x15F8 <= 0 and +0x15F4 > 0: decrement +0x15F4 (0x223651) and retreat.
// When both are <= 0: call Begin (0x223970) on that frame without decrementing either timer.
inline Event Step(Cycle& y,const Config& c,Rng& rng,float dist,float dist3d=-1.0f) noexcept {
    if(y.counter>0) {
        y.phase=Phase::Approach;
        const float d3=dist3d>=0.0f ? dist3d : dist;
        if(dist<c.closeIn)--y.counter;
        if(d3<y.stopRadius)--y.counter;
        return Event::None;
    }
    if(y.retreatLeft>0) {
        const bool started=y.phase!=Phase::Retreat;
        y.phase=Phase::Retreat;
        --y.retreatLeft;
        return started ? Event::BackoffStart : Event::None;
    }
    y=Begin(c,rng);
    return Event::BackoffEnd;
}

constexpr float kWalkSpeed=1.0f;       // 4.1's walk command (+0x278)
constexpr float kRetreatSpeed=kWalkSpeed;  // 4.1 0x2238BB: -1 x the same command, facing the target

// How the walk is steered this frame (4.1's AI 0x2234B6..0x2238BF, every frame, at any distance): with a target the
// heading is the target itself (its position minus the Hector's) unless a route gives a point (Drive below), the body turns to it
// (clamp(10 x angle, -1, 1) x 0.03 rad a frame: EDF6's FaceTarget with limit 0.1 x TurnSpeed 0.3) and the walk command
// is along the body's own facing only (+0x338, the local z: forward 1, backing off -1 while still facing the
// target, 0 inside the stop radius). It never walks sideways. EDF6's Berserker in a fight (its follow state 0x34D890)
// faces the target but walks to a point beside it (0x3408D0: a slot plus the target's lead), so the legs walk forward
// while the body slides up to 90 degrees sideways (2026-10-18 M113: 43 % of the walking frames over 11 degrees off).
// `takeover` false (no target): the game's own walk. `retreat`: walk backward. `go` false: stand. `speed`: MoveTo's
// speed argument in every case (the length of the walk vector the class multiplies by MoveSpeed[0]).
struct Walk {
    bool takeover=false;
    bool retreat=false;
    bool go=true;
    float speed=kWalkSpeed;
};

inline Walk Steer(const Cycle& y,const Config& c,float dist,bool haveTarget=true,float dist3d=-1.0f) noexcept {
    (void)c;
    Walk w;
    if(!haveTarget)return w;
    w.takeover=true;
    w.speed=kWalkSpeed;
    // 0x223607..0x223649: on the way to the target itself it stands, without turning, inside the stop radius.
    w.go=y.phase==Phase::Retreat || (dist3d>=0.0f ? dist3d : dist)>=y.stopRadius;
    if(y.phase==Phase::Retreat) { w.retreat=true; w.speed=kRetreatSpeed; }
    return w;
}

// Where the walk goes (EDF41.exe 0x22342A..0x2238BF). A live point of the mission's route or path network (SetAiRoute,
// SetAiPath: 4.1 +0x270 / +0x280 / +0x290) comes before the target, in a fight too: the network's explorer itself picks the
// next point toward the target. The target is the heading only without such a point. Backing off turns the explorer round
// (0x223675: its direction becomes 1, the points lead away) and the body walks backward to them, its back first.
// Inside the stop radius it stands only when it heads for the target, not on a route (0x223640).
// It walks along its own facing only (+0x338), so it turns in an arc and never slides sideways.
// The speed is the script's (SetAiMoveSpeed, 4.1 +0x278, EDF6 +0x4B8), 1.0 by default.
enum class Goal { None, Route, Target };
struct Drive {
    Goal goal=Goal::None;
    bool backward=false;        // walk along the body's local -z
    bool faceAway=false;        // the body turns its back to the goal
    float speed=kWalkSpeed;     // always positive
};
inline float ScriptSpeed(float v) noexcept { return std::isfinite(v) && v>=0.0f ? v : kWalkSpeed; }
inline Drive Choose(bool routePoint,bool fights,const Walk& walk,float scriptSpeed) noexcept {
    Drive d;
    d.goal=routePoint ? Goal::Route : fights && walk.go ? Goal::Target : Goal::None;
    d.backward=fights && walk.retreat;
    d.faceAway=d.backward && routePoint;
    d.speed=walk.speed*ScriptSpeed(scriptSpeed);
    return d;
}

// Not 4.1's: a Hector that is told to walk and does not get anywhere (caught on a building's edge; EDF6's collision is
// another one than 4.1's) turns aside for a while. Once a second the way made is compared with the way commanded.
constexpr float kStuckShare=0.25f,kDetourAngle=1.0f;   // radians
constexpr int kStuckEvery=60,kStuckTimes=3,kDetourFrames=150;
// The speed that Unstick may count: the command, but no more than the controller really passes on. A Hector that lands
// stands still for a moment although it is told to walk; that is not "held". `asked` below 0: not known.
inline float CountedSpeed(float command,float asked) noexcept {
    return asked<0.0f ? command : (std::min)(std::fabs(command),asked);
}
struct Unstick {
    float x=0.0f,z=0.0f,wanted=0.0f;
    int frames=0,slow=0,detour=0,tries=0;
    // One frame; `speed`: the walk command (6 units a second for 1). The angle to add to the heading.
    float Step(float px,float pz,float speed) noexcept {
        if(frames==0) { x=px; z=pz; wanted=0.0f; }
        wanted+=std::fabs(speed)*0.1f;
        if(++frames>kStuckEvery) {
            const float dx=px-x,dz=pz-z,made=std::sqrt(dx*dx+dz*dz);
            frames=0;
            if(wanted<1.5f)slow=0;                       // it mostly stood on purpose
            else if(made<wanted*kStuckShare)++slow;
            else { slow=0; if(detour==0)tries=0; }
            if(slow>=kStuckTimes && detour==0) { slow=0; detour=kDetourFrames; ++tries; }
        }
        if(detour==0)return 0.0f;
        --detour;
        const float angle=tries>2 ? 2.0f*kDetourAngle : kDetourAngle;
        return (tries&1)!=0 ? angle : -angle;
    }
};

// What a Hector stands on. 4.1 moves it with CharacterControl_Walk (init 0x575F10, called at 0x21DBB3: a capsule of radius
// 10, slope limit 1.09956 rad = 63 degrees at 0x21DB48): only a surface within the limit carries it, a steeper one is an
// obstacle to slide along. EDF6's WalkingEnemyBase has CharacterControl_Cling (object +0x1160), a sphere. A Hector's data
// (Cling 0, ClingTilt 0.7) already keep it off walls (0x53E612), and off slopes over 45 degrees too. In the air 4.1 still adds
// the walk velocity (0x576554), Cling does not (0x6DAF80). hector_walk.h has 4.1's controller; this is the way back to Cling.
constexpr float kSlopeCosine=0.45399f;   // cos 1.09956
inline bool Carries(const float* normal) noexcept { return normal[1]>=kSlopeCosine; }
// The falling speed to keep. A body caught between two steep faces does not fall, but its speed would grow without end.
constexpr float kHeldFall=-6.0f;         // 4.1's push-down speed (walk +0x74, 0x5760A8)
inline float FallSpeed(float ballistic,float real) noexcept {
    return ballistic<kHeldFall && real>-1.0f ? kHeldFall : ballistic;
}

// ---- the walk animation (4.1: mode 0x2220E0, state and rate 0x2224E0, re-chosen every frame) --------------------------
// 4.1 picks the legs' animation from what the body does, not from what it is told: the yaw change this frame (+0x1314),
// the eased local velocity per frame (+0x12E0 x / +0x12E8 z) and the walk command per frame (+0x12F0, 0.1 x the AI's):
//  - stand when all three are about zero (|yaw step| < 1e-4, |v|^2 < 1e-4, |command|^2 < 1e-8);
//  - turn when the yaw changes (> 1e-4) and either nothing is commanded or the turn outweighs the walk
//    (|yaw step| > 0.4 |v|): turn_l for a growing yaw, turn_r otherwise, at |yaw step| x v_turn_animation_speed (112);
//  - otherwise walk along the velocity's larger local axis: x > 0 walk_l, x <= 0 walk_r when |x| > |z|, else z > 0
//    walk_f, z <= 0 walk_b, at |v| x v_walk_animation_speed (10: 1.0 at 4.1's 0.1 a frame).
// EDF6's WalkingEnemyBase decides it otherwise (its walk state 0x540710: by the walk command against 22.5 degree side
// windows, 0x53C4A0; its stand state 0x5405B0: a turn only past FaceTarget's clamp 0.1 (+0xFA4), which Berserker's
// walking states clamp to exactly 0.1, 0x34D8E9 / 0x34D95A / 0x34DA6A, so never, and at the clamped angle x 112):
// a Hector standing while it turns to its target plays stand and slides round on its feet.
enum class Gait { Stand, WalkF, WalkB, WalkL, WalkR, TurnL, TurnR };
constexpr float kGaitStill=1e-4f,kGaitCommand=1e-8f,kGaitTurnOverWalk=0.4f;

// yawStep: this frame's yaw change (radians); vx, vz: the velocity per frame in the body's frame (+x the model's x
// axis, +z its forward); command2: the squared walk command per frame.
inline Gait PickGait(float yawStep,float vx,float vz,float command2) noexcept {
    const float turn=std::fabs(yawStep);
    const float v2=vx*vx+vz*vz;
    if(turn<kGaitStill && v2<kGaitStill && command2<kGaitCommand)return Gait::Stand;
    if(turn>kGaitStill && (command2<kGaitCommand || turn>kGaitTurnOverWalk*std::sqrt(v2)))
        return yawStep>0.0f ? Gait::TurnL : Gait::TurnR;
    if(std::fabs(vx)>std::fabs(vz))return vx>0.0f ? Gait::WalkL : Gait::WalkR;
    return vz>0.0f ? Gait::WalkF : Gait::WalkB;
}

// The playback rate 4.1 gives `g`: walkSpeed / turnSpeed are the CAS variables v_walk_animation_speed and
// v_turn_animation_speed (per frame units, as 4.1 multiplies them).
inline float GaitRate(Gait g,float yawStep,float vx,float vz,float walkSpeed,float turnSpeed) noexcept {
    switch(g) {
    case Gait::TurnL: case Gait::TurnR: return std::fabs(yawStep)*turnSpeed;
    case Gait::WalkF: case Gait::WalkB: case Gait::WalkL: case Gait::WalkR: return std::sqrt(vx*vx+vz*vz)*walkSpeed;
    case Gait::Stand: default: return 1.0f;
    }
}

// ---- weapon aim -------------------------------------------------------------------------------------------------------
constexpr float kPi=3.14159265358979f;
constexpr float kPitchMin=-0.5f*kPi,kPitchMax=0.4f*kPi;
constexpr float kYawGiveUp=0.6f*kPi,kYawStop=0.7f*kPi;
constexpr float kAimEase=0.1f,kAimRelax=0.95f;
constexpr float kRollShare=0.6f;
constexpr int kChestHold=120;

struct ArmAim {
    float pitch=0.0f,yaw=0.0f,roll=0.0f;
};

inline float Wrap(float a) noexcept { return std::remainder(a,2.0f*kPi); }
inline float PitchOf(const float* v) noexcept {
    const float flat=std::sqrt(v[0]*v[0]+v[2]*v[2]);
    return flat>1e-6f || std::fabs(v[1])>1e-6f ? -std::atan2(v[1],flat) : 0.0f;
}
inline float YawOf(const float* v) noexcept { return std::fabs(v[0])+std::fabs(v[2])>1e-6f ? std::atan2(v[0],v[2]) : 0.0f; }

// One frame of the arm on `side` (0 arms_l, 1 arms_r). `forward`: where the weapon points now, with the arm turned by `a`;
// `to`: the way from the weapon to the target. Both in the frame of the bone the arm hangs on.
inline void StepAim(ArmAim& a,bool attacking,int side,const float* forward,const float* to) noexcept {
    if(!attacking) {
        a.pitch*=kAimRelax;
        a.yaw*=kAimRelax;
        a.roll*=kAimRelax;
        return;
    }
    float pitch=a.pitch+PitchOf(to)-PitchOf(forward);
    if(pitch<kPitchMin)pitch=kPitchMin;
    if(pitch>kPitchMax)pitch=kPitchMax;
    const float turn=Wrap(a.yaw+Wrap(YawOf(to)-YawOf(forward)));
    const float out=side==1 ? turn : -turn;              // side 1's limits as 4.1 has them, side 0 the mirror
    float yaw=out>kYawStop ? kYawStop : out;
    if(out<-kYawGiveUp) { pitch=0.0f; yaw=0.0f; }
    float roll=-kRollShare*out;
    if(roll>0.0f)roll=0.0f;
    if(roll<-0.5f*kPi)roll=-0.5f*kPi;
    if(side!=1) { yaw=-yaw; roll=-roll; }
    a.pitch+=(pitch-a.pitch)*kAimEase;
    a.yaw+=(yaw-a.yaw)*kAimEase;
    a.roll+=(roll-a.roll)*kAimEase;
}

// The chest's turn. `to`: the way from the chest to the target in the body's frame.
struct ChestAim {
    float yaw=0.0f,wanted=0.0f;
    int hold=0;
    void Step(bool attacking,const float* to) noexcept {
        if(attacking) {
            wanted=0.5f*YawOf(to);
            hold=kChestHold;
        } else if(hold>0)--hold;
        else wanted=0.0f;
        yaw+=(wanted-yaw)*kAimEase;
    }
};

// Row-vector 4x4 matrices (rows x, y, z, position; v' = v M), the game's layout.
inline void Mul4(const float* a,const float* b,float* out) noexcept {
    float r[16];
    for(int i=0;i<4;++i)
        for(int j=0;j<4;++j)
            r[i*4+j]=a[i*4+0]*b[0*4+j]+a[i*4+1]*b[1*4+j]+a[i*4+2]*b[2*4+j]+a[i*4+3]*b[3*4+j];
    for(int i=0;i<16;++i)out[i]=r[i];
}

// The inverse of an affine matrix (any invertible 3x3 part, last column 0 0 0 1). false: singular.
inline bool InverseAffine(const float* m,float* out) noexcept {
    const float a=m[0],b=m[1],c=m[2],d=m[4],e=m[5],f=m[6],g=m[8],h=m[9],i=m[10];
    const float A=e*i-f*h,B=-(d*i-f*g),C=d*h-e*g;
    const float det=a*A+b*B+c*C;
    if(!(std::fabs(det)>1e-12f))return false;
    const float k=1.0f/det;
    float r[16]={A*k,-(b*i-c*h)*k,(b*f-c*e)*k,0.0f, B*k,(a*i-c*g)*k,-(a*f-c*d)*k,0.0f, C*k,-(a*h-b*g)*k,(a*e-b*d)*k,0.0f,
                 0.0f,0.0f,0.0f,1.0f};
    for(int j=0;j<3;++j)r[12+j]=-(m[12]*r[0+j]+m[13]*r[4+j]+m[14]*r[8+j]);
    for(int j=0;j<16;++j)out[j]=r[j];
    return true;
}

// Rz(roll) Rx(pitch) Ry(yaw), 4.1's order (0x22B109..0x22B186): with no roll +Z goes to (cos p sin y, -sin p, cos p cos y).
inline void AimRotation(const ArmAim& a,float* out) noexcept {
    const float cp=std::cos(a.pitch),sp=std::sin(a.pitch),cy=std::cos(a.yaw),sy=std::sin(a.yaw);
    const float cr=std::cos(a.roll),sr=std::sin(a.roll);
    const float z[16]={cr,sr,0.0f,0.0f, -sr,cr,0.0f,0.0f, 0.0f,0.0f,1.0f,0.0f, 0.0f,0.0f,0.0f,1.0f};
    const float r[16]={cy,0.0f,-sy,0.0f, sp*sy,cp,sp*cy,0.0f, cp*sy,-sp,cp*cy,0.0f, 0.0f,0.0f,0.0f,1.0f};
    Mul4(z,r,out);
}

// A bone's local turned by `rot` in its parent's frame, about the bone itself.
inline void TurnLocal(const float* local,const float* rot,float* out) noexcept {
    float r[16];
    Mul4(local,rot,r);
    for(int i=12;i<16;++i)r[i]=local[i];
    for(int i=0;i<16;++i)out[i]=r[i];
}

// The target in a frame: the components of `to - frame position` along the frame's (normalised) axes.
inline void InFrame(const float* frame,const float* to,float* l) noexcept {
    const float d[3]={to[0]-frame[12],to[1]-frame[13],to[2]-frame[14]};
    for(int row=0;row<3;++row) {
        const float* v=frame+row*4;
        const float n=std::sqrt(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
        l[row]=n>1e-6f ? (d[0]*v[0]+d[1]*v[1]+d[2]*v[2])/n : 0.0f;
    }
}

// The arms that start an attack (kArmLeft | kArmRight) with the target `dist` away; 0 when no arm reaches it.
inline unsigned PickArms(const Config& c,Rng& rng,float dist) noexcept {
    const bool left=c.range[0]>dist,right=c.range[1]>dist;
    if(!left && !right)return 0u;
    if(left!=right)return left ? kArmLeft : kArmRight;
    if(rng.Below(2)==0 || c.sameWeapon)return kArmLeft|kArmRight;
    return rng.Below(2)==0 ? kArmLeft : kArmRight;
}

// ---- the weapons' own animations and the head (4.1's weapon state machines; EDF41.exe) -------------------------------
// 401 cannon (0x227C1C .. 0x2280BA) and launcher (0x229B00 .. 0x229F9C): an attack plays the weapon CAS's `open` (the
// barrel halves part, 60 / 120 frames), fires only when it is open, and plays `close` when the attack ends. 401 gatling
// (0x228BF0): its barrels turn all the time, the CAS variable v_roll_speed (+0x6B4) set every frame to +0x6C0, 1 from the
// start (0x2285C3) and 5 from its first attack on (0x228FAB, never set back). Their CAS clips come with the object's SGO
// (tools/make_edf41_objects.py hector_anim: per frame, per bone, translation and rotation as the clip has them); the
// plugin writes them as the bones' locals while the arm's battery attacks; the battery's charge time is 4.1's time to
// the first shot (tools/make_edf41_objects.py HECTOR_CHARGE: open, then the cannon's charge), so it fires once open. The head (Hector 0x222D80 .. 0x223070, player `head`): closed for 300 +
// rand(900) frames, `open`, open for 300 + rand(900) frames, `close`, again.
enum class WeaponKind { None=0, OpenClose=1, Roll=2 };
constexpr int kKeyFloats=7;                     // tx ty tz qx qy qz qw
constexpr float kRollIdle=1.0f,kRollFiring=5.0f;
constexpr int kHeadWaitBase=300,kHeadWaitRand=900;

// One clip: `frames` keys `step` frames apart, each kKeyFloats per bone.
struct Clip {
    int frames=0;
    float step=1.0f;
    const float* keys=nullptr;  // frames * bones * kKeyFloats
    float Length() const noexcept { return frames>1 ? step*static_cast<float>(frames-1) : 0.0f; }
};

// The pose of bone `b` (of `bones`) at `time` (clamped, or wrapped when `loop`): translation lerped, rotation nlerped
// (the shorter way).
inline void SamplePose(const Clip& c,int bones,int b,float time,bool loop,float* out) noexcept {
    if(c.frames<=0 || !c.keys) { for(int i=0;i<kKeyFloats;++i)out[i]=i==6 ? 1.0f : 0.0f; return; }
    const float len=c.Length();
    if(loop && len>0.0f) { time=std::fmod(time,len); if(time<0.0f)time+=len; }
    float f=c.step>0.0f ? time/c.step : 0.0f;
    if(f<0.0f)f=0.0f;
    int i=static_cast<int>(f);
    if(i>=c.frames-1) { i=c.frames-1; f=static_cast<float>(i); }
    const float u=f-static_cast<float>(i);
    const int j=i+1<c.frames ? i+1 : i;
    const float* a=c.keys+(static_cast<std::size_t>(i)*bones+b)*kKeyFloats;
    const float* z=c.keys+(static_cast<std::size_t>(j)*bones+b)*kKeyFloats;
    for(int k=0;k<3;++k)out[k]=a[k]+(z[k]-a[k])*u;
    const float dot=a[3]*z[3]+a[4]*z[4]+a[5]*z[5]+a[6]*z[6];
    const float s=dot<0.0f ? -1.0f : 1.0f;
    float q[4],n=0.0f;
    for(int k=0;k<4;++k) { q[k]=a[3+k]+(s*z[3+k]-a[3+k])*u; n+=q[k]*q[k]; }
    n=n>1e-12f ? 1.0f/std::sqrt(n) : 0.0f;
    for(int k=0;k<4;++k)out[3+k]=q[k]*n;
}

// A local matrix (row vectors, the game's layout) from translation + quaternion (x y z w): rows are the rotated axes.
// Checked against the model: Hector401Launcher's gun_bottom_l bind rows (-0.5 -0.866 0)(0.866 -0.5 0) are its open
// clip's (0 0 -0.866 0.5).
inline void PoseMatrix(const float* p,float* m) noexcept {
    const float x=p[3],y=p[4],z=p[5],w=p[6];
    m[0]=1-2*(y*y+z*z); m[1]=2*(x*y+z*w);   m[2]=2*(x*z-y*w);   m[3]=0;
    m[4]=2*(x*y-z*w);   m[5]=1-2*(x*x+z*z); m[6]=2*(y*z+x*w);   m[7]=0;
    m[8]=2*(x*z+y*w);   m[9]=2*(y*z-x*w);   m[10]=1-2*(x*x+y*y); m[11]=0;
    m[12]=p[0]; m[13]=p[1]; m[14]=p[2]; m[15]=1;
}

// The open / close cycle of one arm's weapon: which clip and when, frame by frame.
struct OpenClose {
    enum class Phase { Closed, Opening, Open, Closing } phase=Phase::Closed;
    float t=0.0f;                // time in the clip being played
};

// One frame (`attacking`: the arm's battery attacks). Returns the clip to pose from (0 open, 1 close) and its time.
inline int StepOpenClose(OpenClose& s,bool attacking,float openLen,float closeLen,float& time) noexcept {
    using P=OpenClose::Phase;
    if(attacking && (s.phase==P::Closed || s.phase==P::Closing)) {
        // reverse a half-done close from the same opening (the two clips mirror each other)
        const float done=s.phase==P::Closing && closeLen>0.0f ? 1.0f-s.t/closeLen : 0.0f;
        s.phase=P::Opening; s.t=done*openLen;
    } else if(!attacking && (s.phase==P::Open || s.phase==P::Opening)) {
        const float done=s.phase==P::Opening && openLen>0.0f ? 1.0f-s.t/openLen : 0.0f;
        s.phase=P::Closing; s.t=done*closeLen;
    }
    switch(s.phase) {
    case P::Opening:
        s.t+=1.0f;
        if(s.t>=openLen) { s.phase=P::Open; s.t=openLen; }
        time=s.t; return 0;
    case P::Open: time=openLen; return 0;
    case P::Closing:
        s.t+=1.0f;
        if(s.t>=closeLen) { s.phase=P::Closed; s.t=closeLen; }
        time=s.t; return 1;
    case P::Closed: default: time=closeLen; return 1;
    }
}

// The gatling's barrels: the clip's clock advances at 1, at 5 once it has attacked (4.1 never sets it back).
struct Barrels {
    bool fired=false;
    float t=0.0f;
};
inline float StepRoll(Barrels& r,bool attacking,float loopLen) noexcept {
    if(attacking)r.fired=true;
    r.t+=r.fired ? kRollFiring : kRollIdle;
    if(loopLen>0.0f)r.t=std::fmod(r.t,loopLen);
    return r.t;
}

// The head: wait, open, wait, close.
struct Head {
    enum class Phase { ClosedWait, Opening, OpenWait, Closing } phase=Phase::ClosedWait;
    int wait=-1;                 // -1: not drawn yet
};
// One frame. `clipDone`: the head player's clip has reached its end. Returns the state to play now ("open" / "close") or
// null.
inline const wchar_t* StepHead(Head& h,Rng& rng,bool clipDone) noexcept {
    using P=Head::Phase;
    switch(h.phase) {
    case P::ClosedWait:
    case P::OpenWait:
        if(h.wait<0)h.wait=kHeadWaitBase+rng.Below(kHeadWaitRand);
        if(h.wait-->0)return nullptr;
        h.wait=-1;
        if(h.phase==P::ClosedWait) { h.phase=P::Opening; return L"open"; }
        h.phase=P::Closing; return L"close";
    case P::Opening:
        if(clipDone)h.phase=P::OpenWait;
        return nullptr;
    case P::Closing: default:
        if(clipDone)h.phase=P::ClosedWait;
        return nullptr;
    }
}
// EDF41.exe 220A04..220F67 and 21F790..21FA00. World-space displacement,
// unit up vector and axial twist have separate accumulators.
struct Response {
    float offset[3]{},velocity[3]{},up[3]{0,1,0},lean[3]{},yaw=0,spin=0;
    bool active=false;
    bool hit(float ratio,float radius,const float* impulse,const float* normal,const float* relative) noexcept {
        const bool blast=radius>1e-6f;
        const float* d=blast?normal:impulse;
        if(!d || !std::isfinite(radius) || !(ratio>0) || !std::isfinite(ratio))return false;
        float n=0;
        for(int i=0;i<3;++i) {
            if(!std::isfinite(relative[i]))return false;
            n+=d[i]*d[i];
        }
        if(!(n>1e-12f) || !std::isfinite(n))return false;
        const float amount=ratio*(blast?40.f*radius:200.f);
        if(!std::isfinite(amount))return false;
        const float unit=(blast?-1.f:1.f)/std::sqrt(n);
        const bool above=relative[1]>0;
        for(int i=0;i<3;++i) {
            const float x=d[i]*unit*amount;
            if(blast) {
                velocity[i]+=.06f*x;
                lean[i]+=(above?.01f:-.01f)*x;
            } else {
                offset[i]+=x;
                if(above) { up[i]+=.08f*x; lean[i]+=.02f*x; }
            }
        }
        if(!blast) {
            const float turn=relative[2]*d[0]-relative[0]*d[2];
            spin+=(turn>0?.02f:-.02f)*amount;
        }
        active=true;
        return true;
    }
    void step() noexcept {
        if(!active)return;
        float n=0,u=0;
        for(int i=0;i<3;++i) {
            offset[i]=.95f*offset[i]+velocity[i];
            velocity[i]*=.9f;
            up[i]+=.05f*((i==1?1.f:0.f)-up[i])+lean[i];
            lean[i]*=.9f;
            u+=up[i]*up[i];
        }
        offset[1]+=2;
        for(float x:offset)n+=x*x;
        if(n>25)for(float& x:offset)x*=5/std::sqrt(n);
        offset[1]-=2;
        if(u>1e-10f)for(float& x:up)x/=std::sqrt(u);
        else {up[0]=up[2]=0;up[1]=1;}
        yaw=.95f*yaw+spin;
        spin*=.9f;
        if(yaw>3.14159265f)yaw=3.14159265f;
        if(yaw< -3.14159265f)yaw=-3.14159265f;
        float residual=yaw*yaw+spin*spin;
        for(int i=0;i<3;++i) {
            float t=up[i]-(i==1?1.f:0.f);
            residual+=offset[i]*offset[i]+velocity[i]*velocity[i]+t*t+lean[i]*lean[i];
        }
        if(!std::isfinite(residual) || residual<1e-10f)*this=Response{};
    }
    void transform(const float* centre,float* out) const noexcept {
        // Shortest rotation taking vertical to up, then translate around the pivot.
        float x=up[0],y=up[1],z=up[2];
        const float h=x*x+z*z;
        const float k=h>1e-10f?(1-y)/h:0;
        float tilt[16]={1-k*x*x,-x,-k*x*z,0, x,y,z,0, -k*x*z,-z,1-k*z*z,0, 0,0,0,1};
        if(y<0 && h<=1e-10f)tilt[0]=-1;
        float turn[16];
        AimRotation(ArmAim{0.0f,yaw,0.0f},turn);
        Mul4(turn,tilt,out);
        for(int i=0;i<3;++i)
            out[12+i]=centre[i]+offset[i]-(centre[0]*out[i]+centre[1]*out[4+i]+centre[2]*out[8+i]);
    }
};
}  // namespace hector
