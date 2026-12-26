// The quiet log keeps every line that says a part is off or failed, and drops the running diagnostics.
#include "compat_log_filter.h"
#include <cstdio>
int main(){
    static constexpr const char* keep[]={
        "REFUSED: unsupported EDF.dll PE identity",
        "install Sound              PASS",
        "LaserBullet02Skip: fingerprint mismatch at 0x25412F; not patched",
        "LEAF41 install=0 FAIL",
        "EDF41SOUND subtitles from the bundle: rows=0 FAIL",
        "EDF41SOUND no EDF41_VOICE bank for language EN: 4.1's voices are off",
        "EDF41SOUND no subtitle table in the bundle for language EN",
        "EDF41SOUND subtitles x.SGO: cannot be opened (2)",
        "EDF41SOUND subtitles x.SGO: not a voice table",
        "EDF41SOUND bundle SE missing path=",
        "EDF41SOUND bundle dragon SE missing path=",
        "EDF41SOUND bundle voice EN pair missing path=",
        "EDF41SOUND weapon bank x.ACB failed to load (ok=0 node=0 cache=0)",
        "EDF41CLASS the registration hook failed: the 4.1 classes are off",
        "EDF41BEFORE off: EDF.dll is not the known build (stamp 00000000)",
        "EDF41AI off (ini Edf41Ai=0)",
        "EDF41MOTHER the vtable clones could not be built: off",
        "EDF41FORTRESS the class's parts switch / death are not EDF.dll's: not hooked",
        "HSDK walk 0: no capsule, keeps the cling controller"};
    static constexpr const char* drop[]={
        "EDF41DRAGON 0 pass: range 120, 12 degrees off, gliding=1",
        "EDF41M401 hull 0 action 1: layout a 4x4 -> 16 panels made, 0 kept, 0 failed, 0 old ones vanish",
        "EDF41SOUND subtitles from the bundle: rows=1",
        "EDF41SOUND bundle SE PASS path=x",
        "EDF41SOUND subtitle 'E002_08' from the bundle (row 1, hit 1)",
        "LEAF41 install=1",
        "HSDK walk 0: state=2 air=0 action=1",
        "DIAG_PROP installed=1"};
    for(const char* line:keep)if(!crew::EssentialLogLine(line)){std::printf("FAIL lost: %s\n",line);return 1;}
    for(const char* line:drop)if(crew::EssentialLogLine(line)){std::printf("FAIL noise: %s\n",line);return 1;}
    if(crew::EssentialLogLine(nullptr))return 1;
    std::puts("PASS quiet log filter");
    return 0;
}
