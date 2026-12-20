// Standalone MSVC regression: no EDF.dll, no game or mission hooks.
#include <Windows.h>
#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <fstream>
#include <string>
#include "PluginAPI_legacy.h"
static int errors;
static void invalid(const wchar_t*,const wchar_t*,const wchar_t*,unsigned,uintptr_t){++errors;}
int wmain(int argc,wchar_t**argv){
    if(argc!=2||GetModuleHandleW(L"EDF.dll"))return 1;
    FILE* f=std::fopen("stdio_repro.log","ab");if(!f)return 2;
    auto old=_set_thread_local_invalid_parameter_handler(invalid);
    errno=0;
    int r=std::setvbuf(f,nullptr,_IOLBF,0);
    int err=errno;
    _set_thread_local_invalid_parameter_handler(old);
    std::fclose(f);
    std::printf("MSVC legacy setvbuf returned %d errno %d handler calls %d\n",r,err,errors);
    if(!r||err!=EINVAL||errors!=1)return 3;
    auto lib=LoadLibraryW(argv[1]);if(!lib)return 4;
    auto init=reinterpret_cast<bool(EDFMLAPI*)(PluginInfo*)>(GetProcAddress(lib,"EML6_Load"));
    if(!init||GetModuleHandleW(L"EDF.dll"))return 5;
    for(int i=0;i<3;i++){
        PluginInfo info{};
        if(init(&info)||info.version.patch!=18||info.version.minor!=7)return 6;
        std::printf("%s v%d.%d.%d.%d\n",info.name,info.version.major,info.version.minor,info.version.patch,info.version.build);
    }
    std::ifstream in("EDF41Compatibility.log");
    std::string line;int n=0;
    while(std::getline(in,line)){
        if(line!="EDF41Compatibility: REFUSED: unsupported EDF.dll PE identity")return 7;
        n++;
    }
    std::printf("Log lines flushed before unloading: %d\n",n);
    return n==3?0:8;
}


