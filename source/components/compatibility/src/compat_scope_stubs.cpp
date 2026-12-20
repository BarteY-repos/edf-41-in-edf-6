// MissionBundle-only fail-safe stubs for optional All Forces player Enemy Control / controlled-PVP surfaces.
// These systems are intentionally NOT installed by EDF41Compatibility.dll. The retained EDF4.1 boss source still
// contains dormant adapters used by the full All Forces plugin; these definitions make that dormant source link
// without importing the unrelated control/PVP runtime.
#include "enemy_control.h"
#include "enemy_control_native.h"
#include "enemy_control_weapon_aim.h"
#include "pvp_controlled.h"
#include "pvp_controlled_spawn.h"

namespace crew {
bool EnemyControlTargetActive(const void*) noexcept { return false; }
bool EnemyControlWeaponAim(const void*,float*) noexcept { return false; }
bool EnemyControlAimMatrix(const void*,float*) noexcept { return false; }

namespace enemy_control {
bool ValidInput(const Input&) noexcept { return false; }
std::uint32_t AbilityId(const char*,const wchar_t*,unsigned) noexcept { return 0; }
}

namespace enemy_native {
bool RegisterControlledAiExtension(std::uint32_t,std::uint32_t,OwnsAiFn,InputFn,SkillSeedFn) noexcept { return false; }
}

namespace controlled_pvp {
bool Probe(const ObjRef&,const Hooks&) noexcept { return false; }
bool Acquire(const ObjRef&,const char*,const Hooks&,Lease* out) noexcept { if(out)*out={}; return false; }
bool Frame(const Lease&) noexcept { return false; }
bool Restore(Lease* lease) noexcept { if(lease)*lease={}; return true; }
bool ReadStatus(const Lease&,Status* out) noexcept { if(out)*out={}; return false; }
bool ReadBaseline(const ObjRef&,const ObjRef&,int*,int*) noexcept { return false; }
bool ReadAppliedTeam(const ObjRef&,int*) noexcept { return false; }
bool ReadBaselineForMember(const ObjRef&,int*,int*) noexcept { return false; }
bool ReadEmitterBaseline(const Emitter&,int*) noexcept { return false; }
bool CanPrepareSpawns(const ObjRef&,const SpawnProof&,unsigned) noexcept { return false; }
bool PrepareSpawns(const ObjRef&,const SpawnProof&,unsigned,std::uint64_t* token) noexcept { if(token)*token=0; return false; }
bool CanPrepareAcceptedSpawns(const ObjRef&,const SpawnProof&,unsigned) noexcept { return false; }
bool PrepareAcceptedSpawns(const ObjRef&,const SpawnProof&,unsigned,std::uint64_t* token) noexcept { if(token)*token=0; return false; }
bool AdoptSpawn(std::uint64_t,const ObjRef&,const ObjRef&) noexcept { return false; }
void FinishSpawns(std::uint64_t) noexcept {}
bool FaultForMember(const ObjRef&,Result) noexcept { return false; }
bool OwnsMember(const ObjRef&) noexcept { return false; }
bool HasLeases() noexcept { return false; }
bool HasTemporaryTeam(const ObjRef&) noexcept { return false; }
bool ReadControlRoot(const ObjRef&,ObjRef*) noexcept { return false; }
}

bool RegisterControlledPvpSpawnResolver(ControlledPvpSpawnResolver) noexcept { return false; }
} // namespace crew
