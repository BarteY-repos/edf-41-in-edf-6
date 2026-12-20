#pragma once
#include <cwchar>
namespace crew::tree41 {
// Some TRBs deliberately reuse the same trunk for a bare tree.
// Both the model AND an explicit leaf atlas must be present.
inline bool UsesAtlas(const wchar_t* model,const wchar_t* atlas) noexcept {
    if(!model || !atlas)return false;
    constexpr const wchar_t* models[]={
        L"sk_tree10m01a",L"sk_tree10m01b",L"sk_tree15m01a",L"sk_tree15m01b",
        L"sk_tree15m02a",L"sk_tree15m02b",L"sk_tree20m01a",L"sk_tree20m01b",
        L"sk_tree3m01a",L"sk_sugi20ma",L"sk_sugi30ma"
    };
    constexpr const wchar_t* atlases[]={
        L"sk_leaf01_multi",L"sk_leaf02_multi",L"sk_leaf03_multi",L"sk_leaf04_multi",L"sk_leaf04_light"
    };
    for(auto name:models)if(!_wcsicmp(model,name)) {
        for(auto leaf:atlases)if(!_wcsicmp(atlas,leaf))return true;
        return false;
    }
    return false;
}
}
