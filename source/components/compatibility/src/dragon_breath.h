#pragma once
namespace crew::edf41dragon {
struct Window {
    int state=-1;
    float from=0.f,to=0.f;
    constexpr bool contains(int clip,float time) const noexcept {
        return state>=0 && state==clip && time>=from && time<=to;
    }
};
// One instance per DragonBig. The host resolves CAS names, reads the target
// and owns the audio, projectile and network handles. No native class layout.
class DragonBreath {
    bool glidePass=false,passSoundPlayed=false;
public:
    static constexpr int capacity=4;
    Window windows[capacity]{};
    int windowCount=0,glideAttack=-1;
    constexpr bool start(float sample) noexcept {
        if(!(sample<.5f) || glideAttack<0)return false;
        glidePass=true;
        passSoundPlayed=false;
        return true;
    }
    constexpr bool passing(int state) const noexcept {return glidePass && state==glideAttack;}
    constexpr bool pending(int state) const noexcept {return passing(state) && !passSoundPlayed;}
    constexpr bool consumeSound(int state,bool flame,float dot) noexcept {
        if(!pending(state) || !(flame || dot<0.f))return false;
        passSoundPlayed=true;
        return true;
    }
    constexpr bool finish(int state,float time,float length) noexcept {
        if(!passing(state) || !(time>=length))return false;
        glidePass=false;
        return true;
    }
    constexpr bool active(int state,float time) const noexcept {
        for(int i=0;i<windowCount;++i)if(windows[i].contains(state,time))return true;
        return false;
    }
    static constexpr float damage(float level) noexcept {return level*.00375f;}
};
}
