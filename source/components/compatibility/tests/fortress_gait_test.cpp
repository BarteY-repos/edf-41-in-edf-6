#include "fortress_gait.h"
#include <cstdio>
using namespace fortress41;
#define CHECK(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 static_assert(Gait::direction(0x99999999)==Step::Forward);
 static_assert(Gait::direction(0x9999999a)==Step::Left);
 static_assert(Gait::direction(0xcccccccc)==Step::Left);
 static_assert(Gait::direction(0xcccccccd)==Step::Right);
 Gait g{7};
 CHECK(g.observe(3,1,false)==Step::Keep&&!g.started&&g.rng==7);
 CHECK(g.observe(3,1,true)==Step::Forward&&g.rng==0x8d6bcfc5f45b6086ULL);
 CHECK(g.observe(3,1,true)==Step::Keep);
 CHECK(g.observe(3,2,true)==Step::Keep);
 CHECK(g.observe(4,0,false)==Step::Keep&&g.state==3&&g.time==2);
 CHECK(g.observe(3,.5f,true)==Step::Forward&&g.rng==0x90bffaf47a8569a1ULL);
 CHECK(g.observe(4,1,true)==Step::Forward&&g.rng==0x6cbf91c08bb77448ULL);
 unsigned f=0,l=0,r=0;
 for(int i=0;i<100000;i++){
    auto s=g.observe(5+i,0,true);
    f+=s==Step::Forward;l+=s==Step::Left;r+=s==Step::Right;
    CHECK(g.observe(6+i,1,false)==Step::Keep);
    CHECK(g.observe(5+i,1,true)==Step::Keep);
 }
 std::printf("forward=%u left=%u right=%u\n",f,l,r);
 CHECK(f+l+r==100000&&f>59000&&f<61000&&l>19000&&l<21000&&r>19000&&r<21000);
}
