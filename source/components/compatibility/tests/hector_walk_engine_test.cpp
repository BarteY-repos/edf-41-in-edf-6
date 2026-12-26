// hector_walk.inc against a stand-in for EDF.dll: the order of creation and removal, the exchange of the bodies, the hooks
// and the ways back to the old controller. It cannot show that the real engine walks or does not crash.
#include <Windows.h>
#include <malloc.h>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <new>
#include <string>
#include <unordered_map>
#include "hector_ai.h"
#include "hector_walk.h"
#define CHECK(test) do {if(!(test)){std::printf("FAIL line %d: %s\n",__LINE__,events.c_str());return 1;}}while(false)
struct Body {bool in=true;float position[4]{};};
static std::string events;
static Body sphere,capsule;
static int capsuleCount;
static bool failInit;
static hector_walk::Info given;
alignas(16) static unsigned char character[0x90];         // the character body: wall limit +0x60, support limit +0x64
namespace crew {
unsigned char* image;
constexpr std::size_t kClingAt=0x1160,kPosAt=0x90,kWalkVectorAt=0x1290,kMoveSpeedAt=0xF94;
int redirects;
bool moveInstalled=true;
void Log(const char*,...) noexcept {}
bool Readable(const void*,std::size_t,bool=false) noexcept { return true; }
bool RedirectCall(unsigned char*,void*,void*,bool&) noexcept { ++redirects; return true; }
bool InstallClingMove(bool&) noexcept { return moveInstalled; }
namespace hectorNative { const void* ours; bool isNative(const void* p) noexcept { return p==ours; } }
#include "hector_walk.inc"
}
using namespace crew;
template<class T> static T& F(void* p,std::size_t at){return *reinterpret_cast<T*>(static_cast<unsigned char*>(p)+at);}
static void* __fastcall Ctor(void* w){events+="ctor ";return w;}
static void __fastcall Init(void* w,void*,const hector_walk::Info* info){
    events+="init ";
    if(failInit)return;
    given=*info; capsule.in=true; capsuleCount=1; std::memcpy(capsule.position,info->position,16);
    F<void*>(w,0)=character; F<float>(character,0x60)=0.5f; F<float>(character,0x64)=std::cos(info->slope); F<float>(w,0xD4)=0.8660254f; F<void*>(w,8)=&capsule; F<void*>(w,0x10)=&capsuleCount;
}
static void __fastcall Dtor(void* w){
    if(F<void*>(w,8)){static_cast<Body*>(F<void*>(w,8))->in=false;--capsuleCount;}
    events+="dtor ";
}
static void __fastcall Step(void* w){events+=std::fabs(F<float>(character,0x60))<0.001f ? "step " : "BAD ";if(F<unsigned char>(w,0xD0))F<unsigned char>(w,0x91)=0;}
static void __fastcall Gravity(void*,float s){events+=s==2.f?"gravity ":"BAD ";}
static void __fastcall Layer(void*,int l){events+=l==77?"layer ":"BAD ";}
static void __fastcall Remove(void* b){static_cast<Body*>(b)->in=false;events+=b==&sphere?"sphere-out ":"capsule-out ";}
static bool __fastcall In(void* b){return static_cast<Body*>(b)->in;}
static const float* __fastcall Where(void* b){return static_cast<Body*>(b)->position;}
static void __fastcall Flags(void*,int){events+="flags ";}
static int __fastcall EnemyLayer(void*){return 77;}
static void __fastcall Probe(void*,float){events+="probe ";}
template<class Fn> static void Put(std::size_t at,Fn* fn){
    unsigned char* p=image+at; p[0]=0x48;p[1]=0xB8; void* v=reinterpret_cast<void*>(fn); std::memcpy(p+2,&v,8); p[10]=0xFF;p[11]=0xE0;
}
int main(){
 image=static_cast<unsigned char*>(VirtualAlloc(nullptr,0x20C0000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));
 CHECK(image);
 bool changed=false;
 CHECK(!hectorWalk::Install(changed) && !hectorWalk::ready && redirects==0);       // another EDF.dll: nothing is touched
 Put(hectorWalk::kWalkCtor,&Ctor); Put(hectorWalk::kWalkInit,&Init); Put(hectorWalk::kWalkDtor,&Dtor);
 Put(hectorWalk::kWalkStep,&Step); Put(hectorWalk::kWalkGravity,&Gravity); Put(hectorWalk::kWalkLayer,&Layer);
 Put(hectorWalk::kRemoveBody,&Remove); Put(hectorWalk::kBodyInWorld,&In); Put(hectorWalk::kBodyPosition,&Where);
 Put(hectorWalk::kBodyFlags,&Flags); Put(hectorWalk::kEnemyLayer,&EnemyLayer); Put(hectorWalk::kProbe,&Probe);
 alignas(16) static unsigned char object[0x16F0],other[0x16F0],physics[0xB10];
 static unsigned char guard[0x16F0];
 int sphereCount=1,layers=0;
 F<void*>(image,0x20B2958)=physics; F<void*>(image,0x20B2970)=&layers;
 void* cling=object+0x1160;
 hectorNative::ours=object;
 F<void*>(cling,0x10)=&sphere; F<void*>(cling,0x18)=&sphereCount; F<float>(cling,0xB0)=12.f;
 F<float>(object,0x90)=5.f; F<float>(object,0x94)=6.f; F<float>(object,0x98)=7.f;

 std::memcpy(guard,object,sizeof(object));
 CHECK(!hectorWalk::Attach(object) && events.empty());                             // switched off
 hectorWalk::ready=true;
 failInit=true;
 CHECK(!hectorWalk::Attach(object) && events=="ctor init dtor ");                  // no capsule: the object is as it was
 CHECK(!std::memcmp(guard,object,sizeof(object)) && sphere.in && hectorWalk::controls.empty());
 failInit=false; events.clear();

 for(int mission=0;mission<2;++mission) {                                          // and again after a restart
  sphere.in=true; events.clear();
  CHECK(hectorWalk::Attach(object));
  CHECK(events=="ctor init layer gravity sphere-out ");
  CHECK(given.position[0]==5.f && given.position[1]==6.f && given.position[2]==7.f);
  CHECK(F<void*>(cling,0x10)==&capsule && F<void*>(cling,0x18)==&capsuleCount && F<float>(cling,0xB0)==0.f);
  CHECK(!sphere.in && capsule.in && sphereCount==1 && capsuleCount==1);
  void* walk=hectorWalk::controls.at(object)->walk;
  CHECK(std::fabs(F<float>(walk,0xD8)-3.25f)<0.001f && std::fabs(F<float>(walk,0xD4)-std::cos(given.slope))<0.001f && F<float>(character,0x60)==0.f); // no upright walls; 63-deg wall threshold

  events.clear();
  hectorWalk::ProbeHook(other+0x1160,1.f/60.f);                                    // someone else's enemy
  CHECK(events=="probe " && !hectorWalk::Move(other+0x1160,&given.up[0]));
  events.clear();

  F<unsigned char>(walk,0x91)=2; capsule.position[1]=9.f;
  hectorWalk::ProbeHook(cling,1.f/60.f);
  CHECK(F<unsigned char>(cling,0x70)==1 && F<float>(cling,0x24)==9.f && F<float>(cling,0x54)==1.f && F<unsigned char>(object,0x1490)==1);
  const float velocity[4]={3.f,-2.f,4.f,1.f};
  CHECK(hectorWalk::Move(cling,velocity) && events=="step " && F<float>(character,0x60)==0.f);
  F<float>(walk,0x34)=-30.f; events.clear();                                       // held between two banks: no endless fall
  CHECK(hectorWalk::Move(cling,velocity) && F<float>(walk,0x34)==hector::kHeldFall);
  F<float>(walk,0x34)=0.f;
  F<int>(object,0x12DC)=2; F<float>(object,0x1298)=1.f; F<float>(object,0xF94)=6.f; // landing, but it stands: no sliding
  const float none[4]={0.f,0.f,0.f,1.f};
  CHECK(hectorWalk::Move(cling,none) && F<float>(walk,0x28)==0.f);
  F<unsigned char>(walk,0x91)=0; hectorWalk::ProbeHook(cling,1.f/60.f);            // in the air it walks on
  CHECK(hectorWalk::Move(cling,none) && F<float>(walk,0x28)==6.f);
  F<unsigned char>(walk,0x91)=2; F<int>(object,0x12DC)=0; hectorWalk::ProbeHook(cling,1.f/60.f);
  CHECK(hectorWalk::Move(cling,velocity));
  CHECK(F<float>(walk,0x20)==3.f && F<float>(walk,0x24)==0.f && F<float>(walk,0x28)==4.f);

  F<int>(cling,0xB8)=4; F<float>(cling,0x80)=6.f; F<float>(cling,0x84)=0.f;        // the game's "lost the ground"
  hectorWalk::ProbeHook(cling,1.f/60.f);
  CHECK(F<unsigned char>(cling,0x70)==1 && F<int>(cling,0xB8)==0 && F<float>(walk,0x30)==0.f && !F<unsigned char>(walk,0xD0));
  F<int>(cling,0xB8)=16; F<float>(cling,0x84)=20.f;                                // a real launch
  hectorWalk::ProbeHook(cling,1.f/60.f);
  CHECK(F<unsigned char>(cling,0x70)==0 && F<float>(walk,0x34)==20.f && F<unsigned char>(walk,0xD0)==1);

  F<float>(walk,0x20)=3.6f; F<float>(walk,0x28)=4.8f;
  CHECK(std::fabs(hectorWalk::Asked(object)-1.f)<1e-5f && hectorWalk::Asked(other)<0.f);
  capsule.in=false; events.clear();                                                // knocked down, or dead
  CHECK(hectorWalk::Asked(object)==0.f);
  hectorWalk::ProbeHook(cling,1.f/60.f);
  CHECK(hectorWalk::Move(cling,velocity) && events.empty() && F<float>(walk,0x34)==0.f && !F<unsigned char>(walk,0xD0));
  if(mission==0)capsule.in=true;                                                   // stands up; the second one stays dead

  hectorWalk::Detach(object);
  CHECK(events=="dtor " && F<void*>(cling,0x10)==&sphere && F<void*>(cling,0x18)==&sphereCount && F<float>(cling,0xB0)==12.f);
  CHECK(!capsule.in && capsuleCount==0 && sphereCount==1 && hectorWalk::controls.empty());
  hectorWalk::Detach(object);                                                      // twice does nothing
  CHECK(events=="dtor ");
 }
 F<int>(physics,0xB00)=1; sphere.in=true; events.clear();
 CHECK(hectorWalk::Attach(object) && events=="ctor init layer flags gravity sphere-out ");
 hectorWalk::Detach(object);
 std::puts("PASS Hector walk engine half");
}
