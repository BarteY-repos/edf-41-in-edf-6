#include "hector_entity.h"
#include <cstdio>
using namespace crew::hector41;
#define CHECK(test) do {if(!(test)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 unsigned variants=0;
 for(auto& left:profiles)for(auto& right:profiles){
  if(left.generation!=right.generation)continue;
  const Actor a{left.generation,left.arm,right.arm,1.f};
  hector::Config c;
  c.sameWeapon=left.arm==right.arm;
  for(int i=0;i<2;i++){
   char arm=i?a.right:a.left;
   c.range[i]=arm=='S'?0.f:arm=='C'?2000.f:a.generation==301?150.f:250.f;
  }
  Hector h;
  CHECK(h.spawn(1,a,c,42) && !h.spawn(1,a,c,42));
  CHECK(!h.tick(1,1,false,true,15,true).simulated);
  for(unsigned f=1;f<=2400;f++){
   const auto o=h.tick(1,f,true,true,15.f,(f%300)==1);
   CHECK(o.simulated && !(o.shields&o.startArms));
   CHECK(!h.tick(1,f,true,true,15,true).simulated);
   if(f==1 && o.shields!=3)CHECK(o.startArms);
  }
  const float p[]={1,4,0},d[]={0,0,1},n[]={0,0,-1};
  CHECK(h.accepted(1,1,.01f,0,d,n,p));
  CHECK(!h.accepted(1,1,.01f,0,d,n,p));
  CHECK(h.accepted(1,2,.02f,10,d,n,p) && h.response().active);
  CHECK(h.retire(1) && !h.retire(1) && !h.response().active);
  CHECK(!h.spawn(1,a,c,42) && h.spawn(2,a,c,42));
  CHECK(!h.accepted(1,3,.01f,0,d,n,p) && !h.tick(1,3000,true,true,1,true).simulated);
  ++variants;
 }
 std::printf("PASS %u arm pairs, 2400 ticks per pair\n",variants);
}
