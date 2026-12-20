#include "dragon_breath.h"
#include <cassert>
#include <cstdio>
using namespace crew::edf41dragon;
int main(){
 DragonBreath a;
 a.windows[0]={1,50.900002f,197.899994f};
 a.windows[1]={2,65.f,183.699997f};
 a.windows[2]={3,26.799999f,105.699997f};
 a.windowCount=3;
 a.glideAttack=3;
 DragonBreath b=a;
 unsigned count=0;
 for(int k=0;k<3;k++){
  auto w=a.windows[k];
  assert(a.active(w.state,w.from)&&a.active(w.state,w.to));
  for(int tick=0;tick<24000;tick++){
   float t=tick/100.f;
   assert(a.active(k+1,t)==(t>=w.from && t<=w.to));++count;
  }
 }
 assert(!a.start(.5f)&&a.start(.4999f));
 assert(!a.consumeSound(3,false,0) && !a.consumeSound(2,true,-1));
 assert(a.consumeSound(3,true,20)&&!a.consumeSound(3,true,-1)&&!b.pending(3));
 assert(!a.finish(3,119,120)&&a.finish(3,120,120)&&!a.finish(3,120,120));
 assert(a.start(0)&&a.consumeSound(3,false,-1));
 assert(a.damage(100)==.375f);
 std::printf("PASS %u samples + pass, cue, reset, isolation\n",count);
}
