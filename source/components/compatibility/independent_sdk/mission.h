#pragma once
#include "lifecycle.h"
#include "mission_scope41.h"
#include "online_authority.h"

namespace sdk {
// Single world thread. The engine adapter supplies fresh session facts each tick.
// No engine object memory is retained. A token must accompany every callback.
class Mission {
public:
    struct Token {
        Id epoch=0;
        std::uintptr_t address=0;
        World::Ref ref;
        explicit operator bool() const noexcept {return bool(ref);}
    };
    enum class Step { rejected, remote, simulate, owner };
    bool addClass(Id type,World::Factory factory){
        return !active && !busy && world.addClass(type,factory);
    }
    bool begin(std::wstring_view path,int pack) noexcept {
        if(busy || active || epoch==std::numeric_limits<Id>::max() ||
           !crew::scope41::Match(path,pack))return false;
        ++epoch;
        active=true;
        return true;
    }
    Token create(std::uintptr_t address,Id type,void* context,bool objective) noexcept {
        if(!active || busy || !address)return {};
        Guard lock(busy);
        try {
            auto result=actors.try_emplace(address);
            if(!result.second)return {};
            auto it=result.first;
            try {
                auto ref=world.spawn(type,context);
                if(!ref){actors.erase(it);return {};}
                it->second={ref.id(),0,objective,false};
                if(objective)++remaining;
                return {epoch,address,ref};
            } catch(...){actors.erase(it);return {};}
        } catch(...){return {};}
    }
    template<class Fn>
    Step tick(const Token& token,Id frame,const crew::online::Facts& facts,Fn&& fn) noexcept {
        static_assert(std::is_nothrow_invocable_v<Fn,Entity&,Step>);
        auto* entry=find(token);
        if(!entry || entry->dead || !frame || frame<=entry->frame)return Step::rejected;
        Guard lock(busy);
        entry->frame=frame;
        const auto mode=crew::online::Authority(facts)?Step::owner:
            crew::online::RunsHere(facts)?Step::simulate:Step::remote;
        if(mode==Step::remote)return mode;
        if(!world.visit(token.ref,[&](Entity& actor){std::forward<Fn>(fn)(actor,mode);}))
            return Step::rejected;
        return mode;
    }
    // Called after confirmed death, including events replicated to guests.
    bool died(const Token& token) noexcept {
        auto* entry=find(token);
        if(!entry || entry->dead)return false;
        entry->dead=true;
        if(entry->objective)--remaining;
        return true;
    }
    bool retire(const Token& token) noexcept {
        auto* entry=find(token);
        if(!entry)return false;
        Guard lock(busy);
        if(!world.remove(token.ref))return false;
        if(entry->objective && !entry->dead)--remaining;
        actors.erase(token.address);
        return true;
    }
    bool end() noexcept {
        if(!active || busy)return false;
        Guard lock(busy);
        active=false;
        remaining=0;
        actors.clear();
        return world.clear();
    }
    ~Mission(){end();}
    std::size_t objectives()const noexcept{return remaining;}
    std::size_t size()const noexcept{return world.count();}
private:
    struct Entry {Id id,frame;bool objective,dead;};
    struct Guard {
        bool& flag;
        explicit Guard(bool& f):flag(f){flag=true;}
        ~Guard(){flag=false;}
    };
    Entry* find(const Token& token) noexcept {
        if(busy || !active || token.epoch!=epoch || !token.ref)return nullptr;
        auto it=actors.find(token.address);
        if(it==actors.end() || it->second.id!=token.ref.id() || !world.owns(token.ref))return nullptr;
        return &it->second;
    }
    Id epoch=0;
    bool active=false,busy=false;
    std::size_t remaining=0;
    std::map<std::uintptr_t,Entry> actors;
    World world;
};
}
