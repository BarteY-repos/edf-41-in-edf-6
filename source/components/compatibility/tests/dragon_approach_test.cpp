#include "../src/edf41dragon_approach.h"
#include <cmath>
#include <cstdio>
using namespace crew::edf41dragon;
static int bad=0;
static void Check(bool ok,const char* what) { if(!ok) { ++bad; std::printf("FAIL %s\n",what); } }
int main() {
    Check(std::fabs(StartRadius(40.0f)-100.0f)<1e-3f,"40 -> 100");
    Check(std::fabs(StartRadius(70.0f)-175.0f)<1e-3f,"70 -> 175");
    Check(StartRadius(99.999f)<=250.0f && StartRadius(99.999f)>249.0f,"100 -> 250");
    for(float r=40.01f;r<100.0f;r+=0.37f)Check(StartRadius(StartRadius(r))==StartRadius(r),"kept once set");
    float clock=0.0f,last=0.0f; int frames=0;
    while(clock<=15.0f && frames<10000) { clock+=1.0f/60.0f; clock=SlowClock(clock,last); ++frames; }
    Check(std::abs(frames-1800)<=3,"15 s on the clock take 30 s");
    clock=1.0f/60.0f; clock=SlowClock(clock,last);
    Check(clock<0.02f,"a new approach starts at 0");
    int count=200; for(int i=0;i<200;++i)count=CruiseCount(count,count,false);
    Check(count==0,"far from the target the count still runs");
    Check(CruiseCount(100,96,false)==99,"near the target it runs no faster");
    Check(CruiseCount(0,150,true)==150,"a new count is kept");
    Check(CruiseHeight(100.0f,-25.0f)==350.0f && CruiseHeight(100.0f,225.0f)==350.0f,"cruise points lie over the home height");
    Approach a;
    Check(a.Step(0.5f,50.0f,200.0f,false,0.9f)==Order::Turn,"no attack more than one radian off");
    Check(a.Step(1.0f,201.0f,200.0f,false,0.9f)==Order::Turn,"no attack outside the start radius");
    Check(a.Step(0.6f,150.0f,200.0f,false,0.5f)==Order::Hover && !a.passing(),"hover");
    Check(a.Step(0.6f,150.0f,200.0f,false,0.49f)==Order::Pass && a.passing(),"pass");
    Check(a.Step(0.9f,100.0f,200.0f,false,0.9f)==Order::Turn,"one attack an approach");
    Check(a.Step(0.9f,90.0f,200.0f,true,0.9f)==Order::Climb && !a.passing(),"climbs away with the flame");
    (void)a.Step(0.9f,100.0f,200.0f,false,0.0f);
    Check(a.Step(-0.1f,20.0f,200.0f,false,0.9f)==Order::Climb,"climbs away past the target");
    (void)a.Step(0.9f,100.0f,200.0f,false,0.0f); a.Restart();
    Check(!a.passing(),"a new approach starts clean");
    std::printf("%s (%d frames)\n",bad ? "FAIL" : "PASS",frames);
    return bad;
}
