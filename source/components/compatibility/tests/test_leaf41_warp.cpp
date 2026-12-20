#include <cstdio>
#include <cassert>
#include <cstdarg>
#include <windows.h>
#include <wrl/client.h>
namespace crew{
 unsigned char* image=nullptr;
 void Log(const char* fmt,...){va_list a;va_start(a,fmt);vprintf(fmt,a);puts("");va_end(a);}
}
#include "edf41_tree.h"
#include "edf41_leaf.h"
using namespace crew;
using namespace crew::leaf41;
using Microsoft::WRL::ComPtr;
std::wstring_view path=L"./Mods/.edf6ml/shadow/PackViews/MP49_edf41-standalone_campaign/MISSION/MissionPack49/M515";
inline uint64_t crew::leaf41::selected() noexcept{return missionKey(path,49);}
void load(const char* file,size_t dest){
 auto f=fopen(file,"rb");assert(f);assert(fread(image+dest,1,bytes,f)==bytes);fclose(f);
}
int main(){ _set_error_mode(_OUT_TO_STDERR);
 assert(selected()&&!missionKey(path,50));
 assert(missionKey(L"./Mods/.edf6ml/shadow/PackViews/MP49_edf41-standalone_dlc1/MISSION/MissionPack49/M515",49));
 assert(crew::tree41::UsesAtlas(L"sk_tree10m01b",L"sk_leaf01_multi")&&!crew::tree41::UsesAtlas(L"sk_gairojyu_13m01",L"sk_leaf01_multi")&&!crew::tree41::UsesAtlas(L"sk_tree10m01a",nullptr));
 image=(unsigned char*)VirtualAlloc(nullptr,0x1800000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
 assert(image);load("6ps.dxbc",ps);load("6matte.dxbc",matte);
 // Exercise both dispatch stubs with a test device, outside the game.
 constexpr unsigned char pre[]={0x55,0x48,0x8d,0x6a,0x91,0x48,0x83,0xec,0x30,0x48,0x8b,0x44,0x24,0x60,0x48,0x89,0x44,0x24,0x20};
 constexpr unsigned char post[]={0x48,0x83,0xc4,0x30,0x5d,0xc3};
 auto x=image+0x1161e03;
 memcpy(x-sizeof pre,pre,sizeof pre);memcpy(x,"\x48\x8b\x55\x6f\xff\x50\x78",7);memcpy(x+7,post,sizeof post);
 for(auto k:{0x11453bf,0x11455ee}){
    memcpy(image+k-4,"\x48\x83\xec\x28\x48\x8b\x01\xff\x50\x48\x48\x83\xc4\x28\xc3",15);
 }
 DWORD old;
 
 x[0]=0;assert(!install());x[0]=0x48;
 for(auto k:{0x1145000,0x1161000})assert(VirtualProtect(image+k,4096,PAGE_EXECUTE_READ,&old));
 assert(install());
 ComPtr<ID3D11Device>d;ComPtr<ID3D11DeviceContext>ctx;
 assert(SUCCEEDED(D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_WARP,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&d,nullptr,&ctx)));
 ComPtr<ID3D11PixelShader> p,m;
 auto cf=reinterpret_cast<decltype(&create)>(x-sizeof pre);
 auto code=image+ps;
 assert(SUCCEEDED(cf(d.Get(),&code,bytes,nullptr,&p)));assert(tagged(p.Get()));
 ComPtr<ID3D11PixelShader> p2;assert(SUCCEEDED(cf(d.Get(),&code,bytes,nullptr,&p2)));assert(tagged(p2.Get())&&tagged(p.Get()));UINT sz=sizeof(void*);assert(SUCCEEDED(p->GetPrivateData(key,&sz,m.GetAddressOf())));assert(m.Get()!=p.Get());
 for(auto k:{0x11453bf,0x11455ee}){
   auto bf=reinterpret_cast<decltype(&leaf41::bind)>(image+k-4);
   auto check=[&](ID3D11PixelShader* in,ID3D11PixelShader* expected){
      bf(ctx.Get(),in,nullptr,0);ComPtr<ID3D11PixelShader> actual;ctx->PSGetShader(&actual,nullptr,nullptr);printf("in %p actual %p expected %p\n",in,actual.Get(),expected);fflush(stdout);assert(actual.Get()==expected);
   };
   auto saved=path;armed=0;check(p.Get(),p.Get());armed=selected();
   check(p.Get(),m.Get());check(nullptr,nullptr);check(m.Get(),m.Get());
   path=L"./Mods/.edf6ml/shadow/PackViews/MP49_edf41-standalone_campaign/MISSION/MissionPack49/M122";
   check(p.Get(),p.Get());armed=selected();check(p.Get(),m.Get());
   path=L"./Mods/.edf6ml/shadow/PackViews/MP49_edf41-standalone_dlc2/MISSION/MissionPack49/M112";
   check(p.Get(),p.Get());armed=selected();assert(armed.load());check(p.Get(),m.Get());
   path=L"./Mods/.edf6ml/shadow/PackViews/MP49_other/MISSION/MissionPack49/M112";
   check(p.Get(),p.Get());path=saved;check(p.Get(),p.Get());armed=selected();check(p.Get(),m.Get());
 }
 puts("PASS WARP dispatch, M515 / M122 / M515, unarmed, null, foreign, bad site");
}

