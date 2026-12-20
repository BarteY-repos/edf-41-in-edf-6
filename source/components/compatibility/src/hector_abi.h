// MSVC x64 type identities for the two engine interfaces. The compiler emits
// both complete object locators, including image-relative class descriptors.
// This layout object is only used to obtain RTTI, never passed to EDF.
namespace xgs::snapshot {class IRecordable {public:virtual void sceneIdentity(){};};}
namespace xgs::game {class SceneObject : public snapshot::IRecordable {unsigned char data[0x118];};}
namespace net {class NetworkObject {public:virtual void networkIdentity(){};};}
class GameObjectBase : public xgs::game::SceneObject,public net::NetworkObject {};
class BasicAnimationCharacter : public GameObjectBase {};
class WalkingEnemyBase : public BasicAnimationCharacter {
    unsigned char storage[0x16f0-sizeof(GameObjectBase)];
};
class EDF41_Hector final : public WalkingEnemyBase {};
static_assert(sizeof(xgs::game::SceneObject)==0x120 && sizeof(EDF41_Hector)==0x16f0);

namespace crew::hectorNative {
using Ptr=const void*;
struct SceneABI {Ptr locator;Ptr slot[72];};
struct NetABI {Ptr locator;Ptr slot[22];};
static SceneABI primary{};
static NetABI network{};
static bool armed=false;
static bool isNative(const void* obj) noexcept {
    return armed && obj && *static_cast<Ptr const*>(obj)==primary.slot;
}
bool arm() noexcept;
bool construct(void* info) noexcept;
}
