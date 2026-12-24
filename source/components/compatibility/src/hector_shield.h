#pragma once
#include <cmath>
#include <cstddef>
namespace crew::shield41 {
#include "hector_shield.inc"
// Reverse the incoming impulse at the body contact. Clip against the
// convex pieces in gun_shield coordinates. A hit from behind must pass.
template<std::size_t N>
inline bool crosses(const float (&planes)[N][4],float radius,const float* p,const float* d) noexcept {
    float lo=0,hi=1.e30f;
    for(const auto& eq:planes){
        const float gap=radius-eq[3]-eq[0]*p[0]-eq[1]*p[1]-eq[2]*p[2];
        const float dot=eq[0]*d[0]+eq[1]*d[1]+eq[2]*d[2];
        if(std::fabs(dot)<1.e-7f){if(gap<0)return false;continue;}
        const float t=gap/dot;
        if(dot<0){if(t>lo)lo=t;}
        else if(t<hi)hi=t;
        if(hi<lo)return false;
    }
    return hi>=lo;
}
inline bool blocks(const float* world,const float* contact,const float* impulse) noexcept {
    float p[3]{},d[3]{};
    for(int i=0;i<3;i++){
        const auto axis=world+4*i;
        float len=0;
        for(int j=0;j<3;j++){
            len+=axis[j]*axis[j];
            p[i]+=(contact[j]-world[12+j])*axis[j];
            d[i]-=impulse[j]*axis[j];
        }
        if(!(len>1.e-6f && len<1.e6f))return false;
        p[i]/=len;d[i]/=len;
        if(!std::isfinite(p[i]) || !std::isfinite(d[i]))return false;
        for(int k=0;k<i;k++){
            const auto v=world+4*k;
            if(std::fabs(axis[0]*v[0]+axis[1]*v[1]+axis[2]*v[2])>.002f*len)return false;
        }
    }
    const float norm=std::sqrt(d[0]*d[0]+d[1]*d[1]+d[2]*d[2]);
    if(!(norm>1.e-6f && std::isfinite(norm)))return false;
    for(auto& c:d)c/=norm;
    return crosses(hull0,radius0,p,d)||crosses(hull1,radius1,p,d)||crosses(hull2,radius2,p,d);
}

// Inverse of the complete row-vector bone transform, including shear.
// Reject nearly singular bases instead of projecting onto non-orthogonal axes.
inline bool affineBlocks(const float* m,const float* point,const float* impulse) noexcept {
    double dual[3][3]{},len2[3]{},det=0;
    for(int i=0;i<3;++i){
        const auto* b=m+4*((i+1)%3);
        const auto* c=m+4*((i+2)%3);
        for(int j=0;j<3;++j){
            int k=(j+1)%3,l=(j+2)%3;
            dual[i][j]=double(b[k])*c[l]-double(b[l])*c[k];
            len2[i]+=double(m[4*i+j])*m[4*i+j];
        }
        if(!(len2[i]>1.e-6 && len2[i]<1.e6))return false;
    }
    for(int j=0;j<3;++j)det+=m[j]*dual[0][j];
    if(!(det*det>1.e-8*len2[0]*len2[1]*len2[2]))return false;
    float p[3]{},d[3]{};
    for(int i=0;i<3;++i){
        double a=0,b=0;
        for(int j=0;j<3;++j){
            a+=(double(point[j])-m[12+j])*dual[i][j];
            b-=impulse[j]*dual[i][j];
        }
        p[i]=float(a/det);d[i]=float(b/det);
        if(!std::isfinite(p[i]) || !std::isfinite(d[i]))return false;
    }
    const float norm=std::sqrt(d[0]*d[0]+d[1]*d[1]+d[2]*d[2]);
    if(!(norm>1.e-6f && std::isfinite(norm)))return false;
    for(auto& v:d)v/=norm;
    return crosses(hull0,radius0,p,d)||crosses(hull1,radius1,p,d)||crosses(hull2,radius2,p,d);
}

// World point in gun_shield coordinates. The same inverse as affineBlocks.
inline bool toShield(const float* m,const float* point,double* out) noexcept {
    double dual[3][3]{},len2[3]{},det=0;
    for(int i=0;i<3;++i){
        const auto* b=m+4*((i+1)%3);
        const auto* c=m+4*((i+2)%3);
        for(int j=0;j<3;++j){
            const int k=(j+1)%3,l=(j+2)%3;
            dual[i][j]=double(b[k])*c[l]-double(b[l])*c[k];
            len2[i]+=double(m[4*i+j])*m[4*i+j];
        }
        if(!(len2[i]>1.e-6 && len2[i]<1.e6))return false;
    }
    for(int j=0;j<3;++j)det+=m[j]*dual[0][j];
    if(!(det*det>1.e-8*len2[0]*len2[1]*len2[2]))return false;
    for(int i=0;i<3;++i){
        out[i]=0;
        for(int j=0;j<3;++j)out[i]+=(double(point[j])-m[12+j])*dual[i][j];
        out[i]/=det;
        if(!std::isfinite(out[i]))return false;
    }
    return true;
}
// Does the segment from a to b meet the piece?
template<std::size_t N>
inline bool between(const float (&planes)[N][4],float radius,const double* a,const double* b) noexcept {
    double lo=0,hi=1;
    for(const auto& eq:planes){
        const double gap=double(radius)-eq[3]-eq[0]*a[0]-eq[1]*a[1]-eq[2]*a[2];
        const double dot=eq[0]*(b[0]-a[0])+eq[1]*(b[1]-a[1])+eq[2]*(b[2]-a[2]);
        if(std::fabs(dot)<1.e-9){if(gap<0)return false;continue;}
        const double t=gap/dot;
        if(dot<0){if(t>lo)lo=t;}
        else if(t<hi)hi=t;
        if(hi<lo)return false;
    }
    return true;
}
// Distance from p to the convex piece: Dykstra's projection onto its half-spaces.
// It approaches the true value from below, so the result is only used after it settles.
template<std::size_t N>
inline double distance(const float (&planes)[N][4],float radius,const double* p) noexcept {
    double x[3]={p[0],p[1],p[2]},shift[N]{};
    for(int pass=0;pass<400;++pass){
        double moved=0;
        for(std::size_t i=0;i<N;++i){
            const auto& eq=planes[i];
            const double n2=double(eq[0])*eq[0]+double(eq[1])*eq[1]+double(eq[2])*eq[2];
            const double over=(eq[0]*x[0]+eq[1]*x[1]+eq[2]*x[2]+eq[3]-radius)/n2+shift[i];
            const double next=over>0?over:0,step=shift[i]-next;
            shift[i]=next;
            for(int j=0;j<3;++j)x[j]+=step*eq[j];
            moved+=std::fabs(step);
        }
        if(moved<1.e-5)break;
    }
    double d=0;
    for(int j=0;j<3;++j)d+=(x[j]-p[j])*(x[j]-p[j]);
    return std::sqrt(d);
}
// EDF 4.1's rule for a blast. 28B930 drops every body whose nearest point is hidden from the blast centre by a hostile
// shield, and the Hector (2210E0) refuses the hit when its shield is the body nearest to the centre.
// points: the nearest points on the Hector's own bodies, 0x30 bytes apart as in the game's hit record.
inline bool blastBlocked(const float* m,const float* centre,const unsigned char* points,std::size_t count) noexcept {
    double c[3];
    if(!count || !toShield(m,centre,c))return false;
    double nearest=1.e30;
    bool open=false;
    for(std::size_t i=0;i<count;++i){
        double p[3];
        if(!toShield(m,reinterpret_cast<const float*>(points+i*0x30),p))return false;
        nearest=std::fmin(nearest,std::sqrt((p[0]-c[0])*(p[0]-c[0])+(p[1]-c[1])*(p[1]-c[1])+(p[2]-c[2])*(p[2]-c[2])));
        open=open || !(between(hull0,radius0,c,p)||between(hull1,radius1,c,p)||between(hull2,radius2,c,p));
    }
    if(!open)return true;
    return distance(hull0,radius0,c)<nearest || distance(hull1,radius1,c)<nearest || distance(hull2,radius2,c)<nearest;
}
}
