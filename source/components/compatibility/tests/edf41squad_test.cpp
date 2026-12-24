// The combat spread of friendly soldiers (src/edf41squad.h) on plain memory. No game needed.
#include "../src/edf41squad.h"

#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace crew::edf41squad;
namespace {
int checks=0;
void Check(bool ok,const char* what) {
    ++checks;
    if(!ok) { std::fprintf(stderr,"FAIL: %s\n",what); std::exit(1); }
}
struct Obj {
    std::vector<unsigned char> m=std::vector<unsigned char>(0x2200);
    explicit Obj(bool player) { m[kAiFlags]=player?0:kAiListed; m[edf::kHumanPlayer]=player; edf::Put(m.data(),kCombatSpread,kNative); }
    unsigned char* p() { return m.data(); }
    void Follow(Obj* o) { edf::Put<const void*>(p(),kLeader,o?o->p():nullptr); }
    float Factor() { return edf::At<float>(p(),kCombatSpread); }
};
}  // namespace

int main() {
    Obj player(true),lead(false),member(false),other(false);
    Check(!Apply(member.p()) && member.Factor()==2.0f,"alone: native");
    member.Follow(&lead);
    Check(!Apply(member.p()) && member.Factor()==2.0f,"led by an NPC: native");
    lead.Follow(&player);
    Check(Apply(lead.p()) && lead.Factor()==1.0f,"squad leader recruited by a player: x1");
    Check(Apply(member.p()) && member.Factor()==1.0f,"member of that squad: x1");
    Check(!Apply(member.p()),"second frame: no change");
    member.Follow(nullptr);
    Check(Apply(member.p()) && member.Factor()==2.0f,"released (leader dead): native again");
    // a root the AI does not run but that is no player (a vehicle, an object), and a player's flag on an AI object
    other.p()[kAiFlags]=0; member.Follow(&other);
    Check(!Apply(member.p()),"root without the player flag: native");
    other.p()[kAiFlags]=kAiListed; other.p()[edf::kHumanPlayer]=1;
    Check(!Apply(member.p()),"root run by the AI: native");
    Check(!LedByPlayer(player.p()),"a player is not led by itself");
    // a loop ends
    lead.Follow(&member); member.Follow(&lead);
    Check(!LedByPlayer(member.p()),"looped chain: left alone");
    // a value from somewhere else is not ours to change
    lead.Follow(&player); member.Follow(&lead); edf::Put(member.p(),kCombatSpread,3.0f);
    Check(!Apply(member.p()) && member.Factor()==3.0f,"unknown value kept");
    std::printf("edf41squad: %d checks passed\n",checks);
}
