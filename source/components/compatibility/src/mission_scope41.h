#pragma once
#include <cstdint>
#include <cstring>
#include <string_view>

namespace crew {
namespace scope41 {
using Byte=unsigned char;
inline std::uint32_t Word(const Byte* p) noexcept {
    std::uint32_t v;
    std::memcpy(&v,p,4);
    return v;
}
// Read the immutable DSGO backing table. Never call the game's lazy SGO
// accessors from a physics worker. The caller guards the live buffer with SEH.
inline const wchar_t* Path(const Byte* data,unsigned table,unsigned row) noexcept {
    if(!data || Word(data)!=0x4f475344 || Word(data+4)!=16 || Word(data+12)!=16)return nullptr;
    const unsigned count=Word(data+8);
    if(count>100000 || table>=count)return nullptr;
    const Byte* node=data+16+16*table;
    for(unsigned index:{row,1u}) {
        if(Word(node+8)!=3 || Word(node)>0x1000000)return nullptr;
        const Byte* list=node+Word(node);
        if(index>=Word(list+12) || index>=count || Word(list+8)>0x1000000)return nullptr;
        unsigned child=Word(list+Word(list+8)+index*4);
        if(child>=count)return nullptr;
        node=data+16+16*child;
    }
    if(Word(node+8)!=1 || Word(node)>0x1000000)return nullptr;
    return reinterpret_cast<const wchar_t*>(node+Word(node));
}
inline bool Match(std::wstring_view path,int pack) noexcept {
    constexpr std::wstring_view prefix=L"./Mods/.edf6ml/shadow/PackViews/MP";
    if(pack<0 || pack>99 || path.substr(0,prefix.size())!=prefix)return false;
    path.remove_prefix(prefix.size());
    const wchar_t digits[]={wchar_t(L'0'+pack/10),wchar_t(L'0'+pack%10)};
    const std::wstring_view slot(digits,2);
    if(path.substr(0,2)!=slot)return false;
    path.remove_prefix(2);
    for(std::wstring_view part:{L"_edf41-standalone_campaign/MISSION/MissionPack",
                               L"_edf41-standalone_dlc1/MISSION/MissionPack",
                               L"_edf41-standalone_dlc2/MISSION/MissionPack"}) {
        if(path.substr(0,part.size())!=part)continue;
        path.remove_prefix(part.size());
        if(path.substr(0,2)!=slot || path.size()<7 || path[2]!=L'/')return false;
        const auto id=path.substr(3);
        return id.find_first_not_of(L"DMP_0123456789")==id.npos;
    }
    return false;
}
inline bool SafeToken(std::wstring_view s) noexcept {
    if(s.empty())return false;
    for(wchar_t ch:s) {
        const bool ok=(ch>=L'a' && ch<=L'z') || (ch>=L'A' && ch<=L'Z') ||
                      (ch>=L'0' && ch<=L'9') || ch==L'_' || ch==L'-';
        if(!ok)return false;
    }
    return true;
}
inline bool MatchAuthoring(std::wstring_view path,int pack) noexcept {
    if(pack<0 || pack>99)return false;
    const wchar_t digits[]={wchar_t(L'0'+pack/10),wchar_t(L'0'+pack%10)};
    const std::wstring_view slot(digits,2);
    // Direct Authoring Suite runtime_test_kit path: ./Mods/MISSION/MissionPack<slot>/<id>
    constexpr std::wstring_view direct=L"./Mods/MISSION/MissionPack";
    if(path.substr(0,direct.size())==direct) {
        path.remove_prefix(direct.size());
        if(path.size()<4 || path.substr(0,2)!=slot || path[2]!=L'/')return false;
        return SafeToken(path.substr(3));
    }
    // Any Mod Platform MissionBundle PackView path:
    // ./Mods/.edf6ml/shadow/PackViews/MP<slot>_<bundle_slug>/MISSION/MissionPack<slot>/<id>
    constexpr std::wstring_view prefix=L"./Mods/.edf6ml/shadow/PackViews/MP";
    if(path.substr(0,prefix.size())!=prefix)return false;
    path.remove_prefix(prefix.size());
    if(path.size()<4 || path.substr(0,2)!=slot || path[2]!=L'_')return false;
    path.remove_prefix(3);
    const auto slash=path.find(L'/');
    if(slash==path.npos || !SafeToken(path.substr(0,slash)))return false;
    path.remove_prefix(slash);
    constexpr std::wstring_view mid=L"/MISSION/MissionPack";
    if(path.substr(0,mid.size())!=mid)return false;
    path.remove_prefix(mid.size());
    if(path.size()<4 || path.substr(0,2)!=slot || path[2]!=L'/')return false;
    return SafeToken(path.substr(3));
}
inline bool MatchObjectScope(std::wstring_view path,int pack) noexcept {
    return Match(path,pack) || MatchAuthoring(path,pack);
}
}
bool IsEdf41Mission() noexcept;
bool IsEdf41ObjectScope() noexcept;
}
