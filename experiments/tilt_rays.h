#ifndef LEONARDO_EXPERIMENTS_TILT_RAYS_H
#define LEONARDO_EXPERIMENTS_TILT_RAYS_H

#include "tilt.h"
#include <cstddef>
#include <limits>

namespace tilt::rays {

class Sampler {
    struct Blocker {
        V centre, plane, local_u, local_v;
        double offset;

        bool hit(V ray) const {
            // Plane faces along centre, so 0 < t = offset / denom < 1
            // exactly when denom > offset. This also skips parallel rays.
            const double denom = dot(plane, ray);
            if (denom <= offset) return false;
            const V delta = ray * (offset / denom) - centre;
            return std::abs(dot(local_u, delta)) <= 1.0 &&
                   std::abs(dot(local_v, delta)) <= 1.0;
        }
    };

    Quad light_; // receiver-relative centre
    V normal_;
    double weight_;
    std::array<Blocker, 4> blocks_{};
    std::size_t count_;

    static void check_point(V p) {
        if (!(std::abs(p.x) <= 100 && std::abs(p.y) <= 100 && std::abs(p.z) <= 100))
            throw std::invalid_argument("Point outside scene bounds");
    }

    static V checked_cross(const Quad& q, V centre) {
        const V n = cross(q.u, q.v);
        // Fused multiply-add can leave a residual even for identical edges.
        // Scale the roundoff checks to the inputs so small quads still work.
        constexpr double eps = 8 * std::numeric_limits<double>::epsilon();
        if (std::hypot(n.x, n.y, n.z) <= eps * norm(q.u) * norm(q.v))
            throw std::invalid_argument("Degenerate parallelogram");
        const double scale = std::abs(n.x * centre.x) + std::abs(n.y * centre.y)
                           + std::abs(n.z * centre.z);
        if (std::abs(dot(n, centre)) <= eps * scale)
            throw std::invalid_argument("Receiver in quad plane");
        return n;
    }

    double sample(double a, double b, std::size_t count) const {
        const V ray = light_.c + light_.u * (2*a - 1) + light_.v * (2*b - 1);
        const double facing = dot(normal_, ray);
        if (facing <= 0) return 0;
        for (std::size_t i = 0; i < count; ++i)
            if (blocks_[i].hit(ray)) return 0;

        // Each cosine contributes a factor 1/r, in addition to inverse square.
        const double r2 = dot(ray, ray);
        return weight_ * facing / (r2 * r2);
    }

public:
    explicit Sampler(const Scene& s)
        : light_{s.light.c - s.point, s.light.u, s.light.v},
          normal_(s.normal), count_(s.blocks.size()) {
        if (count_ > blocks_.size())
            throw std::invalid_argument("Too many blockers");
        check_point(s.point);
        if (!(std::abs(dot(normal_, normal_) - 1) <= 1e-9))
            throw std::invalid_argument("Expected unit receiver normal");

        double bottom = s.light.c.z;
        for (V p : s.light.corners()) {
            check_point(p);
            if (p.z <= s.point.z)
                throw std::invalid_argument("Light must be above receiver");
            bottom = std::min(bottom, p.z);
        }
        // The area Jacobian is 4|u x v|. Multiplying by the absolute
        // light cosine cancels |u x v| and leaves a constant numerator.
        weight_ = 4 * std::abs(dot(checked_cross(s.light, light_.c), light_.c));

        for (std::size_t i = 0; i < count_; ++i) {
            const Quad& q = s.blocks[i];
            for (V p : q.corners()) {
                check_point(p);
                if (p.z <= s.point.z || p.z >= bottom)
                    throw std::invalid_argument("Blocker outside supported depth range");
            }
            const V c = q.c - s.point;
            const V n = checked_cross(q, c);
            const double d = dot(n, c);
            // Dual basis extracts coefficients of the two half-edges even
            // when they are skew. Orient the plane only after forming it.
            const double inv_area = 1 / std::hypot(n.x, n.y, n.z);
            const V dual = (n * inv_area) * inv_area;
            blocks_[i] = {c, d < 0 ? n * -1 : n, cross(q.v, dual),
                          cross(dual, q.u), std::abs(d)};
        }
    }

    double operator()(double a, double b) const { return sample(a, b, count_); }
    double clear(double a, double b) const { return sample(a, b, 0); }
};

inline double midpoint(const Scene& s, int side) {
    if (side <= 0) throw std::invalid_argument("Expected positive grid size");
    const Sampler sampler(s);
    double sum = 0;
    for (int j = 0; j < side; ++j) {
        const double b = (j + 0.5) / side;
        double row = 0;
        for (int i = 0; i < side; ++i)
            row += sampler((i + 0.5) / side, b);
        sum += row;
    }
    return sum / (double(side) * side);
}

} // namespace tilt::rays

#endif
