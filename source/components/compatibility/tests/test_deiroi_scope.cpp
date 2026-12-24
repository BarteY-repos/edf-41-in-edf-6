// Compile with Mod Platform runtime/include and common/memory.cpp. No game.
#define NOMINMAX
#include "edf6ml/mission_scoped_inline_patch.hpp"
#include "edf41deiroi.cpp"
#include <cstdio>
namespace crew {
unsigned char* image;
void Log(const char*,...) noexcept {}
bool IsEdf41ObjectScope() noexcept { return false; }
bool edf41c::GroundHit(const float*,const float*,float*,void*) noexcept {return false;}
}
int main(){
 using namespace crew;
 using namespace edf6ml::patcher;
 namespace d=scoped::detail;
 image=(unsigned char*)VirtualAlloc(nullptr,0xb00000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
 if(!image)return 1;
 memcpy(image+kWorldRay,kRayBytes,8);
 auto* site=image+kCallSite;
 auto* guard=image+0x400000;
 int cell=0;
 Callbacks cb{};
 cb.module_base=(uintptr_t)image;
 cb.read=[](void*,uintptr_t a,void* b,size_t n){memcpy(b,(void*)a,n);return true;};
 for(auto slots:std::vector<std::vector<int>>{{6,7},{3},{4,8,17,99}}){
    memcpy(site-2,kSiteBytes,7);
    FilePlan input,out;
    d::raw(input,d::mod(kCallSite),{0xe9});
    d::pointer(input,d::mod(kCallSite+1),d::mod(0x500000));
    std::string err;
    if(!scoped::GuardFile(input,cb,(uintptr_t)&cell,slots,out,err)){puts(err.c_str());return 2;}
    auto resolve=[&](Expr e){return (e.kind==BaseKind::Module?image+e.base:guard)+e.delta;};
    for(auto& w:out.writes){
        auto* at=resolve(w.address);
        if(w.kind==WriteKind::Raw)memcpy(at,w.raw.data(),w.raw.size());
        else {int delta=int(resolve(w.target)-at-4);memcpy(at,&delta,4);}
    }
    auto* replay=guard+12+12*slots.size()+2;
    if(ScopedRayReplay()!=replay)return 3;
    for(auto p:{guard+20,replay+1,replay+6,replay+12}){
        *p^=1;
        if(InstallEdf41Deiroi())return 4;
        *p^=1;
    }
    unsigned char before[1024],jump[5];
    memcpy(before,guard,1024);memcpy(jump,site,5);
    if(!InstallEdf41Deiroi()||memcmp(jump,site,5))return 5;
    int off=int(replay-guard)+1;
    if(memcmp(before,guard,off)||memcmp(before+off+4,guard+off+4,1024-off-4)||!memcmp(before+off,guard+off,4))return 6;
    printf("GuardFile %zu slots PASS, only replay displacement changed\n",slots.size());
 }
}
