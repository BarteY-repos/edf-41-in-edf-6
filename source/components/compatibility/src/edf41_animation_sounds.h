#pragma once
// The sound events of a 4.1 object's animations, from its SGO key edf41_sound_events (objects/pylib/edf41_sound.py):
// [[state, clip, [[time, 1 = stop, preset, channel, bone, follows the bone], ...]], ...].
#include "edf41_sound_channels.h"
#include "edf41classes.h"

#include <string>
#include <utility>
#include <vector>

namespace crew { namespace edf41sound {
struct SoundKey { float time=0.0f; int kind=0,channel=-1; std::wstring name,node; bool trace=false; };
struct SoundClip { int state=-1,clip=0; std::vector<SoundKey> events; };

// `stateIndex`: the CAS state of a name. False, and no clips: the table is missing or malformed.
template<class StateOf> bool ReadSoundEvents(const edf41c::SgoNode* table,StateOf stateIndex,std::vector<SoundClip>& clips) {
    using namespace edf41c;
    clips.clear();
    const auto bad=[&] { clips.clear(); return false; };
    const int count=Count(table);
    if(count<0 || count>128)return bad();
    for(int i=0;i<count;++i) {
        const SgoNode* row=Child(table,i);
        wchar_t state[128];
        std::int32_t clip=0;
        if(!Text(Child(row,0),state,128) || !Int(Child(row,1),&clip))return bad();
        SoundClip entry;
        entry.state=stateIndex(state);
        entry.clip=clip;
        const SgoNode* events=Child(row,2);
        const int keys=Count(events);
        if(keys<0 || keys>128)return bad();
        for(int k=0;k<keys;++k) {
            const SgoNode* key=Child(events,k);
            SoundKey event;
            std::int32_t kind=0,channel=-1,trace=0;
            wchar_t name[128],node[128];
            if(!Float(Child(key,0),&event.time) || !Int(Child(key,1),&kind) || !Text(Child(key,2),name,128)
               || !Int(Child(key,3),&channel) || !Text(Child(key,4),node,128) || !Int(Child(key,5),&trace))return bad();
            event.kind=kind;
            event.channel=channel;
            event.name=name;
            event.node=node;
            event.trace=trace!=0;
            entry.events.push_back(std::move(event));
        }
        clips.push_back(std::move(entry));
    }
    return true;
}
}} // namespace crew::edf41sound
