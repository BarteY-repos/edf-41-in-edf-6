// Pure C++ unit test for mission_scope41 Authoring Suite decoupling.
// Verifies strict Standalone scope is unchanged while Authoring Suite /
// MissionBundle / runtime_test_kit paths gain object scope without matching
// vanilla EDF6 or malformed paths.
#include "mission_scope41.h"
#include <cassert>
#include <cstdio>

int main() {
    using namespace crew::scope41;

    // Standalone EDF4.1 paths: Match AND MatchObjectScope true.
    const wchar_t* standalone[] = {
        L"./Mods/.edf6ml/shadow/PackViews/MP49_edf41-standalone_campaign/MISSION/MissionPack49/M190",
        L"./Mods/.edf6ml/shadow/PackViews/MP50_edf41-standalone_dlc1/MISSION/MissionPack50/M710",
        L"./Mods/.edf6ml/shadow/PackViews/MP51_edf41-standalone_dlc2/MISSION/MissionPack51/DM001",
    };
    const int standalonePacks[] = {49, 50, 51};
    for (int i = 0; i < 3; ++i) {
        assert(Match(standalone[i], standalonePacks[i]));
        assert(MatchObjectScope(standalone[i], standalonePacks[i]));
        assert(!Match(standalone[i], standalonePacks[i] + 1));
    }

    // Authoring Suite MissionBundle PackViews paths: Match false, MatchAuthoring/MatchObjectScope true.
    assert(!Match(L"./Mods/.edf6ml/shadow/PackViews/MP12_my-custom-bundle/MISSION/MissionPack12/M001", 12));
    assert(MatchAuthoring(L"./Mods/.edf6ml/shadow/PackViews/MP12_my-custom-bundle/MISSION/MissionPack12/M001", 12));
    assert(MatchObjectScope(L"./Mods/.edf6ml/shadow/PackViews/MP12_my-custom-bundle/MISSION/MissionPack12/M001", 12));
    assert(MatchAuthoring(L"./Mods/.edf6ml/shadow/PackViews/MP06_dlc4missionpack_mp04/MISSION/MissionPack06/M001", 6));

    // Authoring Suite runtime_test_kit direct path: Match false, MatchAuthoring/MatchObjectScope true.
    assert(!Match(L"./Mods/MISSION/MissionPack09/DM001", 9));
    assert(MatchAuthoring(L"./Mods/MISSION/MissionPack09/DM001", 9));
    assert(MatchObjectScope(L"./Mods/MISSION/MissionPack09/DM001", 9));
    assert(MatchAuthoring(L"./Mods/MISSION/MissionPack09/custom_stage-01", 9));

    // Vanilla EDF6 and malformed/hostile paths: ALL rejected.
    const struct { const wchar_t* path; int pack; } rejected[] = {
        {L"", 9},
        {L"./MISSION/M001", 1},
        {L"./MISSION/MissionPack01/M001", 1},
        {L"/cri_bind/MISSION/MissionPack01/M001", 1},
        {L"./Mods/MISSION/MissionPack09/DM001", 10},        // pack mismatch
        {L"./Mods/MISSION/MissionPack09/", 9},              // empty mission id
        {L"./Mods/MISSION/MissionPack09/../M001", 9},       // traversal
        {L"./Mods/MISSION/MissionPack09/M001/extra", 9},    // extra slash
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_/MISSION/MissionPack12/M001", 12},             // empty slug
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_a/b/MISSION/MissionPack12/M001", 12},          // slash in slug
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_../MISSION/MissionPack12/M001", 12},           // traversal slug
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_foo/MISSION/MissionPack13/M001", 12},          // slot mismatch
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_foo/MISSION/MissionPack12/M001", 13},          // pack mismatch
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_foo/MISSION/MissionPack12/M001/sub", 12},      // extra segment
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_foo/MISSION/MissionPack12/M001", -1},          // negative pack
        {L"./Mods/.edf6ml/shadow/PackViews/MP12_foo/MISSION/MissionPack12/M001", 100},         // pack > 99
    };
    for (const auto& c : rejected) {
        assert(!Match(c.path, c.pack));
        assert(!MatchAuthoring(c.path, c.pack));
        assert(!MatchObjectScope(c.path, c.pack));
    }

    std::puts("PASS test_authoring_scope");
    return 0;
}
