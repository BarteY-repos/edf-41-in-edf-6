#pragma once
#include <windows.h>
#include <cwchar>
#include <cstdio>

namespace crew::voice {
// Both audio loaders need physical files before a mission is selected.
inline bool BundleFile(HMODULE plugin,const wchar_t* folder,const wchar_t* name,wchar_t (&path)[MAX_PATH]) noexcept {
    path[0]=0;
    if(!plugin || !name || !*name || wcspbrk(name,L"/\\:"))return false;
    wchar_t module[MAX_PATH],cwd[MAX_PATH];
    const DWORD n=GetModuleFileNameW(plugin,module,MAX_PATH);
    DWORD root=GetCurrentDirectoryW(MAX_PATH,cwd);
    if(!n||n>=MAX_PATH||!root||root>=MAX_PATH)return false;
    while(root && cwd[root-1]==L'\\')--root;
    if(n<=root || _wcsnicmp(module,cwd,root) || module[root]!=L'\\')return false;
    auto* tail=wcsrchr(module,L'\\');
    if(!tail)return false;
    *tail=0;
    tail=wcsrchr(module,L'\\');
    if(!tail || tail<=module+root || _wcsicmp(tail,L"\\plugins"))return false;
    *tail=0;
    for(auto* p=module+root;*p;++p)if(*p==L'\\')*p=L'/';
    if(_snwprintf_s(path,MAX_PATH,_TRUNCATE,L".%ls/override/%ls/%ls",module+root,folder,name)<0)return false;
    WIN32_FILE_ATTRIBUTE_DATA a{};
    return GetFileAttributesExW(path,GetFileExInfoStandard,&a) &&
           !(a.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY) && (a.nFileSizeHigh||a.nFileSizeLow);
}
inline bool AudioFile(HMODULE plugin,const wchar_t* name,wchar_t (&path)[MAX_PATH]) noexcept {
    return BundleFile(plugin,L"SOUND/PC",name,path);
}
inline bool WeaponBank(HMODULE plugin,wchar_t (&path)[MAX_PATH]) noexcept {
    return AudioFile(plugin,L"EDF41_WEAPON_SE.ACB",path);
}
inline bool DragonBank(HMODULE plugin,wchar_t (&path)[MAX_PATH]) noexcept {
    return AudioFile(plugin,L"EDF41_EN_DRAGON.ACB",path);
}
// CRI opens the physical AWB itself. Resolve both files under this DLL's
// bundle, even before a mission is selected. Never mix banks across mods.
inline bool Resolve(HMODULE plugin,const wchar_t* lang,wchar_t (&awb)[MAX_PATH]) noexcept {
    awb[0]=0;
    if(!plugin || !lang || !lang[0] || !lang[1])return false;
    wchar_t tag[3]={};
    for(int i=0;i<2;++i){
        wchar_t ch=lang[i];
        if(ch>=L'a' && ch<=L'z')ch-=L'a'-L'A';
        if(ch<L'A'||ch>L'Z')return false;
        tag[i]=ch;
    }
    wchar_t list[MAX_PATH],name[64],index[64];
    if(swprintf_s(name,L"EDF41_VOICE.%ls.AWB",tag)<0 ||
       swprintf_s(index,L"EDF41_VOICE.%ls_LIST.AWE",tag)<0)return false;
    return AudioFile(plugin,name,awb)&&AudioFile(plugin,index,list);
}
// The bundle's subtitle table for a language as the game names it (en, ja, kr, cn, sc).
inline bool CaptionTable(HMODULE plugin,const wchar_t* language,wchar_t (&path)[MAX_PATH]) noexcept {
    path[0]=0;
    if(!language || !language[0] || !language[1] || language[2])return false;
    wchar_t tag[3]{};
    for(int i=0;i<2;++i) {
        const wchar_t ch=language[i]>=L'a' && language[i]<=L'z' ? static_cast<wchar_t>(language[i]-(L'a'-L'A')) : language[i];
        if(ch<L'A' || ch>L'Z')return false;
        tag[i]=ch;
    }
    wchar_t name[64];
    return swprintf_s(name,L"EDF6_VOICETABLE.%ls.SGO",tag)>0 && BundleFile(plugin,L"MISSION",name,path);
}
}
