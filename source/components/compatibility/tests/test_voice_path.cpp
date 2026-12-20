// From a test directory, pass the game directory and the absolute plugin path.
// The plugin is only mapped for its file name. No game code or hooks run.
#include <initializer_list>
#include "edf41_voice_path.h"
int wmain(int argc,wchar_t**argv){
    if(argc!=3||!SetCurrentDirectoryW(argv[1]))return 1;
    auto plugin=LoadLibraryExW(argv[2],nullptr,DONT_RESOLVE_DLL_REFERENCES);
    if(!plugin)return 2;
    wchar_t path[MAX_PATH];
    for(auto lang:{L"en",L"JA"}){
        if(!crew::voice::Resolve(plugin,lang,path))return 3;
        FILE* f=nullptr;
        if(_wfopen_s(&f,path,L"rb"))return 4;
        char magic[4];
        if(fread(magic,1,4,f)!=4||memcmp(magic,"AFS2",4))return 5;
        fclose(f);
        wprintf(L"PASS %ls\n",path);
    }
    return crew::voice::Resolve(plugin,L"zz",path)?6:0;
}
