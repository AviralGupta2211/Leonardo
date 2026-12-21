// Direct solid-angle GGX reference for a unit-radiance spherical light.
#ifndef LEONARDO_EXPERIMENTS_FLUX_NATIVE_H
#define LEONARDO_EXPERIMENTS_FLUX_NATIVE_H

#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace flux_native {
namespace detail {

constexpr double pi = 3.14159265358979323846;
using Vec = std::array<double, 3>;

inline Vec unit(const Vec& a) {
    const double n = std::hypot(a[0], a[1], a[2]);
    if (!(std::abs(n - 1) <= 1e-7))
        throw std::invalid_argument("expected a unit direction");
    return {a[0] / n, a[1] / n, a[2] / n};
}

struct Node {
    double t = 0, w = 0;
    // Cache the unsplit band's mapping for reuse across pixels.
    double a = std::sin(t*pi/2), b = std::cos(t*pi/2);
};

// Gauss-Legendre on [0, 1]. Solve only for nonnegative roots.
inline std::vector<Node> rule(int n) {
    std::vector<Node> nodes(n);
    for (int i = 0; i < (n + 1) / 2; ++i) {
        double x = std::cos(pi * (i + 0.75) / (n + 0.5));
        for (int iteration = 0; ; ++iteration) {
            double p = 1, prev = 0;
            for (int j = 1; j <= n; ++j) {
                const double next = ((2*j - 1)*x*p - (j - 1)*prev) / j;
                prev = p;
                p = next;
            }
            const double dp = n * (prev - x*p) / (1 - x*x);
            const double step = p / dp;
            if (std::abs(step) < 2e-16 || iteration == 16) {
                const double w = 1 / ((1 - x*x)*dp*dp);
                nodes[i] = {(1 - x)/2, w};
                nodes[n - 1 - i] = {(1 + x)/2, w};
                break;
            }
            x -= step;
        }
    }
    return nodes;
}

struct Rules {
    std::vector<Node> coarse, fine;
    explicit Rules(int n) : coarse(rule(n)), fine(rule(n + 8)) {}
};

inline const Rules& rules(int order) {
    if (order == 16) {
        static const Rules standard(16);
        return standard;
    }
    thread_local Rules other(order);
    if (int(other.coarse.size()) != order) other = Rules(order);
    return other;
}

// x,y are the horizontal coordinates of the rim, so x=s*cos(limit),
// y=s*sin(limit). The arc is centered at offset relative to the mirror.
struct Arc {
    double co, so;  // cos(offset), |sin(offset)|

    double integral(double x, double y, double s, double k, double peak) const {
        const double limit = std::atan2(y, x);
        if (peak == 0) return 2 * limit;
        if (k == 1) return 2 * limit * (1 + peak) * (1 + peak);

        // tan(phi/2) = k tan(q) turns the azimuth integrand into
        // dphi + 2 k peak (2 + peak b) dq, b = cos²(q) + k² sin²(q).
        // Dot and cross of (k cos(phi/2), sin(phi/2)) at the two ends,
        // scaled by 2s, give the oriented q span, even across the seam.
        double diff = x - s*co;
        const double sum = x + s*co;
        // Factor x² - (s cos(offset))² near a mirror crossing.
        if (std::abs(sum) > s)
            diff = (s*so - y) * (s*so + y) / sum;
        const double k2 = k*k;
        const double dot = diff + k2*sum, cross = 2*k*y;

        // Integral of b = ((1+k²) span + (1-k²) sin(span) cos(q0+q1))/2.
        double span, b;
        if (cross < dot/16) {
            // For short arcs the terms can nearly cancel. Write atan(t)
            // as h*(1+2p), h=t/(1+t²), and combine the leading terms
            // algebraically. The omitted term in p is at most t^12/143.
            const double t = cross/dot, z = t*t, h = t/(1 + z);
            const double p = z*(1./3 - z*(1./15 - z*(1./35 - z*(1./63 - z/99))));
            span = h*(1 + 2*p);
            b = h*((1 + k2)*p + k2*(2*x/dot));
        } else {
            span = std::atan2(cross, dot);
            const double product = cross * (k2*sum - diff) / (dot*dot + cross*cross);
            b = 0.5 * ((1 + k2)*span + (1 - k2)*product);
        }
        return 2 * (limit + k * peak * (2*span + peak*b));
    }
};

// Use sin²(theta) to smooth both tangencies of a partial ring band.
// Compare two rules per panel and bisect the largest error first. A
// band-wide budget avoids chasing negligible tails of a sharp highlight.
template<class Sample>
inline double band(double low, double height, double nv, double sv,
                   double alpha, const Rules& quadrature, Sample sample) {
    if (height <= 0) return 0;
    struct Panel { double lo, hi, value, error; };
    Panel panels[64];
    int count = 0;
    double total = 0, error = 0;
    auto add = [&](double lo, double hi) {
        if (hi <= lo) return;
        auto estimate = [&](const std::vector<Node>& nodes) {
            double sum = 0;
            for (const auto& node : nodes) {
                double a = node.a, b = node.b;
                if (lo != 0 || hi != pi/2) {
                    const double theta = lo + (hi - lo)*node.t;
                    a = std::sin(theta);
                    b = std::cos(theta);
                }
                sum += node.w * (2*a*b) * sample(low + height*(a*a), a*a, b*b);
            }
            return (hi - lo)*sum;
        };
        const double coarse = estimate(quadrature.coarse);
        const double value = estimate(quadrature.fine);
        const double err = std::abs(value - coarse);
        panels[count++] = {lo, hi, value, err};
        total += value;
        error += err;
    };

    // A narrow mirror lobe can otherwise fall between both sets of nodes.
    // Broad lobes start with just one panel and refine on demand.
    const double width = alpha * (sv + alpha);
    double last = 0;
    if (width < height || alpha < height || nv < height) {
        double cuts[] = {alpha, nv - width, nv, nv + width};
        std::sort(cuts, cuts + 4);
        for (double mu : cuts) {
            if (mu <= low || mu >= low + height) continue;
            const double next = std::asin(std::sqrt(std::min(1.0, (mu - low)/height)));
            add(last, next);
            last = next;
        }
    }
    add(last, pi/2);
    while (count < 64 && error > 5e-13 * total) {
        auto worst = std::max_element(panels, panels + count,
            [](const Panel& a, const Panel& b) { return a.error < b.error; });
        const Panel old = *worst;
        *worst = panels[--count];
        total -= old.value;
        error -= old.error;
        const double mid = (old.lo + old.hi)/2;
        add(old.lo, mid);
        add(mid, old.hi);
    }
    return height * total;
}

} // namespace detail

// Unit directions away from the surface, +Z normal, radius = R/d,
// perceptual roughness in [0.1, 1]. Unit Fresnel, separable Smith.
// order in [1, 256] sets the base elevation rule size. Each panel uses
// order+8 for its value. The error estimate guides up to 64 panels per band.
inline double evaluate(const std::array<double, 3>& v, const std::array<double, 3>& axis,
                       double radius, double rough, int order = 16) {
    using detail::pi;
    const auto eye = detail::unit(v), light = detail::unit(axis);
    const double vx = eye[0], vy = eye[1], nv = eye[2];
    const double ax = light[0], ay = light[1], nz = light[2];
    if (!(nv > 0 && radius > 0 && radius < 1 && rough >= 0.1 && rough <= 1))
        throw std::invalid_argument("invalid view, radius or roughness");
    if (order < 1 || order > 256)
        throw std::invalid_argument("expected order in [1, 256]");
    if (nz <= -radius) return 0;

    const auto& rules = detail::rules(order);
    const double sv = std::hypot(vx, vy), sa = std::hypot(ax, ay);
    const double alpha = rough*rough, a2 = alpha*alpha;
    const double factor = a2 / (2*pi*(nv + std::sqrt(nv*nv + a2*sv*sv)));

    auto ring = [&](double mu, double s, auto azimuth) {
        // GGX denominator for unnormalized H = V+L is
        // H.z²*d + 4 sv s sin²(phi/2). Rationalize sv-s near grazing.
        const double hz = mu + nv;
        const double delta = hz < 1 ? (mu - nv)/(s + sv) : (sv - s)/hz;
        const double d = a2 + delta*delta;
        const double k = hz * std::sqrt(d / (hz*hz*d + 4*sv*s));
        const double g1 = 2*mu / (mu + std::sqrt(mu*mu + a2*s*s));
        return g1 * azimuth(k, (1 - a2)/d);
    };

    const double c = std::sqrt((1 - radius)*(1 + radius));
    const double half = sa*radius, top = nz*c + half;
    const double top_x = sa*c - nz*radius;
    double result = 0;
    if (half > 0) {
        // Rim elevations nz*c +/- half, clipped at mu=0. Factor the
        // difference of squares for caps almost tangent to the horizon.
        const double low = nz >= radius ? (nz - radius)*(nz + radius)/top : 0;
        const double height = nz >= radius ? 2*half :
            (nz < 0 ? (radius + nz)*(radius - nz)/(half - nz*c) : top);
        const double fraction = std::min(1.0, height/(2*half));
        const double scale = sv > 0 ? sv*sa : 1;
        const detail::Arc arc{-(vx*ax + vy*ay)/scale, std::abs(vx*ay - vy*ax)/scale};
        result = detail::band(low, height, nv, sv, alpha, rules,
            [&](double mu, double u, double t) {
                const double down = fraction*t, up = u + (1 - fraction)*t;
                const double x = top_x + 2*nz*radius*down;
                const double y = 2*radius*std::sqrt(down*up);
                const double s = std::sqrt(x*x + y*y);
                return ring(mu, s, [&](double k, double peak) {
                    return arc.integral(x, y, s, k, peak);
                });
            });
    }
    if (sa < radius && nz > 0) {
        // Complete rings to the pole. 1-top can round to zero for tiny caps.
        const double height = top_x*top_x / (1 + top);
        result += detail::band(top, height, nv, sv, alpha, rules,
            [&](double mu, double, double t) {
                return ring(mu, std::sqrt(height*t*(2 - height*t)), [](double k, double peak) {
                    return 2*pi*(1 + k*peak*(2 + peak*(1 + k*k)/2));
                });
            });
    }
    return factor * result;
}

} // namespace flux_native
#endif
