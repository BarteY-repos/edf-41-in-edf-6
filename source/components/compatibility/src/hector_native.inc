// Offline WalkingEnemyBase subclass, registered only through the bundle's factory.
// No Berserker allocation, constructor, RTTI, update, controller or gun offsets.
namespace crew::hectorNative {
static constexpr std::size_t baseSize=sizeof(EDF41_Hector);
static constexpr std::size_t secondary=0x120;
static std::uint64_t __fastcall destroy(void* object,unsigned flags) noexcept {
    {
        std::unique_lock<std::mutex> hold(tableLock,std::try_to_lock);
        if(hold.owns_lock()) {
            const auto it=table.find(object);
            if(it!=table.end()) {
                StopGatling(it->second,16);
                table.erase(it);
            }
        }
    }
    hectorWalk::Detach(object);
    auto* p=static_cast<unsigned char*>(object);
    *reinterpret_cast<Ptr*>(p)=image+0x17ccb98;
    *reinterpret_cast<Ptr*>(p+secondary)=image+0x17ccde0;
    return reinterpret_cast<edf41c::DtorFn>(image+0x53c180)(object,flags);
}
static std::uint64_t __fastcall destroyNet(void* sub,unsigned flags) noexcept {
    return destroy(static_cast<unsigned char*>(sub)-secondary,flags);
}
// No player seat. The network snapshot still expects an optional vector bit.
static void __fastcall noSeat(void*,void* writer) noexcept {
    reinterpret_cast<void(__fastcall*)(void*,int)>(image+0x12b5790)(writer,0);
}
static void __fastcall readSeat(void*,void* reader) noexcept {
    if(reinterpret_cast<unsigned char(__fastcall*)(void*)>(image+0x12b4bb0)(reader)==1){
        alignas(16) float discarded[4]{};
        reinterpret_cast<void(__fastcall*)(void*,float*)>(image+0x760c50)(reader,discarded);
    }
}
static void __fastcall input(void* object) noexcept {
    // The local AI is the sole source of movement. No player controls.
    *reinterpret_cast<unsigned*>(static_cast<unsigned char*>(object)+0x12c0)=0;
}
static void __fastcall damage(void* object,void* info) {
    reinterpret_cast<void(__fastcall*)(void*,void*)>(image+0x53e670)(object,info);
    if(reaction)ApplyHectorResponse(object,info);
    AfterDamage(object);
}
// SetLevel (0x54E740) stores the level and raises event 8 once, which asks this slot. The base's answer is an empty
// "yes": every concrete class sizes its durability here (0x4F6D00), or the actor keeps its SGO's base HP.
static std::uint64_t __fastcall levelSet(void* object) noexcept {
    edf41c::SizeDurability(object);
    auto* o=static_cast<unsigned char*>(object);
    const auto f=[o](std::size_t at){float v;std::memcpy(&v,o+at,4);return v;};
    const float base=f(edf41c::kBaseDurabilityAt),max=f(edf41c::kMaxDurabilityAt);
    if(base>0.f) {
        const float scaled=max*f(0x480)/base;
        if(std::isfinite(scaled))std::memcpy(o+0x484,&scaled,4);
    }
    static std::atomic<unsigned> said{0};
    if(said.fetch_add(1)<32)Log("HSDK2 durability object=%p level=%g base=%g max=%g",object,f(edf41c::kLevelAt),base,max);
    return 1;
}
static std::uint64_t __fastcall update(void* object,void* frame) {
    return UpdateHector(object,frame,true);
}
bool arm() noexcept {
    // Explicit inherited service bindings for EDF.dll 0D509239. Zero entries
    // are owned by this implementation. Never copy a concrete enemy vtable.
    constexpr unsigned scene[]={
        0x54b010,0,0x54be10,0x53ea40,0x53e750,0,0x125270,0x54a000,
        0x54a290,0x53e690,0x54aa50,0x54a970,0x266be0,0x54abe0,0x54c4b0,0x54a330,
        0,0x54aa30,0,0x54a510,0x54a4b0,0x54aac0,0x54abd0,0x266bb0,
        0x266bc0,0x266970,0x54a320,0x266bf0,0x54a240,0x54a260,0x54a250,0x54a2e0,
        0x266bd0,0x266960,0x54f8d0,0x54f8e0,0x54c800,0x54caa0,0x54c900,0x267180,
        0x54cbe0,0x54cbc0,0x54cbd0,0x54cb60,0x54c6e0,0x316f20,0x316f40,0x316f30,
        0x53c1e0,0x317da0,0x317db0,0x318340,0x3173b0,0x318320,0x53dfc0,0x3408c0,
        0x53e420,0,0x343d10,0x5405b0,0x540710,0x53fb00,0x53f960,0x53fee0,
        0x540070,0x53fc90,0x53fe20,0x540240,0x53dec0,0,0,0x53eea0
    };
    constexpr unsigned netMethods[]={
        0,0x127010,0x317670,0x549c40,0x774920,0x53ef80,0x53cad0,0x125a80,
        0x125190,0x1251a0,0x1251b0,0x125230,0x125a90,0x127d30,0x773b50,0x53eeb0,
        0x773da0,0x54d770,0x7739e0,0x549c50,0x53ccb0,0x1256a0
    };
    static_assert(sizeof(scene)/sizeof(*scene)==72 && sizeof(netMethods)/sizeof(*netMethods)==22);
    const auto* base=reinterpret_cast<Ptr const*>(image+0x17ccb98);
    const auto* other=reinterpret_cast<Ptr const*>(image+0x17ccde0);
    constexpr unsigned char ctor[]={0x48,0x8b,0xc4,0x48,0x89,0x58,0x18,0x48,0x89,0x48,0x08};
    if(!Readable(base,sizeof(primary.slot)) || !Readable(other,sizeof(network.slot)) ||
       !Readable(image+0x53ab80,sizeof(ctor)) || std::memcmp(image+0x53ab80,ctor,sizeof(ctor)) ||
       base[1]!=image+0x53c180 || base[5]!=image+0x53ea50 || base[18]!=image+0x53e670 ||
       other[0]!=image+0x53c000 || base[57]!=image+0x12da74a ||
       base[69]!=base[57] || base[70]!=base[57])return false;
    static EDF41_Hector identity;
    auto* sub=static_cast<net::NetworkObject*>(&identity);
    if(reinterpret_cast<unsigned char*>(sub)-reinterpret_cast<unsigned char*>(&identity)!=secondary)return false;
    primary.locator=(*reinterpret_cast<Ptr const* const*>(&identity))[-1];
    network.locator=(*reinterpret_cast<Ptr const* const*>(sub))[-1];
    if(!primary.locator || !network.locator ||
       static_cast<const unsigned*>(network.locator)[1]!=secondary)return false;
    for(int i=0;i<72;++i)if(scene[i]){
        if(base[i]!=image+scene[i])return false;
        primary.slot[i]=image+scene[i];
    }
    for(int i=1;i<22;++i){
        if(other[i]!=image+netMethods[i])return false;
        network.slot[i]=image+netMethods[i];
    }
    primary.slot[1]=reinterpret_cast<Ptr>(&destroy);
    primary.slot[5]=reinterpret_cast<Ptr>(&update);
    primary.slot[6]=reinterpret_cast<Ptr>(&levelSet);
    primary.slot[16]=reinterpret_cast<Ptr>(&ShieldAccept);
    primary.slot[18]=reinterpret_cast<Ptr>(&damage);
    primary.slot[57]=reinterpret_cast<Ptr>(&input);
    primary.slot[69]=reinterpret_cast<Ptr>(&noSeat);
    primary.slot[70]=reinterpret_cast<Ptr>(&readSeat);
    network.slot[0]=reinterpret_cast<Ptr>(&destroyNet);
    armed=true;
    return true;
}
bool construct(void* info) noexcept {
    if(!armed || !info || InSession())return false;
    using New=void*(__fastcall*)(std::size_t);
    using Ctor=void*(__fastcall*)(void*,void*);
    auto* p=static_cast<unsigned char*>(reinterpret_cast<New>(image+0x12d85b0)(baseSize));
    if(!p){Log("HSDK2 allocation failed");return true;}
    // The constructor publishes the scene object. Never retry after this point.
    auto* result=reinterpret_cast<Ctor>(image+0x53ab80)(p,info);
    if(result!=p || *reinterpret_cast<Ptr*>(p)!=image+0x17ccb98 ||
       *reinterpret_cast<Ptr*>(p+secondary)!=image+0x17ccde0){
        Log("HSDK2 unexpected walking base construction object=%p",p);
        return true;
    }
    *reinterpret_cast<Ptr*>(p+secondary)=network.slot;
    *reinterpret_cast<Ptr*>(p)=primary.slot;
    const bool walks=hectorWalk::Attach(p);
    Log("HSDK2 native object=%p walk=%d",p,walks?1:0);
    return true;
}
}
