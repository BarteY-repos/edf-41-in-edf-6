#include "hector_flight.h"
#include <cstdio>
#include <limits>
using namespace crew::hector41;
#define CHECK(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
static int lobs(){
 // Flown as the bullet core flies it: v += g*factor/3600, p += v, once a frame.
 const float g[3]={0,-9.8f,0};
 for(float x:{20.f,100.f,200.f,300.f})for(float y:{-40.f,0.f,30.f}){
  const float from[3]={5,60,-7},to[3]={5+x*.6f,60+y,-7+x*.8f};
  float v[3];
  CHECK(lob(from,to,.8f,kPlasmaGravity,g,v));
  float p[3]={from[0],from[1],from[2]},near=1e9f,top=-1e9f;
  for(int n=0;n<1800;++n){
   float d=0;
   for(int i=0;i<3;++i){v[i]+=g[i]*kPlasmaGravity/3600;p[i]+=v[i];d+=(p[i]-to[i])*(p[i]-to[i]);}
   near=std::fmin(near,std::sqrt(d));top=std::fmax(top,p[1]);
  }
  CHECK(near<1.5f);
  if(x>=200&&y==0)CHECK(top>from[1]+8);      // it arcs
 }
 float v[3];const float at[3]={1,2,3};
 CHECK(!lob(at,at,.8f,.5f,g,v)&&!lob(at,g,0,.5f,g,v));
 const float barrel[3]={0,0,1},near[3]={0,.05f,1},far[3]={0,.3f,1};
 float d[3];
 onBarrel(near,barrel,kPlasmaCone,d);CHECK(d[1]>.049f&&std::fabs(d[1]*d[1]+d[2]*d[2]-1)<1e-5f);
 onBarrel(far,barrel,kPlasmaCone,d);CHECK(d[1]==0&&d[2]==1);
 for(float a:{0.f,.05f,.1f})for(float r:{0.f,2.f,5.f})for(int up=0;up<2;++up){
  float s[3]={0,up?1.f:0.f,up?0.f:1.f};
  scatter(s,a,r);
  CHECK(std::fabs(s[up?1:2]-std::cos(a))<1e-5f&&std::fabs(s[0]*s[0]+s[1]*s[1]+s[2]*s[2]-1)<1e-5f);
 }
 return 0;
}
int main(){
 if(lobs())return 1;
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
