#include "../../components/compatibility/src/mission_scope41.h"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <vector>
int main(int argc,char** argv){
 using namespace crew::scope41;
 unsigned yes=0,no=0;
 for(int i=1;i<argc;++i){
  std::filesystem::path p(argv[i]);
  auto name=p.filename().string();
  int pack=name.find("MISSIONPACK")==name.npos?0:std::atoi(name.substr(name.find("MISSIONPACK")+11,2).c_str());
  bool ours=p.string().find("_edf41-standalone_")!=name.npos;
  std::ifstream f(p,std::ios::binary);
  std::vector<Byte> d((std::istreambuf_iterator<char>(f)),{});
  if(d.size()<32)return 3;
  unsigned table=Word(d.data()+16+Word(d.data()+16)+16);
  unsigned n=0;
  while(auto path=Path(d.data(),table,n)){
   if(Match(path,pack)!=ours || Match(path,pack+1))return 1;
   ++n;
  }
  std::cout<<name<<" "<<n<<" "<<ours<<std::endl;
  if(!n)return 2;
  (ours?yes:no)+=n;
 }
 return yes==294 && no>0?0:4;
}

