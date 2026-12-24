// The Deiroi watch (src/edf41deiroi.cpp WatchTick): hooks only the known update, always calls it, writes only in EDF4.1
// missions, and reports a Deiroi that stops being updated. No game.
#include "edf41deiroi.cpp"
#include <cstdarg>
#include <cstdio>
#include <string>
#include <vector>
static bool scope=true;
static int updates=0;
static std::vector<std::string> lines;
namespace edf {
bool Readable(const void*,std::size_t,bool) noexcept { return true; }
bool RedirectCall(unsigned char*,void*,void*,bool& changed) noexcept { return changed=true; }
bool PatchVtableSlot(void** slot,void* expected,void* replacement) noexcept {
    if(*slot!=expected)return false;
    *slot=replacement;
    return true;
}
}
namespace crew {
unsigned char* image;
void Log(const char* f,...) noexcept { char b[512]; va_list v; va_start(v,f); vsnprintf(b,sizeof b,f,v); va_end(v); lines.push_back(b); }
bool IsEdf41ObjectScope() noexcept { return scope; }
bool edf41c::GroundHit(const float*,const float*,float*,void*) noexcept { return false; }
}
static void __fastcall Update(void*,void*) { ++updates; }
#define CHECK(x) do { if(!(x)) { std::printf("FAIL line %d: %s\n",__LINE__,#x); return 1; } } while(0)
int main() {
    using namespace crew;
    std::vector<unsigned char> data(kVtable+64);
    image=data.data();
    auto** slot=reinterpret_cast<void**>(image+kVtable);
    *slot=image+kUpdate+1;
    CHECK(!InstallWatch() && *slot==image+kUpdate+1);   // another build or another hook: left alone
    *slot=image+kUpdate;
    CHECK(InstallWatch() && *slot==reinterpret_cast<void*>(&WatchTick));
    nextUpdate=&Update;
    std::vector<unsigned char> a(0x2000),b(0x2000);
    const float pos[3]={-498,0,44},hp=1234;
    std::memcpy(a.data()+kPosAt,pos,12); std::memcpy(a.data()+kHpAt,&hp,4); a[kFallingAt]=1;
    const auto before=a;
    scope=false; WatchTick(a.data(),nullptr);
    CHECK(updates==1 && lines.empty() && watched.empty());
    scope=true; WatchTick(a.data(),nullptr); WatchTick(a.data(),nullptr);
    CHECK(updates==3 && lines.size()==1 && lines[0].find("first update: pos -498 0 44 hp 1234 falling")!=std::string::npos);
    a[kFallingAt]=0; WatchTick(a.data(),nullptr);
    CHECK(lines.size()==2 && lines[1].find("falling")==std::string::npos);   // a change is written at once
    a[kFallingAt]=1; CHECK(a==before);                                       // the object is only read
    watched[a.data()].last-=4000;                                            // not updated for 4 s
    WatchTick(b.data(),nullptr);
    CHECK(lines.size()==4 && lines[2].find("is gone, last seen: pos -498 0 44")!=std::string::npos && watched.size()==1);
    watchLines=kWatchLines; watched.clear(); WatchTick(a.data(),nullptr);
    CHECK(lines.size()==4 && updates==6);
    std::puts("PASS watch");
}
