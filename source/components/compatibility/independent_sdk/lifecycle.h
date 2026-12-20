#pragma once
#include <cstdint>
#include <map>
#include <iterator>
#include <type_traits>
#include <memory>
#include <utility>
#include <limits>

namespace sdk {
// Single world thread. Keys are local IDs, never pointers or network IDs.
using Id = std::uint64_t;
struct Entity {
    virtual ~Entity() = default;
    // On failure or exception the destructor must unwind any acquired resources.
    virtual bool attach(Id) = 0;
    virtual void detach() noexcept = 0;
};
class World {
    struct Slot {
        std::unique_ptr<Entity> object;
        bool visible = false;
        explicit Slot(std::unique_ptr<Entity> p):object(std::move(p)){}
        ~Slot(){ if (visible) {visible=false; object->detach();} }
    };
public:
    using Factory = std::unique_ptr<Entity>(*)(void*);
    class Ref {
        friend class World;
        std::weak_ptr<Slot> slot;
        Id id_ = 0;
    public:
        Id id() const noexcept {return id_;}
        explicit operator bool() const noexcept {
            auto ptr=slot.lock();
            return ptr && ptr->visible;
        }
    };
    World()=default;
    World(const World&)=delete;
    World& operator=(const World&)=delete;
    ~World(){clear();}
    bool addClass(Id type, Factory factory) {
        return !busy && type && factory && factories.emplace(type,factory).second;
    }
    Ref spawn(Id type, void* context=nullptr) {
        auto it=factories.find(type);
        if(busy || it==factories.end() || next==std::numeric_limits<Id>::max())return {};
        Guard hold(busy);
        auto object=it->second(context);
        if(!object)return {};
        auto slot=std::make_shared<Slot>(std::move(object));
        const Id id=++next;
        live.emplace(id,slot);
        try {
            if(!slot->object->attach(id)){live.erase(id);return {};}
        } catch(...) {live.erase(id);throw;}
        slot->visible=true;
        Ref ref;ref.id_=id;ref.slot=slot;
        return ref;
    }
    // A reference cannot pin an entity after removal. Keep borrowed data inside fn.
    template<class F> bool visit(const Ref& ref,F&& fn){
        if(busy)return false;
        Guard hold(busy);
        auto slot=resolve(ref);
        if(!slot)return false;
        std::forward<F>(fn)(*slot->object);
        return true;
    }
    bool owns(const Ref& ref)const noexcept {return !busy && bool(resolve(ref));}
    bool remove(const Ref& ref) noexcept {
        if(busy)return false;
        Guard hold(busy);
        auto slot=resolve(ref);
        if(!slot)return false;
        live.erase(ref.id_);
        return true;
    }
    bool clear() noexcept {
        if(busy)return false;
        Guard hold(busy);
        while(!live.empty()){
            auto node=live.extract(std::prev(live.end()));
            node.mapped().reset();
        }
        return true;
    }
    std::size_t count()const noexcept{return live.size()-(busy && !live.empty() && !live.rbegin()->second->visible ? 1u:0u);}
private:
    struct Guard {
        bool& flag;
        explicit Guard(bool& f):flag(f){flag=true;}
        ~Guard(){flag=false;}
    };
    std::shared_ptr<Slot> resolve(const Ref& ref)const noexcept{
        auto it=live.find(ref.id_);
        if(it==live.end() || !it->second->visible || ref.slot.lock()!=it->second)return {};
        return it->second;
    }
    bool busy=false;
    Id next=0;
    std::map<Id,Factory> factories;
    std::map<Id,std::shared_ptr<Slot>> live;
};
}

