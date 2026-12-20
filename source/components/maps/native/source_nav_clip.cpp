// Area-preserving clipping of candidate C contacts on the original NAV plane.
#include <algorithm>
#include <array>
#include <span>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <vector>
#include <stdexcept>
using namespace std;
namespace {
struct Pt { double x,y,z; bool operator==(const Pt&)const=default; };
using Tri=array<Pt,3>;
using Poly=vector<Pt>;
struct Plane {
    double x,y,z,d;
    double eval(Pt a)const{return x*a.x+y*a.y+z*a.z+d;}
};
struct Box {
    Pt a{1e30,1e30,1e30},b{-1e30,-1e30,-1e30};
    void add(Pt p){
        a={min(a.x,p.x),min(a.y,p.y),min(a.z,p.z)};
        b={max(b.x,p.x),max(b.y,p.y),max(b.z,p.z)};
    }
    bool meets(const Box& r)const{
        return a.x<=r.b.x&&b.x>=r.a.x&&a.y<=r.b.y&&b.y>=r.a.y&&a.z<=r.b.z&&b.z>=r.a.z;
    }
};
double area(const Poly& p){
    double s=0;
    for(size_t j=2;j<p.size();j++)
        s+=(p[j-1].x-p[0].x)*(p[j].z-p[0].z)-(p[j-1].z-p[0].z)*(p[j].x-p[0].x);
    return abs(s)*.5;
}
struct Piece {Poly p;vector<int> labels;};
using Planes=array<Plane,5>;
bool planes(const Tri& t,double low,double high,Planes& h){
    Pt o=t[0],a=t[1],b=t[2];
    a={a.x-o.x,a.y-o.y,a.z-o.z};
    b={b.x-o.x,b.y-o.y,b.z-o.z};
    double y=a.z*b.x-a.x*b.z;
    if(abs(y)<1e-12)return false;
    double x=(a.y*b.z-a.z*b.y)/y,z=(a.x*b.y-a.y*b.x)/y,d=x*o.x+o.y+z*o.z;
    h[0]={x,1,z,low-d};h[1]={-x,-1,-z,d-high};
    for(int k=0;k<3;k++){
        Pt u=t[k],v=t[(k+1)%3];
        double m=v.z-u.z,n=u.x-v.x,scale=(y>0?-1.:1.)/hypot(m,n);
        h[k+2]={m*scale,0,n*scale,-(m*u.x+n*u.z)*scale};
    }
    return true;
}
bool cut(const Piece& part,span<const Plane> h,int owner,vector<Piece>& out){
    for(auto& q:h){
        bool miss=true;
        for(auto p:part.p)if(q.eval(p)<=1e-10){miss=false;break;}
        if(miss)return false;
    }
    size_t base=out.size();
    Poly p=part.p;
    for(auto& q:h){
        Poly inside,outside;
        Pt prev=p.back();
        double s=q.eval(prev);
        if(abs(s)<1e-10)s=0;
        for(auto v:p){
            double t=q.eval(v);
            if(abs(t)<1e-10)t=0;
            if((t<0&&s>0)||(t>0&&s<0)){
                double r=s/(s-t);
                Pt w{prev.x+r*(v.x-prev.x),prev.y+r*(v.y-prev.y),prev.z+r*(v.z-prev.z)};
                inside.push_back(w);outside.push_back(w);
            }
            if(t<=0)inside.push_back(v);
            if(t>=0)outside.push_back(v);
            prev=v;s=t;
        }
        if(area(inside)<1e-12){out.resize(base);return false;}
        if(outside.size()!=inside.size()||outside!=inside){
            if(area(outside)>=1e-12)out.push_back({move(outside),part.labels});
        }
        p=move(inside);
    }
    out.push_back({move(p),part.labels});out.back().labels.push_back(owner);
    return true;
}
struct Node {Box box;int l,r,begin,end;};
struct Mesh {
    vector<int> ids;
    vector<Node> nodes;
    vector<Box> boxes;
    vector<vector<Piece>> pieces;
    int build(int begin,int end){
        Node n{{},-1,-1,begin,end};
        for(int i=begin;i<end;i++){auto& b=boxes[ids[i]];n.box.add(b.a);n.box.add(b.b);}
        if(end-begin>8){
            bool x=n.box.b.x-n.box.a.x>n.box.b.z-n.box.a.z;
            auto key=[&](int i){auto& b=boxes[i];return x?b.a.x+b.b.x:b.a.z+b.b.z;};
            int mid=(begin+end)/2;
            nth_element(ids.begin()+begin,ids.begin()+mid,ids.begin()+end,[&](int a,int b){return key(a)<key(b);});
            n.l=build(begin,mid);n.r=build(mid,end);
        }
        nodes.push_back(n);return int(nodes.size()-1);
    }
    Mesh(const Tri* tris,int count):ids(count),boxes(count),pieces(count){
        iota(ids.begin(),ids.end(),0);
        for(int i:ids){
            for(auto p:tris[i])boxes[i].add(p);
            pieces[i].push_back({Poly(tris[i].begin(),tris[i].end()),{}});
        }
        build(0,count);
    }
    void apply(int at,const Box& box,span<const Plane> h,int owner){
        auto& n=nodes[at];
        if(!n.box.meets(box))return;
        if(n.l>=0){apply(n.l,box,h,owner);apply(n.r,box,h,owner);return;}
        for(int j=n.begin;j<n.end;j++){
            int i=ids[j];
            if(!boxes[i].meets(box))continue;
            auto& current=pieces[i];
            vector<Piece> next;
            for(auto& part:current){
                if(find(part.labels.begin(),part.labels.end(),owner)!=part.labels.end()||!cut(part,h,owner,next))
                    next.push_back(move(part));
            }
            current.swap(next);
            if(current.size()>50000)throw runtime_error("fragment limit");
        }
    }
};
}
#define API extern "C" __declspec(dllexport)
API void* make_mesh(const Tri* t,int n){try{return n>0?new Mesh(t,n):nullptr;}catch(...){return nullptr;}}
API void drop_mesh(Mesh* m){delete m;}
API int apply_mesh(Mesh* m,const Tri* tris,int n,int owner,double lo,double hi){
    try{
        for(int i=0;i<n;i++){
            Planes h;
            if(!planes(tris[i],lo,hi,h))continue;
            Box b;for(auto p:tris[i])b.add(p);
            b.a.y-=hi;b.b.y-=lo;
            m->apply(int(m->nodes.size())-1,b,h,owner);
        }
        return 0;
    }catch(...){return -1;}
}
API int read_mesh(Mesh* m,double* out,int capacity){
    int cursor=0;
    for(int i=0;i<int(m->pieces.size());i++)for(auto& part:m->pieces[i]){
        int size=4+int(part.labels.size()+part.p.size()*3);
        if(out){
            if(cursor+size>capacity)return -1;
            double* ptr=out+cursor;
            *ptr++=i;*ptr++=area(part.p);*ptr++=double(part.labels.size());*ptr++=double(part.p.size());
            for(int v:part.labels)*ptr++=v;
            for(auto v:part.p){*ptr++=v.x;*ptr++=v.y;*ptr++=v.z;}
        }
        cursor+=size;
    }
    return cursor;
}



API int apply_solid(Mesh* m,const Pt* bounds,const Plane* planes,int count,int owner){
    try{
        if(!m||!bounds||!planes||count<4||owner>=0)return -1;
        Box b{bounds[0],bounds[1]};
        m->apply(int(m->nodes.size())-1,b,{planes,size_t(count)},owner);
        return 0;
    }catch(...){return -1;}
}
