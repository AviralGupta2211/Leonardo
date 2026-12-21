// Unit-radiance spherical emitter and opaque foreground caps, Lambertian / pi.
#ifndef LEONARDO_EXPERIMENTS_HALO_INTEGRAL_H
#define LEONARDO_EXPERIMENTS_HALO_INTEGRAL_H

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace halo {

struct V { double x, y, z; };
inline V operator+(V a, V b) { return {a.x+b.x, a.y+b.y, a.z+b.z}; }
inline V operator-(V a, V b) { return {a.x-b.x, a.y-b.y, a.z-b.z}; }
inline V operator-(V a) { return {-a.x, -a.y, -a.z}; }
inline V operator*(V a, double s) { return {a.x*s, a.y*s, a.z*s}; }
inline V operator/(V a, double s) { return {a.x/s, a.y/s, a.z/s}; }
inline double dot(V a, V b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
inline V cross(V a, V b) {
    return {a.y*b.z-a.z*b.y, a.z*b.x-a.x*b.z, a.x*b.y-a.y*b.x};
}
inline double length(V a) { return std::sqrt(dot(a,a)); }
inline V unit(V a) { return a / length(a); }

struct Cap { V axis; double cosine; };

namespace detail {

constexpr int capacity = 16;
constexpr double tau = 6.283185307179586476925286766559;
inline double radius2(double c) { return (1-c)*(1+c); }

struct Interval { double lo, hi; };

// One oriented inequality a.w >= c. Flipping both signs for a blocker
// traverses its boundary clockwise as seen from the blocker's axis.
struct Circle {
    V a, u, v;
    double c, r2;
    double lo, hi;
    int size;
    bool redundant;
    Interval cuts[capacity+1]; // at most one non-wrapping cut per other circle

    void init(V axis, double cosine) {
        a = axis;
        c = cosine;
        r2 = radius2(c);
        lo = 0;
        hi = tau;
        size = 0;
        redundant = false;
    }

    // Remove the arc opposite the projection of the other axis. Clip
    // seam-crossing cuts directly against the ends of the parameter domain.
    void exclude(V other, double k, double root) {
        if (!size && lo == 0 && hi == tau) {
            u = unit(std::abs(a.z) < 0.8 ? V{-a.y,a.x,0} : V{0,-a.z,a.y});
            v = cross(a,u);
        }
        double center = std::atan2(-dot(other,v), -dot(other,u));
        if (center < 0) center += tau;
        const double half = std::atan2(root, -k);
        const double left = center-half, right = center+half;
        if (left <= 0) {
            lo = std::max(lo, right);
            hi = std::min(hi, left+tau);
        } else if (right >= tau) {
            lo = std::max(lo, right-tau);
            hi = std::min(hi, left);
        } else {
            cuts[size++] = {left, right};
        }
    }

    // Integral of n.(w x dw) / (2 pi) over gaps in the union of cuts.
    double contribution(V n) {
        const double axial = r2 * dot(n,a);
        if (!size && lo == 0 && hi == tau) return axial;
        const double scale = c * std::sqrt(r2);
        const double x = scale * dot(n,u), y = scale * dot(n,v);
        auto primitive = [&](double t) {
            if (c == 0 || t == 0 || t == tau) return axial*t;
            return axial*t - x*std::sin(t) + y*(std::cos(t)-1);
        };
        std::sort(cuts, cuts+size, [](Interval p, Interval q) { return p.lo < q.lo; });
        double pos = lo, sum = 0;
        for (int i = 0; i < size && pos < hi; ++i) {
            if (cuts[i].lo > pos)
                sum += primitive(std::min(hi, cuts[i].lo)) - primitive(pos);
            pos = std::max(pos, cuts[i].hi);
        }
        if (pos < hi) sum += primitive(hi) - primitive(pos);
        return sum / tau;
    }
};

// With several almost tangent circles meeting, independently rounded
// discriminants can leave unmatched arc ends. Keep the low parts of sums
// and products in this rare case, including when normalizing the axes.
struct Wide {
    double hi, lo;
    Wide(double h, double l = 0) : hi(h), lo(l) {}
};
inline Wide operator+(Wide a, Wide b) {
    const double s = a.hi+b.hi, v = s-a.hi;
    const double e = ((a.hi-(s-v))+(b.hi-v)) + (a.lo+b.lo);
    return {s+e, (s-(s+e))+e};
}
inline Wide operator-(Wide a, Wide b) { return a + Wide{-b.hi,-b.lo}; }
inline Wide operator*(Wide a, Wide b) {
    const double p = a.hi*b.hi;
    const double e = std::fma(a.hi,b.hi,-p) + (a.hi*b.lo + a.lo*b.hi);
    return {p+e, (p-(p+e))+e};
}
inline Wide square(Wide x) { return x*x; }
inline double contact_disc(V a, V b, Wide c, Wide d) {
    // h = 1 - cos(angle) = (|a-b|^2 - (|a|-|b|)^2) / (2 |a| |b|).
    // Norms depart from one only by roundoff for the supplied unit axes.
    const Wide da = square(a.x)+square(a.y)+square(a.z)-1;
    const Wide db = square(b.x)+square(b.y)+square(b.z)-1;
    const Wide chord = square(Wide(a.x)-b.x) + square(Wide(a.y)-b.y) + square(Wide(a.z)-b.z);
    const Wide h = (chord - square(da-db)*0.25) * (0.5 - (da+db)*0.25);
    return ((1-square(c))*h*(2-h) - square((d-c)+c*h)).hi;
}

// Return false for an empty intersection (up to zero-area contact).
inline bool intersect(Circle& p, Circle& q) {
    const double t = dot(p.a,q.a);
    const double sign = t < 0 ? -1 : 1;
    const V delta = q.a - p.a*sign;
    // h = 1 - |t|. At tiny separations even the radial roundoff in
    // unit vectors matters. Use only their transverse displacement.
    double h = 0.5*dot(delta,delta);
    if (h < 1e-8) {
        const V transverse = cross(p.a,delta);
        h = dot(transverse,transverse)/(1+std::abs(t));
    }
    if (h == 0) {
        if (sign < 0) return p.c + q.c < 0; // band or empty
        (p.c >= q.c ? q : p).redundant = true; // one owner, including ties
        return true;
    }
    const double kp = std::abs(t) < 0.5 ? q.c-p.c*t : (q.c-sign*p.c)+sign*p.c*h;
    const double kq = std::abs(t) < 0.5 ? p.c-q.c*t : (p.c-sign*q.c)+sign*q.c*h;
    // Both circles have the same discriminant. Use the smaller circle
    // to reduce cancellation when one radius is tiny.
    const double sine2 = std::abs(t) < 0.5 ? 1-t*t : h*(2-h);
    double disc = p.r2 < q.r2 ? p.r2*sine2-kp*kp : q.r2*sine2-kq*kq;
    if (std::abs(disc) < 1e-5*std::min(p.r2,q.r2)*sine2)
        disc = contact_disc(p.a, q.a*sign, p.c, q.c*sign);
    if (disc <= 0) {
        if (kp > 0 && kq > 0) return false;
        if (kp > 0) p.redundant = true; // q lies inside p
        if (kq > 0) q.redundant = true;
        return true;
    }
    const double root = std::sqrt(disc);
    if (p.lo < p.hi) p.exclude(delta, kp, root);
    if (q.lo < q.hi) q.exclude(delta*(-sign), kq, root);
    return true;
}

} // namespace detail

// Unit normal and unit axes. Cosines in [0,1]. A null pointer is valid
// for zero blockers. Visibility depends on direction alone.
inline double irradiance(V normal, Cap light, const Cap* blockers, int count) {
    if (count < 0 || count > detail::capacity || (count && !blockers))
        throw std::invalid_argument("Expected 0 to 16 foreground caps");
    const double c = light.cosine, r2 = detail::radius2(c);
    const double r = std::sqrt(r2), z = dot(normal, light.axis);
    if (c >= 1 || z <= -r) return 0;

    detail::Circle circles[detail::capacity+2];
    circles[0].init(light.axis, c);
    int m = 1;
    if (z < r) circles[m++].init(normal, 0);
    for (int i = 0; i < count; ++i) {
        const Cap b = blockers[i];
        if (b.cosine >= 1) continue;
        const double s = std::sqrt(detail::radius2(b.cosine));
        if (dot(normal,b.axis) <= -s) continue;
        // Compare angular separation to the sum/difference of radii.
        // Leave close calls to the chord-based intersection calculation.
        const double d = dot(light.axis,b.axis) - c*b.cosine;
        if (d < -r*s - 1e-14) continue;
        if (b.cosine <= c && d > r*s + 1e-14) return 0;
        circles[m++].init(-b.axis, -b.cosine);
    }
    if (m == 1) return std::min(1.0, r2*z);

    double sum = 0;
    for (int i = 0; i < m; ++i) {
        auto& p = circles[i];
        // A covered boundary can still cut other circles. Skip a constraint
        // only when another single constraint already implies it.
        for (int j = i+1; j < m && !p.redundant; ++j) {
            auto& q = circles[j];
            if (!q.redundant && !detail::intersect(p,q)) return 0;
        }
        if (!p.redundant && p.lo < p.hi) sum += p.contribution(normal);
    }
    return std::clamp(sum, 0.0, 1.0);
}

} // namespace halo
#endif
