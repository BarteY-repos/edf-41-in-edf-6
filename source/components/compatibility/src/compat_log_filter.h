// Which log lines are written without the debug log: start-up results and anything that says a part is off or failed.
#pragma once
#include <cstring>
namespace crew {
inline bool EssentialLogLine(const char* line) noexcept {
    if(!line)return false;
    static constexpr const char* kStarts[]={"REFUSED:","install ","LaserBullet02Skip:"};
    for(const char* text:kStarts)if(std::strncmp(line,text,std::strlen(text))==0)return true;
    // Whole phrases: a bare "off" or "failed" is also in lines about aiming ("degrees off") and panel counts ("0 failed").
    static constexpr const char* kPhrases[]={
        " FAIL","ERROR","mismatch","not what this was written for","NOT hooked","not hooked",
        " off (ini"," off: ",": off"," are off",
        "check failed","hook failed","failed to load","allocation failed","fault while hooking",
        "unavailable","bundle SE missing","bundle dragon SE missing","EN pair missing",
        "no subtitle table","cannot be opened","not a voice table",
        "not registered","nothing registered","no 4.1 class can be registered","not readable","no executable page",
        "no capsule, keeps"
    };
    for(const char* text:kPhrases)if(std::strstr(line,text))return true;
    return false;
}
}  // namespace crew
