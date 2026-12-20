#pragma once
#include "lifecycle.h"

namespace sdk {
// Non-copyable handle to a single service-owned resource. Service outlives lease.
template<class Service>
class Lease {
    Service* owner=nullptr;
    using Handle=typename Service::Handle;
    Handle handle{};
public:
    Lease()=default;
    Lease(const Lease&)=delete;
    Lease& operator=(const Lease&)=delete;
    ~Lease(){reset();}
    void reset() noexcept {
        static_assert(noexcept(owner->release(handle)));
        auto* service=std::exchange(owner,nullptr);
        if(service)service->release(std::exchange(handle,Handle{}));
    }
    template<class... Args> bool acquire(Service& service,Args&&... args){
        static_assert(std::is_pointer_v<Handle> || std::is_integral_v<Handle>);
        if(owner)return false;
        handle=service.acquire(std::forward<Args>(args)...);
        if(!handle)return false;
        owner=&service;
        return true;
    }
    Handle get()const noexcept{return handle;}
};
}
