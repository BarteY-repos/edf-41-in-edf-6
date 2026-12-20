from pathlib import Path
src=Path('../../components/compatibility/src/compat_entry.cpp').read_text()
def part(start,end):
 a=src.index(start)
 return src[a:src.index(end,a)]
test=Path('test.cpp').read_text()
header="""
#include "../../components/compatibility/common/edf/layout.h"
#include <atomic>
#include <cassert>
namespace scope41=crew::scope41; using edf::At;
using edf::Put;
unsigned char image[0x2100000]{};
void Log(const char*,...) {}
"""+part('constexpr unsigned kOnline=', 'constexpr unsigned char kOnlineCode')+part('bool IsEdf41Mission() noexcept {','namespace {\n// Only change')+part('using ModifierFn=', 'using TreeBuildFn')+part('bool VehiclePair(', 'void __fastcall CarBaseInitHook')+part('void __fastcall CarBaseModifierHook(', 'bool InstallVehicleCollisionFix')
logic="""
  unsigned char mgr[1024]{},entry[40]{},raw[256]{},doc[128]{},body[3*0xb0]{},cache[256]{};
  auto e=entry;
  Put(image,kGameStatus,mgr);
  Put(mgr,kModeTable,&e);
  Put(mgr,kModeCount,1ull);
  Put(entry,kModeRaw,raw);
  Put(raw,0x74,pack);
  Put(mgr,0x220,doc);
  Put(mgr,0x228,table);
  Put(doc,0x50,d.data());
  unsigned char world[128]{}; Put(world,0x38,body);
  unsigned char *a=body,*b=body+0xb0;
  Put(a,0x50,0u);Put(b,0x50,1u);Put(a,0x54,0x600cau);Put(b,0x54,0x600cau);
  origModifier=[](void*,void*,void*,void*,void*,void*){};
  carBaseBodies[0]={world,a,0,body};
  origFilterPairs=[](void*,const unsigned char*,unsigned*,int n){return n;};
  carBaseBodyCount=2;
"""
check="""
   Put(mgr,0x48,n);
   assert(IsEdf41Mission()==ours);
   for(int type=0;type<3;++type){
    carBaseBodies[1]={world,type==0?a:b,type==1?2u:1u,body};
    edf41CollisionActive=true;
    memset(cache,0,sizeof(cache));
    CarBaseModifierHook(nullptr,nullptr,nullptr,&a,&b,cache);
    assert(At<unsigned>(a,0x54)==0x600cau && At<unsigned>(b,0x54)==0x600cau);
    for(int j=0;j<64;++j)assert(At<float>(cache,j*4)==(ours && type==2 && j>=48 && j<56?1.f:0.f));
   }
   unsigned pair[]={0,1};
   edf41CollisionActive=true;
   assert(CarBaseFilterPairsHook(nullptr,world,pair,1)==1);
   assert(At<unsigned>(a,0x54)==(ours?0x6000au:0x600cau));
   assert(At<unsigned>(b,0x54)==At<unsigned>(a,0x54));
   carBaseBodies[0].until=carBaseBodies[1].until=0;
   unsigned props[]={0,2,1,2};
   assert(CarBaseFilterPairsHook(nullptr,world,props,2)==2);
   assert(At<unsigned>(a,0x54)==0x600cau && At<unsigned>(b,0x54)==0x600cau);
   assert(At<unsigned>(body+0x160,0x54)==0u);
   Put(raw,0x74,pack+1);assert(!IsEdf41Mission());Put(raw,0x74,pack);
"""
Path('simulate.cpp').write_text(test.replace('int main(',header+'int main(').replace('  unsigned n=0;',logic+'  unsigned n=0;').replace('   ++n;',check+'   ++n;'))


