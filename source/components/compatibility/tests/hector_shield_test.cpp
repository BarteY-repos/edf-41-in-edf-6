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
 std::printf("PASS shield %u\n",n);
}
