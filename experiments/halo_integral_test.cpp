#include "halo_integral.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>

using halo::V;
using halo::Cap;
using halo::cross;
using halo::dot;
using halo::unit;
using Caps = std::vector<Cap>;

constexpr double pi = 3.14159265358979323846;
constexpr V X{1,0,0}, Y{0,1,0}, Z{0,0,1};

static V polar(double theta, double phi = 0) {
    return {std::sin(theta)*std::cos(phi), std::sin(theta)*std::sin(phi), std::cos(theta)};
}

static double evaluate(Cap light, const Caps& b, V n = Z) {
    return halo::irradiance(n, light, b.data(), static_cast<int>(b.size()));
}

static void check(const char* name, double value, double expected, double tolerance = 5e-14) {
    if (!(value >= 0 && value <= 1 && std::abs(value-expected) <= tolerance)) {
        std::fprintf(stderr, "%s: got %.17g expected %.17g (tol %g)\n",
                     name, value, expected, tolerance);
        std::exit(1);
    }
}

// Independent numerical reference in the frame n = Z. At fixed z, split
// the latitude at all cap crossings and test rays in the open sectors.
namespace reference {
static double width(double z, const Caps& caps) {
    double angles[36] = {-pi, pi};
    int count = 2;
    const double r = std::sqrt(1-z*z);
    for (Cap cap : caps) {
        const V a = cap.axis;
        const double t = cap.cosine-a.z*z, s = r*std::hypot(a.x,a.y);
        if (std::abs(t) >= s) continue;
        const double center = std::atan2(a.y,a.x), half = std::acos(t/s);
        angles[count++] = std::remainder(center-half, 2*pi);
        angles[count++] = std::remainder(center+half, 2*pi);
    }
    std::sort(angles, angles+count);
    double sum = 0;
    for (int j = 1; j < count; ++j) {
        const double phi = (angles[j-1]+angles[j])/2;
        const V w{r*std::cos(phi),r*std::sin(phi),z};
        if (dot(w,caps[0].axis) < caps[0].cosine) continue;
        bool hit = false;
        for (size_t i = 1; i < caps.size(); ++i)
            if (dot(w,caps[i].axis) > caps[i].cosine) { hit = true; break; }
        if (!hit) sum += angles[j]-angles[j-1];
    }
    return sum;
}

// Split quadrature at extrema in z and at changes in crossing order.
// Solve the two plane equations for a line, then intersect the unit sphere.
static std::vector<double> levels(const Caps& caps) {
    std::vector<double> zs{0,1};
    auto add = [&](double z) { if (z > 0 && z < 1) zs.push_back(z); };
    for (size_t i = 0; i < caps.size(); ++i) {
        const auto [a,c] = caps[i];
        const double extent = std::sqrt(1-c*c)*std::hypot(a.x,a.y);
        add(c*a.z-extent);
        add(c*a.z+extent);
        for (size_t j = 0; j < i; ++j) {
            const auto [b,d] = caps[j];
            const V v = cross(a,b);
            const double vv = dot(v,v);
            if (vv == 0) continue;
            const V p = cross(b*c-a*d,v)/vv;
            if (dot(p,p) > 1) continue;
            const double dz = v.z*std::sqrt((1-dot(p,p))/vv);
            add(p.z-dz);
            add(p.z+dz);
        }
    }
    std::sort(zs.begin(),zs.end());
    return zs;
}

static double integrate(Cap light, const Caps& blockers, int order) {
    Caps caps{light};
    caps.insert(caps.end(),blockers.begin(),blockers.end());
    const auto zs = levels(caps);
    double sum = 0;
    // Gauss-Legendre in t with z = mid + half*sin(pi*t/2). This change
    // of variables smooths square-root endpoints in the sector widths.
    for (int k = 0; k < order; ++k) {
        double t = std::cos(pi*(k+0.75)/(order+0.5)), deriv = 0;
        for (int iter = 0; iter < 8; ++iter) {
            double p = 1, q = 0;
            for (int j = 1; j <= order; ++j) {
                const double next = ((2*j-1)*t*p-(j-1)*q)/j;
                q = p;
                p = next;
            }
            deriv = order*(q-t*p)/(1-t*t);
            t -= p/deriv;
        }
        const double offset = std::sin(pi*t/2);
        const double weight = std::cos(pi*t/2)/((1-t*t)*deriv*deriv);
        for (size_t j = 1; j < zs.size(); ++j) {
            const double half = (zs[j]-zs[j-1])/2;
            if (half < 1e-15) continue;
            const double z = zs[j-1] + half*(1+offset);
            sum += weight*half*z*width(z,caps);
        }
    }
    return sum;
}
} // namespace reference

static void analytic() {
    const Cap sky{Z,0}, disk{Z,0.6}, half{X,0};
    check("sky", halo::irradiance(Z,sky,nullptr,0), 1);
    check("back", evaluate({-Z,0},{}), 0);
    check("point", evaluate({Z,1},{}), 0);
    check("disk", evaluate(disk,{{Z,1},{-Z,0}}), 0.64);
    check("annulus", evaluate(disk,{{Z,0.8},{Z,0.9},{Z,0.8}}), 0.28);
    check("covered", evaluate(disk,{{Z,0.5}}), 0);
    check("coincident", evaluate(disk,{disk}), 0);
    check("same as horizon", evaluate(half,{sky}), 0);
    check("reverse horizon", evaluate(half,{{-Z,0}}), 0.5);
    check("opposite hemispheres", evaluate(sky,{half,{-X,0}}), 0);
    check("quarter", evaluate(sky,{half,{Y,0}}), 0.25);
    check("horizon", evaluate({X,0.6},{}), (std::acos(0.6)-0.48)/pi);
    check("16 duplicates", evaluate(disk,Caps(16,half)), 0.32);
    check("band", evaluate(sky,{{X,0.6},{-X,0.6}}), 1-2*(std::acos(0.6)-0.48)/pi);
    check("horizon tangent", evaluate({{0.6,0,0.8},0.6},{}), 0.64*0.8);
    check("below tangent", evaluate({{0.6,0,-0.8},0.6},{}), 0);
    for (double delta : {-1e-10,0.,1e-10}) {
        const Cap inner{polar(0.3+delta),std::cos(0.2)};
        const Cap outer{polar(0.7+delta),std::cos(0.2)};
        const Cap l{Z,std::cos(0.5)};
        const double total = std::pow(std::sin(0.5),2);
        check("internal contact", evaluate(l,{inner}), total-inner.axis.z*std::pow(std::sin(0.2),2));
        check("external contact", evaluate(l,{outer}), total);
        check("blockers touching", evaluate(sky,{{Z,std::cos(0.5)},outer}),
              1-total-outer.axis.z*std::pow(std::sin(0.2),2));
    }
    for (double angle : {0.,1e-12,0.3,1.5,2.2,pi-1e-8,pi}) {
        const V a = polar(angle,1.234);
        check("hemisphere", evaluate({a,0},{}), (1+a.z)/2);
        check("complement", evaluate(sky,{{a,0}}), (1-a.z)/2);
        check("spherical wedge", evaluate(sky,{half,{{std::cos(angle),std::sin(angle),0},0}}),
              (pi-angle)/(2*pi));
    }
    for (int count : {-1,1,17}) {
        Cap b[17]{};
        try { (void)halo::irradiance(Z,sky,count == 1 ? nullptr : b,count); }
        catch (const std::invalid_argument&) { continue; }
        std::exit(1);
    }
}

// Perturbations at the scale of unit-vector rounding should not change
// whole arcs. Compare the perturbed union to its known limiting cap.
static void clustered() {
    std::mt19937 rng(783);
    auto d = [&]() { return rng()/2147483648.0-1; };
    auto axis = [&]() { return unit({d(),d(),d()}); };
    for (int k = 0; k < 1024; ++k) {
        const V n = axis(), a = axis(), v = unit(cross(a,axis()));
        const Cap sky{n,0};
        Caps b;
        for (int i = 1; i <= 8; ++i) {
            const double r = i*0.18;
            b.push_back({unit(a*std::cos(r)+v*std::sin(r)),std::cos(r)});
        }
        // Eight nested circles tangent at the same point a.
        check("multiple contact",evaluate(sky,b,n),evaluate(sky,{b.back()},n));
        const Cap one{a,0.5+0.5*d()};
        for (auto& cap : b)
            cap = {unit(a+axis()*1e-16),std::clamp(one.cosine+d()*1e-16,0.,1.)};
        check("almost coincident",evaluate(sky,b,n),evaluate(sky,{one},n));
        check("almost covered",evaluate(one,b,n),0);
    }
}

static int cases = 0;
static double max_error = 0;
static void compare(Cap light, Caps b) {
    const double exact = evaluate(light,b);
    double coarse = reference::integrate(light,b,48);
    double fine = reference::integrate(light,b,96);
    constexpr double tolerance = 5e-13;
    for (int order = 192; order <= 1536 && std::abs(fine-coarse) > 1e-13; order *= 2) {
        coarse = fine;
        fine = reference::integrate(light,b,order);
    }
    ++cases;
    if (std::abs(fine-coarse)>tolerance || std::abs(fine-exact)>tolerance)
        std::fprintf(stderr,"case %d: %.17g %.17g %.17g\n",cases,exact,coarse,fine);
    max_error = std::max(max_error,std::abs(fine-exact));
    check("quadrature convergence",coarse,fine,tolerance);
    check("numerical reference",exact,fine,tolerance);
    std::reverse(b.begin(),b.end());
    check("order",evaluate(light,b),exact,1e-13);
    // Rotate the entire configuration, including the horizon.
    const V n = unit({-2,3,5}), u = unit(cross(n,X)), v = cross(n,u);
    auto rotate = [&](V w) { return u*w.x+v*w.y+n*w.z; };
    light.axis = rotate(light.axis);
    for (auto& cap : b) cap.axis = rotate(cap.axis);
    check("rotation",evaluate(light,b,n),exact,1e-13);
}

int main() {
    analytic();
    clustered();
    compare({X,0.4},{{Y,0},{-Z,0},{X,0.6},{X,0.6}});
    compare({Z,0},{{X,0},{Y,0},{unit(X+Y),0},{unit(X-Y),0}});
    compare({Z,0.05},{{X,0.03},{-X,0.03},{Y,0.04},{-Y,0.04}});
    compare({Z,0},{{polar(0.4),0.6},{polar(0.4+1e-10),0.6}});
    compare({polar(1.2),0.5},{{polar(1.2+1e-9),0.5}});
    Caps ring;
    for (int j = 0; j < 16; ++j) ring.push_back({polar(0.8,j*pi/8),std::cos(0.23)});
    compare({Z,0},ring);
    compare({polar(1.15),0.24},ring);
    std::mt19937 rng(62035);
    auto uniform = [&]() { return rng()/4294967296.0; };
    for (int i = 0; i < 714; ++i) {
        const double theta = 2.3*uniform();
        Cap light{polar(theta,2*pi*uniform()),uniform()};
        Caps b;
        for (int j = 0; j < i%17; ++j) {
            const double angle = std::acos(2*uniform()-1);
            const V a = polar(angle,2*pi*uniform());
            if (i%3 == 0) b.push_back({a,uniform()});
            else if (i%3 == 1) b.push_back({a,0.72+0.28*uniform()});
            else b.push_back({unit(light.axis+a*0.65),0.85+0.15*uniform()});
        }
        compare(light,b);
    }
    std::printf("%d slice comparisons, max absolute difference %.9g\n",cases,max_error);
}
