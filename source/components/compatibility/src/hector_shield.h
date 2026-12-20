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
}
