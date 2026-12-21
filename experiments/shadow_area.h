// Uniform area visibility on a plane. The field is a short sum of outer products.
// All coordinates are in metres. No cosine, distance, BSDF or bounce terms here.
#ifndef LEONARDO_SHADOW_AREA_H
#define LEONARDO_SHADOW_AREA_H

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <vector>

struct Rect { double x0, y0, x1, y1; };
struct Block { Rect bounds; double z; };
struct Shot { Rect light; double height; std::vector<Block> blocks; };

namespace shadow {

inline void check(const Shot& s, Rect view, int w, int h) {
    auto valid = [](Rect r) {
        return r.x0 < r.x1 && r.y0 < r.y1 && std::isfinite(r.x1-r.x0)
            && std::isfinite(r.y1-r.y0);
    };
    if (!valid(view) || !valid(s.light) || !std::isfinite(s.height) || s.height <= 0
            || s.blocks.size() > 6 || w < 1 || w > 8192 || h < 1 || h > 8192)
        throw std::invalid_argument("Unsupported shot");
    for (auto b : s.blocks)
        if (!valid(b.bounds) || !(0 < b.z && b.z < s.height)
                || !std::isfinite(s.height/b.z))
            throw std::invalid_argument("Invalid blocker");
}

inline double center(double low, double high, int i, int n) {
    return low + (high - low) * ((i + 0.5) / n);
}

struct Strip {
    std::vector<double> length;
    int first;
    int last;
};

// The intersection of any subset of the projected rectangles is rectangular.
// Its normalised 1D width depends on just one receiver coordinate.
inline Strip axis(const Shot& shot, Rect view, int n, unsigned mask, bool y_axis) {
    auto lo = [y_axis](Rect r) { return y_axis ? r.y0 : r.x0; };
    auto hi = [y_axis](Rect r) { return y_axis ? r.y1 : r.x1; };
    const double a = lo(shot.light), b = hi(shot.light);
    Strip strip{std::vector<double>(n), n, 0};
    for (int i = 0; i < n; ++i) {
        double r = center(lo(view), hi(view), i, n);
        double left = a, right = b;
        for (unsigned k = 0; k < shot.blocks.size(); ++k) {
            if (!(mask & (1U << k))) continue;
            const Block& block = shot.blocks[k];
            double ratio = shot.height / block.z;
            left = std::max(left, r + (lo(block.bounds) - r) * ratio);
            right = std::min(right, r + (hi(block.bounds) - r) * ratio);
            if (right <= left) break;
        }
        if (left < right) {
            strip.length[i] = (right-left)/(b-a);
            strip.first = std::min(i, strip.first);
            strip.last = i+1;
        }
    }
    return strip;
}

// Allocate the caller's output once. Rebuild all support intervals each frame.
// Skip empty support of a subset, since every superset is also empty.
inline void integrate(const Shot& s, Rect view, int w, int h, std::vector<double>& result) {
    check(s, view, w, h);
    result.assign(static_cast<size_t>(w)*h, 1.0);
    bool empty[64] = {};
    for (unsigned mask = 1; mask < (1U << s.blocks.size()); ++mask) {
        int sign = 1;
        for (unsigned bits = mask; bits; bits &= bits-1) {
            sign = -sign;
            if (empty[mask ^ (bits & -bits)]) {
                empty[mask] = true;
                break;
            }
        }
        if (empty[mask]) continue;
        auto xs = axis(s, view, w, mask, false);
        if (xs.first >= xs.last) {
            empty[mask] = true;
            continue;
        }
        auto ys = axis(s, view, h, mask, true);
        if (ys.first >= ys.last) {
            empty[mask] = true;
            continue;
        }
        for (int j = ys.first; j < ys.last; ++j) {
            const double scale = sign * ys.length[j];
            if (scale == 0) continue;
            double* row = result.data() + j*w;
            for (int i = xs.first; i < xs.last; ++i)
                row[i] += scale * xs.length[i];
        }
    }
    for (auto& v : result) v = std::clamp(v, 0.0, 1.0);
}
} // namespace shadow
#endif
