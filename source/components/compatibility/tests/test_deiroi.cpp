// Offline test. Pass fixture.bin from the local DeroyGeneratorFix parser.
#include "edf41deiroi.cpp"
#include <vector>
#include <fstream>
#include <cstdio>
static int writes;
namespace edf {
bool Readable(const void* p,std::size_t n,bool) noexcept {
 auto d=reinterpret_cast<uintptr_t>(p)-reinterpret_cast<uintptr_t>(crew::image);
 return d<0xb00000 && n<=0xb00000-d;
}
bool RedirectCall(unsigned char*,void*,void*,bool& changed) noexcept { ++writes; return changed=true; }
bool PatchVtableSlot(void**,void*,void*) noexcept { return false; }
}
namespace crew {
unsigned char* image;
void Log(const char*,...) noexcept {}
bool IsEdf41ObjectScope() noexcept { return false; }
bool edf41c::GroundHit(const float*,const float*,float*,void*) noexcept {return false;}
}
int main(int argc,char** argv){
 using namespace crew;
 std::vector<unsigned char> data(0xb00000);
 image=data.data();
 memcpy(image+kWorldRay,kRayBytes,8);
 memcpy(image+kCallSite-2,kSiteBytes,7);
 if(!InstallEdf41Deiroi()||writes!=1)return 1;
 auto set=[&](int i,int op,int dst){image[i]=op;int d=dst-i-5;memcpy(image+i+1,&d,4);};
 set(kCallSite,0xe9,0x400000);
 set(0x3220e5,0xe8,0x10602b);
 if(argc!=2||!std::ifstream(argv[1],std::ios::binary).read((char*)image+0x400000,195))return 2;
 if(!InstallEdf41Deiroi()||writes!=1)return 3;
 for(int i=0;i<195;i++){
   image[0x400000+i]^=1;
   if(InstallEdf41Deiroi())return 4;
   image[0x400000+i]^=1;
 }
 image[0x3220e6]^=1;
 if(InstallEdf41Deiroi()||writes!=1)return 5;
 puts("PASS standalone, shared, 195 mutations, wrong secondary target");
}
