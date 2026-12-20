#include "hector_flight.h"
#include <cstdio>
#include <limits>
using namespace crew::hector41;
#define CHECK(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 unsigned passed=0,skip=0;
 for(auto& row:rows)for(float base:row.scale)for(char arm:{row.left,row.right}){
  Actor a=Actor{row.generation,row.left,row.right,base,row.dynamic}.bind(.7f);
  if(arm=='S'){CHECK(!flight(a.generation,arm,a.scale).life);++skip;continue;}
  float s=a.scale;
  for(float v:{.5f,5.f,20.f,25.f,30.f}){
   const bool g=arm=='G',l=arm=='L',plasma=arm=='C'&&a.generation==301;
   const float k=g?2.5f:l?10.f:40.f;
   const float size=g?(a.generation==301?.6f:1.6f):l?(v>25?10:5+.2f*v):plasma?3.15f:50.f;
   const float radius=g?0:l?5+.3f*v:plasma?(v>20?17:8+.45f*v):30;
   const int life=g?60:l?300:plasma?1800:120;
   auto speed=[&](float x){return g?1.55f+.5f*x:l?.5f+.1f*x:plasma?.78425f+.0225f*x:10.f;};
   auto test=[&](int n,float u){return soloFlight(a,arm,n,u,radius,size,v*k);};
   auto f=test(life,speed(v));
   CHECK(f.life==life&&std::abs(f.speed-speed(s))<.00001f);
   CHECK(f.radius==(g?0:l?5+.3f*s:plasma?(s>20?17:8+.45f*s):30));
   if(l){CHECK(std::abs(f.size-(s>25?10:5+.2f*s))<.00001f);CHECK(f.rgba[0]==1+.03f*s&&f.rgba[1]==f.rgba[0]/4);}
   CHECK(!test(life-1,speed(v)).life&&!test(life,speed(v)*.95f).life&&!test(life,std::numeric_limits<float>::quiet_NaN()).life);
   a.network=true;CHECK(!test(life,speed(v)).life);a.network=false;
   ++passed;
  }
 }
 CHECK(passed+skip*5==8100);
 std::printf("flight %u, shield slots %u OK\n",passed,skip);
}
