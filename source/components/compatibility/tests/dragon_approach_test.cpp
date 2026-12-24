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
    std::printf("%s (%d frames)\n",bad ? "FAIL" : "PASS",frames);
    return bad;
}
