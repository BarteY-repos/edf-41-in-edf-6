// A soldier on a mission route walks on where the navigation mesh has a gap (edf41squad.cpp). No engine calls:
// tests/edf41route_test.cpp.
//
// EDF 4.1 steers a soldier straight at the next route point. EDF6 walks only where its path controller (soldier+0x850) points
// (+0x150, read in 0x5A2B50). A goal on another part of the mesh gets no path, also no partial one. The direction is then not
// always zero: while a request runs it is goal minus position (0xE62E0), and avoidance adds to it. So the test is the state of
// the navigator (controller+0x1E0, state at +0x190, read in 0xE6030): 0 follows a path, 1 has none, 2 has asked for one,
// 3 came to the end of one.
// Seen in the data of NW_UNDERGROUND01: a ledge of 1.1 m at the crater rim splits the mesh, so the squad of M124 starts on an
// island of it and the mission waits for its route. EDF6 has the straight walk itself: soldier+0x1D54 = 0.
#pragma once
#include "edf/layout.h"
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace crew::edf41route {
constexpr std::size_t kPosition=0x90,kNet=0x128,kDead=0x2E8,kAiBits=0x380,kExplorer=0x4A8,kSpeedFactor=0x4B8,kArrival=0x4BC;
constexpr std::size_t kPointValid=0x4D0,kLeader=0x548,kController=0x850,kLeaderOnRoute=0x1D38,kUsePath=0x1D54;
constexpr std::size_t kExplorerSpeed=0x28,kGoal=0x50,kDirection=0x150;   // explorer; controller; controller
constexpr std::size_t kNavigator=0x1E0,kNavigatorState=0x190;             // controller; navigator
constexpr int kFollowsPath=0,kNoNavigator=-1;
constexpr std::uint32_t kFixPosition=0x8000;
constexpr float kFollowerNear=6.0f,kSlowest=0.1f;
constexpr int kStandFrames=60,kHoldFrames=120,kAskFrames=60;

struct State { bool direct=false; int frames=0; };
enum class Change { none,straight,path };

inline int NavigatorState(const unsigned char* controller) noexcept {
    const auto* navigator=edf::At<const unsigned char*>(controller,kNavigator);
    return navigator ? edf::At<int>(navigator,kNavigatorState) : kNoNavigator;
}

// The soldier has to be somewhere else: on its own route, or behind a leader that is on one. Squads led by a player do not count.
inline bool HasToWalk(const unsigned char* s,const unsigned char* controller) noexcept {
    using edf::At;
    if((s[kNet]&1) || s[kDead])return false;
    const auto* explorer=At<const unsigned char*>(s,kExplorer);
    float arrived;
    if(explorer) {
        if(!s[kPointValid] || !(At<float>(explorer,kExplorerSpeed)*At<float>(s,kSpeedFactor)>=kSlowest))return false;
        arrived=At<float>(s,kArrival);
    } else {
        if(!At<const void*>(s,kLeader) || !s[kLeaderOnRoute] || (At<std::uint32_t>(s,kAiBits)&kFixPosition))return false;
        arrived=kFollowerNear;
    }
    const float x=At<float>(controller,kGoal)-At<float>(s,kPosition),z=At<float>(controller,kGoal+8)-At<float>(s,kPosition+8);
    return x*x+z*z>arrived*arrived;
}

// Once a frame, before the soldier's AI state runs.
inline Change Step(State& st,unsigned char* s) noexcept {
    using edf::At;
    auto* const controller=At<unsigned char*>(s,kController);
    if(!controller) { st={}; return Change::none; }
    const bool usesPath=s[kUsePath]!=0;
    if(st.direct==usesPath) {                 // a new object at this address, or the game set the flag itself
        st={};
        if(!usesPath)return Change::none;     // the game's own straight walk (a Wing Diver in the air)
    }
    const float x=At<float>(controller,kDirection),z=At<float>(controller,kDirection+8);
    const bool path=NavigatorState(controller)==kFollowsPath && x*x+z*z>1e-4f,walk=HasToWalk(s,controller);
    if(!st.direct) {
        st.frames=walk && !path ? st.frames+1 : 0;
        if(st.frames<kStandFrames)return Change::none;
        st={true,0};
        s[kUsePath]=0;
        return Change::straight;
    }
    ++st.frames;
    if(!walk || (path && st.frames>=kHoldFrames)) {
        st={};
        s[kUsePath]=1;
        return Change::path;
    }
    // A failed path is asked for again only when the goal changes; 0x5A2B50 writes the real goal back in this frame.
    if(st.frames%kAskFrames==0)edf::Put(controller,kGoal,At<float>(controller,kGoal)+0.5f);
    return Change::none;
}
}  // namespace crew::edf41route
