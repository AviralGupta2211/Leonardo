#ifndef LEONARDO_EXPERIMENTS_SHADOW_ORACLE_H
#define LEONARDO_EXPERIMENTS_SHADOW_ORACLE_H

#include <algorithm>
#include <cassert>

// Include after the global Rect, Block and Shot definitions. At most six blockers.
inline double exact_visibility(const Shot& s, double x, double y) {
    assert(s.blocks.size() <= 6);
    const Rect& light = s.light;
    Rect clipped[6];
    double edges[12];
    int n = 0;
    for (const Block& block : s.blocks) {
        // A ray reaches the blocker at z / height along the segment.
        // Invert that interpolation to find its footprint on the aperture.
        const double scale = s.height / block.z;
        const Rect& b = block.bounds;
        const double x0 = std::max(light.x0, x + (b.x0 - x) * scale);
        const double x1 = std::min(light.x1, x + (b.x1 - x) * scale);
        if (x0 >= x1) continue;
        const double y0 = std::max(light.y0, y + (b.y0 - y) * scale);
        const double y1 = std::min(light.y1, y + (b.y1 - y) * scale);
        if (y0 >= y1) continue;
        clipped[n] = {x0, y0, x1, y1};
        edges[2 * n] = x0;
        edges[2 * n + 1] = x1;
        ++n;
    }

    if (n == 0) return 1.0;
    const double width = light.x1 - light.x0;
    const double height = light.y1 - light.y0;
    if (n == 1) {
        const Rect& r = clipped[0];
        return 1.0 - ((r.x1 - r.x0) / width) * ((r.y1 - r.y0) / height);
    }

    // Between consecutive x edges the active set is constant. Sorting by
    // lower y once lets each slab merge its active intervals in one pass.
    // Insertion sort needs only one temporary for these tiny arrays.
    const auto sort_by = [](auto* items, int size, auto key) {
        for (int i = 1; i < size; ++i) {
            const auto item = items[i];
            int j = i;
            while (j > 0 && key(items[j - 1]) > key(item)) {
                items[j] = items[j - 1];
                --j;
            }
            items[j] = item;
        }
    };
    sort_by(edges, 2 * n, [](double edge) { return edge; });
    sort_by(clipped, n, [](const Rect& r) { return r.y0; });
    double visible = ((edges[0] - light.x0) + (light.x1 - edges[2 * n - 1])) / width;
    for (int i = 1; i < 2 * n; ++i) {
        const double left = edges[i - 1], right = edges[i];
        if (left == right) continue;
        // Sum gaps in the union directly to preserve small visible slivers.
        double top = light.y0, gap = 0.0;
        for (int j = 0; j < n; ++j) {
            const Rect& r = clipped[j];
            if (r.x1 <= left || r.x0 >= right) continue;
            if (r.y0 > top) gap += r.y0 - top;
            top = std::max(top, r.y1);
        }
        gap += light.y1 - top;
        visible += ((right - left) / width) * (gap / height);
    }
    return std::clamp(visible, 0.0, 1.0);
}

inline double ray_visibility(const Shot& s, double x, double y, int side) {
    assert(s.blocks.size() <= 6 && side > 0);
    if (s.blocks.empty()) return 1.0;
    const double dx = (s.light.x1 - s.light.x0) / side;
    const double dy = (s.light.y1 - s.light.y0) / side;
    const int n = static_cast<int>(s.blocks.size());
    double t[6];
    for (int k = 0; k < n; ++k) t[k] = s.blocks[k].z / s.height;

    long long hits = 0;
    for (int row = 0; row < side; ++row) {
        // Direct segment tests share the y coordinate across a sample row.
        const double ly = s.light.y0 + (row + 0.5) * dy;
        int active[6], count = 0;
        for (int k = 0; k < n; ++k) {
            const double by = y + (ly - y) * t[k];
            const Rect& b = s.blocks[k].bounds;
            if (b.y0 <= by && by <= b.y1) active[count++] = k;
        }
        if (count == 0) continue;
        for (int col = 0; col < side; ++col) {
            const double lx = s.light.x0 + (col + 0.5) * dx;
            for (int j = 0; j < count; ++j) {
                const int k = active[j];
                const double bx = x + (lx - x) * t[k];
                const Rect& b = s.blocks[k].bounds;
                if (b.x0 <= bx && bx <= b.x1) {
                    ++hits;
                    break;
                }
            }
        }
    }
    const long long total = static_cast<long long>(side) * side;
    return static_cast<double>(total - hits) / static_cast<double>(total);
}

#endif
