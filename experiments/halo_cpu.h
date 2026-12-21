#pragma once
// Double precision reference, including input validation and transfer function.
#include "halo_integral.h"
#include <cstdlib>
#include <istream>

namespace halo_cpu {
using namespace halo;
constexpr double pi = 3.141592653589793;
constexpr int floor_id = 16;

inline V mul(V p,V q) { return {p.x*q.x, p.y*q.y, p.z*q.z}; }
inline double peak(V v) { return std::max({v.x, v.y, v.z}); }
inline V rgb(std::istream& input) {
    V v{};
    if (!(input >> v.x >> v.y >> v.z) || !std::isfinite(dot(v,v)))
        throw std::invalid_argument("Bad vector");
    return v;
}
inline V positive(std::istream& input, double maximum) {
    V p=rgb(input);
    if (p.x<0 || p.y<0 || p.z<0 || peak(p)>maximum) throw std::invalid_argument("Radiometry");
    return p;
}
inline double scalar(std::istream& input) {
    double d;
    if (!(input >> d) || !std::isfinite(d)) throw std::invalid_argument("Bad scalar");
    return d;
}
struct Surface {
    V kd, ks;
    static Surface read(std::istream& input) {
        Surface m{positive(input,1),positive(input,1)};
        if (peak(m.kd+m.ks)>1) throw std::invalid_argument("Reflectance");
        return m;
    }
};
struct Ball {
    V center;
    double r;
    Surface mat;
    V emit;
};
struct Value {
    V color;
    unsigned path;
};
struct Scene {
    int w,h;
    V eye, forward, right, up;
    Surface ground;
    int n, count;
    Ball balls[16]{};

    Scene(int width,int height,std::istream& input):w(width),h(height) {
        eye=rgb(input);
        V target=rgb(input);
        double fov=scalar(input);
        if (eye.z<=0 || !(fov>0 && fov<150) || (target.x==eye.x && target.y==eye.y))
            throw std::invalid_argument("Camera");
        double step=2*std::tan(fov*pi/360)/h;
        forward=unit(target-eye);
        V horizontal=unit(cross(forward,{0,0,1}));
        right=horizontal*step;
        up=cross(horizontal,forward)*step;
        ground=Surface::read(input);
        int lights;
        if (!(input>>n>>lights) || n<1 || n>12 || lights<1 || lights>4)
            throw std::invalid_argument("Scene size");
        count=n+lights;
        for(int i=0;i<count;i++) {
            Ball& b=balls[i];
            b.center=rgb(input);
            b.r=scalar(input);
            if(b.r<=0 || b.center.z<b.r || length(eye-b.center)<=b.r)
                throw std::invalid_argument("Camera inside, ground overlap or bad radius");
            for(int j=0;j<i;j++)
                if(length(balls[j].center-b.center)<=b.r+balls[j].r)
                    throw std::invalid_argument("Overlapping balls");
            if(i<n) b.mat=Surface::read(input);
            else b.emit=positive(input,1e5);
        }
        input>>std::ws;
        if(!input.eof()) throw std::invalid_argument("Extra input");
    }

    int nearest(V p,V d,int previous,double& dist) const {
        dist=1.e20;
        int hit=-1;
        if (previous!=floor_id && d.z<0) {
            double t=-p.z/d.z;
            if(t>1e-10 && t<dist) { dist=t; hit=floor_id; }
        }
        for(int i=0;i<count;++i) {
            if(i==previous) continue;
            const Ball& b=balls[i];
            V q=b.center-p;
            double t=dot(d,q);
            if(t<=0 || t-b.r>=dist) continue;
            V across=q-d*t;
            double disc=b.r*b.r-dot(across,across);
            if(disc<=0) continue;
            double first=t-std::sqrt(disc);
            if(first>1e-10 && first<dist) { hit=i; dist=first; }
        }
        return hit;
    }

    V direct(V p,V normal,int self) const {
        Cap caps[16];
        double power[16];
        for(int i=0;i<count;++i) {
            if(i==self) continue;
            V v=balls[i].center-p;
            double sq=dot(v,v), inv=1/std::sqrt(sq);
            power[i]=std::max(0.,sq-balls[i].r*balls[i].r);
            caps[i]={v*inv,std::sqrt(power[i])*inv};
        }
        V result{};
        for(int i=n;i<count;++i) {
            // Both positive ray roots multiply to |center-p|^2-r^2.
            // Disjoint spheres have disjoint intervals along a shared ray,
            // hence the smaller product always identifies the front sphere.
            Cap mask[16];
            int used=0;
            for(int j=0;j<count;++j)
                if(j!=self && power[j]<power[i]) mask[used++]=caps[j];
            double weight=irradiance(normal,caps[i],mask,used);
            result=result+balls[i].emit*weight;
        }
        return result;
    }

    Value sample(double x,double y) const {
        V dir=unit(forward+right*(x-w*0.5)+up*(h*0.5-y));
        V p=eye, throughput{1,1,1}, color{};
        unsigned signature=0;
        int id=-1;
        for(int depth=0;depth<=3;depth++) {
            double t;
            id=nearest(p,dir,id,t);
            signature=(signature<<5)+static_cast<unsigned>(id+1);
            if(id<0) break;
            if(id>=n && id!=floor_id) {
                color=color+mul(throughput,balls[id].emit);
                break;
            }
            p=p+dir*t;
            V normal=id==floor_id?V{0,0,1}:unit(p-balls[id].center);
            if(id==floor_id) p.z=0;
            Surface m=id==floor_id?ground:balls[id].mat;
            if(peak(m.kd)>0) color=color+mul(mul(m.kd,throughput),direct(p,normal,id));
            throughput=mul(throughput,m.ks);
            if(depth==3 || peak(throughput)==0) break;
            dir=unit(dir-normal*(2*dot(dir,normal)));
        }
        return {color,signature};
    }
};

inline unsigned char encode(double linear) {
    if (!std::isfinite(linear)) std::abort();
    double x=std::clamp(linear,0.,1.);
    return static_cast<unsigned char>(0.5+255*(x<=0.0031308?12.92*x:1.055*std::pow(x,1/2.4)-0.055));
}
} // namespace halo_cpu
