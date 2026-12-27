// Leonardo film kit · temporal_test.cpp
// Checks temporal.h on small rendered scenes with a known answer: a still wall, a camera that
// moves, an object that moves, a light that changes, a ball that streaks and a ball out of focus.
// Prints one line per check and returns non-zero if any fails.
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "kit/film.h"
#include "kit/render.h"
#include "kit/temporal.h"

using namespace lk;

static int g_fail = 0;

static void check(bool ok, const char* name, const std::string& detail = "") {
  std::printf("%s %s%s%s\n", ok ? "ok  " : "FAIL", name, detail.empty() ? "" : "  ", detail.c_str());
  if (!ok) ++g_fail;
}

static const int W = 160, H = 90;

static Material lambert(Vec3 albedo) {
  Material m = Material::diffuse(albedo);
  m.specular = 0;
  return m;
}

// A pale wall 5 m away that fills the picture, lit by an even sky. A black roof out of sight hides
// part of that sky from the wall, so every sample is a coin toss and the picture is noisy. In
// front, 4 m away, a dark ball of 0.15 m radius: about 17 px, and 111 px to the metre.
struct Stage {
  Scene s;
  int wall = -1, ball = -1;
  Camera cam;
};

static Stage make_stage(bool with_ball, float ball_z = -4.0f, float ball_r = 0.15f) {
  Stage st;
  st.s.sky.kind = Sky::Uniform;
  st.s.sky.zenith = Vec3(1.0f);
  st.wall = st.s.add("wall", shape::plane(8, 6), lambert(Vec3(0.7f, 0.6f, 0.5f)), Mat4::translate({0, 0, -5}) * Mat4::rotate_x(PI / 2));
  st.s.add("roof", shape::plane(12, 3), lambert(Vec3(0)), Mat4::translate({0, 1.2f, -3.5f}) * Mat4::rotate_x(PI));
  if (with_ball) st.ball = st.s.add("ball", shape::sphere(ball_r, 48, 24), lambert(Vec3(0.05f, 0.06f, 0.08f)), Mat4::translate({0, 0, ball_z}));
  st.cam.pos = {0, 0, 0};
  st.cam.target = {0, 0, -1};
  st.cam.focal_mm = 100;
  st.cam.sensor_mm = 36;
  return st;
}

static RenderJob make_job(const Stage& st, int frame, int spp) {
  RenderJob j;
  j.scene = &st.s;
  j.cam = st.cam;
  j.cam_end = st.cam;
  j.width = W;
  j.height = H;
  j.mode = Mode::Final;
  j.q.spp = spp;
  j.q.max_depth = 2;
  j.frame = frame;
  return j;
}

static std::unique_ptr<temporal::Source> source_of(const Stage& st, const RenderJob& j, const temporal::Params& prm) {
  std::unique_ptr<temporal::Source> src(new temporal::Source());
  render_frame(j, src->frame);
  src->cam = j.cam;
  for (const Object& o : st.s.objects) src->xf.push_back(o.xf);
  temporal::prepare(*src, prm);
  return src;
}

static float luma(const Image& im, int x, int y) { return luminance(im.rgb(x, y)); }

// Root mean square difference of the luma over a box (x1 and y1 are not included).
static double rms(const Image& a, const Image& b, int x0 = 0, int y0 = 0, int x1 = W, int y1 = H) {
  double s = 0;
  int n = 0;
  for (int y = y0; y < y1; ++y)
    for (int x = x0; x < x1; ++x) { double d = luma(a, x, y) - luma(b, x, y); s += d * d; ++n; }
  return std::sqrt(s / std::max(1, n));
}
// Mean signed difference of the luma, a minus b, over the pixels where `take` says so.
template <class F>
static double bias(const Image& a, const Image& b, F take, int* count = nullptr) {
  double s = 0;
  int n = 0;
  for (int y = 0; y < H; ++y)
    for (int x = 0; x < W; ++x)
      if (take(x, y)) { s += luma(a, x, y) - luma(b, x, y); ++n; }
  if (count) *count = n;
  return s / std::max(1, n);
}
static double mean_weight(const Image& wgt, int x0, int y0, int x1, int y1) {
  double s = 0;
  int n = 0;
  for (int y = y0; y < y1; ++y)
    for (int x = x0; x < x1; ++x) { s += wgt.at(x, y); ++n; }
  return s / std::max(1, n);
}
static bool same_bytes(const Image& a, const Image& b) {
  return a.d.size() == b.d.size() && std::memcmp(a.d.data(), b.d.data(), a.d.size() * sizeof(float)) == 0;
}

// ---------------------------------------------------------------------------------------------
static void test_still() {
  Stage st = make_stage(false);
  temporal::Params prm;
  Frame ref;
  { RenderJob j = make_job(st, 1000, 1024); render_frame(j, ref); }
  std::vector<std::unique_ptr<temporal::Source>> src;
  for (int k = 0; k < 7; ++k) src.push_back(source_of(st, make_job(st, k, 4), prm));
  const temporal::Source& c = *src[3];

  Frame out;
  temporal::accumulate(c, {}, prm, out);
  check(same_bytes(out.color, c.frame.color) && same_bytes(out.half_a, c.frame.half_a) && same_bytes(out.depth, c.frame.depth),
        "alone: a frame with no neighbours comes back as it was");

  std::vector<const temporal::Source*> others;
  for (int k = 0; k < 7; ++k) if (k != 3) others.push_back(src[(size_t)k].get());
  Image wgt;
  temporal::accumulate(c, others, prm, out, &wgt);
  double e1 = rms(c.frame.color, ref.color), e7 = rms(out.color, ref.color), mw = mean_weight(wgt, 0, 0, W, H);
  check(e1 / e7 > 2.2 && mw > 6.5, "still: seven frames of a still wall carry the noise of seven times the samples",
        strf("error %.4f -> %.4f (x%.2f, sqrt 7 is 2.65), weight %.2f", e1, e7, e1 / e7, mw));
  double mc = 0, mo = 0, mr = 0;
  for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) { mc += luma(c.frame.color, x, y); mo += luma(out.color, x, y); mr += luma(ref.color, x, y); }
  check(std::fabs(mo - mr) / mr < 0.01, "still: the picture keeps its brightness", strf("one frame %.4f, seven %.4f, reference %.4f", mc / (W * H), mo / (W * H), mr / (W * H)));
  double ha = rms(out.half_a, ref.color), hb = rms(out.half_b, ref.color), hab = rms(out.half_a, out.half_b);
  check(hab > 1.2 * e7 && std::fabs(ha - hb) < 0.25 * ha, "still: the two halves stay independent, so a denoiser can still read the noise from them",
        strf("half a %.4f, half b %.4f, a against b %.4f, their mean %.4f", ha, hb, hab, e7));
  bool kept = same_bytes(out.depth, c.frame.depth) && same_bytes(out.id, c.frame.id) && same_bytes(out.motion, c.frame.motion);
  check(kept, "still: depth, id and motion stay the centre frame's own");
}

// ---------------------------------------------------------------------------------------------
static void test_camera() {
  // The camera trucks 2 cm a frame and turns a little: the wall slides about 0.6 px a frame at
  // one side and more at the other, never by a whole number of pixels.
  Stage st = make_stage(false);
  temporal::Params prm;
  auto cam_at = [&](int k) {
    Camera c = st.cam;
    c.pos = {0.02f * (float)k, 0.004f * (float)k, 0};
    c.target = {0.02f * (float)k + 0.003f * (float)k, 0, -1};
    return c;
  };
  std::vector<std::unique_ptr<temporal::Source>> src;
  for (int k = -3; k <= 3; ++k) {
    RenderJob j = make_job(st, 10 + k, 4);
    j.cam = j.cam_end = cam_at(k);
    src.push_back(source_of(st, j, prm));
  }
  Frame ref;
  { RenderJob j = make_job(st, 1000, 1024); j.cam = j.cam_end = cam_at(0); render_frame(j, ref); }
  std::vector<const temporal::Source*> others;
  for (int k = 0; k < 7; ++k) if (k != 3) others.push_back(src[(size_t)k].get());
  Frame out;
  Image wgt;
  temporal::accumulate(*src[3], others, prm, out, &wgt);
  double e1 = rms(src[3]->frame.color, ref.color, 8, 8, W - 8, H - 8), e7 = rms(out.color, ref.color, 8, 8, W - 8, H - 8);
  check(e1 / e7 > 2.0 && mean_weight(wgt, 8, 8, W - 8, H - 8) > 6.5, "camera: a wall is followed through a truck and a pan",
        strf("error %.4f -> %.4f (x%.2f), weight %.2f", e1, e7, e1 / e7, mean_weight(wgt, 8, 8, W - 8, H - 8)));
  // The wall's shading has a slope (the roof darkens its top). If points were not followed, the
  // slope would be averaged along the move and the error would have a pattern; it has none.
  double top = bias(out.color, ref.color, [](int, int y) { return y >= 8 && y < H / 2; });
  double bottom = bias(out.color, ref.color, [](int, int y) { return y >= H / 2 && y < H - 8; });
  check(std::fabs(top) < 0.004 && std::fabs(bottom) < 0.004, "camera: nothing is shifted against the reference", strf("mean error top %.5f, bottom %.5f", top, bottom));
}

// ---------------------------------------------------------------------------------------------
static void test_object() {
  // A plate in front of the wall slides 12 px a frame. No shutter, so nothing is blurred and
  // only the transforms say where it went.
  Stage st = make_stage(false);
  int plate = st.s.add("plate", shape::plane(0.5f, 0.5f), lambert(Vec3(0.2f, 0.5f, 0.3f)), Mat4::translate({0, 0, -4}) * Mat4::rotate_x(PI / 2));
  temporal::Params prm;
  auto place = [&](int k) { st.s.objects[(size_t)plate].xf = st.s.objects[(size_t)plate].xf_end = Mat4::translate({0.108f * (float)k, 0, -4}) * Mat4::rotate_x(PI / 2); };
  std::vector<std::unique_ptr<temporal::Source>> src;
  for (int k = -3; k <= 3; ++k) { place(k); src.push_back(source_of(st, make_job(st, 20 + k, 4), prm)); }
  place(0);
  Frame ref;
  { RenderJob j = make_job(st, 1000, 1024); render_frame(j, ref); }
  std::vector<const temporal::Source*> others;
  for (int k = 0; k < 7; ++k) if (k != 3) others.push_back(src[(size_t)k].get());
  Frame out;
  Image wgt;
  temporal::accumulate(*src[3], others, prm, out, &wgt);
  // The plate covers 55 px around the centre of the picture; stay 4 px inside its edge.
  int x0 = W / 2 - 23, x1 = W / 2 + 23, y0 = H / 2 - 23, y1 = H / 2 + 23;
  double e1 = rms(src[3]->frame.color, ref.color, x0, y0, x1, y1), e7 = rms(out.color, ref.color, x0, y0, x1, y1), mw = mean_weight(wgt, x0, y0, x1, y1);
  check(mw > 6.5 && e1 / e7 > 2.0, "object: a plate that slides 12 px a frame is followed through its transforms", strf("weight %.2f, error %.4f -> %.4f", mw, e1, e7));

  // Without the transforms the same pixels find the plate only where it still overlaps.
  std::vector<std::unique_ptr<temporal::Source>> blind;
  for (int k = 0; k < 7; ++k) {
    blind.emplace_back(new temporal::Source(*src[(size_t)k]));
    blind.back()->xf = src[3]->xf;
  }
  std::vector<const temporal::Source*> bo;
  for (int k = 0; k < 7; ++k) if (k != 3) bo.push_back(blind[(size_t)k].get());
  Frame out2;
  Image wgt2;
  temporal::accumulate(*blind[3], bo, prm, out2, &wgt2);
  double mw2 = mean_weight(wgt2, x0, y0, x1, y1);
  check(mw2 < mw - 1.0, "object: without them a neighbour is used only where it shows the same object at that place", strf("weight %.2f", mw2));
  // The wall beside the plate, where a neighbour shows the plate instead: that neighbour is left out.
  int n_bad = 0;
  for (int y = y0; y < y1; ++y)
    for (int x = W / 2 + 30; x < W / 2 + 38; ++x) n_bad += !(wgt.at(x, y) < 6.5f);
  check(n_bad == 0, "object: where a neighbour saw another object, it lends nothing", strf("%d pixels took every neighbour", n_bad));
  double side = rms(out.color, ref.color, W / 2 + 30, y0, W / 2 + 38, y1), plain = rms(src[3]->frame.color, ref.color, W / 2 + 30, y0, W / 2 + 38, y1);
  check(side < plain, "object: and the wall there is still cleaner than one frame", strf("%.4f against %.4f", side, plain));
}

// ---------------------------------------------------------------------------------------------
// Frames made by hand: one surface everywhere, the same in both frames unless a check changes it.
static temporal::Source flat(float level, float noise, uint32_t seed, float depth = 5.0f, float id = 1.0f) {
  temporal::Source s;
  s.frame.alloc(48, 32);
  Frame& f = s.frame;
  for (int y = 0; y < f.h; ++y)
    for (int x = 0; x < f.w; ++x) {
      float a = level + noise * ((float)(hash4(seed, (uint32_t)x, (uint32_t)y, 1u) & 0xffffu) / 65535.0f - 0.5f);
      float b = level + noise * ((float)(hash4(seed, (uint32_t)x, (uint32_t)y, 2u) & 0xffffu) / 65535.0f - 0.5f);
      f.half_a.set(x, y, Vec3(a)); f.half_b.set(x, y, Vec3(b)); f.color.set(x, y, Vec3(0.5f * (a + b)));
      f.albedo.set(x, y, Vec3(0.5f)); f.normal.set(x, y, Vec3(0, 0, 1));
      f.depth.at(x, y) = depth; f.id.at(x, y) = id;
    }
  s.cam.pos = {0, 0, 0}; s.cam.target = {0, 0, -1};
  return s;
}

static void test_rejection() {
  temporal::Params prm;
  temporal::Source c = flat(0.5f, 0.1f, 1);
  temporal::prepare(c, prm);
  auto weight_with = [&](temporal::Source other) {
    temporal::prepare(other, prm);
    Frame out;
    Image wgt;
    temporal::accumulate(c, {&other}, prm, out, &wgt);
    return mean_weight(wgt, 4, 4, 44, 28);
  };
  double same = weight_with(flat(0.5f, 0.1f, 2));
  double other_id = weight_with(flat(0.5f, 0.1f, 2, 5.0f, 2.0f));
  double other_depth = weight_with(flat(0.5f, 0.1f, 2, 5.6f));
  double near_depth = weight_with(flat(0.5f, 0.1f, 2, 5.05f));
  double shadow = weight_with(flat(0.3f, 0.1f, 2));
  double slight = weight_with(flat(0.505f, 0.1f, 2));
  check(same > 1.98, "rejection: the same surface with other noise is taken whole", strf("weight %.3f", same));
  check(other_id < 1.001, "rejection: another object at that place is turned away", strf("weight %.3f", other_id));
  check(other_depth < 1.001 && near_depth > 1.98, "rejection: so is the same object 12% further off, but not 1%", strf("weights %.3f and %.3f", other_depth, near_depth));
  check(shadow < 1.02, "rejection: a surface that went dark between the frames (a shadow that moved) is turned away", strf("weight %.3f", shadow));
  check(slight > 1.9, "rejection: a change of 1%, far inside the noise, is not", strf("weight %.3f", slight));

  // The shadow covers the left half of the neighbour only: the right half is still shared, and the
  // left half of the result stays as bright as the centre frame had it.
  temporal::Source half = flat(0.5f, 0.1f, 3);
  for (int y = 0; y < 32; ++y)
    for (int x = 0; x < 20; ++x) { half.frame.half_a.set(x, y, Vec3(0.2f)); half.frame.half_b.set(x, y, Vec3(0.2f)); half.frame.color.set(x, y, Vec3(0.2f)); }
  temporal::prepare(half, prm);
  Frame out;
  Image wgt;
  temporal::accumulate(c, {&half}, prm, out, &wgt);
  double left = 0, right = mean_weight(wgt, 28, 4, 44, 28);
  for (int y = 4; y < 28; ++y) for (int x = 4; x < 16; ++x) left += luma(out.color, x, y);
  left /= 24.0 * 12.0;
  check(std::fabs(left - 0.5) < 0.01 && right > 1.98, "rejection: a shadow over half the neighbour leaves no mark and the other half is shared", strf("left level %.4f, right weight %.3f", left, right));
}

// ---------------------------------------------------------------------------------------------
// The ball crosses the wall at 20 px a frame with the shutter open for half of it: a 10 px streak.
struct Streak {
  Stage st = make_stage(true);
  float cx = 0;  // the ball's centre in the middle frame when the shutter opens, in pixels
  float r = 0;   // its radius in pixels
  float per_frame = 20.0f;
  RenderJob job(int k, int spp) {
    const float px_per_m = (float)W / (2.0f * 0.18f * 4.0f);
    const float step = per_frame / px_per_m;
    Object& o = st.s.objects[(size_t)st.ball];
    o.xf = Mat4::translate({-0.1f + step * (float)k, 0, -4});
    o.xf_end = Mat4::translate({-0.1f + step * ((float)k + 0.5f), 0, -4});
    cx = (float)W / 2 - 0.1f * px_per_m;
    r = 0.15f * px_per_m;
    RenderJob j = make_job(st, 40 + k, spp);
    j.shutter_seconds = 1.0 / 48;
    return j;
  }
};

static void test_streak() {
  Streak sk;
  temporal::Params prm;
  Frame ref;
  { RenderJob j = sk.job(0, 1024); render_frame(j, ref); }
  const float cx = sk.cx, r = sk.r, cy = (float)H / 2;
  const float streak = 0.5f * sk.per_frame;

  // What the mask marks.
  Frame one;
  { RenderJob j = sk.job(0, 4); render_frame(j, one); }
  Image trail;
  temporal::mark_trails(one, prm.trail, trail);
  auto marked = [&](float x, float y) { return trail.at((int)x, (int)y) > 0; };
  bool lead = marked(cx + r + 2, cy) && marked(cx + r + streak - 2, cy), tail = marked(cx - r + 2, cy) && marked(cx - r + streak - 2, cy);
  bool inside = marked(cx + streak, cy), far = marked(cx + r + streak + 6, cy) || marked(cx - r - 6, cy) || marked(cx, cy + r + 6) || marked(8, 8);
  check(lead && tail && !inside && !far, "streak: the mask covers what the ball passes over and what it uncovers, not its middle and not the wall beyond",
        strf("ahead %d, behind %d, middle %d, beyond %d", (int)lead, (int)tail, (int)inside, (int)far));
  Image none;
  temporal::mark_trails(one, 0.0f, none);
  double total = 0;
  for (float v : none.d) total += v;
  check(total == 0, "streak: a threshold of 0 switches the mask off");

  // Seven frames, as the film driver renders them: marked pixels get seven times the samples.
  std::vector<std::unique_ptr<temporal::Source>> src;
  for (int k = -3; k <= 3; ++k) {
    RenderJob j = sk.job(k, 4);
    j.q.streak = 7;
    j.q.streak_px = prm.trail;
    src.push_back(source_of(sk.st, j, prm));
  }
  { RenderJob j = sk.job(0, 4); (void)j; }  // leave the ball where the middle frame has it
  std::vector<const temporal::Source*> others;
  for (int k = 0; k < 7; ++k) if (k != 3) others.push_back(src[(size_t)k].get());
  Frame with;
  temporal::accumulate(*src[3], others, prm, with);

  // The same frames with the masks taken away: every pixel is followed, streak or not.
  std::vector<std::unique_ptr<temporal::Source>> bare;
  for (int k = 0; k < 7; ++k) {
    bare.emplace_back(new temporal::Source(*src[(size_t)k]));
    bare.back()->trail = Image();
  }
  std::vector<const temporal::Source*> bo;
  for (int k = 0; k < 7; ++k) if (k != 3) bo.push_back(bare[(size_t)k].get());
  Frame without;
  temporal::accumulate(*bare[3], bo, prm, without);

  // Ahead of the ball the wall shows through a ball that covers it for part of the exposure.
  auto ahead = [&](int x, int y) {
    float dx = (float)x + 0.5f - cx, dy = (float)y + 0.5f - cy;
    if (std::fabs(dy) > r - 4) return false;
    float edge = std::sqrt(r * r - dy * dy);
    return dx > edge + 1 && dx < edge + streak - 1;
  };
  int n = 0;
  double b_with = bias(with.color, ref.color, ahead, &n), b_without = bias(without.color, ref.color, ahead);
  check(std::fabs(b_with) < 0.01 && b_without > 0.03 && b_without > 5 * std::fabs(b_with),
        "streak: the ball's blur ahead of it is kept; followed like a surface it would be wiped out",
        strf("mean error over %d pixels: %.4f with the mask, %.4f without (the wall is 0.25 brighter than the ball)", n, b_with, b_without));
  // Where the frames before and after had their streaks, this frame has clean wall.
  auto ghosts = [&](int x, int y) {
    float dx = (float)x + 0.5f - cx, dy = (float)y + 0.5f - cy;
    if (std::fabs(dy) > r - 4) return false;
    float edge = std::sqrt(r * r - dy * dy);
    for (int k = -3; k <= 3; ++k) {
      if (k == 0) continue;
      float d = dx - sk.per_frame * (float)k;
      if (d > edge + 1 && d < edge + streak - 1 && !(dx > -r - 2 && dx < r + streak + 2)) return true;
    }
    return false;
  };
  double g_with = bias(with.color, ref.color, ghosts, &n), g_without = bias(without.color, ref.color, ghosts);
  check(std::fabs(g_with) < 0.004 && g_without < -0.006 && std::fabs(g_without) > 3 * std::fabs(g_with),
        "streak: no faint copy of the neighbours' streaks is left on the wall",
        strf("mean error over %d pixels: %.4f with the mask, %.4f without", n, g_with, g_without));
  // The middle of the ball is followed along its path and comes out cleaner than one frame.
  int bx0 = (int)(cx + streak - 5), bx1 = (int)(cx + streak + 5), by0 = (int)cy - 6, by1 = (int)cy + 6;
  double m1 = rms(src[3]->frame.color, ref.color, bx0, by0, bx1, by1), m7 = rms(with.color, ref.color, bx0, by0, bx1, by1);
  check(m7 < 0.7 * m1, "streak: the middle of the moving ball still gains from its neighbours", strf("error %.5f -> %.5f", m1, m7));
}

// ---------------------------------------------------------------------------------------------
static void test_streak_samples() {
  // The renderer hands a pixel's rare bright samples to its neighbours (Settings::firefly), which
  // would carry a redrawn pixel's change a few pixels out. Off here, so that bytes can be compared.
  struct Restore {
    float firefly = rt::settings().firefly;
    ~Restore() { rt::settings().firefly = firefly; }
  } restore;
  rt::settings().firefly = 0;
  Streak sk;
  Frame ref, plain, more;
  { RenderJob j = sk.job(0, 1024); render_frame(j, ref); }
  { RenderJob j = sk.job(0, 4); render_frame(j, plain); }
  RenderJob j = sk.job(0, 4);
  j.q.streak = 7;
  render_frame(j, more);
  // The renderer marks as the film driver does: streaks, and all of an object that travels.
  Image trail;
  std::vector<char> moving(sk.st.s.objects.size(), 0);
  moving[(size_t)sk.st.ball] = 1;
  temporal::mark_trails(plain, j.q.streak_px, trail, nullptr, &moving);
  int in = 0, changed_out = 0, same_in = 0;
  double e_plain = 0, e_more = 0;
  for (int y = 0; y < H; ++y)
    for (int x = 0; x < W; ++x) {
      bool same = std::memcmp(plain.color.px(x, y), more.color.px(x, y), 3 * sizeof(float)) == 0;
      if (trail.at(x, y) > 0) {
        ++in;
        same_in += same;
        double a = luma(plain.color, x, y) - luma(ref.color, x, y), b = luma(more.color, x, y) - luma(ref.color, x, y);
        e_plain += a * a; e_more += b * b;
      } else {
        changed_out += !same;
      }
    }
  e_plain = std::sqrt(e_plain / std::max(1, in));
  e_more = std::sqrt(e_more / std::max(1, in));
  check(in > 200 && changed_out == 0 && same_in < in / 10, "streak samples: only marked pixels are drawn again; every other pixel keeps its bytes",
        strf("%d marked, %d of them unchanged, %d changed outside", in, same_in, changed_out));
  check(trail.at((int)(sk.cx + 10), H / 2) > 0 && trail.at(8, 8) == 0, "streak samples: all of an object that travels is marked, not only its two ends");
  check(e_plain / e_more > 2.0, "streak samples: seven times the samples leave the streak with well under half the noise",
        strf("error %.4f -> %.4f (x%.2f)", e_plain, e_more, e_plain / e_more));
  uint64_t extra = more.rays - plain.rays;
  check(more.rays > plain.rays && extra < (uint64_t)in * 6u * 4u * 4u, "streak samples: the cost is in proportion to the marked area", strf("%llu rays more for %d pixels", (unsigned long long)extra, in));
  set_threads(1);
  Frame again;
  render_frame(j, again);
  set_threads(2);
  check(same_bytes(again.color, more.color) && again.rays == more.rays, "streak samples: the same bytes on one thread and on two");
  RenderJob off = sk.job(0, 4);
  off.q.streak = 7;
  off.q.motion_blur = false;
  Frame still;
  render_frame(off, still);
  RenderJob off1 = sk.job(0, 4);
  off1.q.motion_blur = false;
  Frame still1;
  render_frame(off1, still1);
  check(same_bytes(still.color, still1.color), "streak samples: with motion blur off nothing is marked and nothing drawn again");
}

// ---------------------------------------------------------------------------------------------
static void test_pan_and_truck() {
  // A pan turns everything together: long streaks, but no two surfaces move against each other.
  Streak sk;
  Object& ball = sk.st.s.objects[(size_t)sk.st.ball];
  ball.xf = ball.xf_end = Mat4::translate({0, 0, -4});
  RenderJob j = make_job(sk.st, 60, 2);
  j.shutter_seconds = 1.0 / 48;
  j.cam_end.target = {0.03f, 0, -1};
  Frame pan;
  render_frame(j, pan);
  Image trail;
  temporal::mark_trails(pan, 2.0f, trail);
  double marked = 0;
  for (float v : trail.d) marked += v;
  float mx = std::fabs(pan.motion.at(W / 2, H / 2, 0));
  check(marked == 0 && mx > 8, "pan: everything moves 13 px together and nothing is marked", strf("%.1f px, %d pixels marked", mx, (int)marked));
  // A truck moves the ball 6.7 px and the wall behind it 5.3 px: the ball's rim is a mix that the
  // next frame holds in other proportions, though the two differ by little more than a pixel.
  RenderJob t = make_job(sk.st, 61, 2);
  t.shutter_seconds = 1.0 / 48;
  t.cam_end.pos = {0.06f, 0, 0};
  t.cam_end.target = {0.06f, 0, -1};
  Frame truck;
  render_frame(t, truck);
  temporal::mark_trails(truck, 2.0f, trail);
  float mb = truck.motion.at(W / 2, H / 2, 0), mw = truck.motion.at(8, 8, 0);
  const float cxp = (float)W / 2, r = 0.15f * (float)W / (2.0f * 0.18f * 4.0f);
  bool ahead = trail.at((int)(cxp - r - 3), H / 2) > 0, behind = trail.at((int)(cxp + r - 3), H / 2) > 0;
  bool middle = trail.at((int)cxp, H / 2) > 0, wall = trail.at(8, 8) > 0 || trail.at((int)(cxp - r - 12), H / 2) > 0;
  check(std::fabs(mb - mw) > 1 && std::fabs(mb - mw) < 2 && ahead && behind && !middle && !wall, "truck: the ball's rim is marked where it moves over the wall behind it",
        strf("ball %.1f px, wall %.1f px: ahead %d, behind %d, middle %d, wall %d", mb, mw, (int)ahead, (int)behind, (int)middle, (int)wall));
  // An orbit keeps the ball in its place while the wall slides behind it: every pixel beside the
  // ball shows wall for the whole exposure, and every pixel on it shows ball. Nothing is mixed.
  RenderJob o = make_job(sk.st, 62, 2);
  o.shutter_seconds = 1.0 / 48;
  o.cam.target = {0, 0, -4};
  o.cam_end.pos = {0.12f, 0, 0};
  o.cam_end.target = {0, 0, -4};
  Frame orbit;
  render_frame(o, orbit);
  temporal::mark_trails(orbit, 2.0f, trail);
  marked = 0;
  for (float v : trail.d) marked += v;
  check(marked == 0 && std::fabs(orbit.motion.at(8, H / 2, 0)) > 2 && std::fabs(orbit.motion.at(W / 2, H / 2, 0)) < 1, "orbit: a wall that slides behind a ball which keeps its place marks nothing",
        strf("wall %.1f px, ball %.1f px, %d pixels marked", orbit.motion.at(8, H / 2, 0), orbit.motion.at(W / 2, H / 2, 0), (int)marked));
}

// ---------------------------------------------------------------------------------------------
static void test_lens() {
  // A ball 1.5 m from a lens focused on the wall at 5 m: its rim is a soft ring about 7 px wide
  // on each side of its outline. It drifts 1 px while the shutter is open, far too little to streak.
  Stage st = make_stage(true, -1.5f, 0.06f);
  st.cam.fstop = 1.4f;
  st.cam.focus = 5.0f;
  const float px_per_m = (float)W / (2.0f * 0.18f * 1.5f);
  Object& ball = st.s.objects[(size_t)st.ball];
  ball.xf_end = Mat4::translate({1.0f / px_per_m, 0, -1.5f});
  RenderJob j = make_job(st, 70, 4);
  j.shutter_seconds = 1.0 / 48;
  Frame f;
  render_frame(j, f);
  const float r = 0.06f * px_per_m, cx = (float)W / 2, cy = (float)H / 2;
  const float disc = st.cam.lens_radius() * std::fabs(1.0f / 5.0f - 1.0f / 1.44f) * (float)W / 0.36f;  // the near side of the ball is 1.44 m away
  Image with, without;
  temporal::mark_trails(f, 2.0f, with, &st.cam);
  temporal::mark_trails(f, 2.0f, without);
  double n_without = 0;
  for (float v : without.d) n_without += v;
  auto m = [&](float dx) { return with.at((int)(cx + dx), (int)cy) > 0; };
  bool rim = m(r - 3) && m(r + 3) && m(-r + 3) && m(-r - 3) && m(r + disc - 2);
  bool beyond = m(r + disc + 5) || m(-r - disc - 5) || with.at(6, 6) > 0;
  bool middle = m(0);
  check(n_without == 0, "lens: a drift of 1 px is no streak", strf("%d pixels marked without the lens", (int)n_without));
  check(rim && !beyond && (r - disc < 3 || !middle), "lens: the soft rim of a ball out of focus is marked as far as its blur reaches",
        strf("radius %.1f px, blur %.1f px: rim %d, beyond %d, middle %d", r, disc, (int)rim, (int)beyond, (int)middle));
  // Standing still it is the same in every frame, and nothing needs marking.
  ball.xf_end = ball.xf;
  Frame g;
  RenderJob js = make_job(st, 71, 4);
  js.shutter_seconds = 1.0 / 48;
  js.cam_end.pos = {0, 0.0005f, 0};   // the shutter has to see something move for the motion buffer to be filled
  js.cam_end.target = {0, 0.0005f, -1};
  render_frame(js, g);
  Image still;
  temporal::mark_trails(g, 2.0f, still, &st.cam);
  double n_still = 0;
  for (float v : still.d) n_still += v;
  check(n_still == 0, "lens: a ball out of focus that keeps its place is not marked", strf("%d pixels", (int)n_still));
  // In focus the ball has a hard edge that mixes nothing.
  Stage sharp = make_stage(true, -1.5f, 0.06f);
  sharp.cam.fstop = 1.4f;
  sharp.cam.focus = 1.44f;
  sharp.s.objects[(size_t)sharp.ball].xf_end = Mat4::translate({1.0f / px_per_m, 0, -1.5f});
  RenderJob jf = make_job(sharp, 72, 4);
  jf.shutter_seconds = 1.0 / 48;
  Frame fs;
  render_frame(jf, fs);
  Image ms;
  temporal::mark_trails(fs, 2.0f, ms, &sharp.cam);
  double n_sharp = 0;
  for (float v : ms.d) n_sharp += v;
  check(n_sharp == 0, "lens: the same ball in focus is not marked, however soft the wall behind it", strf("%d pixels", (int)n_sharp));
}

// The film driver: a frame made alone is the frame the film makes while a shot is walked in
// order, a shot costs one render per frame, nothing crosses a cut, and only final frames with
// motion blur get the extra streak samples.
struct Driven {
  Film film{"temporal-test", W, H, 24};
  std::vector<int> rendered;      // film frame numbers, in the order the renderer was asked
  std::vector<float> streaks;     // Quality::streak of each of those jobs
  Driven() {
    film.build = [](Scene& s) {
      s.sky.kind = Sky::Uniform;
      s.sky.zenith = Vec3(1.0f);
      s.add("wall", shape::plane(8, 6), lambert(Vec3(0.7f, 0.6f, 0.5f)), Mat4::translate({0, 0, -5}) * Mat4::rotate_x(PI / 2));
      s.add("roof", shape::plane(12, 3), lambert(Vec3(0)), Mat4::translate({0, 1.2f, -3.5f}) * Mat4::rotate_x(PI));
      s.add("ball", shape::sphere(0.15f, 48, 24), lambert(Vec3(0.05f, 0.06f, 0.08f)), Mat4::translate({0, 0, -4}));
    };
    // 2.4 m/s across the wall: 11 px a frame, a streak of 5.5 px at 180 degrees.
    film.animate = [](const FrameCtx& c, Scene& s) { s["ball"].xf = Mat4::translate({-0.3f + 2.4f * (float)c.t, 0, -4}); };
    auto direct = [](const FrameCtx&, Scene&, Camera& cam) {
      cam.pos = {0, 0, 0};
      cam.target = {0, 0, -1};
      cam.sensor_mm = 36;
    };
    film.shot("one", 0.25, direct).lens(100);
    film.shot("two", 0.25, direct).lens(100);
    film.layout();
    film.final_q.scale = 1; film.final_q.spp = 4; film.final_q.max_depth = 2;
    film.render = [this](const RenderJob& job, Frame& out) {
      rendered.push_back(job.frame);
      streaks.push_back(job.q.streak);
      render_frame(job, out);
    };
  }
  Frame frame(int shot, int local, Mode mode = Mode::Final) {
    Frame f;
    film.render_with_neighbours(shot, local, mode, mode == Mode::Final ? film.final_q : film.preview_q, W, H, f);
    return f;
  }
};

static void test_driver() {
  char buf[200];
  const int frames = 6;

  Driven walk;
  walk.film.temporal.radius = 2;
  std::vector<Frame> in_order;
  for (int i = 0; i < frames; ++i) in_order.push_back(walk.frame(0, i));
  std::snprintf(buf, sizeof buf, "%d renders for %d frames", (int)walk.rendered.size(), frames);
  check((int)walk.rendered.size() == frames, "driver: a shot walked in order costs one render per frame", buf);

  Driven alone;
  alone.film.temporal.radius = 2;
  Frame lone = alone.frame(0, 3);
  std::snprintf(buf, sizeof buf, "%d renders", (int)alone.rendered.size());
  check((int)alone.rendered.size() == 5, "driver: a lone frame renders its two neighbours on each side", buf);
  check(same_bytes(lone.color, in_order[3].color) && same_bytes(lone.half_a, in_order[3].half_a) && same_bytes(lone.half_b, in_order[3].half_b),
        "driver: a frame made alone equals the frame made while the shot is walked");
  // The scene is left where the frame itself has it, not where the last neighbour put it: at
  // shutter open and, half a frame later with the 180 degree shutter, at shutter close.
  Mat4 want = Mat4::translate({-0.3f + 2.4f * 3.0f / 24.0f, 0, -4});
  Mat4 want_end = Mat4::translate({-0.3f + 2.4f * (float)(3.5 / 24.0), 0, -4});
  check(alone.film.scene["ball"].xf == want, "driver: the scene is put back at the frame that was asked for");
  std::snprintf(buf, sizeof buf, "x at shutter close %.4f, wanted %.4f", alone.film.scene["ball"].xf_end.m[0][3], want_end.m[0][3]);
  check(alone.film.scene["ball"].xf_end == want_end, "driver: and so is every object's place at shutter close", buf);

  Driven first;
  first.film.temporal.radius = 2;
  first.frame(1, 0);
  bool inside = true;
  for (int f : first.rendered) inside = inside && f >= frames && f < 2 * frames;
  std::snprintf(buf, sizeof buf, "%d renders, all in the second shot: %s", (int)first.rendered.size(), inside ? "yes" : "no");
  check(first.rendered.size() == 3 && inside, "driver: the first frame of a shot takes nothing from across the cut", buf);

  Driven last;
  last.film.temporal.radius = 2;
  last.frame(0, frames - 1);
  inside = true;
  for (int f : last.rendered) inside = inside && f >= 0 && f < frames;
  check(last.rendered.size() == 3 && inside, "driver: the last frame of a shot takes nothing from across the cut");

  Driven off;
  Frame plain = off.frame(0, 3);
  Frame direct;
  off.film.render_frame(0, 3, Mode::Final, off.film.final_q, W, H, direct);
  check(off.rendered.size() == 2 && same_bytes(plain.color, direct.color), "driver: radius 0 is the frame as rendered");
  check(off.streaks[0] == 1.0f, "driver: no extra streak samples without the step");

  // The streak gets what the frames around would have lent, unless the film says otherwise.
  bool five = !alone.streaks.empty();
  for (float v : alone.streaks) five = five && v == 5.0f;
  check(five, "driver: with radius 2 the renderer is asked for five times the samples in a streak");
  Driven own;
  own.film.temporal.radius = 2;
  own.film.temporal.streak = 3;
  own.frame(0, 0);
  check(!own.streaks.empty() && own.streaks[0] == 3.0f, "driver: temporal.streak overrides that");
  Driven none;
  none.film.temporal.radius = 2;
  none.film.temporal.trail = 0;
  none.frame(0, 0);
  check(!none.streaks.empty() && none.streaks[0] == 1.0f, "driver: trail 0 asks for no extra samples");

  Driven preview;
  preview.film.temporal.radius = 2;
  preview.frame(0, 3, Mode::Preview);
  check(preview.rendered.size() == 1 && preview.streaks[0] == 1.0f, "driver: a preview frame is rendered alone and as before");

  // The streak is there: with the step on, the ball's blurred edge keeps the wall showing through.
  // Ahead of the ball at frame 3 (it travels to +x) the pixel is part ball, part wall.
  {
    const Frame& f = in_order[3];
    int marked = 0;
    Image trail;
    std::vector<char> moving = {0, 0, 1};
    temporal::mark_trails(f, 2.0f, trail, nullptr, &moving);
    for (float v : trail.d) marked += v > 0 ? 1 : 0;
    std::snprintf(buf, sizeof buf, "%d pixels marked", marked);
    check(marked > 200 && marked < 2000, "driver: the frame carries a motion buffer the mask can read", buf);
  }
}

// A film whose renderer writes one number, so that a frame says which state of the film made it.
struct Stub {
  Film film{"temporal-identity", 2, 2, 24};
  float value = 0.125f;
  int renders = 0;
  Stub() {
    film.build = [](Scene& s) { s.add("card", shape::plane(1, 1), lambert(Vec3(0.5f))); };
    film.shot("one", 0.5, [](const FrameCtx&, Scene&, Camera& cam) { cam.pos = {0, 0, 3}; cam.target = {0, 0, 0}; });
    film.layout();
    film.final_q.scale = 1; film.final_q.spp = 4;
    film.temporal.radius = 3;
    film.render = [this](const RenderJob& job, Frame& out) {
      ++renders;
      out.color.fill(value); out.half_a.fill(value); out.half_b.fill(value);
      out.depth.fill(3.0f); out.id.fill(1); out.normal.fill(0); out.albedo.fill(0.5f); out.motion.fill(0);
      (void)job;
    };
  }
  // Renders the first frame, lets `change` alter the film, walks the first eight of the shot's
  // twelve frames and returns how many of them carry the value the film has after the change.
  int after(const std::function<void(Stub&)>& change) {
    Frame f;
    film.render_with_neighbours(0, 0, Mode::Final, film.final_q, 2, 2, f);
    change(*this);
    value = 0.75f;
    int right = 0;
    for (int i = 0; i < 8; ++i) {
      film.render_with_neighbours(0, i, Mode::Final, film.final_q, 2, 2, f);
      right += std::fabs(f.color.d[0] - 0.75f) < 1e-4f ? 1 : 0;
    }
    return right;
  }
};

// Frames kept for their neighbours belong to one state of the film. When anything that decides a
// sample changes between two calls, none of them may be handed on.
static void test_identity() {
  char buf[200];
  struct Case { const char* what; std::function<void(Stub&)> change; };
  const Case cases[] = {
      {"the scene revision", [](Stub& s) { s.film.scene_revision = "second"; }},
      {"the seed", [](Stub& s) { s.film.seed = 77; }},
      {"the ray depth", [](Stub& s) { s.film.final_q.max_depth = 3; }},
      {"the shutter", [](Stub& s) { s.film.shutter_deg = 90; }},
      {"the lens of the shot", [](Stub& s) { s.film.shots[0].lens(85); }},
      {"what a neighbour may differ by", [](Stub& s) { s.film.temporal.tolerance = 1.0f; }},
      {"the kit's own revision", [](Stub& s) { s.film.kit = kit_revision + 1; }},
  };
  for (const Case& c : cases) {
    Stub s;
    int right = s.after(c.change);
    std::snprintf(buf, sizeof buf, "%d of 8 frames from the changed film, %d renders", right, s.renders);
    // Four renders for the first frame, then frames 0 to 10 for the eight that are walked.
    check(right == 8 && s.renders == 4 + 11, (std::string("identity: kept neighbours are dropped with ") + c.what).c_str(), buf);
  }
  Stub same;
  int right = same.after([](Stub&) {});
  std::snprintf(buf, sizeof buf, "%d renders for frames 0 to 10, %d of 8 frames still from the first state", same.renders, 8 - right);
  check(same.renders == 11 && right < 8, "identity: and kept while nothing that decides a sample changes", buf);

  // A revision, a frame of it, and back: the film is then where one that never left would be.
  auto walk = [](Stub& s, float value, int frames) {
    std::vector<float> seen;
    s.value = value;
    Frame f;
    for (int i = 0; i < frames; ++i) {
      s.film.render_with_neighbours(0, i, Mode::Final, s.film.final_q, 2, 2, f);
      seen.push_back(f.color.d[0]);
    }
    return seen;
  };
  Stub round, never_left;
  walk(round, 0.125f, 8);
  round.film.scene_revision = "second";
  const std::vector<float> redo = walk(round, 0.75f, 1);  // leaves frames 0 to 3 of the second state behind
  round.film.scene_revision = "";
  const std::vector<float> undo = walk(round, 0.125f, 8);
  const std::vector<float> clean = walk(never_left, 0.125f, 8);
  int differ = 0;
  for (size_t i = 0; i < undo.size(); ++i) differ += undo[i] != clean[i] ? 1 : 0;
  std::snprintf(buf, sizeof buf, "redo reads %.3f, %d of 8 frames differ after the undo, %d renders against %d + 4 + %d", redo[0], differ,
                round.renders, never_left.renders, never_left.renders);
  check(std::fabs(redo[0] - 0.75f) < 1e-4f && differ == 0 && round.renders == 2 * never_left.renders + 4 && never_left.renders == 11,
        "identity: after a revision and its undo the frames are those of a film that never left", buf);
}

int main() {
  set_threads(2);
  Timer t;
  test_still();
  test_camera();
  test_object();
  test_rejection();
  test_streak();
  test_streak_samples();
  test_pan_and_truck();
  test_lens();
  test_driver();
  test_identity();
  std::printf("%s: %d failed, %.1f s\n", g_fail ? "FAILED" : "all passed", g_fail, t.seconds());
  return g_fail ? 1 : 0;
}
