// Leonardo film kit · post.h
// Denoising and the look: everything between the renderer's Frame and the picture on screen.
//
//   film.denoise = lk::denoise_frame;
//   lk::Look look;                 // the defaults are a finished look
//   look.exposure = 0.3f;
//   look.letterbox = 2.39f;
//   film.grade = [look](const lk::PostCtx& c, const lk::Frame& f, lk::Image& out) { lk::grade_frame(look, c, f, out); };
//
// Order of the look, and why:
//   1. exposure                      a gain on the light that reaches the lens, so thresholds below mean
//                                    "this bright in the exposed picture"
//   2. distortion, chromatic aberration, bloom, halation, streaks, vignette
//                                    these are light being bent, scattered and lost inside a lens and a film
//                                    base. Light adds linearly, so they must run on scene-linear values: a
//                                    highlight of 40 then throws forty times the glow of a white wall.
//   3. white balance, CDL, contrast, saturation, custom function
//                                    the grade, still scene-linear, so it behaves like relighting
//   4. tone curve                    scene light of any size to display light in 0..1
//   5. sRGB encoding, resampling to the output size, custom display function, sharpening
//   6. overlay                       the film's own drawing, if Look::overlay is set: titles and graphics go
//                                    here, on the finished picture and under the grain, so they belong to
//                                    the print instead of sitting on top of it
//   7. grain                         film grain lives in the print, after the film's own tone response. Added
//                                    before the curve it would be crushed in the highlights and stretched in
//                                    the shadows. It is made at output size so it stays one pixel fine.
//   8. fade, letterbox               last, so black bars are exactly black and a full fade is exactly flat
// Guide mode skips all of it: resample, encode, nothing else.
//
// A title that shares the picture's grain, fade and bars:
//   look.overlay = [card](const lk::PostCtx& c, lk::Image& display) {
//     lk::g2d::Canvas cv(display.w, display.h);
//     lk::g2d::title_card(cv, card, c.f.t, 4.0);
//     lk::g2d::over(display, cv);
//   };
#pragma once

#include <cctype>

#include "film.h"

namespace lk {
namespace post {

// ---------------------------------------------------------------------------------------------
// Gaussian blur
// ---------------------------------------------------------------------------------------------
// Index reflected back into [0, n): -1 becomes 0, -2 becomes 1, n becomes n - 1. A blur that treats
// the border this way keeps a constant image constant and keeps the sum of the image unchanged.
inline int mirror(int i, int n) {
  if (n <= 1) return 0;
  int period = 2 * n;
  i %= period;
  if (i < 0) i += period;
  return i < n ? i : period - 1 - i;
}

// Half of a Gaussian kernel: k[0] is the centre, k[i] the weight i pixels away. k[0] + 2 * sum(k[1..]) = 1.
inline std::vector<float> gaussian_kernel(float sigma) {
  sigma = std::max(sigma, 1e-3f);
  int r = std::max(1, (int)std::ceil(3.0f * sigma));
  std::vector<float> k((size_t)r + 1);
  double sum = 0;
  for (int i = 0; i <= r; ++i) {
    double v = std::exp(-0.5 * (double)i * i / ((double)sigma * sigma));
    k[(size_t)i] = (float)v;
    sum += i == 0 ? v : 2.0 * v;
  }
  for (float& v : k) v = (float)(v / sum);
  return k;
}

// Separable Gaussian blur in place. Sigmas are in pixels; a sigma of zero or less leaves that axis
// alone. The cost grows with sigma, so blur a smaller copy when sigma is above about 20 pixels.
inline void gaussian_blur(Image& img, float sigma_x, float sigma_y) {
  if (img.empty()) return;
  const int w = img.w, h = img.h, c = img.c;
  const size_t row = (size_t)w * c;
  Image tmp(w, h, c);
  if (sigma_x > 0) {
    const std::vector<float> k = gaussian_kernel(sigma_x);
    const int r = (int)k.size() - 1;
    const int x0 = std::min(r, w), x1 = std::max(x0, w - r);  // columns [x0, x1) have every tap inside the row
    parallel_for(0, h, [&](int y, int) {
      const float* s = img.px(0, y);
      float* d = tmp.px(0, y);
      for (size_t j = 0; j < row; ++j) d[j] = k[0] * s[j];
      for (int i = 1; i <= r; ++i) {
        const float ki = k[(size_t)i];
        const size_t o = (size_t)i * c;
        for (size_t j = (size_t)x0 * c; j < (size_t)x1 * c; ++j) d[j] += ki * (s[j - o] + s[j + o]);
        auto edge = [&](int x) {
          const float* a = s + (size_t)mirror(x - i, w) * c;
          const float* b = s + (size_t)mirror(x + i, w) * c;
          for (int ch = 0; ch < c; ++ch) d[(size_t)x * c + ch] += ki * (a[ch] + b[ch]);
        };
        for (int x = 0; x < x0; ++x) edge(x);
        for (int x = x1; x < w; ++x) edge(x);
      }
    }, 4);
    img.d.swap(tmp.d);
  }
  if (sigma_y > 0) {
    const std::vector<float> k = gaussian_kernel(sigma_y);
    const int r = (int)k.size() - 1;
    parallel_for(0, h, [&](int y, int) {
      const float* s = img.px(0, y);
      float* d = tmp.px(0, y);
      for (size_t j = 0; j < row; ++j) d[j] = k[0] * s[j];
      for (int i = 1; i <= r; ++i) {
        const float ki = k[(size_t)i];
        const float* a = img.px(0, mirror(y - i, h));
        const float* b = img.px(0, mirror(y + i, h));
        for (size_t j = 0; j < row; ++j) d[j] += ki * (a[j] + b[j]);
      }
    }, 4);
    img.d.swap(tmp.d);
  }
}
inline void gaussian_blur(Image& img, float sigma) { gaussian_blur(img, sigma, sigma); }

// ---------------------------------------------------------------------------------------------
// Resampling
// ---------------------------------------------------------------------------------------------
// Box and Tent never overshoot, so flat colours stay inside their range. Mitchell is soft and nearly
// free of ringing. Lanczos3 is the sharpest and rings a little next to hard edges.
enum class Filter { Box, Tent, Mitchell, Lanczos3 };

inline float filter_radius(Filter f) {
  return f == Filter::Box ? 0.5f : f == Filter::Tent ? 1.0f : f == Filter::Mitchell ? 2.0f : 3.0f;
}
inline float filter_eval(Filter f, float x) {
  x = std::fabs(x);
  switch (f) {
    case Filter::Box: return x <= 0.5f ? 1.0f : 0.0f;
    case Filter::Tent: return x < 1.0f ? 1.0f - x : 0.0f;
    case Filter::Mitchell:  // Mitchell and Netravali 1988, B = C = 1/3
      if (x < 1.0f) return (7.0f * x * x * x - 12.0f * x * x + 16.0f / 3.0f) / 6.0f;
      if (x < 2.0f) return (-7.0f / 3.0f * x * x * x + 12.0f * x * x - 20.0f * x + 32.0f / 3.0f) / 6.0f;
      return 0.0f;
    default: break;
  }
  if (x < 1e-6f) return 1.0f;
  if (x >= 3.0f) return 0.0f;
  float a = PI * x;
  return 3.0f * std::sin(a) * std::sin(a / 3.0f) / (a * a);
}

// For each output sample along one axis: which source samples it reads and with what weights.
struct Taps {
  int n = 0;                // taps per output sample
  std::vector<int> first;   // first source index per output sample; may lie outside, clamp when reading
  std::vector<float> w;     // n weights per output sample, summing to 1
};
inline Taps make_taps(int src, int dst, Filter f) {
  Taps t;
  double ratio = (double)src / dst;
  // When shrinking, the kernel is widened so that it removes detail the smaller grid cannot hold.
  double stretch = std::max(1.0, ratio);
  double radius = filter_radius(f) * stretch;
  t.n = (int)std::ceil(2.0 * radius) + 1;
  t.first.resize((size_t)dst);
  t.w.resize((size_t)dst * t.n);
  for (int i = 0; i < dst; ++i) {
    double centre = (i + 0.5) * ratio - 0.5;
    int lo = (int)std::floor(centre - radius) + 1;
    t.first[(size_t)i] = lo;
    float* wt = &t.w[(size_t)i * t.n];
    double sum = 0;
    for (int k = 0; k < t.n; ++k) {
      wt[k] = filter_eval(f, (float)((lo + k - centre) / stretch));
      sum += wt[k];
    }
    if (std::fabs(sum) < 1e-9) {
      for (int k = 0; k < t.n; ++k) wt[k] = 0;
      wt[clampi((int)std::lround(centre) - lo, 0, t.n - 1)] = 1;
    } else {
      for (int k = 0; k < t.n; ++k) wt[k] = (float)(wt[k] / sum);
    }
  }
  return t;
}

// Resample to w by h. Works on any number of channels. Each output value is computed as a reference
// sample plus weighted differences, so a flat area comes out exactly flat, with no rounding ripple.
// Lanczos3 on scene-linear values rings hard next to very bright pixels: resample display values, or
// use Mitchell or Tent on scene-linear ones.
inline Image resize(const Image& src, int w, int h, Filter f = Filter::Lanczos3) {
  if (src.empty() || w <= 0 || h <= 0) return Image(std::max(w, 0), std::max(h, 0), src.c);
  if (src.w == w && src.h == h) return src;
  const int c = src.c;
  Image tmp;
  const Image* cur = &src;
  if (src.w != w) {
    const Taps t = make_taps(src.w, w, f);
    tmp.resize(w, src.h, c);
    const int sw = src.w;
    parallel_for(0, src.h, [&](int y, int) {
      const float* s = src.px(0, y);
      float* d = tmp.px(0, y);
      for (int x = 0; x < w; ++x) {
        const float* wt = &t.w[(size_t)x * t.n];
        const int lo = t.first[(size_t)x];
        const float* ref = s + (size_t)clampi(lo, 0, sw - 1) * c;
        const bool inside = lo >= 0 && lo + t.n <= sw;
        for (int ch = 0; ch < c; ++ch) {
          float acc = 0;
          if (inside) {
            const float* q = s + (size_t)lo * c + ch;
            for (int k = 1; k < t.n; ++k) acc += wt[k] * (q[(size_t)k * c] - ref[ch]);
          } else {
            for (int k = 1; k < t.n; ++k) acc += wt[k] * (s[(size_t)clampi(lo + k, 0, sw - 1) * c + ch] - ref[ch]);
          }
          d[(size_t)x * c + ch] = ref[ch] + acc;
        }
      }
    }, 8);
    cur = &tmp;
  }
  if (cur->h == h) return tmp;
  Image out(w, h, c);
  const Taps t = make_taps(cur->h, h, f);
  const size_t len = (size_t)w * c;
  const int sh = cur->h;
  parallel_for(0, h, [&](int y, int) {
    float* d = out.px(0, y);
    const float* wt = &t.w[(size_t)y * t.n];
    const int lo = t.first[(size_t)y];
    const float* ref = cur->px(0, clampi(lo, 0, sh - 1));
    for (int k = 1; k < t.n; ++k) {
      const float wk = wt[k];
      if (wk == 0.0f) continue;
      const float* s = cur->px(0, clampi(lo + k, 0, sh - 1));
      for (size_t j = 0; j < len; ++j) d[j] += wk * (s[j] - ref[j]);
    }
    for (size_t j = 0; j < len; ++j) d[j] += ref[j];
  }, 4);
  return out;
}

// ---------------------------------------------------------------------------------------------
// Tone curves: scene-linear RGB of any size in, display-linear RGB in [0, 1] out
// ---------------------------------------------------------------------------------------------
// What each does to mid grey (0.18) and to a white wall (1.0):
//   None      0.180   1.000   clips at 1; for graphics and tests
//   Reinhard  0.154   0.531   x (1 + x / 16) / (1 + x) per channel; soft, low contrast, reaches 1 at 4
//   Filmic    0.106   0.619   Stephen Hill's fit to the ACES reference transform; dark, hard contrast
//   AgX       0.180   0.607   the default; see tone_agx
enum class Tone { None, Reinhard, Filmic, AgX };

inline Vec3 tone_none(Vec3 c) { return vclamp(c, 0.0f, 1.0f); }

// Extended Reinhard per channel. `white` is the scene value that reaches display white.
inline Vec3 tone_reinhard(Vec3 c, float white = 4.0f) {
  const float iw = 1.0f / (white * white);
  auto f = [iw](float x) {
    x = clampf(x, 0.0f, 65504.0f);
    return saturate(x * (1.0f + x * iw) / (1.0f + x));
  };
  return {f(c.x), f(c.y), f(c.z)};
}

// A filmic curve fitted to the ACES reference rendering and sRGB output transforms (Stephen Hill's
// fit, as used in BakingLab). The two matrices take colours into a wider space and back, which pulls
// bright saturated colours toward white. It maps 0.18 to 0.106 and crushes values below 0.003 to
// black, so a scene lit for this kit's conventions comes out dark and hard; expose up about a stop.
inline Vec3 tone_filmic(Vec3 c) {
  c = vclamp(c, 0.0f, 65504.0f);
  Vec3 v(0.59719f * c.x + 0.35458f * c.y + 0.04823f * c.z, 0.07600f * c.x + 0.90834f * c.y + 0.01566f * c.z,
         0.02840f * c.x + 0.13383f * c.y + 0.83777f * c.z);
  auto f = [](float x) { return (x * (x + 0.0245786f) - 0.000090537f) / (x * (0.983729f * x + 0.4329510f) + 0.238081f); };
  Vec3 o(f(v.x), f(v.y), f(v.z));
  return vclamp(Vec3(1.60475f * o.x - 0.53108f * o.y - 0.07367f * o.z, -0.10208f * o.x + 1.10813f * o.y - 0.00605f * o.z,
                     -0.00327f * o.x - 0.07276f * o.y + 1.07603f * o.z),
                0.0f, 1.0f);
}

namespace impl {
// The S-curve AgX uses, on log exposure normalised to 0..1: a straight middle through the pivot with
// the given slope, bending into a toe that reaches 0 at x = 0 and a shoulder that reaches 1 at x = 1.
// Each side is y = pivot +- S * t / (1 + t^1.5)^(2/3) with t = slope * |x - pivot| / S, and S is
// chosen so the end point is met exactly. The curve is smooth and strictly rising.
struct Sigmoid {
  float xp, yp, slope, toe, shoulder;
  Sigmoid(float xp_, float yp_, float slope_) : xp(xp_), yp(yp_), slope(slope_) {
    auto scale = [](float run, float rise, float s) {
      return std::pow(std::pow(rise, -1.5f) - std::pow(s * run, -1.5f), -1.0f / 1.5f);
    };
    toe = scale(xp, yp, slope);
    shoulder = scale(1.0f - xp, 1.0f - yp, slope);
  }
  float eval(float x) const {
    float d = x - xp;
    float S = d >= 0 ? shoulder : toe;
    float t = slope * std::fabs(d) / S;
    float y = S * t / std::cbrt(sqr(1.0f + t * std::sqrt(t)));
    return d >= 0 ? yp + y : yp - y;
  }
};
// Mid grey sits 10 stops above the bottom of a 16.5 stop range and stays at 0.18 on the display.
constexpr float agx_slope = 3.0f;
constexpr float agx_saturation = 1.15f;
inline const Sigmoid& agx_curve() {
  static const Sigmoid s(10.0f / 16.5f, std::pow(0.18f, 1.0f / 2.2f), agx_slope);
  return s;
}
}  // namespace impl

// An AgX-like curve (after Troy Sobotka's AgX, the default view in Blender 4). Three steps:
//   inset   mix 20% of a weighted grey into each channel, so no channel of a saturated light is zero
//   curve   log2 exposure from 10 stops under to 6.5 stops over mid grey through an S-curve per channel
//   outset  undo the inset on the result, add 15% saturation, then turn the 2.2-encoded value into
//           display light
// Because every channel carries some of the others through the curve, a light that gets brighter
// goes smoothly to white without changing hue, where a per-channel curve alone turns blue to purple
// and red to orange. The base AgX is flat by design; this one is steeper (contrast about 1.26 at
// mid grey against 0.92) and a little more colourful, so a frame looks finished without a grade,
// and it keeps 0.18 at 0.18, so exposure set in the scene is the exposure seen.
inline Vec3 tone_agx(Vec3 c) {
  const impl::Sigmoid& s = impl::agx_curve();
  c = vclamp(c, 0.0f, 65504.0f);
  const Vec3 wgt(0.0424f, 0.0784f, 0.0792f);
  Vec3 v = c * 0.8f + Vec3(dot(wgt, c));
  auto enc = [&s](float x) { return s.eval(saturate((std::log2(std::max(x, 1e-10f) / 0.18f) + 10.0f) / 16.5f)); };
  Vec3 e(enc(v.x), enc(v.y), enc(v.z));
  Vec3 o = (e - Vec3(dot(wgt, e))) * 1.25f;
  Vec3 grey(luminance(o));
  o = vclamp(grey + (o - grey) * impl::agx_saturation, 0.0f, 1.0f);
  return vpow(o, 2.2f);
}

inline Vec3 tone_map(Tone t, Vec3 c) {
  switch (t) {
    case Tone::Reinhard: return tone_reinhard(c);
    case Tone::Filmic: return tone_filmic(c);
    case Tone::AgX: return tone_agx(c);
    default: return tone_none(c);
  }
}

// ---------------------------------------------------------------------------------------------
// 3D lookup tables (.cube)
// ---------------------------------------------------------------------------------------------
// A colour transform stored as an n x n x n grid, the format grading tools exchange. Values between
// grid points are blended from the eight around them.
//   lk::post::Lut3D lut;  if (lut.load("teal-orange.cube")) look.custom_display = [lut](lk::Vec3 c) { return lut.apply(c); };
struct Lut3D {
  int n = 0;
  std::vector<Vec3> d;        // n * n * n entries, red changing fastest, then green, then blue
  Vec3 lo{0, 0, 0}, hi{1, 1, 1};  // the input range the grid covers
  std::string title;

  bool empty() const { return n < 2 || d.size() != (size_t)n * n * n; }
  // A table that holds fn(input) at every grid point. Lut3D::bake(33, [](Vec3 c) { return c; }) is the identity.
  template <class F> static Lut3D bake(int n, F&& fn) {
    Lut3D l;
    l.n = std::max(2, n);
    l.d.resize((size_t)l.n * l.n * l.n);
    float m = 1.0f / (float)(l.n - 1);
    for (int b = 0; b < l.n; ++b)
      for (int g = 0; g < l.n; ++g)
        for (int r = 0; r < l.n; ++r) l.d[((size_t)b * l.n + g) * l.n + r] = fn(Vec3(r * m, g * m, b * m));
    return l;
  }
  static Lut3D identity(int n = 33) { return bake(n, [](Vec3 c) { return c; }); }

  Vec3 apply(Vec3 c) const {
    if (empty()) return c;
    const float m = (float)(n - 1);
    auto cell = [m](float v, float a, float b, int& i0, float& t) {
      float f = (v - a) / (b - a) * m;
      if (!(f > 0.0f)) f = 0.0f;  // also catches NaN
      if (f > m) f = m;
      i0 = std::min((int)f, (int)m - 1);
      t = f - (float)i0;
    };
    int x, y, z;
    float tx, ty, tz;
    cell(c.x, lo.x, hi.x, x, tx);
    cell(c.y, lo.y, hi.y, y, ty);
    cell(c.z, lo.z, hi.z, z, tz);
    auto at = [this](int i, int j, int k) { return d[((size_t)k * n + j) * n + i]; };
    Vec3 c00 = lerp(at(x, y, z), at(x + 1, y, z), tx), c10 = lerp(at(x, y + 1, z), at(x + 1, y + 1, z), tx);
    Vec3 c01 = lerp(at(x, y, z + 1), at(x + 1, y, z + 1), tx), c11 = lerp(at(x, y + 1, z + 1), at(x + 1, y + 1, z + 1), tx);
    return lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz);
  }

  bool save(const std::string& path) const {
    if (empty()) return false;
    FILE* fp = std::fopen(path.c_str(), "w");
    if (!fp) return false;
    if (!title.empty()) std::fprintf(fp, "TITLE \"%s\"\n", title.c_str());
    std::fprintf(fp, "LUT_3D_SIZE %d\nDOMAIN_MIN %.6f %.6f %.6f\nDOMAIN_MAX %.6f %.6f %.6f\n", n, lo.x, lo.y, lo.z, hi.x, hi.y, hi.z);
    for (const Vec3& v : d) std::fprintf(fp, "%.6f %.6f %.6f\n", v.x, v.y, v.z);
    return std::fclose(fp) == 0;
  }
  // Reads a 3D .cube file. One-dimensional tables are not supported. On failure the table is unchanged.
  bool load(const std::string& path) {
    FILE* fp = std::fopen(path.c_str(), "r");
    if (!fp) return false;
    Lut3D out;
    char line[512];
    bool bad = false;
    while (std::fgets(line, sizeof(line), fp)) {
      const char* s = line;
      while (*s == ' ' || *s == '\t') ++s;
      if (*s == '#' || *s == '\n' || *s == '\r' || *s == 0) continue;
      float a, b, c;
      int size = 0;
      if (std::strncmp(s, "TITLE", 5) == 0) {
        const char* q0 = std::strchr(s, '"');
        const char* q1 = q0 ? std::strchr(q0 + 1, '"') : nullptr;
        if (q0 && q1) out.title.assign(q0 + 1, q1);
      } else if (std::sscanf(s, "LUT_3D_SIZE %d", &size) == 1) {
        if (size < 2 || size > 256) bad = true;
        else out.n = size;
      } else if (std::sscanf(s, "DOMAIN_MIN %f %f %f", &a, &b, &c) == 3) out.lo = Vec3(a, b, c);
      else if (std::sscanf(s, "DOMAIN_MAX %f %f %f", &a, &b, &c) == 3) out.hi = Vec3(a, b, c);
      else if (std::sscanf(s, "%f %f %f", &a, &b, &c) == 3) out.d.push_back(Vec3(a, b, c));
      else if (std::strncmp(s, "LUT_1D_SIZE", 11) == 0 || !std::isalpha((unsigned char)*s)) bad = true;
    }
    std::fclose(fp);
    if (bad || out.empty()) return false;
    *this = std::move(out);
    return true;
  }
};

// ---------------------------------------------------------------------------------------------
// Scopes
// ---------------------------------------------------------------------------------------------
// How the luminance of a display image is spread over `bins` equal steps from 0 to 1. Sums to 1.
inline std::vector<float> histogram(const Image& display, int bins = 256) {
  std::vector<float> hst((size_t)std::max(1, bins), 0.0f);
  if (display.empty()) return hst;
  const float unit = 1.0f / ((float)display.w * (float)display.h);
  for (int y = 0; y < display.h; ++y)
    for (int x = 0; x < display.w; ++x) {
      float l = display.c >= 3 ? luminance(display.rgb(x, y)) : display.at(x, y);
      if (!(l > 0.0f)) l = 0.0f;
      hst[(size_t)std::min((int)hst.size() - 1, (int)(l * (float)hst.size()))] += unit;
    }
  return hst;
}
// A waveform monitor as a picture: each column shows how bright the matching columns of the image
// are, with 1.0 at the top and 0 at the bottom. Red, green and blue are traced separately.
inline Image waveform(const Image& display, int w = 480, int h = 256) {
  Image out(w, h, 3);
  if (display.empty() || w < 1 || h < 1) return out;
  const float gain = 12.0f * (float)w / ((float)display.w * (float)display.h) * (float)h / 64.0f;
  for (int y = 0; y < display.h; ++y)
    for (int x = 0; x < display.w; ++x) {
      int ox = std::min(w - 1, x * w / display.w);
      for (int k = 0; k < 3; ++k) {
        float v = display.at(x, y, display.c >= 3 ? k : 0);
        if (!(v > 0.0f)) v = 0.0f;
        int oy = h - 1 - std::min(h - 1, (int)(v * (float)(h - 1) + 0.5f));
        out.at(ox, oy, k) = std::min(1.0f, out.at(ox, oy, k) + gain);
      }
    }
  return out;
}

}  // namespace post

// ---------------------------------------------------------------------------------------------
// The look
// ---------------------------------------------------------------------------------------------
// Every setting of the look in one place. The defaults are a finished, restrained look: the AgX-like
// curve, a little bloom, a soft vignette, light sharpening and fine grain. Look::neutral() switches
// everything off. Lengths are fractions of the frame height, so preview and final match.
struct Look {
  // Exposure and colour, on scene-linear light.
  float exposure = 0.0f;         // stops; +1 doubles the light
  float temperature = 6500.0f;   // kelvin of the light the picture should feel lit by: 4500 is warm, 9000 is cold, 6500 changes nothing
  float tint = 0.0f;             // -1 toward green, +1 toward magenta
  Vec3 slope{1, 1, 1};           // ASC CDL per channel: out = (in * slope + offset) ^ power
  Vec3 offset{0, 0, 0};
  Vec3 power{1, 1, 1};
  float contrast = 1.0f;         // steepness about mid grey, which stays at 0.18; 1.2 is punchy, 0.85 is flat
  float saturation = 1.0f;       // 0 is black and white
  std::function<Vec3(Vec3)> custom;  // optional: scene-linear RGB in and out, applied just before the tone curve

  // Default AgX: it holds 6.5 stops of highlight above mid grey, takes bright coloured lights to
  // white without bending their hue, and leaves 0.18 at 0.18, so a scene exposed by the kit's rule
  // (white wall in the key light near 1.0) lands where it was lit. Filmic is darker and harder.
  post::Tone tone = post::Tone::AgX;
  std::function<Vec3(Vec3)> custom_display;  // optional: sRGB-encoded RGB in 0..1 in and out, after the tone curve; a .cube table goes here

  // Lens and film, on scene-linear light. Each takes light away from a pixel and spreads it, so the
  // total light in the frame stays the same.
  float bloom = 0.06f;              // share of all light that is scattered into a soft glow
  float bloom_radius = 0.012f;      // size of the tightest glow; three wider layers of 2, 4 and 8 times follow
  float bloom_threshold = 0.0f;     // only light above this blooms; 0 is how a real lens behaves
  float halation = 0.0f;            // red glow hugging bright edges, from light bouncing off the film base; try 0.3
  float halation_radius = 0.006f;
  float halation_threshold = 1.0f;
  Vec3 halation_tint{1.0f, 0.28f, 0.06f};
  float streaks = 0.0f;             // horizontal anamorphic streaks through the brightest lights; try 0.3
  float streak_length = 0.5f;       // fraction of the frame width
  float streak_threshold = 2.0f;
  Vec3 streak_tint{0.4f, 0.62f, 1.0f};
  float vignette = 0.2f;            // how much darker the corners are than the centre, 0..1
  float chromatic_aberration = 0.0f;  // red and blue drift apart toward the corners; the shift at the corner as a fraction of the half diagonal, try 0.002
  float distortion = 0.0f;          // above zero bulges the middle (barrel), below zero pinches it (pincushion); try +-0.05

  // Finishing, at output size on display values.
  float sharpen = 0.15f;            // unsharp mask amount
  float sharpen_radius = 1.0f;      // pixels at 1080 lines
  float grain = 0.02f;              // RMS size of the grain at mid grey, in display units (0.02 is 5 steps of 255)
  float grain_size = 1.2f;          // clump size in pixels at 1080 lines
  float grain_chroma = 0.25f;       // 0 is one grain pattern for all three channels, 1 is separate patterns
  float fade = 0.0f;                // 0 shows the picture, 1 shows fade_color
  Vec3 fade_color{0, 0, 0};         // display values; Vec3(1) fades to white
  float letterbox = 0.0f;           // picture aspect ratio to mask to, such as 2.39; 0 leaves the frame open

  // Optional: the film's own drawing on the finished picture, the place for titles. It is given the
  // display image (sRGB-encoded RGB in 0..1, three channels, at the output size) after sharpening
  // and before grain, fade and letterbox, so what it draws carries the same grain as the picture,
  // fades with it and is cut by the bars. A title drawn after grade_frame instead sits on top of
  // the grain and looks pasted on. Called once per frame from the thread that grades, never in
  // guide mode (a guide carries no text). Keep the image's size; values are clamped to 0..1 after.
  std::function<void(const PostCtx&, Image&)> overlay;

  // Nothing but the sRGB encoding: grade_frame then returns exactly srgb_encode(colour).
  static Look neutral() {
    Look l;
    l.tone = post::Tone::None;
    l.bloom = l.vignette = l.sharpen = l.grain = 0.0f;
    return l;
  }
};

namespace post {

namespace impl {
// The share of a pixel's light that counts as highlight: all of it without a threshold, else the part above it.
inline float knee(float lum, float threshold) {
  return threshold <= 0.0f ? 1.0f : std::max(lum - threshold, 0.0f) / std::max(lum, 1e-6f);
}
// The highlights of img averaged over f by f blocks.
inline Image block_highlights(const Image& img, int f, float threshold) {
  const int lw = (img.w + f - 1) / f, lh = (img.h + f - 1) / f;
  Image low(lw, lh, 3);
  parallel_for(0, lh, [&](int Y, int) {
    for (int X = 0; X < lw; ++X) {
      Vec3 acc(0);
      int cnt = 0;
      for (int y = Y * f; y < std::min(img.h, (Y + 1) * f); ++y)
        for (int x = X * f; x < std::min(img.w, (X + 1) * f); ++x) {
          Vec3 c = img.rgb(x, y);
          acc += c * knee(luminance(c), threshold);
          ++cnt;
        }
      low.set(X, Y, acc / (float)cnt);
    }
  }, 4);
  return low;
}
inline void add_scaled(Image& dst, const Image& src, Vec3 k) {
  for (size_t j = 0; j + 2 < dst.d.size(); j += 3) {
    dst.d[j] += src.d[j] * k.x;
    dst.d[j + 1] += src.d[j + 1] * k.y;
    dst.d[j + 2] += src.d[j + 2] * k.z;
  }
}
}  // namespace impl

// Bloom, halation, streaks and vignette on a scene-linear RGB image, in place. The glows are built
// on a copy about 270 lines tall, which is all their softness needs, and added back at full size.
// Each glow removes from a pixel exactly the light it spreads around, so the frame keeps its total.
inline void lens_effects(Image& img, const Look& look) {
  if (img.empty() || img.c != 3) return;
  const int w = img.w, h = img.h;
  const float bloom = saturate(look.bloom), hal = saturate(look.halation), str = saturate(look.streaks);
  const bool glow = bloom > 0 || hal > 0 || str > 0;
  const int gf = glow ? std::max(1, (int)std::lround(h / 270.0)) : 1;
  Image add;
  if (glow) {
    const float unit = (float)h / (float)gf;  // one frame height in pixels of the small copy
    add.resize((w + gf - 1) / gf, (h + gf - 1) / gf, 3);
    if (bloom > 0) {
      Image low = impl::block_highlights(img, gf, look.bloom_threshold);
      // Four Gaussians, each twice as wide as the last: a tight core and a long, faint skirt, like
      // the glare of a real lens. Each is made by blurring the previous one a little more.
      const float share[4] = {0.40f, 0.30f, 0.20f, 0.10f};
      float prev = 0;
      for (int i = 0; i < 4; ++i) {
        float sigma = std::max(0.5f, look.bloom_radius * unit) * (float)(1 << i);
        gaussian_blur(low, std::sqrt(sigma * sigma - prev * prev));
        prev = sigma;
        impl::add_scaled(add, low, Vec3(bloom * share[i]));
      }
    }
    if (hal > 0) {
      Image low = impl::block_highlights(img, gf, look.halation_threshold);
      gaussian_blur(low, std::max(0.5f, look.halation_radius * unit));
      impl::add_scaled(add, low, look.halation_tint * hal);
    }
    if (str > 0) {
      Image low = impl::block_highlights(img, gf, look.streak_threshold);
      // A short bright core and a long tail, both stretched along x only.
      float len = std::max(1.0f, look.streak_length * (float)low.w);
      gaussian_blur(low, len / 12.0f, 0.6f);
      impl::add_scaled(add, low, look.streak_tint * (str * 0.5f));
      gaussian_blur(low, std::sqrt(sqr(len / 4.0f) - sqr(len / 12.0f)), 0.0f);
      impl::add_scaled(add, low, look.streak_tint * (str * 0.5f));
    }
  }
  const float vig = std::min(saturate(look.vignette), 0.95f);
  // Falloff 1 / (1 + k r^2)^2, the shape of natural lens falloff, with k set so the corner loses `vignette`.
  const float vk = vig > 0 ? 1.0f / std::sqrt(1.0f - vig) - 1.0f : 0.0f;
  if (!glow && vk == 0.0f) return;
  const float cx = (float)w * 0.5f, cy = (float)h * 0.5f, inv_r2 = 1.0f / (cx * cx + cy * cy), inv_gf = 1.0f / (float)gf;
  parallel_for(0, h, [&](int y, int) {
    float* p = img.px(0, y);
    for (int x = 0; x < w; ++x, p += 3) {
      Vec3 c(p[0], p[1], p[2]);
      if (glow) {
        float l = luminance(c);
        Vec3 keep(1.0f - bloom * impl::knee(l, look.bloom_threshold));
        if (hal > 0) keep -= look.halation_tint * (hal * impl::knee(l, look.halation_threshold));
        if (str > 0) keep -= look.streak_tint * (str * impl::knee(l, look.streak_threshold));
        c = c * vmax(keep, Vec3(0)) + add.sample(((float)x + 0.5f) * inv_gf, ((float)y + 0.5f) * inv_gf);
      }
      if (vk > 0) {
        float dx = (float)x + 0.5f - cx, dy = (float)y + 0.5f - cy;
        float q = 1.0f + vk * (dx * dx + dy * dy) * inv_r2;
        c = c / (q * q);
      }
      p[0] = c.x; p[1] = c.y; p[2] = c.z;
    }
  }, 8);
}

// Lens distortion and chromatic aberration on a scene-linear RGB image, in place. Both move pixels
// along the line from the centre by an amount that grows with the square of the distance from it.
inline void lens_geometry(Image& img, float distortion, float chromatic_aberration) {
  if (img.empty() || img.c != 3 || (distortion == 0.0f && chromatic_aberration == 0.0f)) return;
  const Image src = img;
  const int w = img.w, h = img.h;
  const float cx = (float)w * 0.5f, cy = (float)h * 0.5f, inv_r2 = 1.0f / (cx * cx + cy * cy);
  const float k = clampf(distortion, -0.5f, 1.0f), ca = chromatic_aberration;
  // Scaled so that no pixel reads from outside the frame: the picture is cropped a little, never padded.
  const float rmin2 = sqr(std::min(cx, cy)) * inv_r2;
  const float norm = 1.0f / std::max(1.0f + k, 1.0f + k * rmin2);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      float dx = (float)x + 0.5f - cx, dy = (float)y + 0.5f - cy;
      float r2 = (dx * dx + dy * dy) * inv_r2;
      float s = (1.0f + k * r2) * norm;
      Vec3 g = src.sample(cx + dx * s, cy + dy * s);
      if (ca != 0.0f) {
        float sr = s * (1.0f - ca * r2), sb = s * (1.0f + ca * r2);
        g.x = src.sample(cx + dx * sr, cy + dy * sr).x;
        g.z = src.sample(cx + dx * sb, cy + dy * sb).z;
      }
      img.set(x, y, g);
    }
  }, 8);
}

// The colour part of a look for one pixel: white balance, CDL, contrast, saturation, the custom
// function and the tone curve. Scene-linear in, display-linear 0..1 out. Build once per frame.
// It holds its own copy of Look::custom, so it may outlive the Look it was built from (a
// temporary included). Exposure is not part of it: grade_frame applies that before the lens.
struct ColorPipe {
  Vec3 wb{1, 1, 1}, slope{1, 1, 1}, offset{0, 0, 0}, power{1, 1, 1};
  bool use_wb = false, use_cdl = false, use_power = false;
  float contrast = 1, saturation = 1;
  std::function<Vec3(Vec3)> custom;  // a copy of the look's, empty when it has none
  Tone tone = Tone::None;

  explicit ColorPipe(const Look& l)
      : slope(l.slope), offset(l.offset), power(l.power), contrast(l.contrast), saturation(l.saturation), custom(l.custom), tone(l.tone) {
    if (l.temperature != 6500.0f || l.tint != 0.0f) {
      // Gains that turn white light into light of the wanted temperature, scaled to leave luminance alone.
      Vec3 a = blackbody(l.temperature), b = blackbody(6500.0f);
      wb = Vec3(a.x / b.x, a.y / b.y, a.z / b.z);
      float t = clampf(l.tint, -1.0f, 1.0f);
      wb *= Vec3(std::exp(0.15f * t), std::exp(-0.3f * t), std::exp(0.15f * t));
      wb = wb / std::max(1e-6f, luminance(wb));
      use_wb = true;
    }
    use_power = power != Vec3(1, 1, 1);
    use_cdl = use_power || slope != Vec3(1, 1, 1) || offset != Vec3(0, 0, 0);
  }
  Vec3 apply(Vec3 c) const {
    if (use_wb) c *= wb;
    if (use_cdl) {
      c = vmax(c * slope + offset, Vec3(0));
      if (use_power) c = Vec3(std::pow(c.x, power.x), std::pow(c.y, power.y), std::pow(c.z, power.z));
    }
    if (contrast != 1.0f) c = vpow(vmax(c, Vec3(0)) * (1.0f / 0.18f), contrast) * 0.18f;
    if (saturation != 1.0f) {
      Vec3 grey(luminance(c));
      c = vmax(grey + (c - grey) * saturation, Vec3(0));
    }
    if (custom) c = custom(c);
    return tone_map(tone, c);
  }
};

// How far a fade has gone at this frame for a shot that fades in over `in_seconds` from its first
// frame and out over `out_seconds` to its last. Assign the result to Look::fade.
inline float fade_in_out(const FrameCtx& f, double in_seconds, double out_seconds) {
  double last = (double)(f.shot_frames - 1) / f.fps;
  float a = in_seconds > 0 ? 1.0f - ease::smooth((float)(f.t / in_seconds)) : 0.0f;
  float b = out_seconds > 0 ? 1.0f - ease::smooth((float)((last - f.t) / out_seconds)) : 0.0f;
  return std::max(a, b);
}

// Film grain for a w by h display image: three channels of noise with mean 0 and deviation 1,
// clumped to about `size` pixels. The pattern depends only on (seed, frame, pixel).
inline Image grain_field(int w, int h, float size, uint32_t seed, uint32_t frame) {
  Image noise(w, h, 3);
  const uint32_t s0 = hash_combine(hash_combine(seed, 0x6772616eU), frame);
  parallel_for(0, h, [&](int y, int) {
    float* d = noise.px(0, y);
    for (int x = 0; x < w; ++x)
      for (int k = 0; k < 3; ++k) {
        // Four random bytes added together are close to a bell curve; their sum has deviation 147.8.
        uint32_t r = hash4(s0, (uint32_t)x, (uint32_t)y, (uint32_t)k);
        int sum = (int)(r & 255u) + (int)((r >> 8) & 255u) + (int)((r >> 16) & 255u) + (int)(r >> 24);
        d[x * 3 + k] = (float)(sum - 510) * (1.0f / 147.80054f);
      }
  }, 16);
  float sigma = 0.4f * size;
  if (sigma > 0.3f) {
    gaussian_blur(noise, sigma);
    // Blurring shrinks the deviation by the sum of the squared kernel weights along each axis; undo that.
    std::vector<float> k = gaussian_kernel(sigma);
    double e = (double)k[0] * k[0];
    for (size_t i = 1; i < k.size(); ++i) e += 2.0 * (double)k[i] * k[i];
    float gain = (float)(1.0 / e);
    for (float& v : noise.d) v *= gain;
  }
  return noise;
}

// Adds film grain to a display image (sRGB-encoded RGB in 0..1) in place: step 7 of the look on
// its own, for a film that composes its finishing steps itself. `amount` is the RMS size at mid
// grey, `size` the clump size in pixels at 1080 lines, `chroma` 0 for one pattern on all channels
// to 1 for separate ones: Look::grain, grain_size and grain_chroma. Pass ctx.seed and ctx.f.frame
// to get exactly the grain grade_frame would have added.
inline void apply_grain(Image& display, float amount, float size, float chroma, uint32_t seed, uint32_t frame) {
  if (!(amount > 0) || display.empty() || display.c != 3) return;
  const int ow = display.w, oh = display.h;
  const Image noise = grain_field(ow, oh, size * (float)oh / 1080.0f, seed, frame);
  const float cm = saturate(chroma), mono = (1.0f - cm) / std::sqrt(3.0f);
  // Mixing a shared pattern with per-channel ones changes the deviation; scale it back to 1.
  const float k0 = amount / std::sqrt(sqr(1.0f - cm) + cm * cm + 2.0f * cm * (1.0f - cm) / std::sqrt(3.0f));
  parallel_for(0, oh, [&](int y, int) {
    float* p = display.px(0, y);
    const float* g = noise.px(0, y);
    for (int x = 0; x < ow; ++x, p += 3, g += 3) {
      float l = saturate(luminance(Vec3(p[0], p[1], p[2])));
      // Full strength at mid grey, a quarter at black and at white, as in a film print.
      float k = k0 * (0.25f + 3.0f * l * (1.0f - l));
      float shared = (g[0] + g[1] + g[2]) * mono;
      for (int c = 0; c < 3; ++c) p[c] = saturate(p[c] + k * (shared + cm * g[c]));
    }
  }, 16);
}
inline void apply_grain(Image& display, const Look& look, const PostCtx& ctx) {
  apply_grain(display, look.grain, look.grain_size, look.grain_chroma, ctx.seed, (uint32_t)ctx.f.frame);
}

namespace impl {
// Brings the image an overlay function has drawn on back to what the rest of the grade expects:
// three channels at w by h, every value finite and in 0..1. An image that came back with another
// size is resampled; one with other channels keeps its first three (a single channel becomes grey).
inline void after_overlay(Image& img, int w, int h) {
  if (img.c != 3 || img.w != w || img.h != h || img.d.size() != (size_t)w * h * 3) {
    Image fixed(w, h, 3);
    if (img.w > 0 && img.h > 0 && img.c > 0 && img.d.size() == (size_t)img.w * img.h * img.c) {
      const Image r = resize(img, w, h, Filter::Tent);
      for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x)
          for (int k = 0; k < 3; ++k) fixed.at(x, y, k) = r.at(x, y, r.c >= 3 ? k : 0);
    }
    img = std::move(fixed);
  }
  for (float& v : img.d) v = v > 0.0f ? (v < 1.0f ? v : 1.0f) : 0.0f;  // NaN becomes 0
}
}  // namespace impl

// ---------------------------------------------------------------------------------------------
// Denoiser
// ---------------------------------------------------------------------------------------------
struct DenoiseParams {
  int iterations = 5;          // filter passes; pass i reaches 2 * 2^i pixels, so five cover a radius of 62
  float sigma_l = 3.0f;        // a neighbour may differ in brightness by about this many noise deviations
  float sigma_z = 1.0f;        // depth tolerance, in units of how far the surface's own slope moves depth
  float firefly = 4.0f;        // a half-buffer value this many times above its surroundings is a stray sample; 0 keeps all
  float albedo_floor = 0.02f;  // added to albedo before dividing, so black surfaces do not blow up
  // Three repairs for what one frame's feature buffers cannot describe. All are off at 0, and the
  // frame is then filtered exactly as before.
  float keep_motion = 0.0f;    // pixels; try 3. A surface that travels further than this during the exposure keeps
                               // its unfiltered samples, and so does everything on its path: depth, id and motion
                               // are taken at shutter open, so the filter would cut a staircase along the
                               // shutter-open outline and smear the streak. Grain inside a streak is not seen.
                               // Reads Frame::motion.
  float defocus = 0.0f;        // share of a pixel's blur circle; try 0.5. After filtering, a pixel the lens has thrown
                               // out of focus is averaged over this share of its own circle of confusion, which
                               // removes the speckle sixteen lens samples leave in a wide blur. Sharp pixels are
                               // not touched. Needs the camera: denoise(ctx, frame, params) or denoise_with(params).
  float flat_normal = 0.0f;    // try 0.85. Frame::normal is the shading normal, relief included, so on a rough
                               // surface few neighbours count as the same surface and little is averaged. With
                               // this set, a pixel whose 7 x 7 neighbourhood agrees on a direction (the mean of
                               // its normals is at least this long) is steered by that mean instead. Corners and
                               // edges, where the neighbourhood disagrees, keep their own. Frame::normal itself
                               // is not changed, and texture is not at stake: it is in the albedo.
};

namespace impl {
struct ExpTable {
  float t[256];
  ExpTable() {
    for (int k = 0; k < 256; ++k) t[k] = std::exp(-((float)k + 0.5f) / 32.0f);
  }
};
inline const float* exp_table() {  // exp(-x) for x in [0, 8) in steps of 1/32
  static const ExpTable e;
  return e.t;
}
inline float clean(float v) { return std::isfinite(v) && v > 0.0f ? v : 0.0f; }

// Box filter of radius r on a one-channel field, in place: the largest value in the box when
// `grow` is set (which spreads a mask by r pixels), otherwise the mean (which feathers it).
inline void box_pass(std::vector<float>& m, int w, int h, int r, bool grow) {
  std::vector<float> tmp(m.size());
  for (int pass = 0; pass < 2; ++pass) {
    const bool horizontal = pass == 0;
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        float acc = 0;
        int cnt = 0;
        for (int k = -r; k <= r; ++k) {
          const int xx = horizontal ? x + k : x, yy = horizontal ? y : y + k;
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          const float v = m[(size_t)yy * w + xx];
          acc = grow ? std::max(acc, v) : acc + v;
          ++cnt;
        }
        tmp[(size_t)y * w + x] = grow ? acc : acc / (float)cnt;
      }
    }, 16);
    m.swap(tmp);
  }
}

// What moves during the exposure. Frame::motion holds, for the surface seen through each pixel
// centre at shutter open, how far it travels on screen while the shutter is open (open minus
// close, in pixels). Every pixel that travels further than `threshold` spreads a weight of 1
// evenly along the straight line to where it ends. The weights that land on a pixel add up to
// the share of the exposure for which something moving covers it: 1 in the middle of a streak,
// falling to 0 at its two ends. `mask` is 1 where that share is above an eighth and one pixel
// around, and fades out with the streak and over the next two pixels, so kept samples meet
// filtered ones without a seam and still surroundings keep no grain. `hard` marks where the
// mask is above a half. Returns false if nothing moves.
inline bool swept_mask(const Image& motion, float threshold, std::vector<uint8_t>& hard, std::vector<float>& mask) {
  const int w = motion.w, h = motion.h;
  const size_t n = (size_t)w * h;
  mask.assign(n, 0.0f);
  bool any = false;
  const float t2 = threshold * threshold, longest = (float)(w + h);
  for (int y = 0; y < h; ++y)  // on one thread: the lines cross each other
    for (int x = 0; x < w; ++x) {
      const float* v = motion.px(x, y);
      const float len2 = v[0] * v[0] + v[1] * v[1];
      if (!(len2 > t2) || !std::isfinite(len2)) continue;
      const float len = std::sqrt(len2), run = std::min(len, longest);
      const int steps = (int)std::ceil(run);
      const float k = run / (len * (float)steps), share = 1.0f / (float)(steps + 1);
      for (int i = 0; i <= steps; ++i) {
        const int xx = (int)std::floor((float)x + 0.5f - v[0] * k * (float)i), yy = (int)std::floor((float)y + 0.5f - v[1] * k * (float)i);
        if (xx < 0 || yy < 0 || xx >= w || yy >= h) break;
        mask[(size_t)yy * w + xx] += share;
      }
      any = true;
    }
  if (!any) return false;
  for (float& v : mask) v = saturate(v * 8.0f);
  box_pass(mask, w, h, 1, true);
  hard.resize(n);
  for (size_t i = 0; i < n; ++i) hard[i] = mask[i] > 0.5f ? 1 : 0;
  box_pass(mask, w, h, 1, true);
  box_pass(mask, w, h, 1, false);
  return true;
}

// Depth of field. Sixteen lens samples cannot fill a blur circle sixty pixels across, so the
// out-of-focus parts of a frame are its noisiest, and their sharp depth buffer stops the filter
// from cleaning them. They are also the parts with no fine detail left. Each pixel is averaged
// over an ellipse that is `share` of its own circle of confusion. A neighbour only counts if its
// own blur reaches the pixel, and the radius grows from zero with the distance to the nearest
// sharp pixel, so nothing sharp bleeds into the blur, nothing in focus is touched, and there is
// no seam around a sharp object in front of a soft background.
inline void defocus_average(Image& col, const Image& depth, const Camera& cam, float share) {
  const int w = col.w, h = col.h;
  if (!(cam.fstop > 0) || !(share > 0) || depth.w != w || depth.h != h || depth.c != 1) return;
  const float fd = cam.focus_distance(), aperture = cam.focal_mm * 0.001f / cam.fstop;  // lens diameter, metres
  const float half_w = cam.sensor_mm / (2.0f * cam.focal_mm), half_h = half_w * (float)h / (float)w;
  const float r_max = 0.02f * (float)h, sq = std::max(1.0f, cam.squeeze);
  const float to_px = 0.5f * aperture / fd * cam.focal_mm / cam.sensor_mm * (float)w;
  Image rad(w, h, 1);
  std::vector<uint8_t> any_row((size_t)h, 0);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const float px = (2.0f * (((float)x + 0.5f) / (float)w + cam.shift.x) - 1.0f) * half_w;
      const float py = (1.0f - 2.0f * (((float)y + 0.5f) / (float)h + cam.shift.y)) * half_h;
      const float d = depth.at(x, y);
      // Depth is distance along the ray; blur depends on distance along the lens axis. Sky is far away.
      const float z = std::isfinite(d) && d < 1e30f ? std::max(d, 1e-6f) / std::sqrt(1.0f + px * px + py * py) : 1.0e6f;
      const float coc = to_px * std::fabs(z - fd) / z;  // radius of the blur circle, pixels
      const float r = std::min(r_max, std::max(0.0f, share * (coc - 1.5f)));
      rad.at(x, y) = r;
      if (r >= 0.5f) any_row[(size_t)y] = 1;
    }
  }, 16);
  bool any = false;
  for (uint8_t a : any_row) any = any || a;
  if (!any) return;
  {
    // Distance to the nearest pixel that is in focus, by two sweeps (chamfer distance).
    Image dist(w, h, 1);
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) dist.at(x, y) = rad.at(x, y) < 0.5f ? 0.0f : 1.0e4f;
    auto relax = [&](int x, int y, int dx, int dy, float c) {
      const int xx = x + dx, yy = y + dy;
      if (xx < 0 || yy < 0 || xx >= w || yy >= h) return;
      dist.at(x, y) = std::min(dist.at(x, y), dist.at(xx, yy) + c);
    };
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) { relax(x, y, -1, 0, 1); relax(x, y, 0, -1, 1); relax(x, y, -1, -1, 1.414f); relax(x, y, 1, -1, 1.414f); }
    for (int y = h - 1; y >= 0; --y)
      for (int x = w - 1; x >= 0; --x) { relax(x, y, 1, 0, 1); relax(x, y, 0, 1, 1); relax(x, y, 1, 1, 1.414f); relax(x, y, -1, 1, 1.414f); }
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) rad.at(x, y) = std::min(rad.at(x, y), 0.7f * std::max(0.0f, dist.at(x, y) - 1.0f));
  }
  // Forty taps on a spiral that fills the disc evenly, twice, the second time turned.
  const int N = 40;
  for (int pass = 0; pass < 2; ++pass) {
    float tx[N], ty[N], td[N];
    for (int i = 0; i < N; ++i) {
      td[i] = std::sqrt(((float)i + 0.5f) / (float)N);
      const float a = 2.39996323f * (float)i + (pass ? 1.2f : 0.0f);
      tx[i] = td[i] * std::cos(a) / sq;
      ty[i] = td[i] * std::sin(a);
    }
    const Image src = col;
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        const float r = rad.at(x, y);
        if (r < 0.5f) continue;
        Vec3 sum = src.rgb(x, y);
        float wsum = 1;
        for (int i = 0; i < N; ++i) {
          const int xx = x + (int)std::lround(tx[i] * r), yy = y + (int)std::lround(ty[i] * r);
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
          const float wgt = saturate((rad.at(xx, yy) - 0.6f * r * td[i]) / (0.25f * r + 1e-3f));
          if (wgt <= 0) continue;
          sum += src.rgb(xx, yy) * wgt;
          wsum += wgt;
        }
        col.set(x, y, sum / wsum);
      }
    }, 8);
  }
}
}  // namespace impl

// Cleans frame.color in place. The method is an edge-avoiding a-trous wavelet filter (Dammertz et
// al. 2010) guided by variance as in SVGF (Schied et al. 2017), for a single frame:
//   1. Stray bright samples are found by comparing the two half images: a firefly sits in one half
//      only, so that pixel takes the other half's value. A real small highlight is in both and stays.
//   2. Colour is divided by albedo. Texture then leaves the picture being filtered and returns
//      untouched at the end, and what is filtered is light, which is smooth.
//   3. The noise of every pixel is estimated from the difference of the halves and smoothed.
//   4. Five passes of a 5 x 5 kernel with growing gaps average each pixel with neighbours that have
//      the same normal, lie on the same surface (depth predicted along the surface's slope), and
//      whose brightness differs by no more than a few times the noise estimated for that pixel.
//   5. Pixels on silhouettes get their anti-aliased mix of the two sides back (see below).
// The last test is what protects everything the feature buffers cannot describe: reflections in a
// mirror, what is seen through glass, shadow edges. Where the picture is already clean the allowed
// difference is near zero and nothing is blurred. Sky pixels (depth INF) only mix with sky.
// Missing buffers are skipped: with no halves the noise is estimated from the neighbourhood, with
// no albedo, normal or depth those tests are simply left out.
// Three options, all off by default (see DenoiseParams):
//   keep_motion  what moves further than that many pixels during the exposure is found from
//                Frame::motion, left out of the averages of what stands still, and given back its
//                unfiltered samples at the end
//   defocus      the last step: out-of-focus pixels are averaged over a share of their blur
//                circle. `cam` is the lens the frame was shot with; without one this is skipped.
//   flat_normal  in step 4, a pixel on a flat face is steered by the mean normal of its 7 x 7
//                neighbourhood instead of its own, so relief in the shading normal no longer
//                keeps the face's pixels apart
inline void denoise(Frame& f, const DenoiseParams& prm, const Camera* cam) {
  Image& col = f.color;
  const int w = col.w, h = col.h;
  if (col.empty() || col.c != 3 || w < 3 || h < 3) return;
  const size_t n = (size_t)w * h;
  auto fits = [&](const Image& im, int c) { return im.w == w && im.h == h && im.c == c && im.d.size() == n * (size_t)c; };
  const bool has_alb = fits(f.albedo, 3), has_nrm = fits(f.normal, 3), has_dep = fits(f.depth, 1);
  const bool has_half = fits(f.half_a, 3) && fits(f.half_b, 3);
  const float floor_ = std::max(1e-3f, prm.albedo_floor);
  using impl::clean;

  for (float& v : col.d) v = clean(v);

  // What moves, and the samples as rendered, which it gets back at the end.
  std::vector<uint8_t> moving;
  std::vector<float> keep;
  Image raw;
  if (prm.keep_motion > 0 && fits(f.motion, 2) && impl::swept_mask(f.motion, prm.keep_motion, moving, keep)) raw = col;
  const uint8_t* mv = raw.empty() ? nullptr : moving.data();
  auto albedo_at = [&](size_t i) {
    if (!has_alb) return Vec3(1);
    const float* a = &f.albedo.d[i * 3];
    return Vec3(clean(a[0]) + floor_, clean(a[1]) + floor_, clean(a[2]) + floor_);
  };
  auto rgb_at = [](const Image& im, size_t i) { return Vec3(clean(im.d[i * 3]), clean(im.d[i * 3 + 1]), clean(im.d[i * 3 + 2])); };

  // Depth as 1 / distance, which is close to linear across a flat surface on screen and is 0 for sky.
  std::vector<uint8_t> sky(n, 0);
  std::vector<float> invz, gx, gy;
  if (has_dep) {
    invz.resize(n); gx.resize(n); gy.resize(n);
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        size_t i = (size_t)y * w + x;
        float d = f.depth.d[i];
        bool s = !std::isfinite(d) || d >= 1e30f;
        sky[i] = s ? 1 : 0;
        invz[i] = s ? 0.0f : 1.0f / std::max(d, 1e-6f);
      }
    }, 16);
    // Slope of 1 / distance at each pixel: the smaller of the two one-sided differences, so that a
    // pixel next to a depth edge takes its slope from its own surface.
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        size_t i = (size_t)y * w + x;
        auto slope = [&](bool has_a, size_t ia, bool has_b, size_t ib) {
          bool va = has_a && sky[ia] == sky[i], vb = has_b && sky[ib] == sky[i];
          float da = va ? invz[i] - invz[ia] : 0.0f, db = vb ? invz[ib] - invz[i] : 0.0f;
          if (va && vb) return std::fabs(da) < std::fabs(db) ? da : db;
          return va ? da : db;
        };
        gx[i] = slope(x > 0, i - 1, x + 1 < w, i + 1);
        gy[i] = slope(y > 0, i - (size_t)w, y + 1 < h, i + (size_t)w);
      }
    }, 16);
  }

  // Fireflies, division by albedo, and a first noise estimate per pixel.
  std::vector<float> irr(n * 3), lum(n), var(n), v0(n), lmin;
  if (has_half) {
    lmin.resize(n);
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        size_t i = (size_t)y * w + x;
        lmin[i] = std::min(luminance(rgb_at(f.half_a, i)), luminance(rgb_at(f.half_b, i)));
      }
    }, 16);
  }
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      size_t i = (size_t)y * w + x;
      Vec3 c = col.rgb(x, y), rho = albedo_at(i);
      float var0 = 0;
      if (has_half) {
        Vec3 a = rgb_at(f.half_a, i), b = rgb_at(f.half_b, i);
        float la = luminance(a), lb = luminance(b);
        // The dimmer half of each pixel around here is almost never a firefly, so the brightest of
        // those is a safe measure of how bright this spot really is.
        float level = 0;
        for (int yy = std::max(0, y - 1); yy <= std::min(h - 1, y + 1); ++yy)
          for (int xx = std::max(0, x - 1); xx <= std::min(w - 1, x + 1); ++xx) level = std::max(level, lmin[(size_t)yy * w + xx]);
        if (prm.firefly > 0 && std::max(la, lb) > prm.firefly * level + 0.3f) {
          c = la < lb ? a : b;
          float l = luminance(c / rho);
          var0 = 0.25f * l * l;
        } else {
          float dl = 0.5f * (luminance(a / rho) - luminance(b / rho));
          var0 = dl * dl;
        }
      }
      Vec3 ir = c / rho;
      col.set(x, y, c);
      irr[i * 3] = ir.x; irr[i * 3 + 1] = ir.y; irr[i * 3 + 2] = ir.z;
      lum[i] = luminance(ir);
      v0[i] = var0;
    }
  }, 8);
  if (!has_half) {
    // No halves: a lone pixel far brighter than all eight around it is clamped to the brightest of
    // them, and the noise is taken to be half the spread of brightness in each 3 x 3 neighbourhood.
    std::vector<float> fix(n, 1.0f);
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        size_t i = (size_t)y * w + x;
        float mx = 0, sum = 0, sum2 = 0;
        int cnt = 0;
        for (int yy = std::max(0, y - 1); yy <= std::min(h - 1, y + 1); ++yy)
          for (int xx = std::max(0, x - 1); xx <= std::min(w - 1, x + 1); ++xx) {
            size_t j = (size_t)yy * w + xx;
            if (j == i || sky[j] != sky[i]) continue;
            mx = std::max(mx, lum[j]);
            sum += lum[j]; sum2 += lum[j] * lum[j];
            ++cnt;
          }
        if (cnt < 2) continue;
        if (prm.firefly > 0 && lum[i] > prm.firefly * mx + 0.3f) fix[i] = mx / lum[i];
        float mean = sum / (float)cnt;
        v0[i] = 0.5f * std::max(0.0f, sum2 / (float)cnt - mean * mean);
      }
    }, 8);
    for (size_t i = 0; i < n; ++i)
      if (fix[i] != 1.0f) {
        irr[i * 3] *= fix[i]; irr[i * 3 + 1] *= fix[i]; irr[i * 3 + 2] *= fix[i];
        lum[i] *= fix[i];
        for (int k = 0; k < 3; ++k) col.d[i * 3 + k] *= fix[i];
      }
  }

  // One difference of two halves is a very rough estimate of noise, so smooth it. The cap by the
  // largest raw value among the neighbours of the same kind (sky or surface) stops the noise of a
  // grainy area from being credited to clean pixels next to it.
  {
    Image vb(w, h, 1);
    vb.d = v0;
    gaussian_blur(vb, 2.0f);
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        const size_t i = (size_t)y * w + x;
        float mx = 0;
        for (int yy = std::max(0, y - 1); yy <= std::min(h - 1, y + 1); ++yy)
          for (int xx = std::max(0, x - 1); xx <= std::min(w - 1, x + 1); ++xx) {
            size_t j = (size_t)yy * w + xx;
            if (sky[j] == sky[i]) mx = std::max(mx, v0[j]);
          }
        var[i] = std::min(vb.d[i], 4.0f * mx);
      }
    }, 16);
  }

  // Brightness used to compare pixels in the first pass: a 3 x 3 average, so that one noisy centre
  // pixel does not reject all of its neighbours. Later passes compare the already filtered values.
  std::vector<float> lref(n);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      size_t i = (size_t)y * w + x;
      float sum = 0, wsum = 0;
      for (int dy = -1; dy <= 1; ++dy)
        for (int dx = -1; dx <= 1; ++dx) {
          int yy = y + dy, xx = x + dx;
          if (yy < 0 || yy >= h || xx < 0 || xx >= w) continue;
          size_t j = (size_t)yy * w + xx;
          if (sky[j] != sky[i]) continue;
          float k = (float)((2 - std::abs(dx)) * (2 - std::abs(dy)));
          sum += k * lum[j]; wsum += k;
        }
      lref[i] = sum / wsum;
    }
  }, 16);

  const std::vector<float> var_first = var;  // the noise of the unfiltered pixels, for step 5
  std::vector<float> irr2(n * 3), lum2(n), var2(n);
  const float* E = impl::exp_table();
  const float K[5] = {1.0f / 16, 1.0f / 4, 3.0f / 8, 1.0f / 4, 1.0f / 16};
  // Relief in the shading normal tells the pixels of one flat face apart. With flat_normal set, a
  // pixel whose 7 x 7 neighbourhood agrees on a direction is steered by the neighbourhood's mean.
  // Normals shorter than a half (sky, or a volume that took most of the samples) take no part.
  std::vector<float> flat;
  if (prm.flat_normal > 0 && has_nrm) {
    std::vector<float> sum[4];
    for (auto& v : sum) v.assign(n, 0.0f);
    const float* src = f.normal.d.data();
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        const size_t i = (size_t)y * w + x;
        const float* q = src + i * 3;
        if (!(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] > 0.25f)) continue;
        sum[0][i] = q[0]; sum[1][i] = q[1]; sum[2][i] = q[2]; sum[3][i] = 1.0f;
      }
    }, 16);
    const std::vector<float> own = sum[3];
    for (auto& v : sum) impl::box_pass(v, w, h, 3, false);
    flat = f.normal.d;
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        const size_t i = (size_t)y * w + x;
        if (!(own[i] > 0) || !(sum[3][i] > 0)) continue;
        const float mx = sum[0][i] / sum[3][i], my = sum[1][i] / sum[3][i], mz = sum[2][i] / sum[3][i];
        const float len = std::sqrt(mx * mx + my * my + mz * mz);
        if (len >= prm.flat_normal) { flat[i * 3] = mx / len; flat[i * 3 + 1] = my / len; flat[i * 3 + 2] = mz / len; }
      }
    }, 16);
  }
  const float* nrm = has_nrm ? (flat.empty() ? f.normal.d.data() : flat.data()) : nullptr;
  const uint8_t* sk = sky.data();
  for (int it = 0; it < prm.iterations; ++it) {
    const int s = 1 << it;
    if (s >= std::max(w, h)) break;
    const float* I = irr.data();
    const float* V = var.data();
    const float* L = it == 0 ? lref.data() : lum.data();
    // The 3 x 3 average compared in the first pass carries 0.375 of a single pixel's noise. Averages
    // can agree by accident where the pixels do not (two stars either side of a sky pixel), so the
    // first pass also asks the pixels themselves to agree, to within twice the usual allowance.
    const float lsd = it == 0 ? 0.375f : 1.0f;
    const float* R = lum.data();
    const bool first = it == 0;
    const float* Z = has_dep ? invz.data() : nullptr;
    float* I2 = irr2.data();
    float* L2 = lum2.data();
    float* V2 = var2.data();
    parallel_for(0, h, [&](int y, int) {
      for (int x = 0; x < w; ++x) {
        const size_t i = (size_t)y * w + x;
        const uint8_t ski = sk[i];
        const float lp = L[i];
        const float sd = std::sqrt(std::max(V[i], 0.0f));
        const float inv_l = 1.0f / (prm.sigma_l * sd * lsd + 1e-4f * (lp + 0.01f));
        const float inv_raw = 1.0f / (2.0f * prm.sigma_l * sd + 1e-4f * (R[i] + 0.01f));
        float dp = 0, gxp = 0, gyp = 0, inv_z = 0;
        if (Z) {
          dp = Z[i]; gxp = gx[i] * (float)s; gyp = gy[i] * (float)s;
          inv_z = 1.0f / (prm.sigma_z * (std::fabs(gxp) + std::fabs(gyp)) + 0.005f * dp + 1e-12f);
        }
        const float* np = nrm && !ski ? nrm + i * 3 : nullptr;
        const float wc = K[2] * K[2];
        float sw = wc, sr = wc * I[i * 3], sg = wc * I[i * 3 + 1], sb = wc * I[i * 3 + 2], sv = wc * wc * V[i];
        for (int dy = -2; dy <= 2; ++dy) {
          const int yy = y + dy * s;
          if (yy < 0 || yy >= h) continue;
          for (int dx = -2; dx <= 2; ++dx) {
            const int xx = x + dx * s;
            if (xx < 0 || xx >= w || (dx == 0 && dy == 0)) continue;
            const size_t j = (size_t)yy * w + xx;
            if (sk[j] != ski) continue;
            if (mv && mv[j] != mv[i]) continue;  // a streak and what stands still do not mix
            float wt = K[dy + 2] * K[dx + 2];
            if (np) {
              const float* nq = nrm + j * 3;
              float dn = np[0] * nq[0] + np[1] * nq[1] + np[2] * nq[2];
              if (!(dn > 0.0f)) continue;
              dn = std::min(dn, 1.0f);
              dn *= dn; dn *= dn; dn *= dn; dn *= dn; dn *= dn;  // to the 32nd power: 10 degrees apart still counts 0.6
              wt *= dn;
            }
            float e = std::fabs(L[j] - lp) * inv_l;
            if (first) e += std::fabs(R[j] - R[i]) * inv_raw;
            if (Z) e += std::fabs(Z[j] - (dp + gxp * (float)dx + gyp * (float)dy)) * inv_z;
            if (!(e < 8.0f)) continue;
            wt *= E[(int)(e * 32.0f)];
            sw += wt;
            sr += wt * I[j * 3]; sg += wt * I[j * 3 + 1]; sb += wt * I[j * 3 + 2];
            sv += wt * wt * V[j];
          }
        }
        const float inv = 1.0f / sw;
        I2[i * 3] = sr * inv; I2[i * 3 + 1] = sg * inv; I2[i * 3 + 2] = sb * inv;
        L2[i] = luminance(Vec3(sr, sg, sb)) * inv;
        V2[i] = sv * inv * inv;
      }
    }, 4);
    irr.swap(irr2); lum.swap(lum2); var.swap(var2);
  }

  Image out(w, h, 3);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      size_t i = (size_t)y * w + x;
      out.set(x, y, Vec3(irr[i * 3], irr[i * 3 + 1], irr[i * 3 + 2]) * albedo_at(i));
    }
  }, 16);
  // The two options, after whichever way the filtered picture was finished.
  auto finish = [&]() {
    if (mv)
      parallel_for(0, h, [&](int y, int) {
        for (int x = 0; x < w; ++x) {
          const float k = keep[(size_t)y * w + x];
          if (k > 0) col.set(x, y, lerp(col.rgb(x, y), raw.rgb(x, y), k));
        }
      }, 16);
    if (cam && prm.defocus > 0 && has_dep) impl::defocus_average(col, f.depth, *cam, prm.defocus);
  };
  if (!has_dep && !has_nrm) {
    col.d.swap(out.d);
    finish();
    return;
  }
  // 5. Put soft edges back. The colour of a pixel on a silhouette is a mix of the two surfaces it
  // straddles, but its features describe only one of them, so the filter above has made it purely
  // that one and the edge has turned into a staircase. The unfiltered colour still knows the mix:
  // find where it lies between the cleaned colours on either side of the edge and use that share.
  // This is done only when the pixel leans toward the far side by more than its noise explains.
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * w + x;
      const Vec3 own = out.rgb(x, y);
      Vec3 other = own;
      float best = 0;
      const int ox[4] = {-1, 1, 0, 0}, oy[4] = {0, 0, -1, 1};
      for (int k = 0; k < 4; ++k) {
        const int xx = x + ox[k], yy = y + oy[k];
        if (xx < 0 || xx >= w || yy < 0 || yy >= h) continue;
        const size_t j = (size_t)yy * w + xx;
        bool edge = sky[j] != sky[i];
        if (!edge && nrm) edge = nrm[i * 3] * nrm[j * 3] + nrm[i * 3 + 1] * nrm[j * 3 + 1] + nrm[i * 3 + 2] * nrm[j * 3 + 2] < 0.9f;
        if (!edge && has_dep) {
          float tol = prm.sigma_z * (std::fabs(gx[i]) + std::fabs(gy[i])) + 0.005f * invz[i] + 1e-12f;
          edge = std::fabs(invz[j] - (invz[i] + gx[i] * (float)ox[k] + gy[i] * (float)oy[k])) > 2.0f * tol;
        }
        if (!edge) continue;
        Vec3 q = out.rgb(xx, yy);
        float d2 = length2(q - own);
        if (d2 > best) { best = d2; other = q; }
      }
      Vec3 result = own;
      if (best > 1e-10f) {
        const Vec3 axis = own - other;
        const float share = dot(col.rgb(x, y) - other, axis) / best;  // 1 on this pixel's own side, 0 on the far side
        const float lean = (1.0f - share) * std::sqrt(best);
        const float noise = 1.7f * std::sqrt(std::max(var_first[i], 0.0f)) * luminance(albedo_at(i));
        if (lean > noise) {
          float t = noise > 0 ? smoothstep(noise, 2.5f * noise, lean) : 1.0f;
          result = own + axis * (t * (saturate(share) - 1.0f));
        }
      }
      col.set(x, y, result);
    }
  }, 16);
  finish();
}
inline void denoise(Frame& f, const DenoiseParams& prm = DenoiseParams()) { denoise(f, prm, nullptr); }

// The same with a film's context: nothing in guide mode or when ctx.q.denoise is false, and the
// shot's lens from ctx.cam for DenoiseParams::defocus (not used when ctx.q.depth_of_field is off,
// because the frame then has no blur).
inline void denoise(const PostCtx& ctx, Frame& f, const DenoiseParams& prm) {
  if (ctx.mode == Mode::Guide || !ctx.q.denoise) return;
  denoise(f, prm, ctx.q.depth_of_field ? &ctx.cam : nullptr);
}
// A denoiser for Film::denoise with settings of your own:
//   lk::post::DenoiseParams p;  p.keep_motion = 3;  p.defocus = 0.5f;
//   film.denoise = lk::post::denoise_with(p);
inline DenoiseFn denoise_with(const DenoiseParams& prm) {
  return [prm](const PostCtx& ctx, Frame& f) { denoise(ctx, f, prm); };
}

}  // namespace post

// ---------------------------------------------------------------------------------------------
// Entry points
// ---------------------------------------------------------------------------------------------
// Cleans frame.color in place. Does nothing in guide mode or when ctx.q.denoise is false.
inline void denoise_frame(const PostCtx& ctx, Frame& frame) {
  if (ctx.mode == Mode::Guide || !ctx.q.denoise) return;
  post::denoise(frame);
}

// Applies the look to frame.color and returns sRGB-encoded RGB in [0, 1] at ctx.out_w by ctx.out_h
// (the frame's own size if those are zero). Reads nothing but frame.color. In guide mode it only
// resamples without overshoot and encodes, so flat key colours come out exact, and Look::overlay
// is not called. To put a title into the picture set Look::overlay; do not draw on `display`
// afterwards, which leaves the title on top of the grain.
inline void grade_frame(const Look& look, const PostCtx& ctx, const Frame& frame, Image& display) {
  const Image& src = frame.color;
  const int fw = src.w, fh = src.h;
  const int ow = ctx.out_w > 0 ? ctx.out_w : fw, oh = ctx.out_h > 0 ? ctx.out_h : fh;
  if (src.empty() || fw < 1 || fh < 1 || ow < 1 || oh < 1) {
    display.resize(std::max(ow, 0), std::max(oh, 0), 3);
    return;
  }
  const bool guide = ctx.mode == Mode::Guide;
  const bool resample = ow != fw || oh != fh, shrink = ow < fw || oh < fh;

  // A working copy: three channels, finite, not negative, with exposure applied.
  const float gain = guide ? 1.0f : std::pow(2.0f, look.exposure);
  Image img(fw, fh, 3);
  parallel_for(0, fh, [&](int y, int) {
    const float* s = src.px(0, y);
    float* d = img.px(0, y);
    for (int x = 0; x < fw; ++x)
      for (int k = 0; k < 3; ++k) d[x * 3 + k] = post::impl::clean(s[(size_t)x * src.c + (k < src.c ? k : 0)]) * gain;
  }, 16);
  auto encode = [&](Image& im) {
    parallel_for(0, im.h, [&](int y, int) {
      float* p = im.px(0, y);
      for (int j = 0; j < im.w * 3; ++j) p[j] = srgb_encode(p[j]);
    }, 16);
  };

  if (guide) {
    if (resample) img = post::resize(img, ow, oh, shrink ? post::Filter::Box : post::Filter::Tent);
    encode(img);
    display = std::move(img);
    return;
  }

  post::lens_geometry(img, look.distortion, look.chromatic_aberration);
  post::lens_effects(img, look);

  // Grade and tone curve. Pixels are averaged together in linear light when the frame is being
  // shrunk, and stretched in encoded values when it is being enlarged, where ringing shows least.
  const post::ColorPipe pipe(look);
  const bool encode_first = !(resample && shrink);
  parallel_for(0, fh, [&](int y, int) {
    float* p = img.px(0, y);
    for (int x = 0; x < fw; ++x, p += 3) {
      Vec3 c = pipe.apply(Vec3(p[0], p[1], p[2]));
      if (encode_first) c = srgb_encode(c);
      p[0] = c.x; p[1] = c.y; p[2] = c.z;
    }
  }, 16);
  if (resample) {
    img = post::resize(img, ow, oh, post::Filter::Lanczos3);
    if (!encode_first) encode(img);
    else for (float& v : img.d) v = saturate(v);
  }

  if (look.custom_display)
    parallel_for(0, oh, [&](int y, int) {
      for (int x = 0; x < ow; ++x) img.set(x, y, vclamp(look.custom_display(img.rgb(x, y)), 0.0f, 1.0f));
    }, 16);

  if (look.sharpen > 0) {
    Image soft = img;
    post::gaussian_blur(soft, std::max(0.3f, look.sharpen_radius * (float)oh / 1080.0f));
    const float amount = look.sharpen;
    parallel_for(0, oh, [&](int y, int) {
      float* p = img.px(0, y);
      const float* q = soft.px(0, y);
      for (int j = 0; j < ow * 3; ++j) p[j] = saturate(p[j] + amount * (p[j] - q[j]));
    }, 16);
  }

  // The film's own drawing goes onto the finished picture here, before the grain, so that a title
  // is part of the print: same grain, same fade, cut by the same bars.
  if (look.overlay) {
    look.overlay(ctx, img);
    post::impl::after_overlay(img, ow, oh);
  }

  post::apply_grain(img, look, ctx);

  if (look.fade > 0) {
    const float t = saturate(look.fade);
    const Vec3 to = vclamp(look.fade_color, 0.0f, 1.0f);
    parallel_for(0, oh, [&](int y, int) {
      for (int x = 0; x < ow; ++x) img.set(x, y, lerp(img.rgb(x, y), to, t));
    }, 16);
  }

  if (look.letterbox > 0) {
    // Bars above and below when the wanted picture is wider than the frame, at the sides when it is narrower.
    int bar_y = std::max(0, (oh - (int)std::lround((double)ow / look.letterbox)) / 2);
    int bar_x = std::max(0, (ow - (int)std::lround((double)oh * look.letterbox)) / 2);
    for (int y = 0; y < oh; ++y)
      for (int x = 0; x < ow; ++x)
        if (y < bar_y || y >= oh - bar_y || x < bar_x || x >= ow - bar_x) img.set(x, y, Vec3(0));
  }
  display = std::move(img);
}

}  // namespace lk
