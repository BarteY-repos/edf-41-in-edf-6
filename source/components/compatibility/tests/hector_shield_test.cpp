#include <initializer_list>
#include "hector_shield.h"
#include <cstdio>
#include <limits>
using namespace crew::shield41;
#define CHECK(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 unsigned n=0;
 for(int k=0;k<360;k++){
  const float a=k*.01745329252f,c=std::cos(a),s=std::sin(a);
  for(float scale:{.5f,1.f,1.3f}){
   float m[]={scale*c,0,-scale*s,0,0,scale,0,0,scale*s,0,scale*c,0,187,30,-72,1};
   for(float y:{-13.f,0.f,13.f}){
    float p[]={187-10*scale*s,30+y*scale,-72-10*scale*c},d[]={-s,0,-c},rev[]={s,0,c},zero[]={0,0,0};
    CHECK(blocks(m,p,d));CHECK(!blocks(m,p,rev));CHECK(!blocks(m,p,zero));
    p[0]+=scale*c*16;p[2]-=scale*s*16;
    CHECK(!blocks(m,p,d));
    p[0]=std::numeric_limits<float>::quiet_NaN();CHECK(!blocks(m,p,d));n+=5;
   }
  }
 }
 // Blasts. Local z is the depth: the shield is near z=0..4, the Hector's body behind it.
 for(int k=0;k<360;k+=5)for(float scale:{.5f,1.f,1.3f}){
  const float a=k*.01745329252f,c=std::cos(a),s=std::sin(a);
  const float m[]={scale*c,0,-scale*s,0,0,scale,0,0,scale*s,0,scale*c,0,187,30,-72,1};
  auto put=[&](float* o,float x,float y,float z){for(int j=0;j<3;j++)o[j]=x*m[j]+y*m[4+j]+z*m[8+j]+m[12+j];};
  float body[2][12]{},centre[3];
  const auto* raw=reinterpret_cast<const unsigned char*>(body);
  put(body[0],0,5,-10);put(body[1],0,-5,-10);
  put(centre,0,0,30);CHECK(blastBlocked(m,centre,raw,2));     // in front, both bodies hidden
  put(centre,0,0,-30);CHECK(!blastBlocked(m,centre,raw,2));   // behind, the body is nearer
  put(body[1],40,0,20);put(centre,40,0,22);
  CHECK(!blastBlocked(m,centre,raw,2));                       // an open body right next to the blast
  put(body[1],60,0,-10);put(centre,8,0,8);
  CHECK(blastBlocked(m,centre,raw,2));                        // one body open, but the shield is the nearest
  CHECK(!blastBlocked(m,centre,raw,0));                       // no contact points: leave it alone
  n+=5;
 }
 std::printf("PASS shield %u\n",n);
}
