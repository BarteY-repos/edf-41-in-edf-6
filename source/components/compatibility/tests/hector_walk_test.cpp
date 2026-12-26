// The Hector on the walk controller: when it stands, what is a jump, which velocity it asks for.
#include "hector_walk.h"
#include <cstdio>
using namespace hector_walk;
#define CHECK(test) do {if(!(test)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
static bool Near(float a,float b){return std::fabs(a-b)<1e-4f;}
int main(){
 const Info info;
 CHECK(info.from[1]-info.radius==0.f);                      // the capsule starts at the feet
 CHECK(info.radius==6.5f && info.to[1]+info.radius==31.5f);   // experimental; 4.1: 10 and 35
 Footing f;
 CHECK(f.Step(2,false) && f.air==0);
 for(int i=0;i<kGraceFrames;++i)CHECK(f.Step(0,false));     // a bump
 CHECK(!f.Step(0,false) && !f.Step(1,false));               // a fall; sliding is not standing
 CHECK(f.Step(2,false) && f.air==0);
 f.launched=true;
 CHECK(!f.Step(0,true) && !f.Step(2,true));                 // a jump leaves at once, also while it still touches
 CHECK(f.Step(2,false) && !f.launched);                     // landed
 CHECK(f.Step(0,false));                                    // and has its grace again
 const float level[3]={6.f,0.f,0.f},up[3]={1.f,9.f,0.f},bad[3]={0.f,std::nanf(""),0.f};
 CHECK(!Launches(level) && Launches(up) && !Launches(bad));
 const float velocity[4]={3.f,-5.f,4.f,1.f},ahead[4]={0.f,0.f,1.f,0.f},side[4]={1.f,0.f,0.f,0.f};
 float out[4];
 Wanted(false,velocity,ahead,6.f,1.f,out);
 CHECK(out[0]==3.f && out[1]==0.f && out[2]==4.f);          // the controller follows the slope, not the caller
 const float quarter=1.5707963f;
 Wanted(true,velocity,ahead,6.f,quarter,out);
 CHECK(Near(out[0],6.f) && Near(out[2],0.f));               // z axis = (sin y, 0, cos y)
 Wanted(true,velocity,side,6.f,quarter,out);
 CHECK(Near(out[0],0.f) && Near(out[2],-6.f));              // x axis = (cos y, 0, -sin y)
 Wanted(false,bad,ahead,6.f,0.f,out);
 CHECK(out[1]==0.f);
 const float broken[4]={std::nanf(""),0.f,1.f,0.f};
 Wanted(false,broken,ahead,6.f,0.f,out);
 CHECK(out[0]==0.f && out[2]==0.f);
 std::puts("PASS Hector walk controller");
}
