#pragma once
#ifdef __cplusplus
extern "C" {
#endif
#define EDFMLAPI __fastcall
union PluginVersion {
    struct { unsigned short build, patch, minor, major; };
    unsigned long long raw;
};
#define PLUG_VER(a,b,c,d) {{d,c,b,a}}
typedef struct PluginInfo {
    enum { MaxInfoVer = 1 };
    unsigned long infoVersion;
    const char* name;
    PluginVersion version;
} PluginInfo;
#ifdef __cplusplus
}
#endif
