// Offline EDF41 startup check. No EDF.exe, game entry point or other mods run.
#define NOMINMAX
#include <windows.h>
#include "PluginAPI_legacy.h"
#include "edf6ml/patcher_legacy_parser.hpp"
#include "edf6ml/mission_scoped_inline_patch.hpp"
#include <fstream>
#include <iostream>
using namespace edf6ml::patcher;
using Byte=unsigned char;
constexpr size_t sizeEDF=0x22ce000;
Byte *base;
int cell;
struct Block{Byte* p; size_t n;std::vector<Byte> prior;};
std::vector<Block> blocks;
std::vector<Byte> patched(sizeEDF);
bool inside(uintptr_t a,size_t n){
 for(auto& b:blocks)if(n<=b.n&&a-(uintptr_t)b.p<=b.n-n)return true;
 return false;
}
void* allocate(void*,size_t n,uintptr_t){
 if(!n||n>0x1000000)return nullptr;
 for(uintptr_t off=0x4000000;off<0x60000000;off+=0x10000){
  auto p=(Byte*)VirtualAlloc((void*)((uintptr_t)base+off),n,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
  if(p){blocks.push_back({p,(n+4095)&~size_t(4095),{}});return p;}
 }
 return nullptr;
}
void check(bool ok,std::string msg){if(!ok){std::cerr<<msg<<" win="<<GetLastError()<<std::endl;ExitProcess(23);}}
int wmain(int argc,wchar_t**argv){
 if(argc!=4)return 2;
 SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
 auto plugin=LoadLibraryW(argv[2]);
 check(plugin!=nullptr,"plugin");
 auto init=(bool(EDFMLAPI*)(PluginInfo*))GetProcAddress(plugin,"EML6_Load");
 check(init!=nullptr,"entry");
 base=(Byte*)LoadLibraryExW(argv[1],nullptr,DONT_RESOLVE_DLL_REFERENCES);
 check(base&&GetModuleHandleW(L"EDF.dll")==HMODULE(base),"inert image");
 auto nt=(IMAGE_NT_HEADERS64*)(base+((IMAGE_DOS_HEADER*)base)->e_lfanew);
 check(nt->OptionalHeader.SizeOfImage==sizeEDF,"size");
 DWORD old;
 check(VirtualProtect(base,sizeEDF,PAGE_READWRITE,&old),"data only");
 blocks.push_back({base,sizeEDF,{}});
 Callbacks cb{};cb.module_base=(uintptr_t)base;cb.alloc=allocate;cb.free_alloc=[](void*,void*){};
 cb.read=[](void*,uintptr_t a,void* p,size_t n){if(!inside(a,n))return false;memcpy(p,(void*)a,n);return true;};
 cb.write=[](void*,uintptr_t a,const void* p,size_t n){
  if(!inside(a,n))return false;
  auto off=a-(uintptr_t)base;if(off<sizeEDF)memset(patched.data()+off,1,n);
  memcpy((void*)a,p,n);return true;
 };
 std::ifstream plan(argv[3]);check(plan.good(),"plan");
 std::vector<FilePlan> scopedFiles;
 auto apply=[&](FilePlan& f){auto r=ExecuteFile(f,cb);check(r.ok,r.error);
  std::cout<<"applied "<<f.name<<" alloc="<<r.allocation_count<<" regions="<<r.write_region_count<<std::endl;};
 int mode;std::string file,slots;
 while(plan>>mode>>file>>slots){
  std::ifstream in(file,std::ios::binary);check(in.good(),file);
  std::string text((std::istreambuf_iterator<char>(in)),{});
  FilePlan f,g;auto result=legacy::Parse(text,file,base,sizeEDF,f);check(result.ok,file+" "+result.error);
  if(!mode){apply(f);continue;}
  std::string err;std::vector<int> ids;
  std::istringstream csv(slots);std::string t;while(getline(csv,t,','))ids.push_back(stoi(t));
  bool ok=mode==2?scoped::GuardRegistrationFile(f,cb,(uintptr_t)&cell,ids,{{result.labels.at("UnlockWeapon"),false},{result.labels.at("IsUnlockWeapon"),true}},g,err)
     :scoped::GuardFile(f,cb,(uintptr_t)&cell,ids,g,err);
  check(ok,file+err);scopedFiles.push_back(g);
 }
 if(!scopedFiles.empty()){FilePlan merged;std::string err;check(MergeFilesAtomic(scopedFiles,merged,err),"merge "+err);apply(merged);}
 for(auto& b:blocks)b.prior.assign(b.p,b.p+b.n);
 PluginInfo info{};bool ok=init(&info);
 int overlap=0,spans=0,external=0;
 for(auto& b:blocks)for(size_t i=0;i<b.n;){
  if(b.prior[i]==b.p[i]){++i;continue;}
  auto start=i;while(i<b.n&&b.prior[i]!=b.p[i]){if(b.p==base&&patched[i])++overlap;++i;}
  if(b.p!=base)++external;
  ++spans;
  std::cout<<"diff "<<std::hex<<((uintptr_t)b.p-(uintptr_t)base+start)<<" "<<std::dec<<(i-start)<<"\n";
 }
 std::cout<<"version="<<info.version.patch<<" EML6_Load="<<ok<<" spans="<<spans<<" overlap="<<overlap<<" allocation_spans="<<external<<std::endl;
 ExitProcess(ok&&!overlap?0:1);
}

