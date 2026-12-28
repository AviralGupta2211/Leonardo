// Checks for post.h. Prints one line per check and returns non-zero if any fails.
//   post_test                 every check, including the timing at 1920x1080 on 4 threads
//   post_test --quick         skips the timing
//   post_test --pictures DIR  also writes contact sheets of the look and the denoiser into DIR
#include "kit/post.h"

#include <cstdio>
#include <cstring>
#include <ctime>
#include <memory>

using namespace lk;

static int failures = 0;

static void check(bool ok, const std::string& what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what.c_str());
  if (!ok) ++failures;
}

// Given constants, a compiler works srgb_encode out by itself, and the last bit can differ from what
// the kit computes while the test runs. So a colour that has to match bit for bit is loaded first.
static Vec3 encoded_at_run_time(Vec3 linear) {
  volatile float r = linear.x, g = linear.y, b = linear.z;
  return srgb_encode(Vec3(r, g, b));
}

// Roughly normal, mean 0, deviation 1, from a hash.
static float gauss(uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
  uint32_t r = hash4(a, b, c, d);
  int s = (int)(r & 255u) + (int)((r >> 8) & 255u) + (int)((r >> 16) & 255u) + (int)(r >> 24);
  return (float)(s - 510) / 147.8f;
}

static PostCtx make_ctx(int w, int h, Mode mode = Mode::Final, int frame = 0) {
  PostCtx c;
  c.mode = mode;
  c.f.mode = mode;
  c.f.frame = frame;
  c.out_w = w;
  c.out_h = h;
  c.seed = hash_combine(7u, (uint32_t)frame);
  return c;
}

static double mean_of(const Image& im) {
  double s = 0;
  for (float v : im.d) s += v;
  return s / (double)im.d.size();
}

// A synthetic render with known truth. Top: sky with stars. Left: a bright wall with a hard shadow
// (no feature marks it) and a mirror patch showing fine stripes (features flat, picture not).
// Right: a darker slanted wall, textured pixel by pixel in its lower half. The walls meet at a hard
// edge at x = 0.45 w. Noise is 25% of the signal, as two independent half images.
struct Synth {
  Frame frame;
  Image truth;
  int edge_x = 0, shadow_x = 0;
};
static Synth make_synth(int w, int h, uint32_t seed, bool fireflies, bool features = true) {
  Synth s;
  s.frame.alloc(w, h);
  s.truth.resize(w, h, 3);
  s.edge_x = (int)(0.45f * w);
  s.shadow_x = (int)(0.20f * w);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      float u = (float)x / w, v = (float)y / h;
      Vec3 alb(0.7f), nrm(0, 0, 1), truth;
      float depth = 5.0f, noise = 0.25f;
      bool sky = v < 0.15f;
      if (sky) {
        alb = lerp(Vec3(0.75f, 0.85f, 1.0f), Vec3(0.2f, 0.4f, 0.9f), v / 0.15f);
        if (hash01((uint32_t)x, (uint32_t)y, 91u) < 0.01f) alb = Vec3(6.0f);
        truth = alb;
        nrm = Vec3(0);
        depth = INF;
        noise = 0;
      } else {
        float light = 0.55f + 0.35f * std::sin(u * 5.0f) * std::cos(v * 4.0f);
        if (x < s.edge_x) {
          if (x < s.shadow_x && v > 0.55f) light *= 0.3f;
          truth = alb * light;
          if (u >= 0.25f && u < 0.40f && v >= 0.6f && v < 0.9f) {  // the mirror
            alb = Vec3(1);
            truth = Vec3((x / 3) % 2 ? 0.85f : 0.15f);
            noise = 0.02f;
          }
        } else {
          nrm = Vec3(0.6f, 0, 0.8f);
          depth = 8.0f + 3.0f * (u - 0.45f) + 0.4f * v;
          if (v > 0.5f) alb = Vec3(0.15f) + Vec3(hash01((uint32_t)x, (uint32_t)y, 1u), hash01((uint32_t)x, (uint32_t)y, 2u), hash01((uint32_t)x, (uint32_t)y, 3u)) * 0.8f;
          truth = alb * (light * 0.35f);
        }
      }
      uint32_t px = (uint32_t)(y * w + x);
      Vec3 half[2];
      for (int k = 0; k < 2; ++k) {
        float shared = gauss(seed, px, (uint32_t)k, 0u);
        Vec3 own(gauss(seed, px, (uint32_t)k, 1u), gauss(seed, px, (uint32_t)k, 2u), gauss(seed, px, (uint32_t)k, 3u));
        half[k] = vmax(truth * (Vec3(1.0f) + (Vec3(shared) * 0.9f + own * 0.3f) * (noise * 1.4142f)), Vec3(0));
      }
      if (fireflies && !sky && hash01(seed, px, 55u) < 0.002f) half[0] += Vec3(40.0f, 36.0f, 30.0f);
      s.truth.set(x, y, truth);
      s.frame.half_a.set(x, y, half[0]);
      s.frame.half_b.set(x, y, half[1]);
      s.frame.color.set(x, y, (half[0] + half[1]) * 0.5f);
      s.frame.albedo.set(x, y, alb);
      s.frame.normal.set(x, y, nrm);
      s.frame.depth.at(x, y) = depth;
    }
  }, 8);
  if (!features) {
    s.frame.half_a = Image(); s.frame.half_b = Image(); s.frame.albedo = Image();
    s.frame.normal = Image(); s.frame.depth = Image();
  }
  return s;
}

struct Box { int x0, y0, x1, y1; };
static double rms(const Image& a, const Image& b, Box r) {
  double s = 0;
  long n = 0;
  for (int y = r.y0; y < r.y1; ++y)
    for (int x = r.x0; x < r.x1; ++x)
      for (int k = 0; k < 3; ++k) { double d = a.at(x, y, k) - b.at(x, y, k); s += d * d; ++n; }
  return std::sqrt(s / (double)std::max(1L, n));
}
// Mean of the columns [x0, x1) over rows [y0, y1), all channels.
static double strip(const Image& a, int x0, int x1, int y0, int y1) {
  double s = 0;
  long n = 0;
  for (int y = y0; y < y1; ++y)
    for (int x = x0; x < x1; ++x)
      for (int k = 0; k < 3; ++k) { s += a.at(x, y, k); ++n; }
  return s / (double)n;
}

// A bright disc that travels `travel` pixels to the right while the shutter is open, in front of a
// lit wall. Colour, the two halves, albedo and normal are averages of 16 samples spread over the
// exposure, as the path tracer makes them; depth and motion come from the pixel centre at shutter
// open, as render.h fills them. Truth is the exact average over the exposure.
struct Moving {
  Frame frame;
  Image truth, cover;  // cover: the share of the exposure for which the disc covers each pixel
};
static Moving make_moving(int w, int h, float travel, uint32_t seed) {
  Moving m;
  m.frame.alloc(w, h);
  m.truth.resize(w, h, 3);
  m.cover.resize(w, h, 1);
  const float cx = 0.30f * w, cy = 0.5f * h, rad = 0.22f * h;
  const Vec3 wall_alb(0.55f, 0.50f, 0.45f), disc_alb(0.90f, 0.82f, 0.60f);
  const int N = 16;
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const float u = (x + 0.5f) / w, v = (y + 0.5f) / h;
      const Vec3 wall = wall_alb * (0.40f + 0.25f * std::sin(u * 4.0f) * std::cos(v * 3.0f)), disc = disc_alb * 1.5f;
      auto inside = [&](float t) {
        float dx = x + 0.5f - (cx + travel * t), dy = y + 0.5f - cy;
        return dx * dx + dy * dy < rad * rad;
      };
      int hits = 0;
      for (int k = 0; k < 256; ++k) hits += inside((k + 0.5f) / 256.0f) ? 1 : 0;
      const float c = hits / 256.0f;
      const uint32_t px = (uint32_t)(y * w + x);
      Vec3 sum[2] = {Vec3(0), Vec3(0)}, alb(0), nrm(0);
      for (int k = 0; k < N; ++k) {
        const bool in = inside(((float)k + hash01(seed ^ 0x51u, px, (uint32_t)k)) / (float)N);
        const float shared = gauss(seed, px, (uint32_t)k, 0u);
        const Vec3 own(gauss(seed, px, (uint32_t)k, 1u), gauss(seed, px, (uint32_t)k, 2u), gauss(seed, px, (uint32_t)k, 3u));
        sum[k & 1] += vmax((in ? disc : wall) * (Vec3(1.0f) + (Vec3(shared) * 0.9f + own * 0.3f) * 0.7f), Vec3(0));
        alb += in ? disc_alb : wall_alb;
        nrm += in ? Vec3(0, 0.6f, 0.8f) : Vec3(0, 0, 1);
      }
      const bool at_open = inside(0.0f);
      m.truth.set(x, y, lerp(wall, disc, c));
      m.cover.at(x, y) = c;
      m.frame.half_a.set(x, y, sum[0] / (float)(N / 2));
      m.frame.half_b.set(x, y, sum[1] / (float)(N / 2));
      m.frame.color.set(x, y, (sum[0] + sum[1]) / (float)N);
      m.frame.albedo.set(x, y, alb / (float)N);
      m.frame.normal.set(x, y, nrm / (float)N);
      m.frame.depth.at(x, y) = at_open ? 3.0f : 5.0f;
      m.frame.id.at(x, y) = at_open ? 2.0f : 1.0f;
      m.frame.motion.px(x, y)[0] = at_open ? -travel : 0.0f;  // open minus close
      m.frame.motion.px(x, y)[1] = 0.0f;
    }
  }, 8);
  return m;
}

// Shallow depth of field. Left: a card in focus with pixel-fine texture. Right: a wall of facets
// 4 m away, each with its own colour, brightness and tilt, a few of them lamps, seen through an
// 85 mm lens at f/1.4 focused at 1 m, so every point is spread over a blur circle `coc` pixels in
// radius. Colour, halves, albedo and normal average 16 lens samples, as render.h makes them (the
// averaged normal of a blurred pixel is therefore shorter than 1); depth is that of the pixel centre.
struct Soft {
  Frame frame;
  Image truth;
  Camera cam;
  float coc = 0;
  int split = 0;
};
static Soft make_defocus(int w, int h, uint32_t seed) {
  Soft s;
  s.frame.alloc(w, h);
  s.truth.resize(w, h, 3);
  s.cam.pos = Vec3(0, 0, 0); s.cam.target = Vec3(0, 0, -1);
  s.cam.focal_mm = 85; s.cam.sensor_mm = 36; s.cam.fstop = 1.4f; s.cam.focus = 1.0f;
  const float z_far = 4.0f;
  // From first principles: seen from a point at z_far the lens spans lens_radius * (z_far - focus) / z_far
  // on the plane of focus, and that plane is focus * sensor / focal metres wide across w pixels.
  s.coc = s.cam.lens_radius() * (z_far - s.cam.focus) / z_far * (float)w / (s.cam.focus * s.cam.sensor_mm / s.cam.focal_mm);
  s.split = (int)(0.3f * w);
  const float R = s.coc;
  // The far wall as a pinhole would see it.
  auto wall_at = [&](int x, int y, Vec3& alb, Vec3& nrm) {
    const int bx = (x + 4000) / 11, by = (y + 4000) / 11;
    const float t = hash01((uint32_t)bx, (uint32_t)by, 17u);
    alb = Vec3(0.25f + 0.6f * t, 0.3f + 0.4f * hash01((uint32_t)bx, (uint32_t)by, 18u), 0.6f - 0.4f * t);
    nrm = normalize(Vec3(1.6f * hash01((uint32_t)bx, (uint32_t)by, 20u) - 0.8f, 1.6f * hash01((uint32_t)bx, (uint32_t)by, 21u) - 0.8f, 1.0f));
    float light = ((bx + by) % 2) ? 0.9f : 0.15f;
    if (hash01((uint32_t)bx, (uint32_t)by, 19u) < 0.10f && (x + 4000) % 11 < 5 && (y + 4000) % 11 < 5) light = 7.0f;  // a lamp
    return alb * light;
  };
  const int N = 16;
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const uint32_t px = (uint32_t)(y * w + x);
      const Ray ray = s.cam.ray((x + 0.5f) / w, (y + 0.5f) / h, (float)w / (float)h);
      const float cosine = dot(ray.d, Vec3(0, 0, -1));
      const bool card = x < s.split;
      Vec3 sum[2] = {Vec3(0), Vec3(0)}, alb_sum(0), nrm_sum(0), truth(0);
      if (card) {
        Vec3 alb = (((x + y) / 3) % 2 ? Vec3(0.85f, 0.78f, 0.62f) : Vec3(0.16f, 0.22f, 0.34f)) * (0.8f + 0.2f * hash01((uint32_t)x, (uint32_t)y, 1u));
        truth = alb * 0.6f;
        for (int k = 0; k < N; ++k) {
          sum[k & 1] += vmax(truth * (1.0f + 0.5f * gauss(seed, px, (uint32_t)k, 0u)), Vec3(0));
          alb_sum += alb;
          nrm_sum += Vec3(0, 0, 1);
        }
      } else {
        const float turn = 6.2832f * hash01(seed ^ 0x77u, px, 0u);
        for (int k = 0; k < N; ++k) {
          const float r = R * std::sqrt(((float)k + hash01(seed ^ 0x78u, px, (uint32_t)k)) / (float)N), a = turn + 2.39996323f * (float)k;
          Vec3 alb, nrm;
          const Vec3 c = wall_at((int)std::floor(x + 0.5f + r * std::cos(a)), (int)std::floor(y + 0.5f + r * std::sin(a)), alb, nrm);
          sum[k & 1] += vmax(c * (1.0f + 0.3f * gauss(seed, px, (uint32_t)k, 0u)), Vec3(0));
          alb_sum += alb;
          nrm_sum += nrm;
        }
        int cnt = 0;
        const int ri = (int)std::ceil(R);
        for (int j = -ri; j <= ri; ++j)  // every pixel of the wall whose centre lies in the blur circle
          for (int i = -ri; i <= ri; ++i) {
            if ((float)(i * i + j * j) > R * R) continue;
            Vec3 alb, nrm;
            truth += wall_at(x + i, y + j, alb, nrm);
            ++cnt;
          }
        truth = truth / (float)cnt;
      }
      s.truth.set(x, y, truth);
      s.frame.half_a.set(x, y, sum[0] / (float)(N / 2));
      s.frame.half_b.set(x, y, sum[1] / (float)(N / 2));
      s.frame.color.set(x, y, (sum[0] + sum[1]) / (float)N);
      s.frame.albedo.set(x, y, alb_sum / (float)N);
      s.frame.normal.set(x, y, nrm_sum / (float)N);
      s.frame.depth.at(x, y) = (card ? s.cam.focus : z_far) / cosine;  // distance along the ray
    }
  }, 8);
  return s;
}

// RMS over the pixels where pick(x, y) is true, of the difference a - b, optionally after blurring
// the difference by `sigma` pixels, which leaves out fine grain and keeps errors of shape.
// A rough wall in shade that meets a brighter wall at a corner two thirds of the way across. Both
// are flat, with pixel-fine texture in the albedo and, when `relief` is set, a shading normal
// tilted by about twenty degrees from pixel to pixel, as a sandy surface's is. The light on
// each face is even, so the true picture is the albedo times one brightness per face. Four
// samples a pixel. On the dark face one sample in twenty-five is a bounce that found the sun,
// eight times the face's brightness, which there is still far under what the stray-sample test
// catches.
struct Rough {
  Frame frame;
  Image truth;
  int corner = 0;
};
static Rough make_rough(int w, int h, uint32_t seed, bool relief) {
  Rough r;
  r.corner = (2 * w) / 3;
  r.frame.alloc(w, h);
  r.truth.resize(w, h, 3);
  const int N = 4;
  const int corner = r.corner;
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const bool side = x >= corner;
      const uint32_t px = (uint32_t)(y * w + x);
      const Vec3 alb = (side ? Vec3(0.55f, 0.50f, 0.45f) : Vec3(0.60f, 0.30f, 0.22f)) * (0.6f + 0.8f * hash01(seed ^ 0x77u, px, 1u));
      const float light = side ? 0.60f : 0.03f;
      Vec3 sum[2] = {Vec3(0), Vec3(0)};
      for (int k = 0; k < N; ++k) {
        float m = 1.0f + 0.1f * gauss(seed, px, (uint32_t)k, 0u);
        if (!side) m *= hash01(seed ^ 0x99u, px, (uint32_t)k) < 0.04f ? 8.0f : 0.7083333f;
        sum[k & 1] += alb * (light * std::max(0.0f, m));
      }
      const Vec3 face = side ? Vec3(0.8f, 0, 0.6f) : Vec3(0, 0, 1), up(0, 1, 0), across = side ? Vec3(0.6f, 0, -0.8f) : Vec3(1, 0, 0);
      const float t = relief ? 0.40f : 0.0f;
      r.truth.set(x, y, alb * light);
      r.frame.half_a.set(x, y, sum[0] / (float)(N / 2));
      r.frame.half_b.set(x, y, sum[1] / (float)(N / 2));
      r.frame.color.set(x, y, (sum[0] + sum[1]) / (float)N);
      r.frame.albedo.set(x, y, alb);
      r.frame.normal.set(x, y, normalize(face + up * (t * gauss(seed, px, 7u, 1u)) + across * (t * gauss(seed, px, 7u, 2u))));
      r.frame.depth.at(x, y) = 5.0f + (side ? 0.02f * (float)(x - corner) : 0.0f);
      r.frame.id.at(x, y) = side ? 2.0f : 1.0f;
    }
  }, 8);
  return r;
}

template <class Pick> static double rms_where(const Image& a, const Image& b, float sigma, Pick pick) {
  Image d(a.w, a.h, 3);
  for (size_t i = 0; i < d.d.size(); ++i) d.d[i] = a.d[i] - b.d[i];
  if (sigma > 0) post::gaussian_blur(d, sigma);
  double s = 0;
  long n = 0;
  for (int y = 0; y < d.h; ++y)
    for (int x = 0; x < d.w; ++x)
      if (pick(x, y))
        for (int k = 0; k < 3; ++k) { s += (double)d.at(x, y, k) * d.at(x, y, k); ++n; }
  return std::sqrt(s / (double)std::max(1L, n));
}

// The look test picture, scene-linear: a grey ramp in stops, a linear ramp, colour patches at three
// exposures, a grid, and small very bright lights on a dark field.
static Image test_picture(int w, int h) {
  Image im(w, h, 3);
  const Vec3 hues[8] = {{1, 0.02f, 0.02f}, {1, 0.35f, 0.02f}, {1, 0.85f, 0.05f}, {0.05f, 1, 0.05f},
                        {0.02f, 0.8f, 1}, {0.02f, 0.05f, 1}, {0.6f, 0.05f, 1}, {1, 0.05f, 0.6f}};
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      float u = (x + 0.5f) / w, v = (y + 0.5f) / h;
      Vec3 c(0.02f);
      if (v < 0.12f) c = Vec3(0.18f * std::pow(2.0f, std::floor(u * 13.0f) - 6.0f));       // grey steps, -6 to +6 stops
      else if (v < 0.22f) c = Vec3(u * 1.2f);                                                 // linear ramp
      else if (v < 0.58f) {                                                                   // colour patches
        int col = std::min(7, (int)(u * 8.0f)), row = (int)((v - 0.22f) / 0.12f);
        float level = row == 0 ? 0.25f : row == 1 ? 1.0f : 8.0f;
        c = hues[col] * level;
        if (fract(u * 8.0f) < 0.04f) c = Vec3(0.02f);
      } else if (u < 0.35f) {                                                                 // grid on mid grey
        c = Vec3(0.18f);
        if (x % 16 == 0 || y % 16 == 0) c = Vec3(0.9f);
      } else if (u > 0.8f) {                                                                  // skin, foliage, sky, white
        int row = std::min(3, (int)((v - 0.58f) / 0.105f));
        const Vec3 nat[4] = {{0.55f, 0.32f, 0.22f}, {0.12f, 0.22f, 0.06f}, {0.20f, 0.36f, 0.72f}, {1.0f, 1.0f, 1.0f}};
        c = nat[row];
      }
      im.set(x, y, c);
    }
  // Lights: white, warm and blue, 2 px across, from 20 to 300 times white.
  const Vec3 tints[3] = {{1, 1, 1}, {1, 0.55f, 0.2f}, {0.25f, 0.45f, 1}};
  for (int i = 0; i < 6; ++i) {
    int cx = (int)(w * (0.42f + 0.065f * i)), cy = (int)(h * (0.70f + 0.16f * (i % 2)));
    float power = 20.0f * std::pow(1.8f, (float)i);
    int r = std::max(1, w / 480);
    for (int y = cy - r; y < cy + r; ++y)
      for (int x = cx - r; x < cx + r; ++x) im.set(x, y, tints[i % 3] * power);
  }
  return im;
}

static void tile(Image& sheet, const Image& im, int tx, int ty) {
  for (int y = 0; y < im.h; ++y)
    for (int x = 0; x < im.w; ++x) sheet.set(tx * im.w + x, ty * im.h + y, im.rgb(x, y));
}

static void pictures(const std::string& dir) {
  make_dirs(dir);
  const int w = 480, h = 270;
  Frame f;
  f.color = test_picture(w, h);
  f.w = w; f.h = h;
  PostCtx ctx = make_ctx(w, h);
  auto shot = [&](const Look& l) { Image d; grade_frame(l, ctx, f, d); return d; };
  auto sheet4 = [&](const std::string& name, const Look& a, const Look& b, const Look& c, const Look& d) {
    Image sheet(w * 2, h * 2, 3);
    tile(sheet, shot(a), 0, 0); tile(sheet, shot(b), 1, 0); tile(sheet, shot(c), 0, 1); tile(sheet, shot(d), 1, 1);
    write_png(dir + "/" + name + ".png", sheet, false);
  };
  Look none = Look::neutral(), rein = none, film = none, agx = none;
  rein.tone = post::Tone::Reinhard; film.tone = post::Tone::Filmic; agx.tone = post::Tone::AgX;
  sheet4("1-tone-none-reinhard-filmic-agx", none, rein, film, agx);

  Look def, up = def, down = def, filmdef = def;
  up.exposure = 1.5f; down.exposure = -1.5f; filmdef.tone = post::Tone::Filmic;
  sheet4("2-default-plus-minus-filmic", def, up, down, filmdef);

  Look bloom = agx, hal = agx, streak = agx, lens = agx;
  bloom.bloom = 0.25f; hal.halation = 0.6f; streak.streaks = 0.5f;
  lens.chromatic_aberration = 0.01f; lens.distortion = 0.15f; lens.vignette = 0.5f;
  sheet4("3-bloom-halation-streaks-lens", bloom, hal, streak, lens);

  Look grain = agx, sharp = agx, box = def, warm = def;
  grain.grain = 0.06f; sharp.sharpen = 1.0f; box.letterbox = 2.39f; box.fade = 0.4f;
  warm.temperature = 4500; warm.contrast = 1.15f; warm.saturation = 1.2f;
  sheet4("4-grain-sharpen-letterbox-warm", grain, sharp, box, warm);

  // Preview path: a quarter-size frame brought up to 960 wide with the default look.
  {
    Frame q;
    q.color = test_picture(240, 135);
    PostCtx c2 = make_ctx(960, 540);
    Image d;
    grade_frame(def, c2, q, d);
    write_png(dir + "/5-quarter-size-upscaled.png", d, false);
  }
  // Denoiser: noisy, cleaned, truth, and four times the remaining error.
  {
    Synth s = make_synth(w, h, 3u, true);
    Image noisy = s.frame.color;
    denoise_frame(make_ctx(w, h), s.frame);
    Image err(w, h, 3);
    for (size_t i = 0; i < err.d.size(); ++i) err.d[i] = std::fabs(s.frame.color.d[i] - s.truth.d[i]) * 4.0f;
    Image sheet(w * 2, h * 2, 3);
    tile(sheet, noisy, 0, 0); tile(sheet, s.frame.color, 1, 0); tile(sheet, s.truth, 0, 1); tile(sheet, err, 1, 1);
    write_png(dir + "/6-denoise-noisy-clean-truth-error.png", sheet, true);
    Synth bare = make_synth(w, h, 3u, true, false);
    Image sheet2(w * 2, h, 3);
    tile(sheet2, bare.frame.color, 0, 0);
    denoise_frame(make_ctx(w, h), bare.frame);
    tile(sheet2, bare.frame.color, 1, 0);
    write_png(dir + "/7-denoise-colour-only.png", sheet2, true);
  }
  Image wf = post::waveform(shot(def));
  write_png(dir + "/8-waveform-default.png", wf, false);
  // Motion blur: as rendered, the default denoiser, keep_motion 3, truth. Then the streak enlarged.
  {
    const int mw = 240, mh = 135;
    Moving m = make_moving(mw, mh, 36.0f, 41u);
    Frame plain = m.frame, kept = m.frame;
    post::denoise(plain);
    post::DenoiseParams p;
    p.keep_motion = 3.0f;
    post::denoise(kept, p);
    Image sheet(mw * 2, mh * 2, 3);
    tile(sheet, m.frame.color, 0, 0); tile(sheet, plain.color, 1, 0); tile(sheet, kept.color, 0, 1); tile(sheet, m.truth, 1, 1);
    write_png(dir + "/9-motion-noisy-default-keep-truth.png", sheet, true);
    // The streak, four times enlarged: default on the left, keep_motion on the right.
    Image crop(240, 120, 3);
    for (int y = 0; y < 120; ++y)
      for (int x = 0; x < 120; ++x) {
        crop.set(x, y, plain.color.rgb(30 + x, 8 + y));
        crop.set(120 + x, y, kept.color.rgb(30 + x, 8 + y));
      }
    write_png(dir + "/9b-motion-enlarged.png", post::resize(crop, 960, 480, post::Filter::Box), true);
  }
  // Depth of field: as rendered, the default denoiser, defocus 0.5, truth.
  {
    const int mw = 240, mh = 135;
    Soft s = make_defocus(mw, mh, 43u);
    PostCtx c2 = make_ctx(mw, mh);
    c2.cam = s.cam;
    Frame plain = s.frame, smooth = s.frame;
    post::denoise(plain);
    post::DenoiseParams p;
    p.defocus = 0.5f;
    post::denoise(c2, smooth, p);
    Image sheet(mw * 2, mh * 2, 3);
    tile(sheet, s.frame.color, 0, 0); tile(sheet, plain.color, 1, 0); tile(sheet, smooth.color, 0, 1); tile(sheet, s.truth, 1, 1);
    write_png(dir + "/10-defocus-noisy-default-smooth-truth.png", sheet, true);
    write_png(dir + "/10b-defocus-enlarged.png", post::resize(sheet, mw * 4, mh * 4, post::Filter::Box), true);
  }
  std::printf("pictures written to %s\n", dir.c_str());
}

int main(int argc, char** argv) {
  bool quick = false;
  std::string pic_dir;
  for (int i = 1; i < argc; ++i) {
    if (!std::strcmp(argv[i], "--quick")) quick = true;
    else if (!std::strcmp(argv[i], "--pictures") && i + 1 < argc) pic_dir = argv[++i];
  }
  set_threads(2);

  // ---- identity and guide --------------------------------------------------------------------
  {
    const int w = 64, h = 36;
    Frame f;
    f.color.resize(w, h, 3);
    for (size_t i = 0; i < f.color.d.size(); ++i) f.color.d[i] = hash01((uint32_t)i, 5u) * (i % 7 == 0 ? 6.0f : 1.0f);
    Image out;
    grade_frame(Look::neutral(), make_ctx(w, h), f, out);
    bool exact = out.w == w && out.h == h && out.c == 3;
    for (size_t i = 0; exact && i < out.d.size(); ++i) exact = out.d[i] == srgb_encode(f.color.d[i]);
    check(exact, "a neutral look returns exactly srgb_encode(input), with only Frame::color filled");

    grade_frame(Look(), make_ctx(w, h, Mode::Guide), f, out);
    exact = true;
    for (size_t i = 0; exact && i < out.d.size(); ++i) exact = out.d[i] == srgb_encode(f.color.d[i]);
    check(exact, "guide mode ignores the look: the default look returns exactly srgb_encode(input)");

    Vec3 key = srgb(0.9f, 0.3f, 0.1f);
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) f.color.set(x, y, key);
    const Vec3 encoded = encoded_at_run_time(key);
    bool flat = true;
    for (int pass = 0; pass < 2; ++pass) {
      PostCtx c = pass == 0 ? make_ctx(160, 90, Mode::Guide) : make_ctx(48, 27, Mode::Guide);
      grade_frame(Look(), c, f, out);
      flat = flat && out.w == c.out_w && out.h == c.out_h;
      for (int y = 0; flat && y < out.h; ++y)
        for (int x = 0; flat && x < out.w; ++x) flat = out.rgb(x, y) == encoded;
    }
    check(flat, "guide mode keeps a flat key colour exact when resampling up (2.5x) and down (0.75x)");

    Frame empty;
    grade_frame(Look(), make_ctx(32, 18), empty, out);
    check(out.w == 32 && out.h == 18 && mean_of(out) == 0.0, "an empty frame grades to black at the output size");
  }

  // ---- tone curves -----------------------------------------------------------------------------
  {
    const post::Tone tones[4] = {post::Tone::None, post::Tone::Reinhard, post::Tone::Filmic, post::Tone::AgX};
    const char* names[4] = {"None", "Reinhard", "Filmic", "AgX"};
    const float grey[4] = {0.18f, 0.15426f, 0.10559f, 0.18f};
    for (int t = 0; t < 4; ++t) {
      bool mono = true, range = true;
      float prev = -1, top = 0;
      for (int i = 0; i <= 4000; ++i) {
        float x = i == 0 ? 0.0f : std::pow(10.0f, -5.0f + 9.0f * (float)i / 4000.0f);
        Vec3 o = post::tone_map(tones[t], Vec3(x));
        mono = mono && o.x >= prev;
        range = range && o.x >= 0 && o.x <= 1 && std::fabs(o.x - o.y) < 2e-4f && std::fabs(o.x - o.z) < 2e-4f;
        prev = o.x;
        top = o.x;
      }
      float g = post::tone_map(tones[t], Vec3(0.18f)).x, wall = post::tone_map(tones[t], Vec3(1.0f)).x;
      check(mono && range && top > 0.99f && std::fabs(g - grey[t]) < 5e-4f,
            strf("tone %-8s rises all the way, stays in 0..1, keeps grey neutral, 0.18 -> %.4f (documented %.4f), 1.0 -> %.3f", names[t], g, grey[t], wall));
    }
    // A blue light getting brighter must go to white without its red overtaking its green (purple).
    Vec3 blue = post::tone_agx(Vec3(0.02f, 0.05f, 1.0f) * 200.0f);
    check(blue.z >= blue.x && blue.y >= blue.x - 1e-3f && blue.x > 0.7f, strf("AgX takes a very bright blue light toward white without turning purple (%.2f %.2f %.2f)", blue.x, blue.y, blue.z));
  }

  // ---- resampling and blur -----------------------------------------------------------------------
  {
    Image flat(37, 23, 3, 0.7312f);
    bool same = true;
    for (post::Filter fl : {post::Filter::Box, post::Filter::Tent, post::Filter::Mitchell, post::Filter::Lanczos3})
      for (int pass = 0; pass < 2; ++pass) {
        Image r = post::resize(flat, pass ? 96 : 20, pass ? 54 : 11, fl);
        for (float v : r.d) same = same && v == 0.7312f;
      }
    check(same, "every resampling filter leaves a constant image exactly constant, up and down");

    Image im(120, 80, 3);
    for (int y = 0; y < im.h; ++y)
      for (int x = 0; x < im.w; ++x)
        for (int k = 0; k < 3; ++k) im.at(x, y, k) = 0.4f + 0.3f * std::sin(x * 0.11f + k) * std::cos(y * 0.07f) + 0.2f * hash01((uint32_t)x, (uint32_t)y, (uint32_t)k);
    double m0 = mean_of(im), worst = 0;
    for (post::Filter fl : {post::Filter::Mitchell, post::Filter::Lanczos3}) {
      worst = std::max(worst, std::fabs(mean_of(post::resize(im, 180, 120, fl)) - m0) / m0);
      worst = std::max(worst, std::fabs(mean_of(post::resize(im, 480, 320, fl)) - m0) / m0);
      worst = std::max(worst, std::fabs(mean_of(post::resize(im, 60, 40, fl)) - m0) / m0);
      worst = std::max(worst, std::fabs(mean_of(post::resize(im, 79, 31, fl)) - m0) / m0);
    }
    check(worst < 2e-3, strf("Lanczos3 and Mitchell preserve the mean at 1.5x, 4x, 0.5x and an odd ratio (worst change %.5f%%)", worst * 100));

    Image b = im;
    post::gaussian_blur(b, 3.5f);
    double e_blur = std::fabs(mean_of(b) - m0) / m0;
    Image fb(41, 17, 3, 0.25f);
    post::gaussian_blur(fb, 9.0f, 2.0f);
    bool fconst = true;
    for (float v : fb.d) fconst = fconst && std::fabs(v - 0.25f) < 1e-6f;
    double spread = std::fabs(b.at(60, 40, 0) - im.at(60, 40, 0));
    check(e_blur < 1e-5 && fconst && spread > 1e-4, strf("gaussian_blur conserves energy (change %.6f%%) and keeps a constant image constant", e_blur * 100));
  }

  // ---- lens effects ------------------------------------------------------------------------------
  {
    Image im(960, 540, 3, 0.02f);
    for (int i = 0; i < 7; ++i) {
      int cx = 200 + i * 90, cy = 150 + (i * 53) % 240;
      for (int y = cy; y < cy + 3; ++y)
        for (int x = cx; x < cx + 3; ++x) im.set(x, y, Vec3(80.0f, 60.0f, 40.0f + 10.0f * i));
    }
    double m0 = mean_of(im);
    Look l = Look::neutral();
    l.bloom = 0.15f;
    Image a = im;
    post::lens_effects(a, l);
    double e_bloom = std::fabs(mean_of(a) - m0) / m0;
    float near = a.at(200 + 8, 150 + 1, 0), far = a.at(900, 500, 0);
    l.halation = 0.4f; l.streaks = 0.4f;
    Image c = im;
    post::lens_effects(c, l);
    double e_all = std::fabs(mean_of(c) - m0) / m0;
    check(e_bloom < 5e-3 && near > 0.1f && far < 0.05f, strf("bloom conserves energy on highlights 4000x the background (change %.4f%%) and glows around them", e_bloom * 100));
    check(e_all < 5e-3, strf("bloom + halation + streaks together conserve energy (change %.4f%%)", e_all * 100));

    Image v(200, 100, 3, 1.0f);
    Look lv = Look::neutral();
    lv.vignette = 0.3f;
    post::lens_effects(v, lv);
    check(std::fabs(v.at(100, 50, 0) - 1.0f) < 1e-3f && std::fabs(v.at(0, 0, 0) - 0.7f) < 0.01f, strf("vignette 0.3 leaves the centre alone and darkens the corner to %.3f", v.at(0, 0, 0)));

    Image g(200, 100, 3, 0.3f);
    post::lens_geometry(g, 0.1f, 0.01f);
    bool gflat = true;
    for (float x : g.d) gflat = gflat && std::fabs(x - 0.3f) < 1e-6f;
    check(gflat, "distortion and chromatic aberration leave a flat image flat and read nothing outside the frame");
  }

  // ---- grain, fade, letterbox ----------------------------------------------------------------------
  {
    bool ok_all = true;
    std::string report;
    for (int pass = 0; pass < 2; ++pass) {
      const int w = pass ? 300 : 256, h = pass ? 1080 : 256;  // the tall one makes clumped grain
      Frame f;
      f.color = Image(w, h, 3, srgb_decode(0.5f));
      Look l = Look::neutral();
      l.grain = 0.03f;
      Image a, b, a2;
      grade_frame(l, make_ctx(w, h, Mode::Final, 10), f, a);
      grade_frame(l, make_ctx(w, h, Mode::Final, 11), f, b);
      grade_frame(l, make_ctx(w, h, Mode::Final, 10), f, a2);
      double sum = 0, sum2 = 0, diff = 0;
      for (size_t i = 0; i < a.d.size(); ++i) {
        double d = a.d[i] - 0.5;
        sum += d; sum2 += d * d;
        diff += std::fabs(a.d[i] - b.d[i]);
      }
      double mean = sum / (double)a.d.size(), sd = std::sqrt(sum2 / (double)a.d.size() - mean * mean);
      bool ok = std::fabs(mean) < 3e-4 && std::fabs(sd - 0.03) < 0.03 * 0.03 && diff / (double)a.d.size() > 0.01 && a.d == a2.d;
      ok_all = ok_all && ok;
      report += strf(" [%dx%d mean %+.5f, deviation %.4f]", w, h, mean, sd);
    }
    check(ok_all, "grain 0.03 on mid grey has zero mean and deviation 0.03, changes with the frame, repeats for the same frame:" + report);

    Frame f;
    f.color = Image(128, 72, 3, 0.4f);
    Look l = Look::neutral();
    l.fade = 1.0f; l.fade_color = Vec3(1);
    Image out;
    grade_frame(l, make_ctx(128, 72), f, out);
    bool white = true;
    for (float v : out.d) white = white && v == 1.0f;
    l.fade = 0.5f; l.fade_color = Vec3(0);
    grade_frame(l, make_ctx(128, 72), f, out);
    check(white && std::fabs(out.at(5, 5, 0) - 0.5f * srgb_encode(0.4f)) < 1e-6f, "fade 1 to white is exactly white, fade 0.5 to black halves the display value");

    l = Look();
    l.letterbox = 2.39f;
    grade_frame(l, make_ctx(128, 72), f, out);
    int bars = 0;
    for (int y = 0; y < 72; ++y) bars += out.rgb(64, y) == Vec3(0, 0, 0) ? 1 : 0;
    check(bars == 72 - (int)std::lround(128 / 2.39) && out.at(64, 36, 1) > 0.1f, strf("letterbox 2.39 masks %d of 72 rows to exact black under the default look", bars));

    Vec3 warm = post::ColorPipe([] { Look k = Look::neutral(); k.temperature = 4500; return k; }()).apply(Vec3(0.5f));
    Look cdl = Look::neutral();
    cdl.slope = Vec3(1.2f, 1, 0.8f); cdl.offset = Vec3(0.01f); cdl.power = Vec3(1.1f); cdl.contrast = 1.3f; cdl.exposure = 1;
    Vec3 g = post::ColorPipe(cdl).apply(Vec3(0.18f));
    Look ct = Look::neutral();
    ct.contrast = 1.5f; ct.saturation = 0;
    Vec3 pivot = post::ColorPipe(ct).apply(Vec3(0.18f)), grey = post::ColorPipe(ct).apply(Vec3(0.9f, 0.2f, 0.1f));
    check(warm.x > warm.y && warm.y > warm.z && std::fabs(luminance(warm) - 0.5f) < 1e-3f && g.x > g.y && g.y > g.z &&
              std::fabs(pivot.x - 0.18f) < 1e-5f && std::fabs(grey.x - grey.z) < 1e-6f,
          strf("temperature 4500 warms without changing luminance (%.3f %.3f %.3f); CDL orders channels; contrast pivots on 0.18; saturation 0 is grey", warm.x, warm.y, warm.z));
  }

  // ---- ColorPipe owns what it needs ---------------------------------------------------------------------
  {
    // The token is held by the custom function. Once the temporary Look is gone, a second holder
    // can only be the pipe's own copy; a pipe that merely pointed into the Look would leave one.
    auto token = std::make_shared<int>(0);
    post::ColorPipe pipe([&token] {
      Look k = Look::neutral();
      k.custom = [token](Vec3 c) { return c * 2.0f; };
      return k;
    }());
    const bool owns = token.use_count() == 2;
    Vec3 r = owns ? pipe.apply(Vec3(0.1f, 0.2f, 0.3f)) : Vec3(0);  // calling through a dangling pointer is not tried
    post::ColorPipe copy = pipe;
    Vec3 r2 = owns ? copy.apply(Vec3(0.1f, 0.2f, 0.3f)) : Vec3(0);
    check(owns && max_comp(vabs(r - Vec3(0.2f, 0.4f, 0.6f))) < 1e-6f && r2 == r,
          strf("ColorPipe built from a temporary Look keeps its own copy of Look::custom (holders of the function's state: %ld, 2 wanted)", (long)token.use_count() - (owns ? 1 : 0)));
  }

  // ---- overlay: drawing between the look and the grain -----------------------------------------------------
  {
    const int w = 256, h = 144;
    Frame f;
    f.color = Image(w, h, 3, 0.0f);
    Look l = Look::neutral();
    l.grain = 0.03f;
    // A flat mid-grey card, as a title would be laid in.
    auto card = [](Image& d) {
      for (int y = d.h / 4; y < d.h * 3 / 4; ++y)
        for (int x = d.w / 4; x < d.w * 3 / 4; ++x) d.set(x, y, Vec3(0.5f));
    };
    auto deviation = [&](const Image& d) {
      double s1 = 0, s2 = 0;
      long n = 0;
      for (int y = h / 4 + 2; y < h * 3 / 4 - 2; ++y)
        for (int x = w / 4 + 2; x < w * 3 / 4 - 2; ++x)
          for (int k = 0; k < 3; ++k) { double v = d.at(x, y, k); s1 += v; s2 += v * v; ++n; }
      double m = s1 / (double)n;
      return std::sqrt(std::max(0.0, s2 / (double)n - m * m));
    };
    PostCtx ctx = make_ctx(w, h, Mode::Final, 4);
    Image plain, pasted, under, noop;
    grade_frame(l, ctx, f, plain);
    pasted = plain;
    card(pasted);  // the old way: drawn after the grade, on top of the grain
    int calls = 0, seen_w = 0, seen_h = 0, seen_c = 0;
    Look lo = l;
    lo.overlay = [&](const PostCtx&, Image& d) { ++calls; seen_w = d.w; seen_h = d.h; seen_c = d.c; card(d); };
    grade_frame(lo, ctx, f, under);
    Look ln = l;
    ln.overlay = [](const PostCtx&, Image&) {};
    grade_frame(ln, ctx, f, noop);
    double sd_pasted = deviation(pasted), sd_under = deviation(under);
    check(calls == 1 && seen_w == w && seen_h == h && seen_c == 3 && sd_pasted == 0.0 && std::fabs(sd_under - 0.03) < 0.003,
          strf("Look::overlay draws under the grain: a mid-grey card has grain deviation %.4f (0.03 wanted); drawn after grade_frame it has %.4f", sd_under, sd_pasted));
    check(noop.d.size() == plain.d.size() && std::memcmp(noop.d.data(), plain.d.data(), plain.d.size() * sizeof(float)) == 0,
          "an overlay that draws nothing leaves the grade byte-identical");

    // Order: the overlay sees the sharpened picture at output size; fade and letterbox come after it.
    Frame q;
    q.color = Image(64, 36, 3, 0.18f);
    Look lf;  // the default look, with a preview-style enlargement
    lf.letterbox = 2.39f;
    float seen_mid = -1;
    bool in_range = true;
    lf.overlay = [&](const PostCtx& c, Image& d) {
      seen_w = d.w; seen_h = d.h;
      seen_mid = d.at(d.w / 2, d.h / 2, 1);
      for (float v : d.d) in_range = in_range && v >= 0.0f && v <= 1.0f;
      if (c.f.frame == 9) for (float& v : d.d) v = 1.0f;
    };
    Image big;
    grade_frame(lf, make_ctx(256, 144, Mode::Final, 9), q, big);
    int bars = 0;
    for (int y = 0; y < 144; ++y) bars += big.rgb(128, y) == Vec3(0, 0, 0) ? 1 : 0;
    Look lw = Look::neutral();
    lw.fade = 1.0f; lw.fade_color = Vec3(0.25f);
    lw.overlay = [](const PostCtx&, Image& d) { for (float& v : d.d) v = 1.0f; };
    Image faded;
    grade_frame(lw, make_ctx(256, 144), q, faded);
    bool flat = true;
    for (float v : faded.d) flat = flat && v == 0.25f;
    check(seen_w == 256 && seen_h == 144 && in_range && seen_mid > 0.3f && seen_mid < 0.6f && bars == 2 * ((144 - (int)std::lround(256 / 2.39)) / 2) && big.at(128, 72, 1) > 0.9f && flat,
          strf("the overlay gets the display image at output size (%dx%d from a 64x36 frame); letterbox (%d rows) and fade still cover what it draws", seen_w, seen_h, bars));

    calls = 0;
    Image guide;
    grade_frame(lo, make_ctx(w, h, Mode::Guide), f, guide);
    // An overlay that misbehaves: wrong size, one channel, NaN and values outside 0..1.
    Look bad = Look::neutral();
    bad.overlay = [](const PostCtx&, Image& d) {
      d = Image(40, 20, 1, 2.0f);
      d.at(3, 3) = NAN; d.at(4, 4) = -5.0f;
    };
    Image fixed;
    grade_frame(bad, make_ctx(w, h), f, fixed);
    bool sane = fixed.w == w && fixed.h == h && fixed.c == 3;
    for (float v : fixed.d) sane = sane && v >= 0.0f && v <= 1.0f;
    check(calls == 0 && mean_of(guide) == 0.0 && sane, "the overlay is not called in guide mode, and one that returns the wrong size or NaN cannot break the frame");

    // The grain step on its own matches the one inside grade_frame.
    Look ng = l;
    ng.grain = 0;
    Image by_hand;
    grade_frame(ng, ctx, f, by_hand);
    post::apply_grain(by_hand, l, ctx);
    check(by_hand.d == plain.d, "post::apply_grain after a grainless grade gives the same bytes as grade_frame with grain");
  }

  // ---- 3D tables -------------------------------------------------------------------------------------
  {
    auto fn = [](Vec3 c) { return Vec3(c.x * c.x, std::sqrt(c.y), 1.0f - c.z); };
    post::Lut3D lut = post::Lut3D::bake(17, fn), back;
    lut.title = "post test";
    std::string path = "/tmp/lk_post_test.cube";
    bool saved = lut.save(path), loaded = back.load(path);
    double worst = 0;
    if (loaded && back.d.size() == lut.d.size())
      for (size_t i = 0; i < lut.d.size(); ++i) worst = std::max(worst, (double)max_comp(vabs(lut.d[i] - back.d[i])));
    std::remove(path.c_str());
    Vec3 q(0.3f, 0.62f, 0.9f), id = post::Lut3D::identity(9).apply(q), at_grid = lut.apply(Vec3(0.25f, 0.5f, 0.75f));
    check(saved && loaded && back.n == 17 && back.title == "post test" && worst < 2e-6 && max_comp(vabs(id - q)) < 1e-6f &&
              max_comp(vabs(at_grid - fn(Vec3(0.25f, 0.5f, 0.75f)))) < 1e-6f && !back.load("/tmp/lk_post_no_such.cube") && back.n == 17,
          strf(".cube tables save and load (worst entry change %.1e), the identity table returns its input, a bad path leaves the table alone", worst));
    std::vector<float> hst = post::histogram(Image(8, 8, 3, 0.55f), 4);
    Image wf = post::waveform(Image(8, 8, 3, 0.55f), 8, 9);
    check(hst[2] > 0.999f && wf.at(3, 4, 0) > 0 && wf.at(3, 0, 0) == 0, "histogram and waveform put a mid-grey image in the middle");
  }

  // ---- denoiser ----------------------------------------------------------------------------------------
  {
    const int w = 320, h = 180;
    Synth s = make_synth(w, h, 11u, false);
    Image noisy = s.frame.color;
    PostCtx ctx = make_ctx(w, h);
    {
      Frame g = s.frame;
      denoise_frame(make_ctx(w, h, Mode::Guide), g);
      PostCtx off = ctx;
      off.q.denoise = false;
      Frame o = s.frame;
      denoise_frame(off, o);
      check(g.color.d == noisy.d && o.color.d == noisy.d, "the denoiser does nothing in guide mode or when q.denoise is false");
    }
    denoise_frame(ctx, s.frame);
    const Image& out = s.frame.color;
    int sky_h = (int)std::ceil(0.15f * h);
    Box all{0, sky_h, w, h}, tex{s.edge_x + 4, h / 2 + 2, w, h}, skyb{0, 0, w, (int)(0.15f * h)};
    double r_in = rms(noisy, s.truth, all), r_out = rms(out, s.truth, all);
    check(r_out * 3.0 <= r_in, strf("synthetic render: RMS error falls %.1fx (%.4f -> %.4f), at least 3x wanted", r_in / r_out, r_in, r_out));
    double t_in = rms(noisy, s.truth, tex), t_out = rms(out, s.truth, tex);
    check(t_out * 3.0 <= t_in, strf("pixel-fine texture survives: RMS error there falls %.1fx (%.4f -> %.4f)", t_in / t_out, t_in, t_out));

    int y0 = sky_h + 4, y1 = h / 2 - 2, ex = s.edge_x;
    double c_true = strip(s.truth, ex - 4, ex, y0, y1) - strip(s.truth, ex, ex + 4, y0, y1);
    double c_out = strip(out, ex - 4, ex, y0, y1) - strip(out, ex, ex + 4, y0, y1);
    check(c_out >= 0.9 * c_true && c_out <= 1.1 * c_true, strf("hard edge between two surfaces keeps %.1f%% of its contrast within 4 px (90%% wanted)", 100 * c_out / c_true));
    int sx = s.shadow_x, sy0 = (int)(0.6f * h), sy1 = h - 4;
    double s_true = strip(s.truth, sx, sx + 4, sy0, sy1) - strip(s.truth, sx - 4, sx, sy0, sy1);
    double s_out = strip(out, sx, sx + 4, sy0, sy1) - strip(out, sx - 4, sx, sy0, sy1);
    check(s_out >= 0.9 * s_true, strf("shadow edge that no feature buffer marks keeps %.1f%% of its contrast within 4 px", 100 * s_out / s_true));
    // Mirror: stripes 3 px wide seen in a surface whose features are flat.
    double hi = 0, lo = 0;
    long nh = 0, nl = 0;
    for (int y = (int)(0.6f * h) + 2; y < (int)(0.9f * h) - 2; ++y)
      for (int x = (int)(0.25f * w) + 3; x < (int)(0.40f * w) - 3; ++x) {
        if ((x / 3) % 2) { hi += out.at(x, y, 1); ++nh; } else { lo += out.at(x, y, 1); ++nl; }
      }
    double stripes = (hi / nh - lo / nl) / 0.7;
    check(stripes > 0.95, strf("reflection in a mirror (features flat, picture striped) keeps %.1f%% of its contrast", 100 * stripes));
    double sky_err = 0;
    for (int y = skyb.y0; y < skyb.y1; ++y)
      for (int x = 0; x < w; ++x) sky_err = std::max(sky_err, (double)max_comp(vabs(out.rgb(x, y) - s.truth.rgb(x, y))));
    check(sky_err < 1e-4, strf("sky and its stars are untouched (worst change %.2e)", sky_err));

    {
      // A slanted silhouette whose colour is anti-aliased while the features come from the pixel centre.
      const int aw = 160, ah = 120;
      Frame a;
      a.alloc(aw, ah);
      Image truth(aw, ah, 3), cover(aw, ah, 1);
      for (int y = 0; y < ah; ++y)
        for (int x = 0; x < aw; ++x) {
          float cov = 0;
          for (int j = 0; j < 4; ++j)
            for (int i = 0; i < 4; ++i) cov += (x + (i + 0.5f) / 4) < 70.0f + 0.31f * (y + (j + 0.5f) / 4) ? 1.0f / 16 : 0.0f;
          bool left = (x + 0.5f) < 70.0f + 0.31f * (y + 0.5f);
          Vec3 half[2];
          for (int k = 0; k < 2; ++k) {
            float na = gauss(31u, (uint32_t)(y * aw + x), (uint32_t)k, 0u), nb = gauss(31u, (uint32_t)(y * aw + x), (uint32_t)k, 1u);
            half[k] = vmax(Vec3(0.56f) * (1 + 0.21f * na) * cov + Vec3(0.10f) * (1 + 0.21f * nb) * (1 - cov), Vec3(0));
          }
          truth.set(x, y, Vec3(0.56f * cov + 0.10f * (1 - cov)));
          cover.at(x, y) = cov;
          a.half_a.set(x, y, half[0]); a.half_b.set(x, y, half[1]); a.color.set(x, y, (half[0] + half[1]) * 0.5f);
          a.albedo.set(x, y, Vec3(0.7f));
          a.normal.set(x, y, left ? Vec3(0, 0, 1) : Vec3(0.6f, 0, 0.8f));
          a.depth.at(x, y) = left ? 5.0f : 8.0f;
        }
      denoise_frame(make_ctx(aw, ah), a);
      double e2 = 0, j2 = 0;
      long cnt = 0;
      for (int y = 2; y < ah - 2; ++y)
        for (int x = 2; x < aw - 2; ++x) {
          float cov = cover.at(x, y);
          if (cov < 0.1f || cov > 0.9f) continue;
          e2 += sqr(a.color.at(x, y, 1) - truth.at(x, y, 1));
          j2 += sqr((cov >= 0.5f ? 0.56f : 0.10f) - truth.at(x, y, 1));  // what a staircase edge would cost
          ++cnt;
        }
      double e = std::sqrt(e2 / cnt), jag = std::sqrt(j2 / cnt);
      check(e < 0.5 * jag, strf("anti-aliased silhouette with centre-sampled features stays soft: RMS error on mixed pixels %.4f, a staircase would be %.4f", e, jag));
    }

    Synth ff = make_synth(w, h, 12u, true);
    double f_in = rms(ff.frame.color, ff.truth, all);
    denoise_frame(ctx, ff.frame);
    double f_out = rms(ff.frame.color, ff.truth, all), f_max = 0;
    for (size_t i = 0; i < ff.truth.d.size(); ++i) f_max = std::max(f_max, (double)std::fabs(ff.frame.color.d[i] - ff.truth.d[i]));
    check(f_out < 1.25 * r_out && f_max < 0.5, strf("fireflies (0.2%% of pixels at 20x white) are removed: RMS %.3f -> %.4f, worst pixel off by %.3f", f_in, f_out, f_max));

    Synth bare = make_synth(w, h, 11u, true, false);
    double b_in = rms(bare.frame.color, bare.truth, all);
    denoise_frame(ctx, bare.frame);
    double b_out = rms(bare.frame.color, bare.truth, all);
    bool finite = true;
    for (float v : bare.frame.color.d) finite = finite && std::isfinite(v);
    check(finite && b_out < b_in, strf("with only colour (no halves, no features) it is safe and still helps: RMS %.4f -> %.4f", b_in, b_out));
    Frame tiny;
    tiny.color = Image(2, 2, 3, 0.5f);
    denoise_frame(ctx, tiny);
    Frame mismatch = make_synth(64, 48, 1u, false).frame;
    mismatch.albedo = Image(10, 10, 3, 0.5f);
    mismatch.depth = Image(64, 48, 3);
    for (int i = 0; i < 40; ++i) mismatch.color.d[(size_t)i * 97] = i % 2 ? NAN : INF;
    denoise_frame(make_ctx(64, 48), mismatch);
    finite = true;
    for (float v : mismatch.color.d) finite = finite && std::isfinite(v);
    check(finite && tiny.color.at(1, 1, 0) == 0.5f, "tiny frames, buffers of the wrong size and NaN or INF pixels are handled");
  }

  // ---- motion blur: DenoiseParams::keep_motion ---------------------------------------------------------------
  {
    const int w = 240, h = 135;
    const float travel = 36.0f;
    Moving m = make_moving(w, h, travel, 41u);
    const Image noisy = m.frame.color;
    Frame plain = m.frame, kept = m.frame, off = m.frame;
    post::denoise(plain);
    post::DenoiseParams p;
    p.keep_motion = 3.0f;
    post::denoise(kept, p);
    denoise_frame(make_ctx(w, h), off);
    auto streak = [&](int x, int y) { float c = m.cover.at(x, y); return c > 0.02f && c < 0.98f; };
    auto still = [&](int x, int y) { return x > (int)(0.30f * w + 0.22f * h + travel) + 12 || x < (int)(0.30f * w - 0.22f * h) - 12 || y < (int)(0.28f * h) - 12 || y > (int)(0.72f * h) + 12; };
    double e_noisy = rms_where(noisy, m.truth, 0, streak), e_plain = rms_where(plain.color, m.truth, 0, streak), e_kept = rms_where(kept.color, m.truth, 0, streak);
    double s_plain = rms_where(plain.color, m.truth, 2.0f, streak), s_kept = rms_where(kept.color, m.truth, 2.0f, streak);
    double q_plain = rms_where(plain.color, m.truth, 0, still), q_kept = rms_where(kept.color, m.truth, 0, still);
    // The outline of the disc where it stood at shutter open, on the side it moves toward. Inside it
    // the disc covers the pixel for the whole exposure; outside, the streak begins. The true picture
    // has no edge there at all, so any jump in how noisy the picture is across that line draws the
    // shutter-open outline into the streak.
    const float ocx = 0.30f * w, ocy = 0.5f * h, orad = 0.22f * h;
    auto ring = [&](int x, int y, bool inside) {
      float dx = x + 0.5f - ocx, dy = y + 0.5f - ocy, d = std::sqrt(dx * dx + dy * dy) - orad;
      return dx > 0.5f * orad && (inside ? d < -1.0f && d > -5.0f : d > 1.0f && d < 5.0f);
    };
    auto jump = [&](const Image& im) {
      return rms_where(im, m.truth, 0, [&](int x, int y) { return ring(x, y, false); }) / rms_where(im, m.truth, 0, [&](int x, int y) { return ring(x, y, true); });
    };
    double j_plain = jump(plain.color), j_kept = jump(kept.color);
    check(off.color.d == plain.color.d, "keep_motion is off by default: denoise_frame equals post::denoise with default settings on a frame with motion");
    check(j_plain > 1.5 && j_kept > 0.77 && j_kept < 1.3,
          strf("motion blur, disc travelling %.0f px: noise jumps %.1fx across the shutter-open outline with the default denoiser, %.1fx with keep_motion 3 (0.77 to 1.3 wanted: no outline)", travel, j_plain, j_kept));
    // Where the disc covers a pixel for a quarter of the exposure or more, the samples must be exactly the rendered ones.
    double changed = rms_where(kept.color, noisy, 0, [&](int x, int y) { return m.cover.at(x, y) >= 0.25f; });
    check(changed == 0.0 && s_kept <= s_plain && q_kept <= 1.02 * q_plain,
          strf("keep_motion gives the streak its samples back (RMS there: rendered %.4f, default %.4f, kept %.4f), its shape is no worse (error after a 2 px blur %.4f -> %.4f) and the still wall stays clean (%.4f -> %.4f)",
               e_noisy, e_plain, e_kept, s_plain, s_kept, q_plain, q_kept));
    Frame nomotion = m.frame, slow = m.frame;
    nomotion.motion = Image();
    post::denoise(nomotion, p);
    p.keep_motion = 50.0f;  // nothing moves that far
    post::denoise(slow, p);
    check(nomotion.color.d == plain.color.d && slow.color.d == plain.color.d, "keep_motion changes nothing without a motion buffer or when nothing moves further than the threshold");
  }

  // ---- depth of field: DenoiseParams::defocus -------------------------------------------------------------------
  {
    const int w = 240, h = 135;
    Soft s = make_defocus(w, h, 43u);
    const Image noisy = s.frame.color;
    PostCtx ctx = make_ctx(w, h);
    ctx.cam = s.cam;
    Frame plain = s.frame, smooth = s.frame, off = s.frame;
    post::denoise(plain);
    post::DenoiseParams p;
    p.defocus = 0.5f;
    post::denoise(ctx, smooth, p);
    denoise_frame(ctx, off);
    const int margin = (int)std::ceil(s.coc) + 2;
    auto blurred = [&](int x, int y) { return x >= s.split + margin && x < w - 2 && y >= 2 && y < h - 2; };
    auto sharp = [&](int x, int) { return x < s.split - 2; };
    double e_noisy = rms_where(noisy, s.truth, 0, blurred), e_plain = rms_where(plain.color, s.truth, 0, blurred), e_smooth = rms_where(smooth.color, s.truth, 0, blurred);
    double c_plain = rms_where(plain.color, s.truth, 0, sharp), c_smooth = rms_where(smooth.color, s.truth, 0, sharp), c_same = rms_where(plain.color, smooth.color, 0, sharp);
    check(off.color.d == plain.color.d, "defocus is off by default: denoise_frame equals post::denoise with default settings on a frame shot through a lens");
    check(e_smooth * 2.0 <= e_plain && c_same == 0.0 && c_smooth == c_plain,
          strf("depth of field, blur circle %.1f px: out-of-focus RMS error rendered %.4f, default denoiser %.4f, defocus 0.5 %.4f (half wanted); the card in focus is untouched (%.4f both ways)",
               s.coc, e_noisy, e_plain, e_smooth, c_plain));
    Frame nolens = s.frame, nodof = s.frame, viafn = s.frame, guide = s.frame;
    post::denoise(nolens, p);  // no camera given
    PostCtx flat = ctx;
    flat.q.depth_of_field = false;
    post::denoise(flat, nodof, p);
    post::denoise_with(p)(ctx, viafn);
    post::denoise(make_ctx(w, h, Mode::Guide), guide, p);
    check(nolens.color.d == plain.color.d && nodof.color.d == plain.color.d && viafn.color.d == smooth.color.d && guide.color.d == noisy.d,
          "defocus needs the lens: without a camera or with q.depth_of_field off nothing changes; denoise_with(p) equals denoise(ctx, frame, p); guide mode is left alone");
  }

  // ---- relief in the shading normal: DenoiseParams::flat_normal ----------------------------------------------
  {
    const int w = 240, h = 135;
    Rough r = make_rough(w, h, 47u, true);
    const Image noisy = r.frame.color;
    Frame plain = r.frame, flat = r.frame, off = r.frame;
    post::denoise(plain);
    post::DenoiseParams p;
    p.flat_normal = 0.85f;
    post::denoise(flat, p);
    denoise_frame(make_ctx(w, h), off);
    auto dark = [&](int x, int y) { return x >= 6 && x < r.corner - 8 && y >= 6 && y < h - 6; };
    auto bright = [&](int x, int y) { return x >= r.corner + 8 && x < w - 6 && y >= 6 && y < h - 6; };
    auto edge = [&](int x, int y) { return x >= r.corner - 4 && x < r.corner + 4 && y >= 6 && y < h - 6; };
    double d_noisy = rms_where(noisy, r.truth, 0, dark), d_plain = rms_where(plain.color, r.truth, 0, dark), d_flat = rms_where(flat.color, r.truth, 0, dark);
    double b_plain = rms_where(plain.color, r.truth, 0, bright), b_flat = rms_where(flat.color, r.truth, 0, bright);
    double e_plain = rms_where(plain.color, r.truth, 0, edge), e_flat = rms_where(flat.color, r.truth, 0, edge);
    check(off.color.d == plain.color.d, "flat_normal is off by default: denoise_frame equals post::denoise with default settings on a rough wall");
    check(d_plain > 0.4 * d_noisy && d_flat * 2.0 <= d_plain,
          strf("a rough wall in shade, RMS error: rendered %.5f, default denoiser %.5f (relief keeps the pixels apart: over four tenths is left), flat_normal 0.85 %.5f (half of that wanted)",
               d_noisy, d_plain, d_flat));
    check(b_flat <= 1.02 * b_plain && e_flat <= 1.05 * e_plain,
          strf("flat_normal leaves the lit wall as clean (%.5f -> %.5f) and does not carry light round the corner (error in the eight columns at the corner %.5f -> %.5f)",
               b_plain, b_flat, e_plain, e_flat));
    check(flat.normal.d == r.frame.normal.d, "flat_normal steers by a copy: Frame::normal is left as rendered");
    // Without relief there is nothing to flatten. Only the three columns either side of the corner
    // get another direction, and what that changes further off, through the filter's long reach, is
    // a small share of the error the filter leaves anyway.
    Rough smooth = make_rough(w, h, 47u, false);
    Frame s_plain = smooth.frame, s_flat = smooth.frame;
    post::denoise(s_plain);
    post::denoise(s_flat, p);
    auto away = [&](int x, int) { return x < r.corner - 4 || x >= r.corner + 4; };
    double same = rms_where(s_flat.color, s_plain.color, 0, away), s_err = rms_where(s_plain.color, smooth.truth, 0, away);
    check(same < 0.05 * s_err, strf("on walls without relief flat_normal changes next to nothing away from the corner (RMS difference %.2g, against an error of %.2g left by the filter)", same, s_err));
    Frame none = r.frame;
    none.normal = Image();
    Frame none_flat = none;
    post::denoise(none);
    post::denoise(none_flat, p);
    check(none.color.d == none_flat.color.d, "flat_normal changes nothing on a frame without a normal buffer");
  }

  // ---- same bytes on 1 and 4 threads ---------------------------------------------------------------------
  {
    const int w = 200, h = 120;
    Image d[2], g[2];
    for (int pass = 0; pass < 2; ++pass) {
      set_threads(pass == 0 ? 1 : 4);
      Synth s = make_synth(w, h, 21u, true);
      denoise_frame(make_ctx(w, h), s.frame);
      d[pass] = s.frame.color;
      Look l;
      l.halation = 0.3f; l.streaks = 0.3f; l.chromatic_aberration = 0.003f; l.distortion = 0.05f; l.temperature = 5200; l.letterbox = 2.0f;
      grade_frame(l, make_ctx(300, 180, Mode::Final, 3), s.frame, g[pass]);
    }
    Image o[2];
    for (int pass = 0; pass < 2; ++pass) {
      set_threads(pass == 0 ? 1 : 4);
      Moving m = make_moving(160, 90, 20.0f, 5u);
      Soft sf = make_defocus(160, 90, 6u);
      post::DenoiseParams p;
      p.keep_motion = 3.0f; p.defocus = 0.5f;
      PostCtx c = make_ctx(160, 90);
      c.cam = sf.cam;
      post::denoise(c, m.frame, p);
      post::denoise(c, sf.frame, p);
      Rough rg = make_rough(160, 90, 8u, true);
      p.flat_normal = 0.85f;
      post::denoise(c, rg.frame, p);
      o[pass] = m.frame.color;
      o[pass].d.insert(o[pass].d.end(), sf.frame.color.d.begin(), sf.frame.color.d.end());
      o[pass].d.insert(o[pass].d.end(), rg.frame.color.d.begin(), rg.frame.color.d.end());
    }
    set_threads(2);
    check(d[0].d.size() == d[1].d.size() && std::memcmp(d[0].d.data(), d[1].d.data(), d[0].d.size() * sizeof(float)) == 0,
          "denoise gives the same bytes on 1 and 4 threads");
    check(o[0].d.size() == o[1].d.size() && std::memcmp(o[0].d.data(), o[1].d.data(), o[0].d.size() * sizeof(float)) == 0,
          "denoise with keep_motion, defocus and flat_normal gives the same bytes on 1 and 4 threads");
    check(g[0].d.size() == g[1].d.size() && std::memcmp(g[0].d.data(), g[1].d.data(), g[0].d.size() * sizeof(float)) == 0,
          "grade with every effect on and a resample gives the same bytes on 1 and 4 threads");
  }

  // ---- timing ---------------------------------------------------------------------------------------------
  if (!quick) {
    set_threads(4);
    Synth s = make_synth(1920, 1080, 5u, true);
    Timer t;
    std::clock_t c0 = std::clock();
    denoise_frame(make_ctx(1920, 1080), s.frame);
    double td = t.seconds(), cd = (double)(std::clock() - c0) / CLOCKS_PER_SEC;
    Image out;
    t.reset();
    grade_frame(Look(), make_ctx(1920, 1080), s.frame, out);
    double tg = t.seconds();
    double cg = (double)(std::clock() - c0) / CLOCKS_PER_SEC - cd;
    set_threads(2);
    // The target is 2 s for the denoiser on 4 free cores. Wall time on a shared machine says little,
    // so the check is on processor time: 8 s of it is 2 s on four free cores.
    check(cd < 8.0 && cg < 8.0, strf("1920x1080 on 4 threads: denoise %.2f s wall, %.2f s of processor time (target 2 s on 4 free cores = 8 s); default look %.2f s wall, %.2f s processor", td, cd, tg, cg));
  }

  if (!pic_dir.empty()) pictures(pic_dir);
  std::printf("%s\n", failures ? "post_test: FAILED" : "post_test: all checks passed");
  return failures ? 1 : 0;
}
