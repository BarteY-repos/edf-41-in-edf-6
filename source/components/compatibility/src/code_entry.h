#pragma once
#include <cstring>
namespace crew {
// The first 8 bytes of a function this plugin calls but does not patch.
enum class Entry { Stock, Detoured, Unknown };
// Detoured: a 5-byte `jmp rel32` over the start (MinHook and the like) with the bytes after it still the expected ones.
inline Entry CheckEntry(const unsigned char* at,const unsigned char* want) noexcept {
    if(std::memcmp(at,want,8)==0)return Entry::Stock;
    return at[0]==0xE9 && want[0]!=0xE9 && std::memcmp(at+5,want+5,3)==0 ? Entry::Detoured : Entry::Unknown;
}
}
