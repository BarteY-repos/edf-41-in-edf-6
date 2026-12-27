#include "code_entry.h"
#include <cstdio>
using namespace crew;
#define CHECK(x) do{if(!(x)){std::printf("FAIL line %d\n",__LINE__);return 1;}}while(false)
int main(){
 const unsigned char want[8]={0x40,0x55,0x53,0x56,0x57,0x41,0x54,0x41};      // CreateSceneObject 0x11945E0
 const unsigned char hooked[8]={0xE9,0x1B,0xBA,0x0D,0xFF,0x41,0x54,0x41};
 const unsigned char otherBuild[8]={0xE9,0x1B,0xBA,0x0D,0xFF,0x41,0x55,0x41};
 const unsigned char changed[8]={0x40,0x55,0x53,0x56,0x57,0x41,0x54,0x90};
 CHECK(CheckEntry(want,want)==Entry::Stock);
 CHECK(CheckEntry(hooked,want)==Entry::Detoured);
 CHECK(CheckEntry(otherBuild,want)==Entry::Unknown);
 CHECK(CheckEntry(changed,want)==Entry::Unknown);
}
