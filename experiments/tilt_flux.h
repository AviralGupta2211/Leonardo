// Integrate the visible part of a moving parallelogram against a cosine.
// All rays point towards +Z. Keep a clipped polygon in the z=1 camera chart.
#ifndef LEONARDO_TILT_FLUX_H
#define LEONARDO_TILT_FLUX_H

#include "tilt.h"

namespace tilt {
namespace angular {

struct Polygon {
    std::array<V,32> v;
    int n=0;
    void add(V p) {
        if (n==32) throw std::domain_error("degenerate clipping sequence");
        v[n++]=p;
    }
    V next(int i) const {return v[i+1==n ? 0:i+1];}
};

inline void check(V p) {
    if (!(std::abs(p.x)<=100 && std::abs(p.y)<=100 && std::abs(p.z)<=100))
        throw std::invalid_argument("coordinate out of bounds");
}

inline Polygon cone(const Quad& q,V eye,double upper) {
    Polygon poly{};
    V normal=cross(q.u,q.v);
    double orientation=dot(normal,q.c-eye);
    if (!(norm(normal)>1.e-10 && std::abs(orientation)>1.e-10))
        throw std::invalid_argument("degenerate cone");
    for (V v:q.corners()) {
        check(v);
        V p=v-eye;
        if (!(p.z>1.e-7 && v.z<upper))
            throw std::invalid_argument("unsupported depth or scale");
        poly.add({p.x/p.z,p.y/p.z,1});
    }
    if (orientation<0) std::reverse(poly.v.begin(),poly.v.begin()+poly.n);
    return poly;
}

inline Polygon clip(const Polygon& src,V plane) {
    Polygon result{};
    for(int i=0;i<src.n;++i) {
        V a=src.v[i],b=src.next(i);
        double da=dot(a,plane),db=dot(b,plane);
        if (da>=0) result.add(a);
        if ((da<0 && db>0) || (da>0 && db<0)) {
            // Interpolate a horizon or occluder boundary in the chart.
            double t=da/(da-db);
            result.add({a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t,1});
        }
    }
    return result;
}

inline double projected(const Polygon& p,V normal) {
    // Vector area of a spherical polygon = 1/2 integral r cross dr.
    // Along one great-circle arc r cross dr is its unit axis times d-angle.
    double integral=0;
    if (p.n<3) return 0;
    for(int i=0;i<p.n;++i) {
        V a=p.v[i],b=p.next(i);
        V axis=cross(a,b);
        double mag=norm(axis);
        if (mag>0)
            integral+=dot(normal,axis)*(std::atan2(mag,dot(a,b))/mag);
    }
    return integral*.5;
}

struct Field {
    Polygon source;
    std::array<std::array<V,4>,4> planes;
    V normal;
    int n;
    explicit Field(const Scene& s): normal(s.normal),n(int(s.blocks.size())) {
        check(s.point);
        if(s.blocks.size()>4 || !(std::abs(dot(normal,normal)-1)<=1.e-9))
            throw std::invalid_argument("invalid scene");
        source=clip(cone(s.light,s.point,101),normal);
        double min_light=101;
        for(V p:s.light.corners()) min_light=std::min(min_light,p.z);
        for(int k=0;k<n;++k) {
            Polygon p=cone(s.blocks[k],s.point,min_light);
            for(int e=0;e<4;++e)
                planes[k][e]=cross(p.v[e],p.next(e));
        }
    }

    template<class Integral>
    double subtract(const Polygon& p,int first,const Integral& integral) const {
        if(p.n<3) return 0;
        double sum=integral(p,normal);
        for(int k=first;k<n;++k) {
            Polygon intersection=p;
            for(V plane:planes[k]) {
                intersection=clip(intersection,plane);
                if(intersection.n<3) break;
            }
            sum-=subtract(intersection,k+1,integral);
        }
        return sum;
    }
};
} // namespace angular

inline double flux(const Scene& s) {
    angular::Field field(s);
    double E=field.subtract(field.source,0,angular::projected);
    if (!(E>=-1.e-10 && E<=std::acos(-1.)+1.e-9))
        throw std::domain_error("unstable angular integral");
    return std::max(0.,E);
}
} // namespace tilt

#endif
