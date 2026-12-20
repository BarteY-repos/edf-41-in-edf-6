#pragma once
#include "hector_entity.h"
#include "../independent_sdk/lifecycle.h"

namespace crew::hector41 {
struct Spawn {
    Actor actor;
    hector::Config config;
    std::uint64_t seed;
};
class Controller final : public sdk::Entity {
    Spawn init;
    sdk::Id generation{};
    Hector pilot;
public:
    explicit Controller(const Spawn& s) noexcept : init(s) {}
    static std::unique_ptr<sdk::Entity> make(void* data) {
        if(!data)return {};
        return std::make_unique<Controller>(*static_cast<const Spawn*>(data));
    }
    bool attach(sdk::Id id) override {
        if(!pilot.spawn(id,init.actor,init.config,init.seed))return false;
        generation=id;
        return true;
    }
    void detach() noexcept override {pilot.retire(generation);}
    Hector& logic() noexcept {return pilot;}
};
// Dedicated typed registry. All accesses under the existing actor-table lock.
class Controllers final {
    sdk::World world;
    static constexpr sdk::Id type=1;
public:
    bool install() noexcept {
        try{return world.addClass(type,&Controller::make);}catch(...){return false;}
    }
    class Link {
        sdk::World* owner=nullptr;
        sdk::World::Ref ref;
    public:
        Link()=default;
        Link(const Link&)=delete;
        Link& operator=(const Link&)=delete;
        ~Link(){reset();}
        bool start(Controllers& controllers,Spawn init) noexcept {
            if(owner)return false;
            try{ref=controllers.world.spawn(type,&init);}catch(...){return false;}
            if(!ref)return false;
            owner=&controllers.world;
            return true;
        }
        void reset() noexcept {
            if(owner){owner->remove(ref);owner=nullptr;ref={};}
        }
        explicit operator bool() const noexcept {return owner!=nullptr;}
        template<class Fn> bool use(Fn fn) const noexcept {
            return owner && owner->visit(ref,[&](sdk::Entity& obj){
                fn(static_cast<Controller&>(obj).logic(),ref.id());
            });
        }
    };
};
}
