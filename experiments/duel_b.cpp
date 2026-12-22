#include <algorithm>
#include <cmath>

namespace {
constexpr int W = 1920, H = 1080, B = 16;
constexpr int CW = W / 4, CH = H / 4, NX = W / B, NY = (H + B - 1) / B;
using Byte = unsigned char;
using Grid = Byte[CH][CW];

// Work in display-code values, where the scorer takes its moments.
inline void luma(const Byte* rgb, Byte* y) {
    for (int x = 0; x < W; ++x, rgb += 3)
        y[x] = static_cast<Byte>((77 * rgb[0] + 150 * rgb[1] + 29 * rgb[2] + 128) >> 8);
}

void pool(const Byte (*rows)[W], Byte* cells, Byte* ranges) {
    for (int x = 0; x < CW; ++x) {
        unsigned sum = 0;
        Byte lo = 255, hi = 0;
        for (int j = 0; j < 4; ++j) {
            for (int i = 0; i < 4; ++i) {
                Byte v = rows[j][4*x+i];
                sum += v;
                lo = std::min(lo, v);
                hi = std::max(hi, v);
            }
        }
        ranges[x] = hi - lo;
        cells[x] = static_cast<Byte>((sum + 8) >> 4);
    }
}

// Bound the influence of any one cue. The score is ordinal.
inline float sat(float x, float half) { return x / (x + half); }

struct Residual { float dc2, ac2; };

template<int R>
Residual residual(const Byte* const (&cur)[4], const Grid& prev, int x, int y) {
    int s = 0, q = 0;
    for (int j = 0; j < R; ++j) {
        for (int i = 0; i < 4; ++i) {
            int d = int(cur[j][i]) - int(prev[y+j][x+i]);
            s += d;
            q += d*d;
        }
    }
    float dc = float(s) / (4*R);
    return {dc*dc, std::max(0.f, float(q) / (4*R) - dc*dc)};
}

// Search on area averages. Subtracting the patch-wide offset lets edges
// match through a lighting change. A mild offset and displacement cost
// discourages accidental matches on smooth materials.
template<int R>
float temporal(const Byte* const (&cur)[4], const Grid& prev,
               const Byte (&ranges)[4][CW], const Grid& prev_ranges,
               int x, int y, float mu, float var) {
    const Residual origin = residual<R>(cur, prev, x, y);
    Residual best = origin;
    int bx = x, by = y;
    float cost = best.ac2 + 0.35f*best.dc2;
    auto search = [&](int step) {
        int cx = bx, cy = by;
        for (int j = -1; j <= 1; ++j) {
            int yy = cy + j*step;
            if (yy < 0 || yy > CH-R) continue;
            for (int i = -1; i <= 1; ++i) {
                int xx = cx + i*step;
                if ((!i && !j) || xx < 0 || xx > CW-4) continue;
                Residual r = residual<R>(cur, prev, xx, yy);
                float c = r.ac2 + 0.35f*r.dc2 +
                          0.65f*((xx-x)*(xx-x) + (yy-y)*(yy-y));
                if (c < cost) { cost = c; best = r; bx = xx; by = yy; }
            }
        }
    };
    if (cost > 1.f) search(3);
    if (cost > 1.f) search(1);

    // Only part of inter-frame disagreement is likely to be render error.
    // SSIM separates mean error and centered error with different scales.
    float ac = sat(best.ac2, 0.24f*(var + 29.26f));
    float dc = sat(best.dc2, 0.075f*mu*mu + 24.f);
    // Area means can match even when one frame has lost all fine detail.
    // Compare 4x4 ranges at the matched position. A range is several
    // standard deviations on noise, so allow proportionately more error.
    int delta2 = 0;
    for (int j = 0; j < R; ++j) {
        for (int i = 0; i < 4; ++i) {
            int d = ranges[j][x+i] - prev_ranges[by+j][bx+i];
            delta2 += d*d;
        }
    }
    float detail = sat(delta2 / float(4*R), 0.9f*(var+29.26f));
    return 0.34f*detail + 0.76f*ac + 0.45f*dc + 0.10f*sat(origin.ac2, var + 60.f);
}

struct Context { float mean, sd; };
} // namespace

extern "C" void estimate(const unsigned char* current, const unsigned char* previous,
                         float* risk) {
    Grid prev, prev_ranges;
    Byte rows[B][W];
    if (previous) {
        for (int j = 0; j < CH; ++j) {
            for (int r = 0; r < 4; ++r)
                luma(previous + (4*j+r)*W*3, rows[r]);
            pool(rows, prev[j], prev_ranges[j]);
        }
    }

    Context context[NY][NX];
    for (int by = 0; by < NY; ++by) {
        int h = std::min(B, H-by*B);
        Byte cells[4][CW], ranges[4][CW];
        for (int j = 0; j < h; ++j)
            luma(current + (by*B+j)*W*3, rows[j]);
        for (int j = 0; j < h/4; ++j)
            pool(rows + 4*j, cells[j], ranges[j]);

        for (int bx = 0; bx < NX; ++bx) {
            int sum = 0, squares = 0, gradients = 0;
            for (int j = 0; j < h; ++j) {
                const Byte* p = rows[j] + B*bx;
                for (int i = 0; i < B; ++i) {
                    sum += p[i];
                    squares += int(p[i])*p[i];
                }
                if (j) {
                    const Byte* up = rows[j-1] + B*bx;
                    for (int i = 0; i < B; ++i) {
                        int dy = p[i] - up[i];
                        gradients += dy*dy;
                    }
                }
                for (int i = 1; i < B; ++i) {
                    int dx = p[i] - p[i-1];
                    gradients += dx*dx;
                }
            }
            float inv = 1.f / (h*B);
            float mu = sum*inv;
            float var = std::max(0.f, squares*inv - mu*mu);
            float sd = std::sqrt(var);
            float g2 = gradients / float(h*(B-1) + (h-1)*B);
            context[by][bx] = {mu, sd};

            const Byte* patch[4] = {};
            float curvature = 0;
            for (int j = 0; j < h/4; ++j) patch[j] = cells[j] + 4*bx;
            for (int j = 0; j < h/4; ++j) {
                for (int i = 1; i <= 2; ++i)
                    curvature += std::abs(patch[j][i-1] - 2*patch[j][i] + patch[j][i+1]);
            }
            for (int j = 1; j+1 < h/4; ++j)
                for (int i = 0; i < 4; ++i)
                    curvature += std::abs(patch[j-1][i] - 2*patch[j][i] + patch[j+1][i]);
            curvature /= float(2*(h/4) + 4*(h/4-2));

            // A small edge displacement incurs squared error proportional
            // to gradient energy. Relative to SSIM's structure denominator
            // (2*var + C2), even small ripples can matter on a smooth patch.
            // Coarser bends survive denoising and reveal shading boundaries.
            float spatial = 0.75f*sat(g2, 0.15f*(var+29.26f))
                          + 0.48f*sat(curvature, 2.5f+0.26f*sd)
                          + 0.35f*sat(sd, 13.f)
                          + 0.22f*sat(curvature, 12.f);
            if (previous)
                spatial += h == B ? temporal<4>(patch, prev, ranges, prev_ranges, 4*bx, 4*by, mu, var)
                                  : temporal<2>(patch, prev, ranges, prev_ranges, 4*bx, 4*by, mu, var);
            risk[by*NX+bx] = spatial;
        }
    }

    // Smooth patches bordering textured geometry can hide contact shadows
    // and reflections. Keep this weaker than evidence in the block itself.
    for (int y = 0; y < NY; ++y) {
        for (int x = 0; x < NX; ++x) {
            Context c = context[y][x];
            float surround = 0;
            auto add = [&](Context n) {
                surround += std::min(80.f, std::abs(c.mean-n.mean) + 0.5f*n.sd);
            };
            add(context[y][std::max(0,x-1)]);
            add(context[y][std::min(NX-1,x+1)]);
            add(context[std::max(0,y-1)][x]);
            add(context[std::min(NY-1,y+1)][x]);
            risk[y*NX+x] += 0.27f*sat(surround, 65.f);
        }
    }
}
