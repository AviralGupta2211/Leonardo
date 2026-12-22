// Fused RGB24 comparison for the 16-pixel tiles in take_metrics.py.
// The caller owns separate buffers per take. Each shard writes disjoint rows.
// Compile without floating-point contraction and without fast math.
#include <algorithm>
#include <cstdint>
#include <cstdlib>

namespace {
inline int luma(const uint8_t* p) {
    // Pillow's RGB -> L, including rounding before the squared terms.
    return (19595 * p[0] + 38470 * p[1] + 7471 * p[2] + 32768) >> 16;
}
}

extern "C" int assay_band(const uint8_t* a, const uint8_t* b, int w, int h,
                          int begin, int end, int16_t* history, double* ssim,
                          uint64_t* totals) {
    if (!((w == 640 && h == 360) || (w == 1280 && h == 720) ||
          (w == 1920 && h == 1080)) || begin < 0 || end <= begin ||
          end > (h + 15) / 16 || !a || !b || !history || !ssim || !totals) {
        return -1;
    }
    // 0-2: RGB, luma and residual-change L1. 3,4: peak value and RGB tile index.
    // 5-260 and 261-516: the two luma histograms.
    std::fill_n(totals, 517, uint64_t(0));
    totals[4] = static_cast<uint64_t>(begin * (w / 16) * 3);
    constexpr double c1 = 6.502500000000001, c2 = 58.522499999999994;
    for (int row = begin; row < end; ++row) {
        const int stop = std::min(h, row * 16 + 16);
        const int n = (stop - row * 16) * 16;
        for (int x = 0; x < w; x += 16) {
            const int tile = row * (w / 16) + x / 16;
            // Each unsigned sum fits within 24 bits even for 256 white pixels.
            int rgb[3] = {};
            int sa = 0, sb = 0, saa = 0, sbb = 0, sdd = 0, l1 = 0, dt = 0;
            for (int y = row * 16; y < stop; ++y) {
                for (int i = y * w + x; i < y * w + x + 16; ++i) {
                    const auto* p = a + 3 * i;
                    const auto* q = b + 3 * i;
                    for (int k = 0; k < 3; ++k)
                        rgb[k] += std::abs(int(q[k]) - p[k]);
                    const int u = luma(p), v = luma(q), d = v - u;
                    ++totals[5 + u];
                    ++totals[261 + v];
                    sa += u;
                    sb += v;
                    saa += u * u;
                    sbb += v * v;
                    sdd += d * d;
                    l1 += std::abs(d);
                    dt += std::abs(d - history[i]);
                    history[i] = static_cast<int16_t>(d);
                }
            }
            totals[1] += l1;
            totals[2] += dt;
            for (int k = 0; k < 3; ++k) {
                totals[0] += rgb[k];
                const auto value = static_cast<uint64_t>((rgb[k] + n / 2) / n);
                if (value > totals[3]) {
                    totals[3] = value;
                    totals[4] = 3 * tile + k;
                }
            }
            const double u = double(sa) / n, v = double(sb) / n;
            const double variance = (double(saa) / n - u * u) + (double(sbb) / n - v * v);
            const double residual = double(sdd) / n - (u - v) * (u - v);
            const double luminance = (2 * u * v + c1) / (u * u + v * v + c1);
            ssim[tile] = luminance * ((variance - residual + c2) / (variance + c2));
        }
    }
    return 0;
}
