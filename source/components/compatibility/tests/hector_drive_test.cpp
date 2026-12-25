// The Hector's walk order (EDF41.exe 0x22342A..0x2238BF): route point first, then the target, backing off, speeds.
#include "hector_ai.h"
#include <cstdio>
#include <initializer_list>
using namespace hector;
#define CHECK(test) do {if(!(test)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 Config c; Cycle y; y.stopRadius=40.f; y.counter=100;
 const Walk far_=Steer(y,c,100.f,true,100.f),near_=Steer(y,c,30.f,true,30.f),none=Steer(y,c,0.f,false);
 CHECK(far_.go && !far_.retreat && !near_.go);
 CHECK(Steer(y,c,30.f,true,60.f).go);                       // the radius is a 3D distance
 CHECK(Choose(false,false,none,1.f).goal==Goal::None);
 CHECK(Choose(true,false,none,1.f).goal==Goal::Route);
 CHECK(Choose(false,true,far_,1.f).goal==Goal::Target);
 CHECK(Choose(false,true,near_,1.f).goal==Goal::None);      // stands
 CHECK(Choose(true,true,near_,1.f).goal==Goal::Route);      // a route point goes first, in a fight too
 y.phase=Phase::Retreat; y.counter=0; y.retreatLeft=10;
 const Walk back=Steer(y,c,10.f,true,10.f);
 Drive d=Choose(false,true,back,1.f);
 CHECK(d.goal==Goal::Target && d.backward && !d.faceAway);
 d=Choose(true,true,back,2.5f);
 CHECK(d.goal==Goal::Route && d.backward && d.faceAway && d.speed==2.5f);
 CHECK(!Choose(true,false,none,1.f).backward);
 CHECK(Choose(true,false,none,0.5f).speed==0.5f && Choose(true,false,none,0.f).speed==0.f);
 CHECK(ScriptSpeed(-1.f)==1.f && ScriptSpeed(std::nanf(""))==1.f);

 // The whole arm turns about the shoulder until the weapon points at the target (HECTOR401: shoulder 28, weapon 7.9 high).
 const auto aim=[](int side,float x,float yy,float z,ArmAim& a,float* miss) {
  const float shoulder[16]={1,0,0,0, 0,1,0,0, 0,0,1,0, side ? -5.9f : 5.9f,8.f,0,1};
  const float weapon[16]={1,0,0,0, 0,.94f,.34f,0, 0,-.34f,.94f,0, 0,-20.f,3.f,1};      // in the shoulder's frame, as animated
  const float chest[16]={1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1},target[3]={x,yy,z};
  for(int n=0;n<200;++n) {
   float rot[16],local[16],held[16],at[16],f[3],to[3];
   AimRotation(a,rot); TurnLocal(shoulder,rot,local); Mul4(weapon,local,held);
   for(int k=0;k<16;++k)at[k]=k<12 ? chest[k] : held[k];
   const float ahead[3]={held[12]+held[8],held[13]+held[9],held[14]+held[10]};
   InFrame(at,ahead,f); InFrame(at,target,to);
   const float len=std::sqrt(to[0]*to[0]+to[1]*to[1]+to[2]*to[2]);
   *miss=1.f-(f[0]*to[0]+f[1]*to[1]+f[2]*to[2])/len;
   StepAim(a,true,side,f,to);
  }
 };
 for(int side=0;side<2;++side)
  for(const float x:{-60.f,0.f,60.f})
   for(const float up:{-20.f,0.f,70.f}) {
    ArmAim a; float miss=1.f;
    aim(side,x,up,100.f,a,&miss);
    CHECK(miss<1e-3f);
    CHECK(side ? a.roll<=0.f : a.roll>=0.f);
   }
 {
  ArmAim a; float miss=1.f;
  aim(1,-100.f,0.f,-40.f,a,&miss);                           // behind the right arm's inner limit: back to 0
  CHECK(std::fabs(a.yaw)<0.05f && std::fabs(a.pitch)<0.05f);
  ArmAim b; b.pitch=b.yaw=b.roll=1.f;
  const float v[3]={0,0,1}; StepAim(b,false,0,v,v);
  CHECK(b.pitch==kAimRelax && b.yaw==kAimRelax && b.roll==kAimRelax);
  ChestAim c2; const float side_[3]={1.f,0.f,0.f};
  for(int n=0;n<200;++n)c2.Step(true,side_);
  CHECK(std::fabs(c2.yaw-0.25f*kPi)<1e-3f);                  // half the angle
  for(int n=0;n<kChestHold;++n)c2.Step(false,side_);
  CHECK(std::fabs(c2.yaw-0.25f*kPi)<1e-3f);                  // held for 120 frames
  for(int n=0;n<200;++n)c2.Step(false,side_);
  CHECK(std::fabs(c2.yaw)<1e-3f);
 }
 Unstick u; int asked=0;
 for(int i=0;i<600;++i)if(u.Step(i*0.1f,0.f,1.f)!=0.f)++asked;
 CHECK(asked==0);                                          // walking freely
 for(int i=0;i<600;++i)if(u.Step(5.f,5.f,0.f)!=0.f)++asked;
 CHECK(asked==0);                                          // standing on purpose
 for(int i=0;i<600;++i)if(u.Step(5.f,5.f,CountedSpeed(1.f,0.f))!=0.f)++asked;
 CHECK(asked==0);                                          // told to walk, but the landing holds it
 CHECK(CountedSpeed(1.f,-1.f)==1.f && CountedSpeed(-1.f,2.f)==1.f && CountedSpeed(1.f,0.4f)==0.4f);
 float first=0.f,second=0.f;
 for(int i=0;i<1200;++i){const float v=u.Step(5.f,5.f,1.f);if(v!=0.f){++asked;if(first==0.f)first=v;else if(v*first<0.f)second=v;}}
 CHECK(asked>=2*kDetourFrames && first!=0.f && second!=0.f); // held: tries one side, then the other
 const float floor_[3]={0.f,1.f,0.f},slope[3]={0.8f,0.6f,0.f},wall[3]={1.f,0.f,0.f},steep[3]={0.92f,0.4f,0.f},roof[3]={0.f,-1.f,0.f};
 CHECK(Carries(floor_) && Carries(slope));
 CHECK(!Carries(wall) && !Carries(steep) && !Carries(roof));
 CHECK(FallSpeed(-3.f,0.f)==-3.f && FallSpeed(-40.f,-40.f)==-40.f && FallSpeed(-40.f,0.f)==kHeldFall && FallSpeed(5.f,0.f)==5.f);
 std::puts("PASS Hector walk order");
}
