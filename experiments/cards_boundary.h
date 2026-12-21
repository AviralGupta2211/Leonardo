// Include after paper.cpp. Solid, opaque cards in increasing z, ground first.
#ifndef LEONARDO_EXPERIMENTS_CARDS_BOUNDARY_H
#define LEONARDO_EXPERIMENTS_CARDS_BOUNDARY_H

namespace paper::edge_light {

struct Cuts {
    double edge[2 + 2 * irradiance_oracle_detail::max_blocks];
    int count = 2;

    explicit Cuts(double start) : edge{start, start + 1} {}

    void add(double a, double b) {
        if (a > edge[0]) edge[count++] = a;
        if (b < edge[1]) edge[count++] = b;
    }

    void sort_unique() {
        std::sort(edge, edge + count);
        count = static_cast<int>(std::unique(edge, edge + count) - edge);
    }
};

template<class Layers>
RGB pixel(const Scene& s, const Layers& views, int w, int h, int i, int j) {
    Cuts xs(i), ys(j);
    const auto top = s.layers.size() - 1;
    for (std::size_t k = 1; k <= top; ++k) {
        const Screen& v = views[k];
        if (v.x1 <= i || v.x0 >= i + 1 || v.y1 <= j || v.y0 >= j + 1) continue;
        xs.add(v.x0, v.x1);
        ys.add(v.y0, v.y1);
    }
    xs.sort_unique();
    ys.sort_unique();

    double linear[3]{};
    Shot shot{s.light, 0, {}};
    shot.blocks.reserve(top);
    for (int row = 1; row < ys.count; ++row) {
        const double y0 = ys.edge[row - 1], y1 = ys.edge[row];
        for (int col = 1; col < xs.count; ++col) {
            const double x0 = xs.edge[col - 1], x1 = xs.edge[col];
            // Each card covers the whole cell or none of its interior.
            auto k = top;
            for (; k > 0; --k) {
                const Screen& v = views[k];
                if (v.x0 <= x0 && v.x1 >= x1 && v.y0 <= y0 && v.y1 >= y1) break;
            }
            const Plane& p = s.layers[k];
            shot.height = s.height - p.z;
            shot.blocks.clear();
            for (std::size_t n = k + 1; n <= top; ++n) {
                const Plane& b = s.layers[n];
                shot.blocks.push_back({b.bounds, b.z - p.z});
            }

            // Invert project() on the visible plane. Coverage is exact,
            // lighting is sampled once at the cell centroid, with y down.
            const double unit = .8 * (s.z - p.z) / w;
            const double x = s.x + .5 * (x0 + x1 - w) * unit;
            const double y = s.y + .5 * (y0 + y1 - h) * unit;
            const double gain = .34 + s.energy * exact_irradiance(shot, x, y) / pi;
            const double area = (x1 - x0) * (y1 - y0);
            for (std::size_t c = 0; c < 3; ++c)
                linear[c] += area * gain * decode(p.color[c]);
        }
    }
    RGB result{};
    for (std::size_t c = 0; c < 3; ++c)
        result[c] = encode(std::clamp(linear[c], 0., 1.));
    return result;
}

} // namespace paper::edge_light

#endif
