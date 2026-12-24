// The Hector's walk order (EDF41.exe 0x22342A..0x2238BF): route point first, then the target, backing off, speeds.
#include "hector_ai.h"
#include <cstdio>
using namespace hector;
#define CHECK(test) do {if(!(test)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 Config c; Cycle y; y.stopRadius=40.f; y.counter=100;
 const Walk far_=Steer(y,c,100.f,true,100.f),near_=Steer(y,c,30.f,true,30.f),none=Steer(y,c,0.f,false);
 CHECK(far_.go && !far_.retreat && !near_.go);
 CHECK(Steer(y,c,30.f,true,60.f).go);                       // the radius is a 3D distance
 CHECK(Choose(false,false,none,1.f).goal==Goal::None);
 CHECK(Choose(true,false,none,1.f).goal==Goal::Route);
 CHECK(Choose(false,true,far_,1.f).goal==Goal::Target);
 CHECK(Choose(false,true,near_,1.f).goal==Goal::None);      // stands
 CHECK(Choose(true,true,near_,1.f).goal==Goal::Route);      // a route point goes first, in a fight too
 y.phase=Phase::Retreat; y.counter=0; y.retreatLeft=10;
 const Walk back=Steer(y,c,10.f,true,10.f);
 Drive d=Choose(false,true,back,1.f);
 CHECK(d.goal==Goal::Target && d.backward && !d.faceAway);
 d=Choose(true,true,back,2.5f);
 CHECK(d.goal==Goal::Route && d.backward && d.faceAway && d.speed==2.5f);
 CHECK(!Choose(true,false,none,1.f).backward);
 CHECK(Choose(true,false,none,0.5f).speed==0.5f && Choose(true,false,none,0.f).speed==0.f);
 CHECK(ScriptSpeed(-1.f)==1.f && ScriptSpeed(std::nanf(""))==1.f);
 std::puts("PASS Hector walk order");
}
