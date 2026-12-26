// The Hector on CharacterControl_Walk, the upright capsule controller: 4.1's Hector uses that class (init 0x575F10, called
// at EDF41.exe 0x21DBB3), EDF6 still has it (init 0x11B8E10) and moves its own people with it. EDF6's WalkingEnemyBase, the
// Hector's base here, has CharacterControl_Cling instead, a sphere made for crawling insects. This file is the part
// without the engine: the init data, when the Hector counts as standing, and the velocity it asks for.
#pragma once
#include <cmath>
#include <cstddef>
#include <cstdint>
namespace hector_walk {
constexpr std::size_t kSize=0x1D0;       // the controller (0x11B8B90 writes up to +0x1CC)
struct alignas(16) Info {                // read by 0x11B8E10; a Humanoid's is filled at 0x464E95..0x464F46
    float from[4]{0.f,6.5f,0.f,1.f};    // experimental: from.y == radius keeps feet on ground; 6.5 clears SK_VALLEY01's pinch (7.8 blocked in M55)
    float to[4]{0.f,25.f,0.f,1.f};
    float radius=6.5f;                   // experimental (4.1 is 10.f: 20 m wide, 35 m high; this: 13 m, 31.5 m); M55's stream bed narrows to 13.4 m at y=74 (15 m at y=77.4)
    float pad24[3]{};
    std::uint8_t shape=0;                // 0: a capsule
    std::uint8_t pad31[3]{};
    float mass=100.f;
    float pad38[2]{};
    float up[4]{0.f,1.f,0.f,1.f};
    float position[4]{0.f,0.f,0.f,1.f};  // the feet
    float rotation[4]{0.f,0.f,0.f,1.f};
    float slope=1.09956f;                // 63 degrees
    float support=0.1f;
    float hardSupport=0.01f;
    float pad7C=0.f;
};
static_assert(offsetof(Info,to)==0x10 && offsetof(Info,radius)==0x20 && offsetof(Info,shape)==0x30 && offsetof(Info,mass)==0x34);
static_assert(offsetof(Info,up)==0x40 && offsetof(Info,position)==0x50 && offsetof(Info,rotation)==0x60);
static_assert(offsetof(Info,slope)==0x70 && offsetof(Info,support)==0x74 && offsetof(Info,hardSupport)==0x78 && sizeof(Info)==0x80);

constexpr int kStanding=2;               // the controller's +0x91: 0 in the air, 1 sliding, 2 standing
constexpr int kGraceFrames=8;            // ours: a bump shorter than this is not a fall
constexpr float kLaunchSpeed=0.5f;       // an upward speed from here on is a jump

// Whether the Hector stands, for the game's own states. The game starts its fall the moment this is false, so a step off
// a kerb must not reach it.
struct Footing {
    int air=0;
    bool launched=false;
    bool Step(int state,bool leaving) noexcept {
        if(state==kStanding && !leaving) {
            air=0;
            launched=false;
            return true;
        }
        if(air<1000000)++air;
        return !launched && air<=kGraceFrames;
    }
    bool Stands() const noexcept { return air==0 && !launched; }
};
// The game's "jump" (0x6DAA10) also comes for a mere loss of ground, with the level walking velocity (0x540986).
inline bool Launches(const float* velocity) noexcept {
    return std::isfinite(velocity[0]+velocity[1]+velocity[2]) && velocity[1]>=kLaunchSpeed;
}
// What the walk wants. Standing: the game's velocity without its height, the controller follows the slope itself. Falling:
// the game asks for nothing, 4.1 goes on walking (0x576554), so the command (+0x1290, in the body's frame) x the speed.
inline void Wanted(bool falling,const float* velocity,const float* command,float speed,float yaw,float* out) noexcept {
    out[0]=velocity[0]; out[1]=0.f; out[2]=velocity[2]; out[3]=1.f;
    if(falling) {
        const float s=std::sin(yaw),c=std::cos(yaw);
        out[0]=(command[0]*c+command[2]*s)*speed;
        out[2]=(command[2]*c-command[0]*s)*speed;
    }
    if(!std::isfinite(out[0]+out[2]))out[0]=out[2]=0.f;
}
}  // namespace hector_walk
