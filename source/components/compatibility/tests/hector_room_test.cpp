#include "hector_source.h"
#include <cassert>
#include <cmath>
#include <cstdio>
using namespace crew::hector41;
int main(){
 const float factors[][4]={{1.2f,.8f,1,1.2f},{1.2f,.8f,1,1.2f},{1.2f,.9f,1.05f,1.2f},{1.2f,1,1.1f,1.2f},{1.2f,1.1f,1.15f,1.2f}};
 const float target[]={1.5f,2.4f,2.4f,2.4f,2.4f};  // the CONFIG.SGO of the bundle carries EDF4.1's own factors
 int count=0,solo=0;
 for(auto& row:onlineRows){
  const Profile *l=nullptr,*r=nullptr;
  for(auto& p:profiles)if(p.generation==row.generation){
   if(row.left==p.arm)l=&p;
   if(row.right==p.arm)r=&p;
  }
  assert(l&&r);
  for(unsigned d=0;d<5;d++){
   auto room=[&](unsigned n){return resolveRoom(row.pack,row.id,d,l,r,n);};
   assert(!room(0).generation&&!room(5).generation);
   if(row.id==L"M208"||row.id==L"M512"){
    auto a=resolve(row.pack,row.id,d,l,r);
    assert(!a.network&&a.hitRatio==1&&a.scale==row.scale[d]);solo++;
   }
   for(unsigned n=1;n<=4;n++){
    auto a=room(n).bind(.7f);
    assert(a.network&&a.generation==row.generation);
    const float s=row.scale[d]*(row.dynamic?.7f:1.f);
    for(char arm:{row.left,row.right}){
     float base=0;
     if(arm=='C')base=40*s;
     if(arm=='G')base=row.generation==301?2.5f*s:s;
     if(arm=='L')base=row.generation==301?15+5*s:14+6*s;
     assert(a.input(arm,0)==0&&a.input(arm,2)==0);
     auto expected=base*(d?2.4f:1.5f)*factors[d][n-1];
     auto actual=a.input(arm,1)*target[d]*factors[d][n-1];
     assert(std::abs(actual-expected)<.00001f*(1+expected));count++;
    }
   }
  }
 }
 assert(count==6480&&solo==35);
 std::printf("room slots %d solo %d OK\n",count,solo);
}
