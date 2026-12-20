#pragma once
#include <string_view>
namespace crew::hector41 {
struct Profile { int generation; char arm; int kind,charge; float muzzle; };
struct Row { std::wstring_view pack,id; int generation; char left,right; float scale[5]; bool dynamic=false; };
struct Ratio { std::wstring_view pack; unsigned difficulty; float original,native; };
#include "hector_tables.inc"
constexpr const Profile* identify(int kind,float charge,float muzzle) noexcept {
    for(const auto& p:profiles)
        if(p.kind==kind && float(p.charge)==charge && p.muzzle==muzzle)return &p;
    return nullptr;
}
// Immutable, copied per actor. No object pointers or engine calls.
struct Actor {
    int generation{};
    char left{},right{};
    float scale{};
    bool dynamic=false;
    float hitRatio=1.f;
    bool network=false;
    // The dynamic rows omit the actor multiplier. Bind on a local copy
    // for each shot, so level changes don't compound across a burst.
    constexpr Actor bind(float raw) const noexcept {
        if(!dynamic)return *this;
        if(!(raw>0.f && raw<=1.f))return {};
        return {generation,left,right,scale*raw,false,hitRatio,network};
    }
    constexpr bool has(char c) const noexcept {return left==c || right==c;}
    // 225690, 226250, 226D70, 227980, 2289E0, 2297F0 in the source game.
    constexpr float damage(char arm) const noexcept {
        if(dynamic || !(scale>0) || !has(arm) || (generation!=301 && generation!=401))return 0;
        if(arm=='C')return 40.f*scale;
        if(arm=='G')return (generation==301 ? 2.5f : 1.f)*scale;
        if(arm=='L')return 20.f*(1.f+(scale-1.f)*(generation==301?.25f:.3f));
        return 0;
    }
    constexpr float input(char arm,int team) const noexcept {
        if(network && team!=1)return 0.f;
        return damage(arm)*hitRatio;
    }
    constexpr char shot(float radius,float size) const noexcept {
        if(has('G') && radius==0 && size==(generation==301?.6f:1.6f))return 'G';
        if(has('C') && (generation==401 ? (radius==30 && size==50) :
                       (radius>=8 && radius<=17 && size==3.15f)))return 'C';
        if(has('L') && radius>=5 && size>=5 && size<=10)return 'L';
        return 0;
    }
};
constexpr Actor resolve(std::wstring_view pack,std::wstring_view id,unsigned difficulty,
                        const Profile* l,const Profile* r) noexcept {
    if(!l || !r || l->generation!=r->generation || difficulty>=5)return {};
    for(const auto& row:rows)
        if(row.generation==l->generation && row.left==l->arm && row.right==r->arm &&
           row.pack==pack && row.id==id)return {row.generation,row.left,row.right,row.scale[difficulty],row.dynamic};
    return {};
}
// Only standard team-1 hits in an explicitly enabled test room. No RPC,
 // extra projectile, HP write, or modification to the host's ownership rules.
constexpr Actor resolveRoom(std::wstring_view pack,std::wstring_view id,unsigned difficulty,
                            const Profile* l,const Profile* r,unsigned players) noexcept {
    if(!l || !r || l->generation!=r->generation || difficulty>=5 || players<1 || players>4)return {};
    for(const auto& row:onlineRows) {
        if(row.generation!=l->generation || row.left!=l->arm || row.right!=r->arm ||
           row.pack!=pack || row.id!=id)continue;
        for(const auto& m:ratios)
            if(m.pack==pack && m.difficulty==difficulty && m.native>0.f)
                return {row.generation,row.left,row.right,row.scale[difficulty],row.dynamic,m.original/m.native,true};
    }
    return {};
}
Actor current(const Profile*,const Profile*) noexcept;
}
