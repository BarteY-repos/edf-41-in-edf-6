#ifdef NDEBUG
#undef NDEBUG
#endif
#include <string>
#include "mission.h"
#include <cassert>
#include <cstdio>
using namespace sdk;
using namespace crew::online;
struct Dummy final:Entity {
    bool attach(Id) override{return true;}
    void detach()noexcept override{}
};
std::unique_ptr<Entity> make(void* ctx){
    if(ctx)throw 1;
    return std::make_unique<Dummy>();
}
int main(){
    using Step=Mission::Step;
    Mission m,foreign;
    const auto path=L"./Mods/.edf6ml/shadow/PackViews/MP07_edf41-standalone_campaign/MISSION/MissionPack07/M001";
    assert(m.addClass(1,make)&&foreign.addClass(1,make));
    assert(!m.begin(path,8)&&!m.begin(L"other",7));
    assert(m.begin(path,7)&&foreign.begin(path,7)&&!m.begin(path,7));
    auto other=foreign.create(42,1,nullptr,true);
    assert(!m.create(42,1,&m,true)&&!m.create(42,9,nullptr,true));
    auto t=m.create(42,1,nullptr,true);
    assert(t&&other&&!m.died(other)&&!m.retire(other));
    assert(!m.create(42,1,nullptr,true)&&m.objectives()==1);
    int actions=0,updates=0;
    auto fn=[&](Entity&,Step mode) noexcept {
        assert(!m.end()&&!m.retire(t)&&!m.died(t));
        ++updates;if(mode==Step::owner)++actions;
    };
    Facts f{};
    assert(m.tick(t,1,f,fn)==Step::owner);
    assert(m.tick(t,1,f,fn)==Step::rejected);
    f.session=true;
    assert(m.tick(t,2,f,fn)==Step::simulate);
    f.known=true;f.host=true;
    assert(m.tick(t,3,f,fn)==Step::owner);
    f.net=kNetRemote;
    assert(m.tick(t,4,f,fn)==Step::remote);
    f.net=kNetLocal;f.host=false;
    assert(m.tick(t,5,f,fn)==Step::owner);
    assert(actions==3&&updates==4);
    assert(m.died(t)&&!m.died(t)&&!m.objectives()&&m.size()==1);
    assert(m.tick(t,6,f,fn)==Step::rejected&&m.retire(t)&&!t);
    auto next=m.create(42,1,nullptr,true);
    assert(next&&!m.retire(t)&&m.end()&&!next);
    for(auto pack:{L"dlc1",L"dlc2"}){
        std::wstring name=std::wstring(L"./Mods/.edf6ml/shadow/PackViews/MP93_edf41-standalone_")+pack+L"/MISSION/MissionPack93/M001";
        assert(m.begin(name,93));
        auto a=m.create(42,1,nullptr,true);
        auto b=m.create(43,1,nullptr,false);
        assert(a&&b&&m.objectives()==1&&!m.died(next)&&m.retire(a)&&!m.objectives());
        assert(m.end()&&!b&&m.size()==0);
    }
    puts("PASS scope, address reuse, authority, duplicate frames, death, teardown");
}

