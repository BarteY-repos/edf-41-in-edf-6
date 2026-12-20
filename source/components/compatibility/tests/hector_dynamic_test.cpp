#include "hector_source.h"
#include <cassert>
#include <cstdio>
#include <cmath>
using namespace crew::hector41;
int main(){
 unsigned n=0;
 for(auto& row:rows)for(unsigned d=0;d<5;d++){
  auto find=[&](char arm)->const Profile*{
   for(auto& p:profiles)if(p.arm==arm && p.generation==row.generation)return identify(p.kind,float(p.charge),p.muzzle);
   return nullptr;
  };
  auto l=find(row.left),r=find(row.right);
  if(!row.dynamic)continue;
  const auto base=resolve(row.pack,row.id,d,l,r);
  assert(base.dynamic && base.damage(row.left)==0.f);
  assert(!base.bind(0).scale && !base.bind(NAN).scale && !base.bind(2.f).scale);
  for(float raw:{.3f,.4f,.5f,.6f,.7f,.75f,.8f,.9f,1.f}){
  auto a=base.bind(raw);
  assert(!a.dynamic && a.bind(raw).scale==a.scale);
  assert(a.scale==row.scale[d]*raw && a.generation==row.generation);
  assert(!resolve(L"base",row.id,d,l,r).scale && !resolve(row.pack,row.id,5,l,r).scale);
  assert(!a.damage(a.shot(1,1)));
  for(char arm:{row.left,row.right}){
   const bool gen=a.generation==401;
   char hit=arm=='S'?0:arm=='C'?a.shot(gen?30.f:9.f,gen?50.f:3.15f):arm=='G'?a.shot(0,gen?1.6f:.6f):a.shot(6.f,5.5f);
   float expected=arm=='S'?0:arm=='C'?40*a.scale:arm=='L'?(gen?14+6*a.scale:15+5*a.scale):(gen?1.f:2.5f)*a.scale;
   assert(std::fabs(a.damage(hit)-expected)<0.0002f);
   if(row.id==L"M404" && d==4)assert(std::fabs(a.damage(hit)-(arm=='C'?889.6f:22.24f))<.001f);
   ++n;
  }
 }
 }
 assert(n==1620);
 printf("%u arm/difficulty rows PASS\n",n);
}
