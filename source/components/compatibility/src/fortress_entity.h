// Pure, donorless state core for EDF4.1's Alien4LegTank301 (Four-Legged Fortress).
// Mirrors the Hector migration pattern (src/hector_entity.h): the host owns rendering,
// Havok physics, weak references, audio, networking, and mission kill counting.
// No MovingFortress memory layout or donor vtable assumptions live here.
#pragma once

#include "edf41fortress_action.h"
#include "fortress_gait.h"

#include <cstdint>

namespace fortress41 {

// The clip rate a script's SetAiMoveSpeed must become. EDF6's fortress walks and turns at route speed x move speed x its
// SGO rate (0x4CB0F0..0x4CB550); 4.1's at its SGO rate alone (0x1CB600..), so M117's 0.5 halves only EDF6's walk, and the
// waves there wait for the end of each route. Returns the move speed that leaves the SGO rate alone, or `now` if none can.
inline float moveSpeed(float now,float route) noexcept {
    const float wanted=1.0f/route;
    return route>0.0f && wanted>0.0f && wanted<1.0e6f ? wanted : now;
}

enum class PartGroup : std::uint8_t {
    Cannon  = 0,  // キャノン右, キャノン左 (2 mounts)
    Gatling = 1,  // ガトリング (1 mount)
    Bit     = 2,  // bit01..bit05 (5 mounts)
};

constexpr int kPartGroupCount = 3;
constexpr int kMountCount     = 8;  // 2 cannons + 1 gatling + 5 bits (FORTRESS_PARTS_SETTING)
constexpr int kHatchHoldFrames = 180;  // 4.1 keeps the belly hatch open 3 s after a drop's last enemy (0x1CBEA2)
constexpr int kCoreGenerator  = 1;  // 0x20100 / 0x20103 target index for the belly core hatch

struct Hardpoint {
    PartGroup group;
    const wchar_t* locator;
    const wchar_t* sgo;
};

constexpr Hardpoint kHardpoints[kMountCount] = {
    {PartGroup::Cannon,  L"キャノン右", L"app:/object/Alien4LegTank301_Cannon.sgo"},
    {PartGroup::Cannon,  L"キャノン左", L"app:/object/Alien4LegTank301_Cannon.sgo"},
    {PartGroup::Gatling, L"ガトリング", L"app:/object/Alien4LegTank301_Gatling.sgo"},
    {PartGroup::Bit,     L"bit01",      L"app:/object/Alien4LegTank301_Bit.sgo"},
    {PartGroup::Bit,     L"bit02",      L"app:/object/Alien4LegTank301_Bit.sgo"},
    {PartGroup::Bit,     L"bit03",      L"app:/object/Alien4LegTank301_Bit.sgo"},
    {PartGroup::Bit,     L"bit04",      L"app:/object/Alien4LegTank301_Bit.sgo"},
    {PartGroup::Bit,     L"bit05",      L"app:/object/Alien4LegTank301_Bit.sgo"},
};

// Actor-local state for one Alien4LegTank301 instance.
// Generation guards prevent stale handles from mutating a recycled slot.
class Fortress final {
    Gait gait_{};
    std::uint64_t generation_ = 0;
    std::uint64_t lastFrame_  = 0;
    unsigned groupMask_       = 0;  // bit (1u << group) enabled by ObjectAction 0..5
    bool alive_               = false;
    bool destroying_          = false;
    bool standingTarget_      = true;
    int hatchHeld_            = 0;

public:
    // Asked once a frame while the drop is over and the hatch is still open. true: it may close now.
    bool mayCloseHatch() noexcept {
        if(++hatchHeld_ <= kHatchHoldFrames) return false;
        hatchHeld_ = 0;
        return true;
    }
    void newDrop() noexcept { hatchHeld_ = 0; }

    struct Intent {
        Step step            = Step::Keep;
        unsigned activeMask  = 0;
        bool standUp         = false;
        bool triggerDestroy  = false;
        bool simulated       = false;
    };

    bool spawn(std::uint64_t id, std::uint64_t seed) noexcept {
        if(!id || alive_ || id <= generation_) return false;
        generation_     = id;
        lastFrame_      = 0;
        gait_           = {};
        gait_.rng       = seed;
        groupMask_      = 0;
        alive_          = true;
        destroying_     = false;
        hatchHeld_      = 0;
        standingTarget_ = true;  // 4.1 fortress has no prone-on-spawn phase
        return true;
    }

    // Host passes the real clip index/time and whether this peer decides (edf41net::Decides).
    Intent tick(std::uint64_t id, std::uint64_t frame, int clip, float time, bool authority) noexcept {
        Intent out{};
        if(!alive_ || generation_ != id || frame <= lastFrame_) return out;
        lastFrame_          = frame;
        out.simulated       = true;
        out.activeMask      = groupMask_;
        out.standUp         = standingTarget_ && !destroying_;
        if(!destroying_) {
            out.step = gait_.observe(clip, time, authority);
        }
        return out;
    }

    // Translates EDF4.1 ObjectAction (0..6) without ever touching donor MovingFortress tables.
    // Returns true if the action belonged to this live instance (4.1 slot 6 always marks handled).
    bool applyAction(std::uint64_t id, int action, bool* destroyNow = nullptr) noexcept {
        if(destroyNow) *destroyNow = false;
        if(!alive_ || generation_ != id) return false;
        const Action a = FromEdf41(action);
        switch(a.kind) {
            case Kind::Parts:
                if(a.on) groupMask_ |= a.groupMask;
                else     groupMask_ &= ~a.groupMask;
                return true;
            case Kind::Destroy:
                if(!destroying_) {
                    destroying_     = true;
                    standingTarget_ = false;
                    groupMask_      = 0;
                    if(destroyNow) *destroyNow = true;
                }
                return true;
            case Kind::Nothing:
                return true;
        }
        return true;
    }

    // Maps any generator message index (0x20100 / 0x20103) to the core hatch generator.
    static constexpr int routeGenerator(int /*requestedIndex*/) noexcept { return kCoreGenerator; }

    bool retire(std::uint64_t id) noexcept {
        if(generation_ != id || !alive_) return false;
        alive_      = false;
        destroying_ = false;
        groupMask_  = 0;
        return true;
    }

    bool alive() const noexcept { return alive_; }
    bool destroying() const noexcept { return destroying_; }
    unsigned activeMask() const noexcept { return groupMask_; }
    std::uint64_t generation() const noexcept { return generation_; }
    const Gait& gait() const noexcept { return gait_; }
};

}  // namespace fortress41
