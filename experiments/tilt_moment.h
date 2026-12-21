// Signed degree-two angular radiance times a clipped cosine.
#ifndef LEONARDO_TILT_MOMENT_H
#define LEONARDO_TILT_MOMENT_H

#include "tilt_flux.h"

namespace tilt {
namespace angular {
struct Moment {
    double intercept;
    V slope;
    // Up to two signed products (a dot r)(b dot r).
    struct Pair {V a,b;};
    std::array<Pair,2> terms{};
    int count=0;

    double at(V r) const {
        double sum=intercept+dot(slope,r);
        for(int k=0;k<count;++k)
            sum+=dot(terms[k].a,r)*dot(terms[k].b,r);
        return sum;
    }
    double operator()(const Polygon& p,V n) const {
        V root=unit(p.v[0]);
        double area=0,boundary=0,cubic=0;
        V first{};
        V u=root;
        for(int i=0;i<p.n;++i) {
            V v=unit(p.next(i)),axis=cross(u,v);
            double sine=norm(axis),cosine=dot(u,v);
            if (cosine < -1+1.e-9)
                throw std::domain_error("near-antipodal edge");
            if(i>0 && i+1<p.n) {
                // Signed area of the unit spherical triangle (root, u, v).
                double factor=1+dot(root,u)+cosine+dot(v,root);
                area+=2*std::atan2(dot(root,axis),factor);
            }
            if(sine>0) {
                // Inward edge normal and the integral of r along the arc.
                V m=axis*(1/sine);
                V arc=(u+v)*(sine/(1+cosine));
                double angle=std::atan2(sine,cosine);
                first=first+m*(.5*angle);
                boundary+=dot(n,m)*dot(slope,arc)+dot(slope,m)*dot(n,arc);
                if(count) {
                    // Even second moments about the bisector. The odd term vanishes.
                    V h=unit(u+v), t=cross(m,h);
                    auto line=[&](V x,V y) {
                        return .5*((angle+sine)*dot(x,h)*dot(y,h)
                                 +(angle-sine)*dot(x,t)*dot(y,t));
                    };
                    for(int k=0;k<count;++k) {
                        const auto& [a,b]=terms[k];
                        cubic+=dot(n,m)*line(a,b)+dot(a,m)*line(b,n)+dot(b,m)*line(n,a);
                    }
                }
            }
            u=v;
        }
        // Spherical Laplacian of a homogeneous cubic is its Euclidean
        // Laplacian minus 12 times the original function.
        for(int k=0;k<count;++k) {
            const auto& [a,b]=terms[k];
            cubic+=2*dot(first,a*dot(b,n)+b*dot(a,n)+n*dot(a,b));
        }
        return intercept*dot(n,first)+dot(n,slope)*area/3+boundary/6+cubic/12;
    }
};
} // namespace angular

inline double integrate_profile(const Scene& s,const angular::Moment& q) {
    if(q.count<0 || q.count>2) throw std::invalid_argument("invalid number of terms");
    angular::Field f(s);
    double value=f.subtract(f.source,0,q);
    if(!std::isfinite(value)) throw std::domain_error("nonfinite angular integral");
    return value;
}

inline double product(const Scene& s,V a,V b) {
    angular::Moment q{};
    q.count=1;
    q.terms[0]={a,b};
    return integrate_profile(s,q);
}

inline double affine(const Scene& s,double b,V a) {
    if(!(std::isfinite(b)&&std::isfinite(a.x)&&std::isfinite(a.y)&&std::isfinite(a.z)))
        throw std::invalid_argument("nonfinite angular profile");
    return integrate_profile(s,angular::Moment{b,a});
}
} // namespace tilt
#endif
