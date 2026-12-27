// Soldiers on a route across a gap of the navigation mesh (src/edf41route.h) on plain memory. No game needed.
#include "../src/edf41route.h"

#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace crew::edf41route;
namespace {
int checks=0;
void Check(bool ok,const char* what) {
    ++checks;
    if(!ok) { std::fprintf(stderr,"FAIL: %s\n",what); std::exit(1); }
}
struct World {
    std::vector<unsigned char> s=std::vector<unsigned char>(0x2200),c=std::vector<unsigned char>(0x260),nav=std::vector<unsigned char>(0x200),e=std::vector<unsigned char>(0x40);
    State st;
    World() {
        edf::Put<void*>(s.data(),kController,c.data());
        edf::Put<void*>(c.data(),kNavigator,nav.data());
        edf::Put<void*>(s.data(),kExplorer,e.data());
        edf::Put(e.data(),kExplorerSpeed,1.0f);
        edf::Put(s.data(),kSpeedFactor,1.0f); edf::Put(s.data(),kArrival,5.0f);
        s[kPointValid]=1; s[kUsePath]=1; Goal(30.0f); Navigator(1);
    }
    void Navigator(int state) { edf::Put(nav.data(),kNavigatorState,state); }
    void Goal(float x) { edf::Put(c.data(),kGoal,x); }
    float GoalX() { return edf::At<float>(c.data(),kGoal); }
    void Path(float x) { edf::Put(c.data(),kDirection,x); Navigator(x!=0.0f ? 0 : 1); }
    Change Run(int n) { Change last=Change::none; for(int i=0;i<n;++i) { const auto r=Step(st,s.data()); if(r!=Change::none)last=r; } return last; }
};
}  // namespace

int main() {
    { World w; w.Path(1.0f); Check(w.Run(1000)==Change::none && w.s[kUsePath]==1,"with a path: native"); }
    { World w;
      Check(w.Run(59)==Change::none && w.s[kUsePath]==1,"59 frames without a path: still native");
      Check(w.Run(1)==Change::straight && w.s[kUsePath]==0,"60 frames: straight");
      Check(w.Run(59)==Change::none && w.GoalX()==30.0f,"no new request yet");
      Check(w.Run(1)==Change::none && w.GoalX()==30.5f,"a new path is asked for once a second"); w.Goal(30.0f);
      w.Path(1.0f);
      Check(w.Run(59)==Change::none && w.s[kUsePath]==0,"straight for 2 s at least");
      Check(w.Run(1)==Change::path && w.s[kUsePath]==1,"path is back: native");
      Check(w.Run(500)==Change::none,"and stays so"); }
    { World w; w.Run(40); w.Path(1.0f); w.Run(1); w.Path(0.0f); Check(w.Run(59)==Change::none,"a short stop starts the count again"); }
    for(const int state:{1,2,3}) {   // the direction alone does not say that there is a path
        World w; w.Path(1.0f); w.Navigator(state);
        Check(w.Run(59)==Change::none && w.Run(1)==Change::straight,"a direction without a path: straight"); }
    { World w; w.Path(1.0f);
      Check([&] { for(int i=0;i<300;++i) { w.Navigator(i%2+1); if(w.Run(1)==Change::straight)return i==59; } return false; }(),"asks again and again: straight");
      w.Navigator(0); Check(w.Run(120)==Change::path,"a path again: native"); }
    { World w; w.Path(1.0f); w.Navigator(2); w.Run(30); w.Navigator(0); w.Run(1); w.Navigator(2); Check(w.Run(59)==Change::none,"a normal request: native"); }
    { World w; edf::Put<void*>(w.c.data(),kNavigator,nullptr); w.Path(1.0f); Check(w.Run(60)==Change::straight,"no navigator: straight"); }
    { World w; w.Goal(4.0f); Check(w.Run(500)==Change::none,"arrived: native"); }
    { World w; w.Run(60); w.Goal(4.0f); Check(w.Run(1)==Change::path && w.s[kUsePath]==1,"arrived while straight: native at once"); }
    { World w; w.Run(60); edf::Put<void*>(w.s.data(),kExplorer,nullptr); Check(w.Run(1)==Change::path,"route over: native at once"); }
    { World w; edf::Put(w.s.data(),kSpeedFactor,0.0f); Check(w.Run(500)==Change::none,"told to wait: native"); }
    { World w; w.s[kDead]=1; Check(w.Run(500)==Change::none,"dead: native"); }
    { World w; w.s[kNet]=1; Check(w.Run(500)==Change::none,"copy of another machine's soldier: native"); }
    { World w; w.s[kUsePath]=0; Check(w.Run(500)==Change::none && w.s[kUsePath]==0,"the game's own straight walk is kept"); }
    { World w; w.Run(60); w.s[kUsePath]=1; Check(w.Run(59)==Change::none && w.s[kUsePath]==1,"new object at the address: counts anew"); }
    { World w; edf::Put<void*>(w.s.data(),kExplorer,nullptr); edf::Put<void*>(w.s.data(),kLeader,w.e.data());
      Check(w.Run(500)==Change::none,"follower of a leader without a route (a player): native");
      w.s[kLeaderOnRoute]=1; Check(w.Run(60)==Change::straight,"follower of a leader on a route: straight"); }
    { World w; edf::Put<void*>(w.s.data(),kExplorer,nullptr); edf::Put<void*>(w.s.data(),kLeader,w.e.data()); w.s[kLeaderOnRoute]=1;
      edf::Put(w.s.data(),kAiBits,kFixPosition); Check(w.Run(500)==Change::none,"follower held in place: native"); }
    { World w; edf::Put<void*>(w.s.data(),kController,nullptr); Check(w.Run(500)==Change::none,"no controller: nothing"); }
    std::printf("edf41route: %d checks passed\n",checks);
}
