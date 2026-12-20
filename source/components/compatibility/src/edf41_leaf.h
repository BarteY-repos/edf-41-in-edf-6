#pragma once
#include <d3d11.h>
#include <atomic>
#include <string_view>
#include <cstring>
#include "mission_scope41.h"
#include "edf/memory.h"
#include "edf/patch.h"
namespace crew::leaf41 {
// A tree observed in one campaign or DLC row cannot authorize another row.
inline uint64_t missionKey(std::wstring_view path,int pack) noexcept {
 if(!scope41::Match(path,pack))return 0;
 uint64_t key=14695981039346656037ull;
 for(auto ch:path)key=(key^uint64_t(ch))*1099511628211ull;
 return key;
}
constexpr size_t ps=0x176c390,matte=0x1774880,bytes=0xfe0;
constexpr GUID key={0x673c251f,0x71fd,0x43e1,{0x81,0xd3,0x82,0x28,0x6a,0xd7,0x57,0x64}};
inline std::atomic<ID3D11PixelShader*> candidates[8]{};
inline void remember(ID3D11PixelShader* s) noexcept {
 for(auto& slot:candidates){
    ID3D11PixelShader* empty=nullptr;
    if(slot.compare_exchange_strong(empty,s)||empty==s)return;
 }
 candidates[7].store(s);
}
inline bool tagged(ID3D11PixelShader* s) noexcept {
 for(auto& slot:candidates){auto* p=slot.load();if(!p)return false;if(p==s)return true;}
 return false;
}
inline std::atomic<uint64_t> armed{0};
inline std::atomic<bool> enabled{false};
inline uint64_t selected() noexcept;
inline HRESULT STDMETHODCALLTYPE create(ID3D11Device* device,const void* code,SIZE_T length,
 ID3D11ClassLinkage* link,ID3D11PixelShader** out) noexcept {
 HRESULT hr=device->CreatePixelShader(code,length,link,out);
 if(SUCCEEDED(hr)&&out&&*out&&length==bytes&&code&&!memcmp(code,image+ps,bytes)){
    ID3D11PixelShader* alt=nullptr;
    HRESULT h=device->CreatePixelShader(image+matte,bytes,link,&alt);
    if(SUCCEEDED(h)&&alt){
       if(alt!=*out)h=(*out)->SetPrivateDataInterface(key,alt);else h=E_FAIL;
       alt->Release();
       if(SUCCEEDED(h))remember(*out);
    }
    Log("LEAF41 particle PS matched, alternate hr=%08lx",h);
 }
 return hr;
}
inline void STDMETHODCALLTYPE bind(ID3D11DeviceContext* ctx,ID3D11PixelShader* shader,
 ID3D11ClassInstance* const* instances,UINT count) noexcept {
 const auto active=armed.load();
 if(shader && !count && active && enabled.load() && tagged(shader) && selected()==active){
    ID3D11PixelShader* alt=nullptr;
    UINT n=sizeof(alt);
    if(SUCCEEDED(shader->GetPrivateData(key,&n,&alt)) && alt){
       ctx->PSSetShader(alt,instances,count);
       alt->Release();
       static std::atomic<unsigned> hits{0};
       auto i=hits.fetch_add(1);
       if(i<3||i==99)Log("LEAF41 particle Deferred r=1 bind=%u",i+1);
       return;
    }
 }
 ctx->PSSetShader(shader,instances,count);
}
// D3D11 calls only. Preserve the fifth stack argument and the RBP-relative bytecode load.
inline bool install() noexcept {
 constexpr unsigned char cp[]={0x48,0x8b,0x55,0x6f,0xff,0x50,0x78};
 constexpr unsigned char bp[]={0x48,0x8b,0x01,0xff,0x50,0x48};
 constexpr unsigned char h1[]={0x69,0x80,0,0x9f,0x46,0x1b,0x40,0xb0,0xb7,0xf9,0x9a,0x4b,0x88,0x24,0xeb,0x21};
 constexpr unsigned char h2[]={0x9f,0x45,0xe8,0xe9,0xf4,0xbf,0x90,0x4f,0x1a,0xd7,0xbf,0x9e,0xaa,0x5e,0x76,0xae};
 if(memcmp(image+ps+4,h1,16)||memcmp(image+matte+4,h2,16))return false;
 struct Site {size_t offset;const unsigned char* old;size_t len;unsigned char next[7];};
 Site sites[]={{0x11453bf,bp,6,{}},{0x11455ee,bp,6,{}},{0x1161e03,cp,7,{}}};
 for(auto& site:sites)if(memcmp(image+site.offset,site.old,site.len))return false;
 for(auto& site:sites){
   auto p=image+site.offset;
   unsigned char relay[]={0x48,0x8b,0x55,0x6f,0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0};
   auto target=reinterpret_cast<uintptr_t>(&create);memcpy(relay+6,&target,8);
   auto stub=site.old==cp?edf::AllocateNearCode(p,relay,sizeof relay):edf::AllocateNearThunk(p,reinterpret_cast<void*>(&bind));
   auto delta=reinterpret_cast<intptr_t>(stub)-reinterpret_cast<intptr_t>(p+5);
   if(!stub||delta<INT32_MIN||delta>INT32_MAX)return false;
   int32_t rel=static_cast<int32_t>(delta);
   memset(site.next,0x90,site.len);site.next[0]=0xe8;memcpy(site.next+1,&rel,4);
 }
 int done=0;
 for(auto& site:sites){
    if(!edf::PatchCode(image+site.offset,site.old,site.next,site.len)){
      while(done){auto& prev=sites[--done];edf::PatchCode(image+prev.offset,prev.next,prev.old,prev.len);}
      return false;
    }
    ++done;
 }
 enabled.store(true);
 return true;
}
}

