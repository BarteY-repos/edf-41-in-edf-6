#ifdef NDEBUG
#undef NDEBUG
#endif
#include <string>
#include "lifecycle.h"
#include <cassert>
#include <cstdio>
using namespace sdk;
struct Stats {int created=0,freed=0,detached=0,mode=0;Id last=0;};
struct Probe final:Entity {
    Stats& s;
    Id key=0;
    explicit Probe(Stats& counters):s(counters){++s.created;}
    ~Probe(){++s.freed;}
    bool attach(Id id)override{key=id;if(s.mode==2)throw 2;return !s.mode;}
    void detach()noexcept override{++s.detached;s.last=key;}
};
std::unique_ptr<Entity> factory(void* ctx){
    if(!ctx)return {};
    return std::make_unique<Probe>(*static_cast<Stats*>(ctx));
}
int main(){
    Stats s;World::Ref old;
    {
        World a,b;
        assert(a.addClass(1,factory)&&b.addClass(1,factory));
        assert(!a.addClass(1,factory)&&!a.addClass(2,nullptr));
        assert(!a.spawn(1)&&!a.spawn(2,&s));
        old=a.spawn(1,&s);auto other=b.spawn(1,&s);
        assert(old.id()==other.id()&&!b.remove(old));
        assert(a.visit(old,[&](Entity&){assert(!a.remove(old)&&!a.clear()&&!a.spawn(1,&s));}));
        assert(a.remove(old)&&!old&&!a.remove(old));
        s.mode=1;assert(!a.spawn(1,&s));
        s.mode=2;try{a.spawn(1,&s);assert(false);}catch(int n){assert(n==2);}
        assert(a.count()==0&&s.freed==3&&s.detached==1);
        s.mode=0;
        for(int i=0;i<100;++i){
            auto first=a.spawn(1,&s);
            for(int j=0;j<100;++j)assert(a.spawn(1,&s));
            assert(a.count()==101&&!a.remove(old)&&a.clear()&&s.last==first.id()&&!first);
            assert(a.clear()&&a.count()==0);
            old=first;
        }
        old=other;
    }
    assert(!old&&s.created==s.freed&&s.created==s.detached+2);
    printf("PASS created=%d freed=%d detached=%d\n",s.created,s.freed,s.detached);
}

