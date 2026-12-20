#ifdef NDEBUG
#undef NDEBUG
#endif
#include "lease.h"
#include "mission.h"
#include <cassert>
#include <cstdio>
using namespace sdk;
struct Service {
    using Handle=unsigned;
    unsigned fail=0,live=0,released=0;
    Handle acquire(unsigned which){
        assert(which==live+1);
        if(fail==which)return 0;
        if(fail==which+3)throw 1;
        return ++live;
    }
    void release(Handle h)noexcept{
        assert(h==live);--live;++released;
    }
};
struct Actor final:Entity {
    Service& s;
    Lease<Service> model,controller,subscription;
    explicit Actor(Service& source):s(source){}
    bool attach(Id)override{
        return model.acquire(s,1u)&&controller.acquire(s,2u)&&subscription.acquire(s,3u);
    }
    void detach()noexcept override{
        subscription.reset();controller.reset();model.reset();
    }
};
std::unique_ptr<Entity> make(void* ctx){return std::make_unique<Actor>(*static_cast<Service*>(ctx));}
int main(){
    Service s;
    Mission m;
    assert(m.addClass(1,make));
    assert(m.begin(L"./Mods/.edf6ml/shadow/PackViews/MP01_edf41-standalone_campaign/MISSION/MissionPack01/M001",1));
    for(unsigned fail=1;fail<=6;++fail){
        s.fail=fail;s.released=0;
        assert(!m.create(1,1,&s,true));
        assert(s.live==0&&s.released==(fail-1)%3&&m.objectives()==0&&m.size()==0);
    }
    s.fail=0;s.released=0;
    auto t=m.create(1,1,&s,true);
    assert(t&&s.live==3&&m.died(t)&&s.live==3&&m.end()&&!t);
    assert(s.live==0&&s.released==3);
    puts("PASS six failures, reverse release, death before teardown");
}
