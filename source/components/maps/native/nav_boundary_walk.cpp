// Ordered traversal of triangle boundaries. Build with /fp:strict.
#include <vector>
#include <cmath>
#include <algorithm>
#include <limits>
using namespace std;
struct P { double x,z; };
struct Edge {P a,b,n;};
struct Seg {P a,b;};
struct Step {int f,r;double t;};
constexpr double eps=1.e-12;
P operator-(P a,P b){return {a.x-b.x,a.z-b.z};}
P operator+(P a,P b){return {a.x+b.x,a.z+b.z};}
P operator*(P a,double s){return {a.x*s,a.z*s};}
double dot(P a,P b){return a.x*b.x+a.z*b.z;}
double clip(double x){return max(0.,min(1.,x));}
double dist2(P p,P q,P a,P b){
    P u=q-p,v=b-a,w=p-a;
    double m=dot(u,u),n=dot(v,v),f=dot(v,w),s=0,t=0;
    if(m<=eps&&n<=eps)return dot(w,w);
    if(m<=eps)t=clip(f/n);
    else {
        double c=dot(u,w);
        if(n<=eps)s=clip(-c/m);
        else {
            double k=dot(u,v),d=m*n-k*k;
            if(abs(d)>eps)s=clip((k*f-c*n)/d);
            t=(k*s+f)/n;
            if(t<0){t=0;s=clip(-c/m);}
            else if(t>1){t=1;s=clip((k-c)/m);}
        }
    }
    P delta=(p+u*s)-(a+v*t);
    return dot(delta,delta);
}
extern "C" __declspec(dllexport) int walk(int n,int start,const Edge* e,const int* next,double radius,Seg* out,int cap){
  try{
    if(n<=0||start<0||start>=n||cap<1||n>10000000)return -1;
    vector<Step> q;
    vector<double> visited(3*n,numeric_limits<double>::infinity());
    vector<char> done(3*n,0);
    int count=0;
    for(int r=0;r<3;r++){
        int i=3*start+r;
        const auto& root=e[i];
        if(next[i]<0){if(count>=cap)return -2;out[count++]={root.a,root.b};}
        else if(root.n.x||root.n.z)q.push_back({next[i],r,dot(root.n,root.a)});
    }
    for(size_t h=0;h<q.size();h++){
        auto step=q[h];
        if(step.f<0||step.f>=n)return -1;
        double& old=visited[3*step.f+step.r];
        if(old<=step.t)continue;
        old=step.t;
        const auto& root=e[3*start+step.r];
        for(int i=step.f*3;i<step.f*3+3;i++){
            P l=e[i].b,r=e[i].a;
            double lp=dot(root.n,l),rp=dot(root.n,r);
            if(lp<=step.t&&rp<=step.t)continue;
            if(dist2(l,r,root.a,root.b)>radius*radius)continue;
            if(next[i]>=0){
                if(next[i]!=start)q.push_back({next[i],step.r,max(min(rp,lp),step.t)});
            }else if(!done[i]){
                if(lp>=step.t&&rp>=step.t)done[i]=1;
                else {
                    double d=rp-lp;
                    P c=l+(r-l)*(abs(d)>eps?(step.t-lp)/d:0.);
                    if(lp<step.t)l=c;else r=c;
                }
                if(count>=cap)return -2;
                out[count++]={r,l};
            }
        }
    }
    return count;
  }catch(...){return -3;}
}
