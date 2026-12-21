// Direct irradiance from a parallel, unit-radiance rectangle. No BRDF factor.
// As in shadow_area.h, assume a valid Shot with 0 < block.z < s.height.
#ifndef LEONARDO_EXPERIMENTS_IRRADIANCE_ORACLE_H
#define LEONARDO_EXPERIMENTS_IRRADIANCE_ORACLE_H

#include "shadow_area.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace irradiance_oracle_detail {

constexpr int max_blocks = 6;

// In receiver-relative coordinates divided by H, the area element cancels
// the remaining H^-2. The kernel is div((u,v) / (2 * (1 + u*u + v*v))).
// Flux along an edge of constant coordinate c, with positive axis normal.
inline double edge_flux(double c, double lo, double hi) {
    const double q2 = 1.0 + c*c;
    const double q = std::sqrt(q2);
    // atan(hi/q) - atan(lo/q) in [0, pi], even when the edge crosses zero.
    const double angle = std::atan2(q * (hi - lo), q2 + lo*hi);
    return 0.5 * (c / q) * angle;
}

inline double gap_flux(double left, double bottom, double right, double top) {
    // Outward normals point in the negative direction on left and bottom.
    return (edge_flux(right, bottom, top) - edge_flux(left, bottom, top))
         + (edge_flux(top, left, right) - edge_flux(bottom, left, right));
}

} // namespace irradiance_oracle_detail

inline double exact_irradiance(const Shot& s, double x, double y) {
    using namespace irradiance_oracle_detail;
    if (s.blocks.size() > max_blocks) throw std::invalid_argument("Too many blockers");

    // A ray has the same horizontal displacement per unit height at every
    // plane. Divide light offsets by H and blocker offsets by their own z.
    const Rect light{(s.light.x0 - x) / s.height, (s.light.y0 - y) / s.height,
                     (s.light.x1 - x) / s.height, (s.light.y1 - y) / s.height};
    Rect clipped[max_blocks];
    double edges[2 + 2 * max_blocks] = {light.x0, light.x1};
    int count = 0;
    for (const Block& b : s.blocks) {
        const Rect r{std::max(light.x0, (b.bounds.x0 - x) / b.z),
                     std::max(light.y0, (b.bounds.y0 - y) / b.z),
                     std::min(light.x1, (b.bounds.x1 - x) / b.z),
                     std::min(light.y1, (b.bounds.y1 - y) / b.z)};
        if (r.x0 >= r.x1 || r.y0 >= r.y1) continue;
        edges[2 + 2*count] = r.x0;
        edges[3 + 2*count] = r.x1;
        // Keep lower y endpoints ordered for all slabs.
        int j = count;
        while (j > 0 && clipped[j-1].y0 > r.y0) {
            clipped[j] = clipped[j-1];
            --j;
        }
        clipped[j] = r;
        ++count;
    }

    const int end = 2 + 2*count;
    std::sort(edges, edges + end);
    double sum = 0.0;
    for (int i = 1; i < end; ++i) {
        const double left = edges[i-1], right = edges[i];
        if (left == right) continue;
        // Every active rectangle spans this slab. Advance past the union of
        // its blocked intervals, integrating only the gaps, including the tail.
        double bottom = light.y0;
        for (int j = 0; j < count; ++j) {
            const Rect& r = clipped[j];
            if (r.x1 <= left || r.x0 >= right) continue;
            if (bottom < r.y0) sum += gap_flux(left, bottom, right, r.y0);
            bottom = std::max(bottom, r.y1);
        }
        if (bottom < light.y1) sum += gap_flux(left, bottom, right, light.y1);
    }
    return sum;
}

inline double ray_irradiance(const Shot& s, double x, double y, int side) {
    if (s.blocks.size() > irradiance_oracle_detail::max_blocks || side <= 0)
        throw std::invalid_argument("Invalid irradiance sampling parameters");

    const double du = (s.light.x1 - s.light.x0) / side;
    const double dv = (s.light.y1 - s.light.y0) / side;
    double sum = 0.0;
    for (int j = 0; j < side; ++j) {
        const double dy = s.light.y0 + (j + 0.5) * dv - y;
        for (int i = 0; i < side; ++i) {
            const double dx = s.light.x0 + (i + 0.5) * du - x;
            bool blocked = false;
            for (const Block& b : s.blocks) {
                const double t = b.z / s.height;
                const double bx = x + t * dx, by = y + t * dy;
                if (b.bounds.x0 <= bx && bx <= b.bounds.x1 &&
                    b.bounds.y0 <= by && by <= b.bounds.y1) {
                    blocked = true;
                    break;
                }
            }
            if (!blocked) {
                const double ux = dx / s.height, uy = dy / s.height;
                const double r2 = 1 + ux*ux + uy*uy;
                sum += 1 / (r2*r2);
            }
        }
    }
    return sum * (du / s.height) * (dv / s.height);
}

#endif
