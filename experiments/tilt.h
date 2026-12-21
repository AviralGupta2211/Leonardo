#ifndef LEONARDO_TILT_H
#define LEONARDO_TILT_H

#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace tilt {
struct V {
    double x,y,z;
    V operator+(V b) const {return {x+b.x,y+b.y,z+b.z};}
    V operator-(V b) const {return {x-b.x,y-b.y,z-b.z};}
    V operator*(double s) const {return {x*s,y*s,z*s};}
};
inline V cross(V a,V b) {
    return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};
}
inline double dot(V a,V b) {return a.x*b.x+a.y*b.y+a.z*b.z;}
inline double norm(V a) {return std::sqrt(dot(a,a));}
inline V unit(V a) {
    double d=norm(a);
    if(!std::isfinite(d)||d<1.e-12) throw std::domain_error("degenerate direction");
    return a*(1/d);
}
struct Quad {
    V c,u,v; // centre and two half-edges in world metres
    std::array<V,4> corners() const {return {c-u-v,c+u-v,c+u+v,c-u+v};}
};
struct Scene {V point,normal; Quad light; std::vector<Quad> blocks;};
} // namespace tilt
#endif
