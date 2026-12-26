// EDF4.1 MissionBundle compatibility host. Frozen target: EDF6.dll SHA-256
// 0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916
// (file hash is enforced by the source-only builder; runtime additionally verifies PE identity and each hook's bytes).
#include "crew.h"
#include "compat_log_filter.h"
#include "hector_source.h"
#include "edf41_leaf.h"
#include "edf41_tree.h"
#include "memory.h"
#include "../include/PluginAPI_legacy.h"
#include <Windows.h>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstring>

namespace crew {
unsigned char* image=nullptr;
namespace {
Config missionCfg{}; // EDF41 defaults in crew.h are the shipping values; all development switches default off.
SRWLOCK logLock=SRWLOCK_INIT;
FILE* persistentLog=nullptr;
constexpr DWORD kEdfStamp=0x678CCB46u;
constexpr DWORD kEdfSizeOfImage=0x022CE000u;
constexpr std::size_t kSystem=0x20B2958,kSystemFrame=0xCE0;
constexpr std::uintptr_t kSystemVtable=0x1AE2278;
constexpr unsigned kOnline=0x7748F0,kGameStatus=0x20B2890;
constexpr std::size_t kModeTable=0x20,kModeCount=0x30,kCurrentMode=0x38,kModeRaw=0x10,kRawRelative=8,kRawOnline=0x68;
constexpr unsigned char kOnlineCode[]={
    0x48,0x8B,0x05,0x99,0xDF,0x93,0x01,0x8B,0x48,0x38,0x83,0xF9,0xFF,0x75,0x03,0x32,
    0xC0,0xC3,0x48,0x8B,0x40,0x20,0x48,0x8B,0x0C,0xC8,0x48,0x8B,0x51,0x10,0x48,0x63,
    0x42,0x08,0x83,0x7C,0x10,0x68,0x00,0x0F,0x95,0xC0,0xC3
};

bool KnownImage() noexcept {
    if(!image || !Readable(image,0x1000))return false;
    __try {
        const auto* dos=reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
        if(dos->e_magic!=IMAGE_DOS_SIGNATURE || dos->e_lfanew<=0)return false;
        const auto* nt=reinterpret_cast<const IMAGE_NT_HEADERS64*>(image+dos->e_lfanew);
        return nt->Signature==IMAGE_NT_SIGNATURE && nt->FileHeader.Machine==IMAGE_FILE_MACHINE_AMD64 &&
            nt->FileHeader.TimeDateStamp==kEdfStamp && nt->OptionalHeader.SizeOfImage==kEdfSizeOfImage;
    } __except(EXCEPTION_EXECUTE_HANDLER){ return false; }
}

const unsigned char* AddSigned(const void* p,std::int64_t d) noexcept {
    const auto at=reinterpret_cast<std::uintptr_t>(p);
    if(!at)return nullptr;
    if(d>=0){const auto x=static_cast<std::uint64_t>(d); if(x>UINTPTR_MAX-at)return nullptr; return reinterpret_cast<const unsigned char*>(at+x);}
    const auto x=static_cast<std::uint64_t>(-(d+1))+1; return x<=at?reinterpret_cast<const unsigned char*>(at-x):nullptr;
}
}

const Config& Cfg() noexcept { return missionCfg; }

bool DebugLogEnabled() noexcept {
    static std::atomic<int> state{-1};
    const int cur=state.load(std::memory_order_acquire);
    if(cur>=0)return cur!=0;
    wchar_t value[4]{};
    const DWORD n=GetEnvironmentVariableW(L"EDF41_DEBUG_LOG",value,4);
    const bool on=n==1
        ? (value[0]==L'1')
        : (GetPrivateProfileIntW(L"Debug",L"Log",0,L".\\EDF41Compatibility.ini")==1);
    state.store(on?1:0,std::memory_order_release);
    return on;
}

void Log(const char* format,...) noexcept {
    char line[2048]{};
    va_list ap;va_start(ap,format);
    _vsnprintf_s(line,sizeof(line),_TRUNCATE,format,ap);
    va_end(ap);
    if(!DebugLogEnabled() && !EssentialLogLine(line))return;
    AcquireSRWLockExclusive(&logLock);
    OutputDebugStringA("EDF41Compatibility: ");OutputDebugStringA(line);OutputDebugStringA("\n");
    if(!persistentLog) {
        persistentLog=std::fopen("EDF41Compatibility.log","ab");
        // Each line is explicitly flushed below. MSVC rejects zero-sized _IOLBF.
    }
    if(persistentLog) {
        std::fputs("EDF41Compatibility: ",persistentLog);
        std::fputs(line,persistentLog);
        std::fputs("\r\n",persistentLog);
        std::fflush(persistentLog);
    }
    ReleaseSRWLockExclusive(&logLock);
}
void CrashLog(const char* text,std::size_t) noexcept { if(text)OutputDebugStringA(text); }

// Development-only stub referenced by retained upstream code. Always returns nullptr in this build;
// do NOT use as a live target or player source (HSDK drive logs player=0,-1 because of this stub).
unsigned char* PlayerHuman() noexcept { return nullptr; }
bool CameraRay(float*,float*) noexcept { return false; }

// Mother401's glow graveyard needs a once-per-native-frame clock even without the full Vehicle Crew frame host.
ULONGLONG GameFrame() noexcept {
    if(!image)return 0;
    __try {
        auto* system=At<unsigned char*>(image,kSystem);
        if(!system || !Readable(system,kSystemFrame+sizeof(std::uint32_t)) || At<const void*>(system,0)!=image+kSystemVtable)return 0;
        return static_cast<ULONGLONG>(At<std::uint32_t>(system,kSystemFrame));
    } __except(EXCEPTION_EXECUTE_HANDLER){return 0;}
}

// Exact side-effect-free online-session read retained from All Forces netprobe.cpp, narrowed to what EDF41NET needs.
bool InSession() noexcept {
    // Capture one module base for the whole read. The final guard rejects a result if
    // the process-global image pointer changed while we traversed the room graph.
    auto* const base=image;
    if(!base || !KnownImage() || !Readable(base+kOnline,sizeof(kOnlineCode)) || std::memcmp(base+kOnline,kOnlineCode,sizeof(kOnlineCode))!=0)return false;
    __try {
        const auto displacement=At<std::int32_t>(base+kOnline,3);
        if(static_cast<std::int64_t>(kOnline)+7+displacement!=kGameStatus)return false;
        if(!Readable(base+kGameStatus,sizeof(void*)))return false;
        const auto* manager=At<const unsigned char*>(base,kGameStatus);
        if(!manager || !Readable(manager,kCurrentMode+sizeof(std::int32_t)))return false;
        const auto current=At<std::int32_t>(manager,kCurrentMode);
        const auto count=At<std::uint64_t>(manager,kModeCount);
        if(current<0 || static_cast<std::uint64_t>(current)>=count || count>UINTPTR_MAX/sizeof(void*))return false;
        const auto* table=At<const unsigned char*>(manager,kModeTable);
        const auto* entry=AddSigned(table,static_cast<std::int64_t>(current)*static_cast<std::int64_t>(sizeof(void*)));
        if(!entry || !Readable(entry,sizeof(void*)))return false;
        const auto* mode=At<const unsigned char*>(entry,0);
        if(!mode || !Readable(mode,kModeRaw+sizeof(void*)))return false;
        const auto* raw=At<const unsigned char*>(mode,kModeRaw);
        if(!raw || !Readable(raw,kRawRelative+sizeof(std::int32_t)))return false;
        const auto relative=At<std::int32_t>(raw,kRawRelative);
        const auto* flag=AddSigned(raw,static_cast<std::int64_t>(relative)+static_cast<std::int64_t>(kRawOnline));
        if(!flag || !Readable(flag,sizeof(std::int32_t)))return false;
        const bool online=At<std::int32_t>(flag,0)!=0;
        // Preserve upstream netprobe's read-consistency guard: a room may disappear while this
        // side-effect-free graph is being traversed. Never use a value assembled from two lifetimes.
        if(image!=base || At<const void*>(base,kGameStatus)!=manager ||
           At<std::int32_t>(manager,kCurrentMode)!=current || At<std::uint64_t>(manager,kModeCount)!=count ||
           At<const void*>(manager,kModeTable)!=table || At<const void*>(entry,0)!=mode ||
           At<const void*>(mode,kModeRaw)!=raw || At<std::int32_t>(raw,kRawRelative)!=relative)return false;
        return online;
    } __except(EXCEPTION_EXECUTE_HANDLER){return false;}
}

// EDF41NET uses this only for non-vehicle boss/part GameObjects. For a registered NetworkObject bit0=remote, bit1=local;
// an unregistered object is simulated independently on every peer, exactly as online::RunsHere specifies.
bool OnlineRunsHere(const void* object) noexcept {
    if(!InSession())return true;
    constexpr std::size_t kNetWord=0x128;
    if(!object || !Readable(static_cast<const unsigned char*>(object)+kNetWord,2))return false;
    const auto net=At<std::uint16_t>(object,kNetWord);
    return (net&3u)==0 || (net&1u)==0;
}

bool InstallEdf41MissionCommands() noexcept;

// Use the selected row for both offline and online. +14FD0 is stale offline.
// The loader rebases field 1 to its physical PackView, including the assigned slot.
namespace {
const wchar_t* SelectedMissionPath(int& pack,std::size_t& len,
                                   const unsigned char*& outMgr,unsigned& outMode,unsigned& outRow,const unsigned char*& outDoc) noexcept {
    const auto* mgr=At<const unsigned char*>(image,kGameStatus);
    if(!mgr)return nullptr;
    const auto mode=At<unsigned>(mgr,kCurrentMode);
    if(mode>=At<std::uint64_t>(mgr,kModeCount) || mode>=1024)return nullptr;
    const auto* modes=At<const unsigned char*>(mgr,kModeTable);
    if(!modes)return nullptr;
    const auto* entry=At<const unsigned char*>(modes,mode*8);
    if(!entry)return nullptr;
    const auto* raw=At<const unsigned char*>(entry,kModeRaw);
    if(!raw)return nullptr;
    pack=At<int>(raw,At<int>(raw,8)+0x74);
    const auto row=At<unsigned>(mgr,0x48);
    const auto* doc=At<const unsigned char*>(mgr,0x220);
    if(!doc || row>=10000)return nullptr;
    const auto* data=At<const unsigned char*>(doc,0x50);
    const auto* path=scope41::Path(data,At<unsigned>(mgr,0x228),row);
    if(!path)return nullptr;
    len=wcsnlen(path,160);
    if(len>=160)return nullptr;
    outMgr=mgr; outMode=mode; outRow=row; outDoc=doc;
    return path;
}
}
inline uint64_t leaf41::selected() noexcept {
    __try {
        int pack=-1; std::size_t len=0;
        const unsigned char* mgr=nullptr; unsigned mode=0,row=0; const unsigned char* doc=nullptr;
        const auto* path=SelectedMissionPath(pack,len,mgr,mode,row,doc);
        if(!path)return 0;
        const auto key=missionKey({path,len},pack);
        return key &&
            At<const void*>(image,kGameStatus)==mgr && At<unsigned>(mgr,kCurrentMode)==mode &&
            At<unsigned>(mgr,0x48)==row && At<const void*>(mgr,0x220)==doc ? key : 0;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return 0; }
}
bool IsEdf41Mission() noexcept { return leaf41::selected()!=0; }
bool IsEdf41ObjectScope() noexcept {
    __try {
        int pack=-1; std::size_t len=0;
        const unsigned char* mgr=nullptr; unsigned mode=0,row=0; const unsigned char* doc=nullptr;
        const auto* path=SelectedMissionPath(pack,len,mgr,mode,row,doc);
        if(!path)return false;
        const bool ok=scope41::MatchObjectScope({path,len},pack);
        return ok &&
            At<const void*>(image,kGameStatus)==mgr && At<unsigned>(mgr,kCurrentMode)==mode &&
            At<unsigned>(mgr,0x48)==row && At<const void*>(mgr,0x220)==doc;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}

// Only queried when a marked actor enters the AI table. The loader can move
// the DLC between slots. Match the validated PackView and selected row.
hector41::Actor hector41::current(const Profile* l,const Profile* r) noexcept {
    __try {
        const auto key=leaf41::selected();
        if(!key || !l || !r)return {};
        const auto* mgr=At<const unsigned char*>(image,kGameStatus);
        const auto row=At<unsigned>(mgr,0x48), difficulty=At<unsigned>(mgr,0x4C);
        const auto mode=At<unsigned>(mgr,kCurrentMode);
        if(mode>=At<std::uint64_t>(mgr,kModeCount) || mode>=1024 || difficulty>=5)return {};
        const auto* entry=At<const unsigned char*>(At<const unsigned char*>(mgr,kModeTable),mode*8);
        const auto* raw=At<const unsigned char*>(entry,kModeRaw);
        if(!raw)return {};
        const auto room=At<int>(raw,At<int>(raw,8)+kRawOnline);
        if(room!=0 && room!=1)return {};
        unsigned players=0;
        if(room) {
            wchar_t value[2]{};
            if(GetEnvironmentVariableW(L"EDF41_HECTOR_ROOM_TEST",value,2)!=1 || value[0]!=L'1' || !InSession())return {};
            // EDF6 D7760 / E18DE read the count (one-based); 78D765 and 790BA6 write it.
            players=At<unsigned>(mgr,0x14FF8);
        }
        const auto* doc=At<const unsigned char*>(mgr,0x220);
        const auto* path=scope41::Path(At<const unsigned char*>(doc,0x50),At<unsigned>(mgr,0x228),row);
        if(!path)return {};
        const auto len=wcsnlen(path,160);
        const std::wstring_view full(path,len);
        if(len>=160 || leaf41::missionKey(full,At<int>(raw,At<int>(raw,8)+0x74))!=key)return {};
        constexpr std::wstring_view tag=L"_edf41-standalone_";
        const auto start=full.find(tag),end=full.rfind(L'/');
        if(start==full.npos || end==full.npos)return {};
        const auto pack=full.substr(start+tag.size());
        const auto name=pack.substr(0,pack.find(L'/')),id=full.substr(end+1);
        const auto result=room?resolveRoom(name,id,difficulty,l,r,players):resolve(name,id,difficulty,l,r);
        if(room && (At<unsigned>(mgr,0x14FF8)!=players || !InSession()))return {};
        if(key!=leaf41::selected() || At<unsigned>(mgr,0x4C)!=difficulty)return {};
        return result;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return {}; }
}

namespace {
// Only change collision response for separate CarBase owners. A body
// array may relocate between level loading and the player's vehicle spawn.
using CarBaseInitFn=void(__fastcall*)(void* vehicle);
using ModifierFn=void(__fastcall*)(void* self,void* a2,void* a3,void* bodyA_ptr,void* bodyB_ptr,void* cache);
ModifierFn origModifier=nullptr;
using FilterPairsFn=int(__fastcall*)(void*,const unsigned char*,std::uint32_t*,int);
FilterPairsFn origFilterPairs=nullptr;
struct CarBody {
    const void* world;
    const void* owner;
    std::uint32_t id;
    const void* array;
    unsigned removed;
    ULONGLONG until;
};
CarBody carBaseBodies[256]{};
SRWLOCK carsLock=SRWLOCK_INIT;
std::atomic<unsigned> pairLogs{0};
std::atomic<int> carBaseBodyCount{0};
std::atomic<bool> edf41CollisionActive{false};
std::atomic<int> propDiagCount{0};
std::atomic<int> treeDiagCount{0};
std::atomic<unsigned> scopeLogs{0};

// EDF+149480 first probes the MDB and can choose a model with built-in
// foliage. For legacy trunk-only models the TRB instead supplies an atlas.
// Skip just that probe. EDF+178850 then loads the real MDB and DDS itself.
using TreeBuildFn=void*(__fastcall*)(void*,const void*,void*,void*,int,unsigned char);
using TreeProbeFn=void*(__fastcall*)(void*,void*,const wchar_t*,const wchar_t*,unsigned char);
thread_local const wchar_t* probeTrunk=nullptr;
void* __fastcall TreeProbeHook(void* manager,void* out,const wchar_t* name,const wchar_t* kind,unsigned char flags) {
    const auto* trunk=probeTrunk;
    if(trunk && name) {
        const auto n=wcsnlen(trunk,64);
        if(n<64 && !_wcsnicmp(name,trunk,n) && !_wcsicmp(name+n,L".mdb"))
            name=nullptr; // 18DD75 returns a correctly initialized empty shared pointer
    }
    return reinterpret_cast<TreeProbeFn>(image+0x18dd30)(manager,out,name,kind,flags);
}
void* __fastcall TreeBuildHook(void* out,const void* desc,void* link,void* state,int index,unsigned char instanced) {
    const bool active=desc && IsEdf41Mission();
    const auto* model=active?At<const wchar_t*>(desc,0):nullptr;
    const auto* atlas=active?At<const wchar_t*>(desc,0x28):nullptr;
    const bool use=tree41::UsesAtlas(model,atlas);
    struct Restore { const wchar_t* last; ~Restore(){probeTrunk=last;} } restore{probeTrunk};
    probeTrunk=use?model:nullptr;
    auto* result=reinterpret_cast<TreeBuildFn>(image+0x149480)(out,desc,link,state,index,instanced);
    if(active && result) {
        const auto* obj=At<const unsigned char*>(result,0);
        if(obj && use && (At<const void*>(obj,0)==image+0x178fff8 || At<const void*>(obj,0)==image+0x1790050)) {
            const auto key=leaf41::selected();
            if(key && leaf41::armed.exchange(key)!=key)
                Log("LEAF41 tree=%.64ls atlas=%.64ls mission=%llx",model,atlas,key);
        }
        static std::atomic<int> other{0};
        if(obj && (use?treeDiagCount:other).fetch_add(1)<16) {
            const auto vtable=At<std::uintptr_t>(obj,0)-reinterpret_cast<std::uintptr_t>(image);
            const bool procedural=vtable==0x178fff8 || vtable==0x1790050;
            Log("DIAG_TREE model=%.64ls atlas=%.64ls requested=%d procedural=%d vt=%zx texture=%d geometry=%d",
                model?model:L"-",atlas?atlas:L"-",int(use),int(procedural),vtable,
                procedural?At<int>(obj,0xc4):-1,At<int>(obj,0x54));
        }
    }
    return result;
}
bool InstallLegacyTreeFix() noexcept {
    bool probe=false,first=false,second=false;
    const bool p=RedirectCall(image+0x149549,image+0x18dd30,reinterpret_cast<void*>(&TreeProbeHook),probe);
    const bool a=p && RedirectCall(image+0x145d22,image+0x149480,reinterpret_cast<void*>(&TreeBuildHook),first);
    const bool b=p && RedirectCall(image+0x14a391,image+0x149480,reinterpret_cast<void*>(&TreeBuildHook),second);
    Log("DIAG_TREE probe=%d paths=%d/%d",int(p),int(a),int(b));
    return p && a && b;
}

// Observe the original decision once, without replaying engine callbacks.
unsigned char __fastcall PropDecision(void* object,void* contact) noexcept {
    const auto result=reinterpret_cast<unsigned char(__fastcall*)(void*,void*)>(image+0x126E50)(object,contact);
    if(propDiagCount.load()<40 && IsEdf41Mission() && propDiagCount.fetch_add(1)<40)
        Log("DIAG_PROP object=%p contact=%p will=%u",object,contact,unsigned(result));
    return result;
}

void LogScope() noexcept {
    if(scopeLogs.fetch_add(1)>=16)return;
    __try {
        const auto* mgr=At<const unsigned char*>(image,kGameStatus);
        const auto* talk=At<const unsigned char*>(image,0x20B29C8);
        const auto* doc=mgr?At<const unsigned char*>(mgr,0x220):nullptr;
        if(!doc)return;
        const auto row=At<unsigned>(mgr,0x48);
        const auto* path=scope41::Path(At<const unsigned char*>(doc,0x50),At<unsigned>(mgr,0x228),row);
        Log("DIAG_SCOPE accepted=1 mode=%d row=%u path=%.150ls talkMask=%x radio=%.4f",
            At<int>(mgr,kCurrentMode),row,path?path:L"(none)",
            talk?At<unsigned>(talk,0x60):0,talk?At<float>(talk,0x64):-1.0f);
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
}

bool VehiclePair(const unsigned char* a,const unsigned char* b) noexcept {
    const auto idA=At<unsigned>(a,0x50),idB=At<unsigned>(b,0x50);
    const auto base=reinterpret_cast<std::uintptr_t>(a)-(idA&0xffffffu)*0xb0ull;
    if(base!=reinterpret_cast<std::uintptr_t>(b)-(idB&0xffffffu)*0xb0ull)return false;
    const void *ownerA=nullptr,*ownerB=nullptr;
    AcquireSRWLockShared(&carsLock);
    const auto count=static_cast<unsigned>(carBaseBodyCount.load());
    for(unsigned i=0;i<256 && i<count;++i) {
        const auto& item=carBaseBodies[i];
        if(item.array!=reinterpret_cast<const void*>(base))continue;
        if(item.id==idA)ownerA=item.owner;
        if(item.id==idB)ownerB=item.owner;
    }
    ReleaseSRWLockShared(&carsLock);
    return ownerA && ownerB && ownerA!=ownerB;
}

// Use only live body IDs from the current Havok filter batch. No saved
// body pointer is dereferenced. Restore our own bits for subsequent pairs.
int __fastcall CarBaseFilterPairsHook(void* self,const unsigned char* world,unsigned* pairs,int count) noexcept {
    const int kept=origFilterPairs(self,world,pairs,count);
    if(!world || !pairs || kept<=0 || kept>count || !edf41CollisionActive.load() || !IsEdf41Mission())return kept;
    auto* array=At<unsigned char*>(world,0x38);
    if(!array)return kept;
    const auto now=GetTickCount64();
    AcquireSRWLockExclusive(&carsLock);
    const auto n=static_cast<unsigned>(carBaseBodyCount.load());
    for(int i=0;i<kept;++i) {
        CarBody *a=nullptr,*b=nullptr;
        for(unsigned j=0;j<n && j<256;++j) {
            auto& car=carBaseBodies[j];
            if(!car.owner || (car.world!=world && car.array!=array))continue;
            if(car.id==pairs[2*i])a=&car;
            if(car.id==pairs[2*i+1])b=&car;
        }
        const bool solid=a && b && a->owner!=b->owner;
        if(!a && !b)continue;
        static std::atomic<unsigned> samples{0};
        if(samples.fetch_add(1)<8)Log("DIAG_FILTER batch=%d ids=%x/%x registered=%d/%d",kept,pairs[2*i],pairs[2*i+1],int(a!=nullptr),int(b!=nullptr));
        for(auto* car:{a,b}) {
            if(!car)continue;
            car->array=array;
            auto* body=array+std::size_t(car->id&0xffffffu)*0xb0u;
            if(At<unsigned>(body,0x50)!=car->id)continue;
            auto* flags=reinterpret_cast<volatile LONG*>(body+0x54);
            if(solid) {
                car->removed|=unsigned(InterlockedAnd(flags,~0xc0L))&0xc0u;
                car->until=now+50;
            } else if(car->removed && now>=car->until) {
                InterlockedOr(flags,LONG(car->removed));
                car->removed=0;
            }
        }
        static std::atomic<unsigned> logs{0};
        if(solid && logs.fetch_add(1)<12)Log("DIAG_FILTER vehicles=%x/%x removed=%x/%x",a->id,b->id,a->removed,b->removed);
    }
    ReleaseSRWLockExclusive(&carsLock);
    return kept;
}

void __fastcall CarBaseInitHook(void* vehicle) noexcept {
    reinterpret_cast<CarBaseInitFn>(image+0x664490)(vehicle);
    const bool accepted=IsEdf41Mission();
    if(!accepted) {
        edf41CollisionActive.store(false,std::memory_order_release);
        AcquireSRWLockExclusive(&carsLock);
        for(auto& item:carBaseBodies)item={};
        carBaseBodyCount.store(0);
        ReleaseSRWLockExclusive(&carsLock);
        return;
    }
    LogScope();
    edf41CollisionActive.store(true,std::memory_order_release);

    __try {
        const auto* ragdoll=reinterpret_cast<const unsigned char*>(vehicle)+0x1320;
        const auto* bodies=At<const unsigned char*>(ragdoll,0x78);
        const auto count=At<std::size_t>(ragdoll,0x88);
        if(!bodies || count==0 || count>4096) return;
        for(std::size_t i=0;i<count;++i) {
            const auto* pb=At<const unsigned char*>(bodies+i*0xc0,0x50);
            if(!pb) continue;
            const auto bodyId=At<std::uint32_t>(pb,0xf0);
            const auto* ww=At<const unsigned char*>(pb,0x100);
            const auto* world=ww?At<const unsigned char*>(ww,0x58):nullptr;
            if(!world)continue;
            const auto* wb=At<const unsigned char*>(world,0x38);
            if(!wb || bodyId==0xffffffffu)continue;
            const auto flags=At<unsigned>(wb+std::size_t(bodyId&0xffffffu)*0xb0u,0x54);
            if(!(flags&8u))continue;
            AcquireSRWLockExclusive(&carsLock);
            for(auto& item:carBaseBodies)if(item.world==world) {
                item.array=wb;
                if(item.id==bodyId)item={};
            }
            const unsigned idx=unsigned(carBaseBodyCount.fetch_add(1));
            carBaseBodies[idx&255u]={world,vehicle,bodyId,wb,0,0};
            ReleaseSRWLockExclusive(&carsLock);
            if(idx<24)Log("DIAG_CAR owner=%p world=%p id=%x flags=%x",vehicle,world,bodyId,flags);
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
}

void __fastcall CarBaseModifierHook(void* self,void* a2,void* a3,void* bodyA_ptr,void* bodyB_ptr,void* cache) noexcept {
    origModifier(self,a2,a3,bodyA_ptr,bodyB_ptr,cache);
    if(edf41CollisionActive.load(std::memory_order_acquire) && carBaseBodyCount.load(std::memory_order_acquire)>0 &&
       bodyA_ptr && bodyB_ptr && cache) {
        const auto* bA=At<const unsigned char*>(bodyA_ptr,0);
        const auto* bB=At<const unsigned char*>(bodyB_ptr,0);
        if(bA && bB) {
            if(!VehiclePair(bA,bB))return;
            if(!IsEdf41Mission()) {
                edf41CollisionActive.store(false,std::memory_order_release);
                return;
            }
            {
                if(pairLogs.fetch_add(1)<8)Log("DIAG_PAIR flags=%x/%x pair-response",At<unsigned>(bA,0x54),At<unsigned>(bB,0x54));
                auto* c=static_cast<unsigned char*>(cache);
                const float one[4]={1.0f,1.0f,1.0f,1.0f};
                std::memcpy(c+0xc0,one,sizeof(one));
                std::memcpy(c+0xd0,one,sizeof(one));
            }
        }
    }
}

bool InstallVehicleCollisionFix() noexcept {
    constexpr unsigned char kExpected[]={0x48,0x8B,0xCE,0xE8,0x16,0x7A,0x00,0x00};
    if(!Matches(0x65ca72,kExpected,sizeof(kExpected))) return false;
    bool changed=false;
    const bool ok=RedirectCall(image+0x65ca75,image+0x664490,reinterpret_cast<void*>(&CarBaseInitHook),changed);
    origFilterPairs=reinterpret_cast<FilterPairsFn>(image+0xd93250);
    auto** filter=reinterpret_cast<void**>(image+0x18BBFC0+0x18);
    const bool fok=edf::PatchVtableSlot(filter,image+0xd93250,reinterpret_cast<void*>(&CarBaseFilterPairsHook));
    auto** mslot=reinterpret_cast<void**>(image+0x17E8C18+0x18);
    void* mexpected=reinterpret_cast<void*>(image+0x5f0860);
    origModifier=reinterpret_cast<ModifierFn>(mexpected);
    const bool mok=edf::PatchVtableSlot(mslot,mexpected,reinterpret_cast<void*>(&CarBaseModifierHook));
    // Diagnostic hooks (EDF4.1 missions only)
    bool pchanged=false;
    const bool prop=RedirectCall(image+0x6F1350,image+0x126E50,reinterpret_cast<void*>(&PropDecision),pchanged);
    Log("DIAG_PROP installed=%d",int(prop));
    return ok && mok && fok;
}
}  // namespace

// RemoveLaserBullet02SkipCheck (author: KittopiaCreator, included with permission):
// removes the LaserBullet02 explosion_skip check at RVA 0x25412f so Genocide Cannon explosions trigger.
// It changes the game's code for every mission, EDF6's own too: the check is not tied to a mission.
bool InstallLaserBullet02SkipFix() noexcept {
    constexpr std::size_t kSite=0x25412f;
    static constexpr unsigned char kExpected[12]={0x85,0xFF,0x75,0x1A,0x33,0xC0,0x89,0x83,0x00,0x0F,0x00,0x00};
    static constexpr unsigned char kPatched[3]={0x90,0x90,0xEB};
    unsigned char* dst=image+kSite;
    if(!image || !Readable(dst,sizeof(kExpected)))return false;
    if(std::memcmp(dst,kPatched,sizeof(kPatched))==0 && std::memcmp(dst+3,kExpected+3,sizeof(kExpected)-3)==0)return true;
    if(std::memcmp(dst,kExpected,sizeof(kExpected))!=0) {
        Log("LaserBullet02Skip: fingerprint mismatch at 0x%zX; not patched",kSite);
        return false;
    }
    DWORD old=0;
    if(!VirtualProtect(dst,sizeof(kPatched),PAGE_EXECUTE_READWRITE,&old))return false;
    std::memcpy(dst,kPatched,sizeof(kPatched));
    VirtualProtect(dst,sizeof(kPatched),old,&old);
    FlushInstructionCache(GetCurrentProcess(),dst,sizeof(kPatched));
    Log("LaserBullet02Skip: patched 0x%zX (85 ff 75 -> 90 90 eb, credit: KittopiaCreator)",kSite);
    return true;
}

bool CompatibilityInstall() noexcept {
    if(!KnownImage()){Log("REFUSED: unsupported EDF.dll PE identity");return false;}
    bool ok=true;
    auto required=[&](const char* name,bool result){Log("install %-18s %s",name,result?"PASS":"FAIL");ok=result&&ok;};
    required("MissionCmd3025",InstallEdf41MissionCommands());
    required("Edf41Ai",InstallEdf41Ai());
    required("Fortress",InstallEdf41Fortress());
    required("Dragon",InstallEdf41Dragon());
    required("Insects",InstallEdf41Insects());
    required("SmallDragon",InstallEdf41SmallDragon());
    required("Before",InstallEdf41Before());
    required("Squad",InstallEdf41Squad());
    required("Sound",InstallEdf41Sound());
    required("Mother301",InstallEdf41Mother());
    required("UfoRobo",InstallEdf41Robo());
    required("Deiroi",InstallEdf41Deiroi());
    required("Mother401",InstallEdf41Mother401());
    required("VehicleCollision",InstallVehicleCollisionFix());
    required("LegacyTrees",InstallLegacyTreeFix());
    // Optional: another mod may have changed the same bytes; the missions work without it.
    Log("install %-18s %s","LaserBullet02Skip",InstallLaserBullet02SkipFix()?"PASS":"FAIL (optional, skipped)");
    const bool leaf=leaf41::install();
    Log("LEAF41 install=%d%s",int(leaf),leaf?"":" FAIL");
    // Deliberately absent: Edf41Natives (MISSION.AC now uses EDF6 natives), Edf41MechBoost, Edf41Bike,
    // player Enemy Control, controlled PVP, RTS/support/player-vehicle systems.
    return ok;
}
} // namespace crew

extern "C" __declspec(dllexport) bool EDFMLAPI EML6_Load(PluginInfo* info) {
    if(!info)return false;
    info->infoVersion=PluginInfo::MaxInfoVer;
    info->name="EDF4.1 MissionBundle Compatibility";
    info->version=PLUG_VER(0,7,23,0);
    crew::image=reinterpret_cast<unsigned char*>(GetModuleHandleW(L"EDF.dll"));
    return crew::CompatibilityInstall();
}

