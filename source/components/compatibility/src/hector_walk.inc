// The engine half of hector_walk.h, inside namespace crew of edf41ai.cpp. Only our own class (hector_native.inc) gets the
// controller, offline as that class is; any other object goes to the game's functions unchanged.
//
// The controller lives in memory of its own: the base destructor frees exactly 0x16F0 bytes, the object must not grow.
// The object keeps its Cling, whose fields the base class reads everywhere. The Cling's body (+0x10) and the body's count
// (+0x18) are exchanged for the capsule's, so the base's own code (teleport, ragdoll, removal, speed) works on the capsule;
// its sphere waits outside the world and is put back before the destructors run, so no count is touched.
namespace hectorWalk {
constexpr std::size_t kBody=0x10,kCtrl=0x18,kCentre=0x20,kNormal=0x50,kSmoothNormal=0x60,kAttached=0x70,kJump=0x80,
                      kRadius=0xB0,kJumpFrames=0xB8,kExtra=0x120;                              // in the Cling
constexpr std::size_t kWalkBody=0x08,kWalkCtrl=0x10,kWanted=0x20,kBallistic=0x30,kState=0x91,kLeaving=0xD0,kWallSin=0xD4,kStep=0xD8;
constexpr std::size_t kSlopeAt=0x60,kSupportAt=0x64;                    // in the character body (the controller's +0)
constexpr std::size_t kProbe=0x6DB200,kProbeSite=0x53D6BC;
constexpr std::size_t kWalkCtor=0x11B8B90,kWalkInit=0x11B8E10,kWalkDtor=0x11B8CE0,kWalkStep=0x11B9890,kWalkGravity=0x11B9800,
                      kWalkLayer=0x11AFA50,kRemoveBody=0x11B1710,kBodyInWorld=0x17E720,kBodyPosition=0x11B15B0,
                      kBodyFlags=0x11B1020,kEnemyLayer=0x106010,kPhysics=0x20B2958,kLayers=0x20B2970;
constexpr std::size_t kActionAt=0x12DC,kLandedAt=0x1490;   // the object's state (2: falling) and "attached last frame"

struct Control {
    alignas(16) unsigned char walk[hector_walk::kSize];
    void* sphere;
    void* sphereCtrl;
    float sphereRadius;
    hector_walk::Footing footing;
    unsigned launches;
    float slope;                 // the cosine of 4.1's slope limit
    bool free;                   // the limit is lifted between the steps
    float height;                // of the feet at the last step
    bool haveHeight;
};
std::mutex controlsLock;
std::unordered_map<const void*,Control*> controls;
bool ready=false;

template<class T> T& At(void* base,std::size_t offset) noexcept {
    return *reinterpret_cast<T*>(static_cast<unsigned char*>(base)+offset);
}
void* Cling(void* self) noexcept { return static_cast<unsigned char*>(self)+kClingAt; }
bool InWorld(void* body) noexcept {
    return body && reinterpret_cast<bool(__fastcall*)(void*)>(image+kBodyInWorld)(body);
}
const float* Position(void* body) noexcept {
    return reinterpret_cast<const float*(__fastcall*)(void*)>(image+kBodyPosition)(body);
}
void Set(float* v,float x,float y,float z) noexcept { v[0]=x; v[1]=y; v[2]=z; v[3]=1.f; }
Control* Of(const void* self) noexcept {
    if(!ready || !hectorNative::isNative(self))return nullptr;
    std::lock_guard<std::mutex> hold(controlsLock);
    const auto it=controls.find(self);
    return it==controls.end() ? nullptr : it->second;
}

// After the base constructor. False: the object keeps its Cling as it was.
bool Attach(void* self) noexcept {
    if(!ready)return false;
    void* cling=Cling(self);
    auto* physics=*reinterpret_cast<unsigned char* const*>(image+kPhysics);
    void* layers=*reinterpret_cast<void* const*>(image+kLayers);
    void* sphere=At<void*>(cling,kBody);
    if(!physics || !layers || !sphere)return false;
    hector_walk::Info info;
    std::memcpy(info.position,static_cast<unsigned char*>(self)+kPosAt,3*sizeof(float));
    if(!std::isfinite(info.position[0]+info.position[1]+info.position[2]))return false;
    auto* c=static_cast<Control*>(_aligned_malloc(sizeof(Control),16));
    if(!c)return false;
    std::memset(static_cast<void*>(c),0,sizeof(*c));
    reinterpret_cast<void*(__fastcall*)(void*)>(image+kWalkCtor)(c->walk);
    reinterpret_cast<void(__fastcall*)(void*,void*,const void*)>(image+kWalkInit)(c->walk,physics+0x10,&info);
    void* body=At<void*>(c->walk,kWalkBody);
    bool ok=At<void*>(c->walk,0)!=nullptr && At<void*>(c->walk,kWalkCtrl)!=nullptr && InWorld(body);
    if(ok) {
        try {
            std::lock_guard<std::mutex> hold(controlsLock);
            ok=controls.emplace(self,c).second;
        }catch(...) { ok=false; }
    }
    if(!ok) {
        reinterpret_cast<void(__fastcall*)(void*)>(image+kWalkDtor)(c->walk);
        _aligned_free(c);
        Log("HSDK walk %p: no capsule, keeps the cling controller",self);
        return false;
    }
    const int layer=reinterpret_cast<int(__fastcall*)(void*)>(image+kEnemyLayer)(layers);
    reinterpret_cast<void(__fastcall*)(void*,int)>(image+kWalkLayer)(c->walk,layer);
    if(*reinterpret_cast<const int*>(physics+0xB00)==1)   // as the Cling's setup does for its sphere, 0x6DA6BA
        reinterpret_cast<void(__fastcall*)(void*,int)>(image+kBodyFlags)(body,0x20000);
    reinterpret_cast<void(__fastcall*)(void*,float)>(image+kWalkGravity)(c->walk,2.f);   // the base's scale, 0x53BC80
    At<float>(c->walk,kStep)=0.5f*info.radius;            // 4.1 0x5760E0

    // EDF6's character body puts an upright wall into the contacts of every surface steeper than the limit (0x11DFBB9);
    // 4.1's has none, its limit only tells standing from sliding. In a gully narrower than the capsule two such walls hold
    // it for good (M121, the stream bed of SK_VALLEY01). So the limit is there for the support check of the step alone.
    // The init puts the asked limit into +0x64 (what counts as support) and leaves +0x60 at EDF6's 60 degrees.
    // Walk_Init also puts sinf(60 deg) = 0.866 into +0xD4 (addManifoldCb 0x11B95EB), blocking slopes steeper than 30 deg.
    c->slope=std::cos(info.slope);
    const float wallSinBefore=At<float>(c->walk,kWallSin);
    if(std::fabs(wallSinBefore-0.8660254f)<0.01f)At<float>(c->walk,kWallSin)=c->slope;
    float& limit=At<float>(At<void*>(c->walk,0),kSlopeAt);
    const float before=limit,support=At<float>(At<void*>(c->walk,0),kSupportAt);
    const bool known=std::fabs(before-0.5f)<0.001f && std::fabs(support-c->slope)<0.001f;   // else not those fields: left alone
    if(known)limit=0.f;
    c->free=known;

    c->sphere=sphere;
    c->sphereCtrl=At<void*>(cling,kCtrl);
    c->sphereRadius=At<float>(cling,kRadius);
    reinterpret_cast<void(__fastcall*)(void*)>(image+kRemoveBody)(sphere);
    At<void*>(cling,kBody)=body;
    At<void*>(cling,kCtrl)=At<void*>(c->walk,kWalkCtrl);
    At<float>(cling,kRadius)=0.f;                         // the capsule's origin is at the feet
    const float* at=Position(body);
    Set(&At<float>(cling,kCentre),at[0],at[1],at[2]);
    Log("HSDK walk %p: capsule at %.1f %.1f %.1f (object %.1f %.1f %.1f, sphere was %.1f) layer=%d slope=%.3f/%.3f free=%d wall=%.3f->%.3f step=%.1f",self,at[0],at[1],at[2],
        info.position[0],info.position[1],info.position[2],c->sphereRadius,layer,before,support,known ? 1 : 0,wallSinBefore,At<float>(c->walk,kWallSin),At<float>(c->walk,kStep));
    return true;
}

// Before the base destructor: the sphere back in its place, then the capsule out of the world, then its memory.
void Detach(void* self) noexcept {
    Control* c=nullptr;
    {
        std::lock_guard<std::mutex> hold(controlsLock);
        const auto it=controls.find(self);
        if(it==controls.end())return;
        c=it->second;
        controls.erase(it);
    }
    void* cling=Cling(self);
    At<void*>(cling,kBody)=c->sphere;
    At<void*>(cling,kCtrl)=c->sphereCtrl;
    At<float>(cling,kRadius)=c->sphereRadius;
    reinterpret_cast<void(__fastcall*)(void*)>(image+kWalkDtor)(c->walk);
    _aligned_free(c);
}

// The Cling's ground probe in the base's move: the fields the base reads, from the capsule.
void __fastcall ProbeHook(void* cling,float dt) {
    void* self=static_cast<unsigned char*>(cling)-kClingAt;
    Control* c=Of(self);
    if(!c) {
        reinterpret_cast<void(__fastcall*)(void*,float)>(image+kProbe)(cling,dt);
        return;
    }
    void* body=At<void*>(c->walk,kWalkBody);
    float* ballistic=&At<float>(c->walk,kBallistic);
    if(!InWorld(body)) {                                  // knocked down: the ragdoll moves the object
        Set(ballistic,0.f,0.f,0.f);
        At<unsigned char>(c->walk,kLeaving)=0;
        c->footing={};
        c->haveHeight=false;
        return;
    }
    float* jump=&At<float>(cling,kJump);
    if(At<int>(cling,kJumpFrames)!=0) {
        if(hector_walk::Launches(jump)) {
            Set(ballistic,jump[0],jump[1],jump[2]);
            At<unsigned char>(c->walk,kState)=0;          // 0x11B9880
            At<unsigned char>(c->walk,kLeaving)=1;
            c->footing.launched=true;
            if(c->launches++<4)Log("HSDK walk %p: launched %.1f %.1f %.1f",self,jump[0],jump[1],jump[2]);
        }
        At<int>(cling,kJumpFrames)=0;
    }
    Set(jump,0.f,0.f,0.f);
    Set(&At<float>(cling,kExtra),0.f,0.f,0.f);
    const float* at=Position(body);
    Set(&At<float>(cling,kCentre),at[0],at[1],at[2]);
    // Level ground for the base: it drops an enemy from a slope over 45 degrees (+0xFAC, 0x54091E), 4.1 from 63, and that
    // is the controller's part, as is following the slope.
    Set(&At<float>(cling,kNormal),0.f,1.f,0.f);
    Set(&At<float>(cling,kSmoothNormal),0.f,1.f,0.f);
    At<unsigned char>(cling,kAttached)=
        c->footing.Step(At<unsigned char>(c->walk,kState),At<unsigned char>(c->walk,kLeaving)!=0) ? 1 : 0;
    // At a landing the base adds the body's last speed to the walk (0x53EB17); the capsule kept walking, that would double it.
    At<unsigned char>(self,kLandedAt)=1;
}

// The base's "set the velocity" in the same move. False: not ours.
bool Move(void* cling,const float* velocity) noexcept {
    auto* self=static_cast<unsigned char*>(cling)-kClingAt;
    Control* c=Of(self);
    if(!c)return false;
    if(!InWorld(At<void*>(c->walk,kWalkBody)))return true;
    hector_walk::Wanted(At<int>(self,kActionAt)==2 && !c->footing.Stands(),velocity,&At<float>(self,kWalkVectorAt),At<float>(self,kMoveSpeedAt),
        At<float>(self,0x1444),&At<float>(c->walk,kWanted));
    const float y=Position(At<void*>(c->walk,kWalkBody))[1];
    float& fall=At<float>(c->walk,kBallistic+4);
    if(c->haveHeight)fall=hector::FallSpeed(fall,(y-c->height)*60.f);
    c->height=y;
    c->haveHeight=true;
    float& slope=At<float>(At<void*>(c->walk,0),kSlopeAt);
    if(c->free)slope=0.f;    // +0x64 already holds 4.1's support limit; keep +0x60 (upright walls, 0x11DFBB9) off during Walk_Step too
    At<float>(c->walk,kStep)=0.5f*hector_walk::Info{}.radius;   // keep 0.5*radius (0x11B914D/0x11B9D72 zero it on init/reset)
    reinterpret_cast<void(__fastcall*)(void*)>(image+kWalkStep)(c->walk);
    if(c->free)slope=0.f;
    return true;
}

// The horizontal speed the controller was last told to walk at, 1 = 6 units a second (as the walk command). It is 0 while
// a landing or the ragdoll holds the Hector. Below 0: no controller of ours.
float Asked(const void* self) noexcept {
    Control* c=Of(self);
    if(!c)return -1.f;
    if(!InWorld(At<void*>(c->walk,kWalkBody)))return 0.f;
    const float* wanted=&At<float>(c->walk,kWanted);
    return std::sqrt(wanted[0]*wanted[0]+wanted[2]*wanted[2])/6.f;
}

void Report(void* self) noexcept {
    Control* c=Of(self);
    if(!c)return;
    const float* wanted=&At<float>(c->walk,kWanted);
    Log("HSDK walk %p: state=%d air=%d action=%d y=%.1f wanted=%.1f,%.1f fall=%.1f in world=%d",self,
        int(At<unsigned char>(c->walk,kState)),c->footing.air,At<int>(self,kActionAt),At<float>(self,kPosAt+4),
        wanted[0],wanted[2],At<float>(c->walk,kBallistic+4),InWorld(At<void*>(c->walk,kWalkBody)) ? 1 : 0);
}

bool Install(bool& changed) noexcept {
    struct Code {std::size_t at;unsigned char bytes[12];};
    constexpr Code code[]={
        {kWalkCtor,{0x40,0x53,0x48,0x83,0xEC,0x20,0x48,0x8B,0xD9,0xE8,0xD2,0x69}},
        {kWalkInit,{0x48,0x8B,0xC4,0x48,0x89,0x58,0x20,0x55,0x56,0x57,0x41,0x56}},
        {kWalkDtor,{0x48,0x89,0x5C,0x24,0x08,0x57,0x48,0x83,0xEC,0x20,0x48,0x8B}},
        {kWalkStep,{0x48,0x8B,0xC4,0x48,0x89,0x58,0x10,0x48,0x89,0x78,0x18,0x4C}},
        {kWalkGravity,{0x40,0x53,0x48,0x83,0xEC,0x30,0x48,0x8B,0x41,0x08,0x48,0x8B}},
        {kWalkLayer,{0x48,0x8B,0x49,0x08,0x41,0xB0,0x01,0xE9,0xE4,0x1D,0x00,0x00}},
        {kRemoveBody,{0x40,0x53,0x48,0x83,0xEC,0x20,0x48,0x8B,0xD9,0xE8,0x02,0xD0}},
        {kBodyInWorld,{0x40,0x53,0x48,0x83,0xEC,0x20,0x48,0x8B,0x81,0x00,0x01,0x00}},
        {kBodyPosition,{0x48,0x83,0xEC,0x28,0x48,0x8B,0x81,0x00,0x01,0x00,0x00,0x8B}},
        {kBodyFlags,{0x48,0x83,0xEC,0x38,0x48,0x8B,0x81,0x00,0x01,0x00,0x00,0x44}},
        {kEnemyLayer,{0x33,0xD2,0x45,0x33,0xC9,0x45,0x33,0xC0,0x8D,0x4A,0x02,0xE9}},
    };
    for(const auto& c:code)
        if(!Readable(image+c.at,sizeof(c.bytes)) || std::memcmp(image+c.at,c.bytes,sizeof(c.bytes))!=0)return false;
    ready=InstallClingMove(changed) &&
        RedirectCall(image+kProbeSite,image+kProbe,reinterpret_cast<void*>(&ProbeHook),changed);
    return ready;
}
}  // namespace hectorWalk
