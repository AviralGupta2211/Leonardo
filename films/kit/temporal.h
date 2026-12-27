// kit/temporal.h - lets a frame use the light its neighbours in time gathered.
//
// A path-traced frame at 16 samples a pixel is noisy, and a denoiser that sees one frame at a time
// smooths every frame differently: in motion the picture boils. A film is a function of time,
// though, so the surface seen in a pixel can be followed exactly into the frames before and after.
// Depth and object id say what the pixel saw; the cameras and the object transforms of both frames
// say where that point is in the other one. accumulate() gathers the samples found there.
//
// A neighbour is turned away where it saw something else (another object, another depth) and where
// its colour differs by more than the noise explains (a shadow that moved, a highlight that slid),
// so nothing smears. With three frames on each side a still surface gets seven times the samples.
//
// Motion blur is the one thing a pixel shows that belongs to no single surface. Where a ball
// streaks across a wall the pixel is part wall, part ball, and in the next frame the ball is
// somewhere else: followed there, the wall is found clean, and the average would wipe the streak
// out and leave a ball that looks frozen, with a faint copy of its streak where the neighbours
// had theirs. mark_trails() finds those pixels from the motion buffer, and with the camera also
// the pixels where a lens out of focus laid one moving surface over another. They keep their own
// samples and lend none; the renderer draws them more instead (Quality::streak).
//
// The other frames still help there. A wall pixel that the ball's streak crosses now is plain
// wall in the frames before and after, sharp and nearly free of noise. That is set aside as the
// pixel's plate, and what is left, the blur laid over it, is smooth by nature: it is averaged
// over a few pixels and put back on the plate. The noise of the streak goes and the mortar lines
// under it stay.
//
// What comes out is still an unfiltered Frame. half_a and half_b stay independent of each other
// and carry less noise, so the denoiser that follows has less to remove and keeps more.
//
//   film.temporal.radius = 3;        // in a film: final frames use three neighbours on each side
//
// The film driver does the rest (film.h, render_with_neighbours). On the command line
// `--temporal N` overrides the radius and `--temporal 0` switches the step off.
#pragma once

#include <cmath>
#include <cstring>
#include <vector>

#include "scene.h"

namespace lk {
namespace temporal {

struct Params {
  int radius = 0;                 // frames on each side whose samples a frame may use; 0 is off
  float tolerance = 2.5f;         // colour difference a neighbour may show, in deviations of the noise
  float floor = 0.03f;            // ... and always this share of the local brightness
  float depth_tolerance = 0.02f;  // how far from its expected place a surface may be, as a share of its distance
  float trail = 2.0f;             // a streak this long, in pixels, keeps its own samples (mark_trails); 0 switches that off
  float streak = 0;               // samples the renderer gives a streak, as a multiple of the frame's (Quality::streak);
                                  // 0 means 2 * radius + 1, what a still surface ends up with
  float smooth = 0.3f;            // a marked pixel is averaged over this share of the blur that marked it, at most four
                                  // pixels, after what it shows behind the blur has been set aside; 0 leaves it as rendered
};

// One rendered frame with what is needed to find its points in another frame.
struct Source {
  Frame frame;             // as rendered, not denoised
  Camera cam;              // at shutter open
  std::vector<Mat4> xf;    // object transforms at shutter open, by object index
  Image soft;              // the colour blurred over a few pixels: what neighbours are compared on
  Image var;               // 1 channel: the variance of the noise left in `soft`
  Image trail;             // 1 channel: above 0 where blur mixed two surfaces in the pixel (mark_trails)
  bool lens = true;        // false if the frame was rendered without depth of field
  std::vector<char> moving;  // by object index: it changed place while the shutter was open; may be empty
};

namespace detail {

// Binomial blur over five pixels in each direction, edges clamped.
inline void blur5(const Image& src, Image& dst) {
  static const float k[5] = {1.0f / 16, 4.0f / 16, 6.0f / 16, 4.0f / 16, 1.0f / 16};
  const int w = src.w, h = src.h, c = src.c;
  Image tmp(w, h, c);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      float* o = tmp.px(x, y);
      for (int i = -2; i <= 2; ++i) {
        const float* p = src.px(std::min(w - 1, std::max(0, x + i)), y);
        for (int ch = 0; ch < c; ++ch) o[ch] += k[i + 2] * p[ch];
      }
    }
  }, 16);
  Image res(w, h, c);
  parallel_for(0, h, [&](int y, int) {
    for (int i = -2; i <= 2; ++i) {
      const int yy = std::min(h - 1, std::max(0, y + i));
      for (int x = 0; x < w; ++x) {
        float* o = res.px(x, y);
        const float* p = tmp.px(x, yy);
        for (int ch = 0; ch < c; ++ch) o[ch] += k[i + 2] * p[ch];
      }
    }
  }, 16);
  dst = std::move(res);
}

// A camera reduced to what projecting a point needs.
struct View {
  Vec3 pos, r, u, f;
  float half_w = 1, half_h = 1;
  Vec2 shift;
  int w = 0, h = 0;
};

inline View view_of(const Camera& cam, int w, int h) {
  View v;
  v.pos = cam.pos;
  cam.basis(v.r, v.u, v.f);
  v.half_w = cam.sensor_mm / (2.0f * cam.focal_mm);
  v.half_h = v.half_w * (float)h / (float)w;
  v.shift = cam.shift;
  v.w = w;
  v.h = h;
  return v;
}

// The direction of the ray through the centre of pixel (x, y): Camera::ray without a lens.
inline Vec3 pixel_dir(const View& v, int x, int y) {
  float px = (2.0f * (((float)x + 0.5f) / (float)v.w + v.shift.x) - 1.0f) * v.half_w;
  float py = (1.0f - 2.0f * (((float)y + 0.5f) / (float)v.h + v.shift.y)) * v.half_h;
  return normalize(v.f + v.r * px + v.u * py);
}

// Where world point P falls in the picture, in pixels with (0.5, 0.5) at the centre of the first
// pixel, and how far it is from the camera. False when P is behind the camera.
inline bool project(const View& v, Vec3 P, float& fx, float& fy, float& dist) {
  Vec3 d = P - v.pos;
  float z = dot(d, v.f);
  if (!(z > 1e-6f)) return false;
  float px = dot(d, v.r) / z, py = dot(d, v.u) / z;
  fx = ((px / v.half_w + 1.0f) * 0.5f - v.shift.x) * (float)v.w;
  fy = ((1.0f - py / v.half_h) * 0.5f - v.shift.y) * (float)v.h;
  dist = length(d);
  return std::isfinite(fx) && std::isfinite(fy);
}

inline bool finite_depth(float d) { return d < 1e20f; }

}  // namespace detail

// Marks the pixels whose colour was mixed from two surfaces that move against each other, which
// is what no other frame holds in the same proportions.
//
// Motion blur: where something passed over what the pixel saw when the shutter opened, and where
// what it saw moved off and uncovered what is behind it. `min_px` is the shortest streak that
// counts, in pixels on the screen. The two surfaces must also move against each other, by a
// quarter of `min_px` or more while the shutter is open: in a pan everything streaks together
// and each pixel holds the same mix in every frame, so a pan marks nothing, while a truck past a
// near post marks the post's edges. What passes behind a nearer surface marks nothing either.
//
// Lens blur, when `cam` is given and has an aperture: the rim of a surface that is out of focus
// and everything behind it within its circle of confusion, again if the two move against each
// other. A brick that tumbles past the lens is a soft disc laid over a sharp wall, and a frame
// later the disc lies over another part of the wall.
//
// Objects that travel, when `moving` is given (one entry per object, set if it changes place
// while the shutter is open): every pixel of such an object that streaks by `min_px` or more.
// A brick that tumbles is smeared along another line in every frame and turns its faces to the
// sun, so its neighbours in time rarely show what this frame shows.
//
// A marked pixel holds the size of the blur that mixed it, in pixels: the length of the streak or
// the radius of the lens's disc, the larger where both apply, and 1 inside a travelling object.
// Others hold 0. The mask is grown by one pixel.
inline void mark_trails(const Frame& f, float min_px, Image& trail, const Camera* cam = nullptr,
                        const std::vector<char>* moving = nullptr) {
  const int w = f.w, h = f.h;
  trail.resize(w, h, 1, 0.0f);
  if (!(min_px > 0) || f.motion.w != w || f.motion.h != h || f.motion.c < 2 || w <= 0 || h <= 0) return;
  Image raw(w, h, 1);
  const float min2 = min_px * min_px, rel2 = 0.0625f * min2;
  bool any = false;
  for (int y = 0; y < h; ++y) {
    for (int x = 0; x < w; ++x) {
      const float* m = f.motion.px(x, y);
      const float len2 = m[0] * m[0] + m[1] * m[1];
      if (!(len2 >= min2) || !(len2 < 1e12f)) continue;
      const int id = (int)std::lround(f.id.at(x, y));
      if (moving && id >= 1 && (size_t)id <= moving->size() && (*moving)[(size_t)id - 1]) {
        raw.at(x, y) = std::max(raw.at(x, y), 1.0f);
        any = true;
      }
      const float near_limit = f.depth.at(x, y) * 0.98f;
      const int n = (int)std::ceil(std::sqrt(len2));
      const float sx = m[0] / (float)n, sy = m[1] / (float)n;
      // The motion buffer holds where the surface was minus where it ends up: it travels along -m,
      // and what follows it into this pixel comes from along +m.
      for (int dir = -1; dir <= 1; dir += 2) {
        for (int i = 1; i <= n; ++i) {
          const int qx = (int)std::floor((float)x + 0.5f + (float)(dir * i) * sx);
          const int qy = (int)std::floor((float)y + 0.5f + (float)(dir * i) * sy);
          if (qx < 0 || qy < 0 || qx >= w || qy >= h) break;
          if ((int)std::lround(f.id.at(qx, qy)) == id) continue;
          const float* mq = f.motion.px(qx, qy);
          const float rx = m[0] - mq[0], ry = m[1] - mq[1];
          if (rx * rx + ry * ry < rel2) continue;        // the two move together: the mix is the same in every frame
          if (f.depth.at(qx, qy) < near_limit) continue;  // it is in front: this surface passes behind it
          any = true;
          const float len = (float)n;
          if (dir < 0) raw.at(qx, qy) = std::max(raw.at(qx, qy), len);   // this surface passes over that pixel
          else { raw.at(x, y) = std::max(raw.at(x, y), len); break; }     // this pixel is uncovered
        }
      }
    }
  }

  if (cam && cam->lens_radius() > 0) {
    const detail::View v = detail::view_of(*cam, w, h);
    const float k = cam->lens_radius() * (float)w / (2.0f * v.half_w);
    const float inv_focus = 1.0f / cam->focus_distance();
    const float min_r = 0.75f * min_px;
    // The radius, in pixels, of the disc the lens draws of what pixel (x, y) shows.
    auto blur = [&](int x, int y) {
      const float d = f.depth.at(x, y);
      if (!detail::finite_depth(d)) return k * inv_focus;
      const float z = d * dot(detail::pixel_dir(v, x, y), v.f);
      return z > 1e-6f ? k * std::fabs(inv_focus - 1.0f / z) : 0.0f;
    };
    auto moves_against = [&](const float* ma, const float* mb) {
      const float rx = ma[0] - mb[0], ry = ma[1] - mb[1];
      return rx * rx + ry * ry >= rel2;
    };
    // Every place where two objects meet in the picture: if the nearer one is out of focus and
    // they move against each other, its disc around that place is mixed.
    auto edge = [&](int ax, int ay, int bx, int by) {
      const int ia = (int)std::lround(f.id.at(ax, ay)), ib = (int)std::lround(f.id.at(bx, by));
      if (ia == ib) return;
      const bool a_front = f.depth.at(ax, ay) <= f.depth.at(bx, by);
      const int fx = a_front ? ax : bx, fy = a_front ? ay : by, ox = a_front ? bx : ax, oy = a_front ? by : ay;
      const float r = blur(fx, fy);
      if (!(r >= min_r)) return;
      const float* mf = f.motion.px(fx, fy);
      if (!moves_against(mf, f.motion.px(ox, oy))) return;
      const int idf = a_front ? ia : ib;
      const float near_limit = f.depth.at(fx, fy) * 0.98f;
      const int R = (int)std::min(64.0f, std::ceil(r));
      for (int dy = -R; dy <= R; ++dy) {
        const int qy = fy + dy;
        if (qy < 0 || qy >= h) continue;
        const int span = (int)std::sqrt((float)(R * R - dy * dy));
        const int x0 = std::max(0, fx - span), x1 = std::min(w - 1, fx + span);
        for (int qx = x0; qx <= x1; ++qx) {
          if (raw.at(qx, qy) >= r) continue;
          if ((int)std::lround(f.id.at(qx, qy)) != idf) {
            if (f.depth.at(qx, qy) < near_limit) continue;             // in front of the soft surface: untouched by it
            if (!moves_against(mf, f.motion.px(qx, qy))) continue;      // travels with it
          }
          raw.at(qx, qy) = r;
        }
      }
      any = true;
    };
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) {
        if (x + 1 < w) edge(x, y, x + 1, y);
        if (y + 1 < h) edge(x, y, x, y + 1);
      }
  }

  if (!any) return;
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      float v = 0;
      for (int dy = -1; dy <= 1; ++dy)
        for (int dx = -1; dx <= 1; ++dx) {
          const int xx = x + dx, yy = y + dy;
          if (xx >= 0 && yy >= 0 && xx < w && yy < h) v = std::max(v, raw.at(xx, yy));
        }
      trail.at(x, y) = v;
    }
  }, 16);
}

// Fills `soft`, `var` and `trail` of a source from its frame. Call once per rendered frame.
inline void prepare(Source& s, const Params& prm = Params()) {
  const Frame& f = s.frame;
  mark_trails(f, prm.trail, s.trail, s.lens ? &s.cam : nullptr, s.moving.empty() ? nullptr : &s.moving);
  detail::blur5(f.color, s.soft);
  Image v(f.w, f.h, 1);
  parallel_for(0, f.h, [&](int y, int) {
    for (int x = 0; x < f.w; ++x) {
      const float* a = f.half_a.px(x, y);
      const float* b = f.half_b.px(x, y);
      float d0 = a[0] - b[0], d1 = a[1] - b[1], d2 = a[2] - b[2];
      // The colour is the mean of the two halves, so its variance is that of (a - b) / 2.
      float e = (d0 * d0 + d1 * d1 + d2 * d2) * (1.0f / 12.0f);
      v.at(x, y) = std::isfinite(e) ? e : 0.0f;
    }
  }, 16);
  // One pixel's estimate of its own noise is itself noise: spread it twice.
  Image v1;
  detail::blur5(v, v1);
  detail::blur5(v1, s.var);
  // The blurred colour averages its pixels with weights whose squares add up to (70 / 256)^2.
  const float gain = (70.0f / 256.0f) * (70.0f / 256.0f);
  for (float& x : s.var.d) x *= gain;
}

// Writes into `out` the centre frame with the samples its neighbours hold of the same surfaces.
// `others` may be empty; a null entry is skipped. Depth, id and motion stay the centre's own.
// Nothing is taken from a pixel in a neighbour's trail mask, and a pixel in the centre's own mask
// keeps its samples; with prm.smooth above 0 the blur in it is smoothed over its plate as the
// head of this file describes, otherwise it stays as rendered. Sources that were never prepared
// have no mask and are used whole.
// If `weight` is given it receives, per pixel, how many frames' worth of samples were used (1 to
// others.size() + 1).
inline void accumulate(const Source& centre, const std::vector<const Source*>& others,
                       const Params& prm, Frame& out, Image* weight = nullptr) {
  using namespace detail;
  const Frame& cf = centre.frame;
  const int w = cf.w, h = cf.h;
  out = cf;
  if (weight) weight->resize(w, h, 1, 1.0f);
  if (w <= 0 || h <= 0) return;

  struct Other {
    const Source* s = nullptr;
    View v;
    std::vector<Mat4> rel;      // takes a point of object k from the centre frame's world to this frame's
    std::vector<char> moved;
    bool trail = false;         // the source has a trail mask
  };
  std::vector<Other> os;
  std::vector<Mat4> inv;        // inverse centre transforms, made only for objects that moved
  std::vector<char> have_inv(centre.xf.size(), 0);
  inv.resize(centre.xf.size());
  for (const Source* s : others) {
    if (!s || s == &centre || s->frame.w != w || s->frame.h != h) continue;
    Other o;
    o.s = s;
    o.trail = s->trail.w == w && s->trail.h == h;
    o.v = view_of(s->cam, w, h);
    size_t n = std::min(centre.xf.size(), s->xf.size());
    o.rel.resize(n);
    o.moved.assign(n, 0);
    for (size_t k = 0; k < n; ++k) {
      if (std::memcmp(&centre.xf[k], &s->xf[k], sizeof(Mat4)) == 0) continue;
      if (!have_inv[k]) { inv[k] = inverse(centre.xf[k]); have_inv[k] = 1; }
      o.rel[k] = s->xf[k] * inv[k];
      o.moved[k] = 1;
    }
    os.push_back(std::move(o));
  }
  if (os.empty()) return;

  const View cv = view_of(centre.cam, w, h);
  const float tol2 = prm.tolerance * prm.tolerance;
  const bool own_trail = centre.trail.w == w && centre.trail.h == h;
  // For marked pixels: what their surface shows where no blur lies over it, by half, then albedo
  // and normal, and how many frames' worth of it was found.
  bool plates = false;
  if (own_trail && prm.smooth > 0)
    for (float v : centre.trail.d)
      if (v > 0) { plates = true; break; }
  Image plate_a, plate_b, plate_g, plate_w;
  if (plates) { plate_a.resize(w, h, 3); plate_b.resize(w, h, 3); plate_g.resize(w, h, 6); plate_w.resize(w, h, 1); }

  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      // A pixel that blur mixed keeps its own samples; its neighbours in time are asked only for
      // the plate, which is what its surface looks like where nothing is laid over it.
      const bool marked = own_trail && centre.trail.at(x, y) > 0;
      if (marked && !plates) continue;
      const float depth = cf.depth.at(x, y);
      const int id = (int)std::lround(cf.id.at(x, y));
      const bool sky = !finite_depth(depth);
      const Vec3 dir = pixel_dir(cv, x, y);
      const Vec3 P = cv.pos + dir * (sky ? 1e6f : depth);

      // How fast depth changes across this pixel: a floor seen at a low angle may be a pixel or
      // two off after the move and still be the same floor.
      float slope = 0;
      if (!sky) {
        auto same = [&](int xx, int yy, float& d) {
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) return false;
          d = cf.depth.at(xx, yy);
          return finite_depth(d) && (int)std::lround(cf.id.at(xx, yy)) == id;
        };
        float d;
        if (same(x - 1, y, d)) slope = std::max(slope, std::fabs(d - depth));
        if (same(x + 1, y, d)) slope = std::max(slope, std::fabs(d - depth));
        if (same(x, y - 1, d)) slope = std::max(slope, std::fabs(d - depth));
        if (same(x, y + 1, d)) slope = std::max(slope, std::fabs(d - depth));
      }

      const float* cs = centre.soft.px(x, y);
      const float cvar = centre.var.at(x, y);
      const float clum = (cs[0] + cs[1] + cs[2]) * (1.0f / 3.0f);

      float sum[12];
      float W = 1;
      if (marked) {
        for (float& v : sum) v = 0;
        W = 0;
      } else {
        const float* a = cf.half_a.px(x, y);
        const float* b = cf.half_b.px(x, y);
        const float* al = cf.albedo.px(x, y);
        const float* nr = cf.normal.px(x, y);
        for (int i = 0; i < 3; ++i) { sum[i] = a[i]; sum[3 + i] = b[i]; sum[6 + i] = al[i]; sum[9 + i] = nr[i]; }
      }

      for (const Other& o : os) {
        Vec3 Pm = P;
        if (!sky && id >= 1 && (size_t)id <= o.rel.size() && o.moved[(size_t)id - 1]) Pm = xf_point(o.rel[(size_t)id - 1], P);
        float fx, fy, dist;
        if (!project(o.v, Pm, fx, fy, dist)) continue;
        const float gx = fx - 0.5f, gy = fy - 0.5f;
        if (!(gx > -1.0f && gy > -1.0f && gx < (float)w && gy < (float)h)) continue;
        const int x0 = (int)std::floor(gx), y0 = (int)std::floor(gy);
        const float tx = gx - (float)x0, ty = gy - (float)y0;
        float tw[4] = {(1 - tx) * (1 - ty), tx * (1 - ty), (1 - tx) * ty, tx * ty};
        const int txs[4] = {x0, x0 + 1, x0, x0 + 1}, tys[4] = {y0, y0, y0 + 1, y0 + 1};
        const Frame& mf = o.s->frame;
        const float dtol = prm.depth_tolerance * dist + 2.0f * slope;
        float wsum = 0;
        for (int i = 0; i < 4; ++i) {
          const int xx = txs[i], yy = tys[i];
          if (xx < 0 || yy < 0 || xx >= w || yy >= h) { tw[i] = 0; continue; }
          if ((int)std::lround(mf.id.at(xx, yy)) != id) { tw[i] = 0; continue; }
          if (o.trail && o.s->trail.at(xx, yy) > 0) { tw[i] = 0; continue; }
          const float dm = mf.depth.at(xx, yy);
          if (sky ? finite_depth(dm) : !(finite_depth(dm) && std::fabs(dm - dist) <= dtol)) { tw[i] = 0; continue; }
          wsum += tw[i];
        }
        if (wsum < 0.25f) continue;
        const float inv_w = 1.0f / wsum;

        float ms[3] = {0, 0, 0}, mvar = 0;
        for (int i = 0; i < 4; ++i) {
          if (tw[i] <= 0) continue;
          const float* p = o.s->soft.px(txs[i], tys[i]);
          const float t = tw[i] * inv_w;
          ms[0] += t * p[0]; ms[1] += t * p[1]; ms[2] += t * p[2];
          mvar += t * o.s->var.at(txs[i], tys[i]);
        }
        float wgt = 1.0f;
        if (!marked) {   // a marked pixel's own colour is a mix and says nothing about its plate
          const float e0 = cs[0] - ms[0], e1 = cs[1] - ms[1], e2 = cs[2] - ms[2];
          const float d2 = (e0 * e0 + e1 * e1 + e2 * e2) * (1.0f / 3.0f);
          const float mlum = (ms[0] + ms[1] + ms[2]) * (1.0f / 3.0f);
          const float fl = prm.floor * std::max(clum, mlum) + 1e-4f;
          const float t = d2 / (tol2 * (cvar + mvar + fl * fl));
          if (!(t < 4.9f)) continue;                     // exp(1 - 4.9) is under 0.02
          wgt = t <= 1.0f ? 1.0f : std::exp(1.0f - t);
        }

        for (int i = 0; i < 4; ++i) {
          if (tw[i] <= 0) continue;
          const float k = wgt * tw[i] * inv_w;
          const float* a = mf.half_a.px(txs[i], tys[i]);
          const float* b = mf.half_b.px(txs[i], tys[i]);
          const float* al = mf.albedo.px(txs[i], tys[i]);
          const float* nr = mf.normal.px(txs[i], tys[i]);
          for (int c = 0; c < 3; ++c) {
            sum[c] += k * a[c]; sum[3 + c] += k * b[c]; sum[6 + c] += k * al[c]; sum[9 + c] += k * nr[c];
          }
        }
        W += wgt;
      }

      if (marked) {
        if (W >= 0.75f) {
          const float iw = 1.0f / W;
          float* pa = plate_a.px(x, y);
          float* pb = plate_b.px(x, y);
          float* pg = plate_g.px(x, y);
          for (int c = 0; c < 3; ++c) { pa[c] = sum[c] * iw; pb[c] = sum[3 + c] * iw; }
          for (int c = 0; c < 6; ++c) pg[c] = sum[6 + c] * iw;
          plate_w.at(x, y) = W;
        }
        continue;
      }
      const float iw = 1.0f / W;
      float* a = out.half_a.px(x, y);
      float* b = out.half_b.px(x, y);
      float* col = out.color.px(x, y);
      float* al = out.albedo.px(x, y);
      float* nr = out.normal.px(x, y);
      for (int c = 0; c < 3; ++c) {
        a[c] = sum[c] * iw;
        b[c] = sum[3 + c] * iw;
        col[c] = 0.5f * (a[c] + b[c]);
        al[c] = sum[6 + c] * iw;
        nr[c] = sum[9 + c] * iw;
      }
      if (weight) weight->at(x, y) = W;
    }
  }, 4);
  if (!plates) return;

  // The blur laid over a marked pixel: its colour less its plate where it has one, the colour
  // itself where it has none (the blurred surface's own rim). Either is smooth across the pixels
  // of one object, so a plane is fitted through it around each pixel, which follows the ramp of a
  // streak up to the outline where the object ends, and its value at the pixel replaces the noisy
  // one. `out` is only read here; the new values go in afterwards.
  Image fit_a(w, h, 3), fit_b(w, h, 3), fitted(w, h, 1);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const float extent = centre.trail.at(x, y);
      if (!(extent > 0)) continue;
      const float rho = std::min(4.0f, std::max(1.0f, prm.smooth * extent));
      const int R = (int)std::ceil(rho);
      const float sigma = rho / 1.5f, k = 1.0f / (2.0f * sigma * sigma);
      const bool plate = plate_w.at(x, y) > 0;
      const float idp = cf.id.at(x, y);
      double s0 = 0, sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0;
      double t0[6] = {0, 0, 0, 0, 0, 0}, tx[6] = {0, 0, 0, 0, 0, 0}, ty[6] = {0, 0, 0, 0, 0, 0};
      int n = 0;
      for (int dy = -R; dy <= R; ++dy) {
        const int yy = y + dy;
        if (yy < 0 || yy >= h) continue;
        for (int dx = -R; dx <= R; ++dx) {
          const int xx = x + dx;
          if (xx < 0 || xx >= w) continue;
          const bool same = cf.id.at(xx, yy) == idp, blurred = centre.trail.at(xx, yy) > 0, has = plate_w.at(xx, yy) > 0;
          float v[6];
          const float* a = out.half_a.px(xx, yy);
          const float* b = out.half_b.px(xx, yy);
          if (plate) {
            if (!same) continue;
            if (!blurred) {
              for (float& e : v) e = 0;                 // clear of the blur: nothing is laid over it
            } else if (has) {
              const float* pa = plate_a.px(xx, yy);
              const float* pb = plate_b.px(xx, yy);
              for (int c = 0; c < 3; ++c) { v[c] = a[c] - pa[c]; v[3 + c] = b[c] - pb[c]; }
            } else {
              continue;
            }
          } else {
            // No plate: the pixel is all blur, and so is every other such pixel beside it, whatever
            // object it is filed under. A streak runs on across the outline it started from.
            if (!(same || (blurred && !has))) continue;
            for (int c = 0; c < 3; ++c) { v[c] = a[c]; v[3 + c] = b[c]; }
          }
          const double g = std::exp(-(double)(dx * dx + dy * dy) * (double)k);
          s0 += g; sx += g * dx; sy += g * dy; sxx += g * dx * dx; sxy += g * dx * dy; syy += g * dy * dy;
          for (int c = 0; c < 6; ++c) { t0[c] += g * v[c]; tx[c] += g * dx * v[c]; ty[c] += g * dy * v[c]; }
          ++n;
        }
      }
      if (n < 3) continue;
      // A little weight on a flat fit keeps a one-sided neighbourhood from reaching too far.
      const double ridge = 0.05 * s0 * (double)(rho * rho);
      const double mxx = sxx + ridge, myy = syy + ridge;
      const double c00 = mxx * myy - sxy * sxy, c01 = sxy * sy - sx * myy, c02 = sx * sxy - mxx * sy;
      const double det = s0 * c00 + sx * c01 + sy * c02;
      const bool plane = n >= 6 && det > 1e-9 * s0 * mxx * myy;
      float* fa = fit_a.px(x, y);
      float* fb = fit_b.px(x, y);
      const float* pa = plate ? plate_a.px(x, y) : nullptr;
      const float* pb = plate ? plate_b.px(x, y) : nullptr;
      for (int c = 0; c < 6; ++c) {
        double v = plane ? (c00 * t0[c] + c01 * tx[c] + c02 * ty[c]) / det : t0[c] / s0;
        if (plate) v += c < 3 ? pa[c] : pb[c - 3];
        (c < 3 ? fa[c] : fb[c - 3]) = v > 0 && std::isfinite(v) ? (float)v : 0.0f;
      }
      fitted.at(x, y) = 1.0f;
    }
  }, 4);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      if (!(fitted.at(x, y) > 0)) continue;
      float* a = out.half_a.px(x, y);
      float* b = out.half_b.px(x, y);
      float* col = out.color.px(x, y);
      const float* fa = fit_a.px(x, y);
      const float* fb = fit_b.px(x, y);
      for (int c = 0; c < 3; ++c) { a[c] = fa[c]; b[c] = fb[c]; col[c] = 0.5f * (fa[c] + fb[c]); }
      if (plate_w.at(x, y) > 0) {
        // The plate's albedo and normal describe the surface the pixel is filed under, which is
        // what a denoiser steers by; the rendered ones are the same mix as the colour.
        const float* pg = plate_g.px(x, y);
        float* al = out.albedo.px(x, y);
        float* nr = out.normal.px(x, y);
        for (int c = 0; c < 3; ++c) { al[c] = pg[c]; nr[c] = pg[3 + c]; }
      }
    }
  }, 16);
}

}  // namespace temporal
}  // namespace lk
