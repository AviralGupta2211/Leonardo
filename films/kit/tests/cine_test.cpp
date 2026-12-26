// Tests for cine.h. Every check is a number: framing through Camera::project, moves at their two
// ends, lens formulas against values worked by hand, and lighting against brute-force sums.
#include "kit/cine.h"

using namespace lk;
namespace cn = lk::cine;

static int g_fail = 0, g_count = 0;

static void check(bool ok, const char* fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  std::vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", buf);
  ++g_count;
  if (!ok) ++g_fail;
}
static void near(double got, double want, double tol, const char* what) {
  check(std::fabs(got - want) <= tol, "%s: got %.6g, want %.6g (tolerance %.3g)", what, got, want, tol);
}
static bool same_cam(const Camera& a, const Camera& b) {
  return a.pos == b.pos && a.target == b.target && a.up == b.up && a.roll == b.roll && a.focal_mm == b.focal_mm &&
         a.sensor_mm == b.sensor_mm && a.fstop == b.fstop && a.focus == b.focus && a.shutter_deg == b.shutter_deg;
}
static const float ASPECT = 16.0f / 9.0f;
// An angle difference brought into -180..180 degrees.
static float wrap_deg(float d) { return d - 360.0f * std::round(d / 360.0f); }

// Irradiance from a quad light by summing 256 x 256 patches: slow, simple, independent of cine.h.
static double quad_sum(const Light& l, Vec3 p, Vec3 n) {
  const int N = 256;
  double sum = 0;
  for (int i = 0; i < N; ++i)
    for (int j = 0; j < N; ++j) {
      Vec3 q = l.pos + l.u * (2.0f * ((float)i + 0.5f) / N - 1.0f) + l.v * (2.0f * ((float)j + 0.5f) / N - 1.0f);
      Vec3 d = q - p;
      double r2 = length2(d);
      Vec3 w = d / (float)std::sqrt(r2);
      double cr = dot(n, w), cl = dot(l.dir, -w);
      if (cr > 0 && cl > 0) sum += cr * cl / r2;
    }
  double dA = (2.0 * length(l.u) / N) * (2.0 * length(l.v) / N);
  return sum * dA * luminance(l.color) * l.intensity;
}
// Irradiance from the sky by summing the whole sphere on an even grid.
static double sky_sum(const Sky& sky, Vec3 n) {
  const int A = 160, B = 320;
  double sum = 0;
  for (int i = 0; i < A; ++i)
    for (int j = 0; j < B; ++j) {
      float z = 1.0f - 2.0f * ((float)i + 0.5f) / A, r = std::sqrt(std::max(0.0f, 1.0f - z * z)), ph = TAU * ((float)j + 0.5f) / B;
      Vec3 d(r * std::cos(ph), z, r * std::sin(ph));
      float c = dot(d, n);
      if (c > 0) sum += (double)luminance(sketch::sky_color(sky, d)) * c;
    }
  return sum * (4.0 * PI / (A * B));
}

static void test_framing() {
  cn::Subject who = cn::Subject::person_at(Vec3(2, 0.3f, -1), 1.8f, Vec3(1, 0, 1));
  float last_dist = INF;
  for (int i = 0; i < cn::shot_size_count; ++i) {
    cn::ShotSize size = (cn::ShotSize)i;
    cn::SizeSpec sp = cn::size_spec(size);
    // Level and square-on: the whole figure's height on screen is the size's own.
    cn::Framing fr;
    fr.size = size;
    Camera cam = cn::frame(who, fr, cn::lens(50), ASPECT);
    // Square-on from eye level. Screen height per subject height of the part the frame is fitted to
    // must equal the size's own figure; for sizes that show the whole figure that is the figure itself.
    Vec2 ft, fb;
    bool fv = cam.project(who.at(sp.hi), ASPECT, ft) && cam.project(who.at(sp.lo), ASPECT, fb);
    double got = (fb.y - ft.y) / (sp.hi - sp.lo), want = cn::screen_height(size);
    check(fv && std::fabs(got - want) <= 0.01 * want && std::fabs(ft.x - 0.5f) < 0.002f && std::fabs(ft.y - sp.top) < 0.004f,
          "%s: subject height on screen %.4f, want %.4f (1%%), top of framed part at (%.3f, %.3f)", sp.name, got, want, ft.x, ft.y);
    if (sp.lo == 0)
      near(cn::measured_height(cam, who, ASPECT), want, 0.01 * want, strf("%s: whole figure as a share of frame height", sp.name).c_str());
    // Every size, tight ones included: the measured height is the size's own figure, although the
    // feet are far outside the frame and deeper than the head.
    near(cn::measured_height(cam, who, ASPECT), want, 0.002 * want, strf("%s: measured_height equals screen_height", sp.name).c_str());
    float dist = distance(cam.pos, who.eyes());
    check(dist < last_dist, "%s: camera at %.2f m, closer than the size before", sp.name, dist);
    last_dist = dist;
    // From 30 degrees round and 10 above, at the left third: both ends of the framed part land on their marks.
    fr.screen_x = cn::left_third; fr.azimuth = radians(30.0f); fr.elevation = radians(10.0f);
    cam = cn::frame(who, fr, cn::lens(50), ASPECT);
    Vec2 a, b;
    bool vis = cam.project(who.at(sp.hi), ASPECT, a) && cam.project(who.at(sp.lo), ASPECT, b);
    double span = sp.bottom - sp.top;
    check(vis && std::fabs((b.y - a.y) - span) <= 0.01 * span, "%s angled: framed part spans %.4f of the frame, want %.4f (1%%)",
          sp.name, b.y - a.y, span);
    check(vis && std::fabs(a.x - cn::left_third) < 0.002 && std::fabs(a.y - sp.top) < 0.004,
          "%s angled: top of framed part at (%.4f, %.4f), want (%.4f, %.4f)", sp.name, a.x, a.y, cn::left_third, sp.top);
    near(cn::measured_height(cam, who, ASPECT), cn::screen_height(size), 0.002 * cn::screen_height(size),
         strf("%s angled: measured_height equals screen_height", sp.name).c_str());
    Vec3 to_cam = cam.pos - who.eyes();
    double az = radians(wrap_deg(degrees(cn::azimuth_of(to_cam) - cn::azimuth_of(who.facing)))), el = cn::elevation_of(to_cam);
    check(std::fabs(degrees((float)az) - 30) < 0.05 && std::fabs(degrees((float)el) - 10) < 0.05,
          "%s angled: camera is %.2f deg round and %.2f deg above the eyes, want 30 and 10", sp.name, degrees((float)az),
          degrees((float)el));
  }
  // Headroom, roll and a wider lens.
  cn::Framing fr;
  fr.size = cn::ShotSize::Medium; fr.headroom = 0.15f; fr.screen_x = cn::right_third;
  Camera cam = cn::frame(who, fr, cn::lens(28), ASPECT);
  Vec2 s;
  cam.project(who.top(), ASPECT, s);
  near(s.y, 0.15, 0.003, "headroom 0.15: top of head on screen");
  near(s.x, cn::right_third, 0.002, "right third: head on screen");
  fr.roll = 0.2f; fr.azimuth = -0.6f;
  cam = cn::frame(who, fr, cn::lens(28), ASPECT);
  cam.project(who.top(), ASPECT, s);
  check(std::fabs(s.y - 0.15) < 0.004 && std::fabs(s.x - cn::right_third) < 0.003 && cam.roll == 0.2f,
        "dutch angle 0.2 rad keeps the head at (%.4f, %.4f)", s.x, s.y);
  // A dutch angle does not shorten the measured height, and nor does a shifted lens.
  fr.size = cn::ShotSize::MediumCloseUp;
  cam = cn::frame(who, fr, cn::lens(28), ASPECT);
  {
    cn::Framing level = fr;
    level.roll = 0;
    Camera flat = cn::frame(who, level, cn::lens(28), ASPECT);
    near(cn::measured_height(cam, who, ASPECT), cn::measured_height(flat, who, ASPECT), 0.01 * cn::screen_height(fr.size),
         "dutch medium close-up with 0.15 headroom: measured height equals the level frame's");
  }
  // The reported case: the page's quick start, a medium close-up on the left third from 30 degrees
  // round. The plain projection of feet and head reads 3.07; the picture shows 3.32.
  {
    cn::Subject hero = cn::Subject::person_at(Vec3(0, 0, 0), 1.75f);
    cn::Framing q;
    q.size = cn::ShotSize::MediumCloseUp; q.screen_x = cn::left_third; q.azimuth = radians(-30.0f);
    Camera qc = cn::frame(hero, q, cn::lens(50, 2.8f));
    near(cn::projected_height(qc, hero, ASPECT), 3.07, 0.01, "quick-start medium close-up: plain projection of the whole axis");
    near(cn::measured_height(qc, hero, ASPECT), cn::screen_height(q.size), 0.002 * cn::screen_height(q.size), "quick-start medium close-up: measured_height");
    near(cn::screen_height(q.size), 3.3214, 1e-3, "medium close-up: nominal height of the figure in frame heights");
    // A figure wholly in frame: the two measures are the same thing.
    q.size = cn::ShotSize::Full; q.elevation = radians(15.0f);
    qc = cn::frame(hero, q, cn::lens(35));
    near(cn::measured_height(qc, hero, ASPECT), cn::projected_height(qc, hero, ASPECT), 1e-5, "full figure, camera 15 deg above: measured equals projected");
    // Behind the camera, and partly behind it.
    Camera away = qc;
    away.target = qc.pos + (qc.pos - qc.target);
    check(cn::measured_height(away, hero, ASPECT) == 0 && cn::projected_height(away, hero, ASPECT) == 0, "a subject behind the camera measures 0");
  }
  // Shifted lens.
  Camera sh = cn::lens(35);
  sh.shift = Vec2(0.05f, -0.1f);
  fr = cn::Framing();
  fr.size = cn::ShotSize::Full; fr.screen_x = 0.4f;
  cam = cn::frame(who, fr, sh, ASPECT);
  cam.project(who.top(), ASPECT, s);
  check(std::fabs(s.x - 0.4) < 0.002 && std::fabs(s.y - 0.08) < 0.003, "shifted lens: head at (%.4f, %.4f), want (0.4, 0.08)", s.x, s.y);
  fr.size = cn::ShotSize::CloseUp;
  near(cn::measured_height(cn::frame(who, fr, sh, ASPECT), who, ASPECT), cn::screen_height(fr.size), 0.002 * cn::screen_height(fr.size),
       "shifted lens, close-up: measured height");
  // Scale: 1.25 looser shows a quarter more.
  fr = cn::Framing();
  fr.size = cn::ShotSize::Wide;
  float h1 = cn::measured_height(cn::frame(who, fr, 50.0f, ASPECT), who, ASPECT);
  fr.scale = 1.25f;
  float h2 = cn::measured_height(cn::frame(who, fr, 50.0f, ASPECT), who, ASPECT);
  near(h1 / h2, 1.25, 0.01, "scale 1.25 makes the figure 1.25 times smaller");
  // Lead room.
  near(cn::lead_x(radians(90.0f)), 2.0 / 3.0, 1e-5, "lead room: a profile facing screen left stands on the right third");
  fr = cn::Framing();
  fr.azimuth = radians(90.0f); fr.screen_x = cn::lead_x(fr.azimuth);
  cam = cn::frame(who, fr, 50.0f, ASPECT);
  Vec2 nose, head;
  cam.project(who.eyes(), ASPECT, head);
  cam.project(who.eyes() + normalize(who.facing) * 0.3f, ASPECT, nose);
  check(nose.x < head.x && head.x > 0.6f, "lead room: looks toward screen left (%.3f -> %.3f) with the space in front", head.x, nose.x);
  near(cn::lead_x(cam, who.facing), 2.0 / 3.0, 0.02, "lead room from a camera and a heading");

  // Things: a long low box must fit by its width.
  Aabb car;
  car.grow(Vec3(-2.2f, 0, -0.9f)); car.grow(Vec3(2.2f, 1.4f, 0.9f));
  cn::Subject thing = cn::Subject::from_box(car);
  fr = cn::Framing();
  fr.size = cn::ShotSize::Full; fr.azimuth = radians(90.0f + 35.0f); fr.elevation = radians(12.0f);
  cam = cn::frame(thing, fr, cn::lens(35), ASPECT);
  cn::ScreenBox sb = cn::screen_box(cam, car, ASPECT);
  check(sb.in_frame > 0.999f && sb.in_action > 0.999f && std::fabs(std::max(sb.width(), sb.height()) - 0.86f) < 0.005f,
        "full shot of a 4.4 m box from above and to one side: inside the safe area, %.3f of the width, %.3f of the height", sb.width(), sb.height());
  check(std::fabs(sb.centre().x - 0.5f) < 0.003f && std::fabs(sb.centre().y - 0.5f) < 0.003f, "its outline is centred (%.4f, %.4f)", sb.centre().x, sb.centre().y);
  cn::Subject post = cn::Subject::object_at(Vec3(0, 0, 0), 3.0f, 0.3f);
  fr.elevation = 0; fr.size = cn::ShotSize::Full;
  near(cn::screen_box(cn::frame(post, fr, cn::lens(35), ASPECT), post, ASPECT).height(), cn::screen_height(cn::ShotSize::Full), 0.005,
       "full shot of a tall thing: its height is the full-shot share of the frame");
  fr.size = cn::ShotSize::Wide; fr.screen_x = cn::right_third;
  sb = cn::screen_box(cn::frame(thing, fr, cn::lens(24), ASPECT), car, ASPECT);
  check(std::fabs(std::max(sb.width(), sb.height()) - 0.4f) < 0.004f && std::fabs(sb.centre().x - cn::right_third) < 0.003f,
        "wide shot of the box on the right third: outline %.3f of the frame, centred at x %.4f", std::max(sb.width(), sb.height()), sb.centre().x);
  fr.screen_x = 0.5f;
  fr.elevation = radians(12.0f);
  fr.size = cn::ShotSize::CloseUp;
  cam = cn::frame(thing, fr, cn::lens(35), ASPECT);
  sb = cn::screen_box(cam, car, ASPECT);
  check(sb.in_frame < 0.5f && sb.in_front, "close-up of the box: only %.2f of its outline is in frame", sb.in_frame);
  cam.project(thing.centre(), ASPECT, s);
  check(std::fabs(s.x - 0.5f) < 0.002f && std::fabs(s.y - 0.5f) < 0.002f, "a close-up of a thing is framed about its middle (%.4f, %.4f)", s.x, s.y);

  // screen_box by hand: a 36 mm lens on a 36 mm sensor sees a width equal to the distance.
  Camera c0 = cn::lens(36);
  c0.pos = Vec3(0, 0, 0); c0.target = Vec3(0, 0, -1);
  Aabb b1;
  b1.grow(Vec3(-5, -1, -10)); b1.grow(Vec3(0, 1, -10));
  sb = cn::screen_box(c0, b1, ASPECT);
  check(std::fabs(sb.lo.x - 0.0f) < 1e-4f && std::fabs(sb.hi.x - 0.5f) < 1e-4f && std::fabs(sb.height() - 0.2f * ASPECT) < 1e-4f,
        "screen box by hand: x %.4f..%.4f, height %.4f", sb.lo.x, sb.hi.x, sb.height());
  near(sb.in_frame, 1.0, 1e-4, "screen box: all inside the frame");
  near(sb.in_action, 0.93, 1e-3, "screen box: share inside the action-safe area");
  near(sb.in_title, 0.90, 1e-3, "screen box: share inside the title-safe area");
  Aabb b2;
  b2.grow(Vec3(0, -1, -10)); b2.grow(Vec3(10, 1, -10));
  near(cn::screen_box(c0, b2, ASPECT).in_frame, 0.5, 1e-4, "screen box: half of it off the right edge");
  Aabb b3;
  b3.grow(Vec3(-1, -1, 5)); b3.grow(Vec3(1, 1, 6));
  check(!cn::screen_box(c0, b3, ASPECT).in_front, "screen box: a box behind the camera is reported as not in front");
  Aabb b4;
  b4.grow(Vec3(-1, -1, -3)); b4.grow(Vec3(1, 1, 3));
  sb = cn::screen_box(c0, b4, ASPECT);
  check(sb.in_front && sb.in_frame < 0.2f, "screen box: a box the camera is inside is in front and mostly out of frame (%.3f)", sb.in_frame);
}

static void test_two_subjects() {
  cn::Subject a = cn::Subject::person_at(Vec3(-0.65f, 0, 0), 1.80f, Vec3(1, 0, 0));
  cn::Subject b = cn::Subject::person_at(Vec3(0.65f, 0, 0), 1.68f, Vec3(-1, 0, 0));
  cn::OverShoulder o;
  Camera cam = cn::over_shoulder(a, b, o, cn::lens(50), ASPECT);
  cn::SizeSpec sp = cn::size_spec(o.size);
  Vec2 top, cut, nearhead, eye;
  bool vis = cam.project(b.at(sp.hi), ASPECT, top) && cam.project(b.at(sp.lo), ASPECT, cut) && cam.project(a.eyes(), ASPECT, nearhead) &&
             cam.project(b.eyes(), ASPECT, eye);
  double span = sp.bottom - sp.top;
  check(vis && std::fabs((cut.y - top.y) - span) <= 0.01 * span, "over shoulder: far subject is a medium close-up (%.4f of frame, want %.4f)",
        cut.y - top.y, span);
  check(vis && std::fabs(top.x - 0.60f) < 0.003f, "over shoulder: far subject at x %.4f, want 0.60", top.x);
  check(vis && std::fabs(nearhead.x - 0.14f) < 0.01f, "over shoulder: near head at x %.4f, want 0.14", nearhead.x);
  Vec3 line = normalize(b.eyes() - a.eyes());
  float behind = -dot(cam.pos - a.eyes(), line);
  check(behind > 0 && distance(cam.pos, a.eyes()) >= 0.7f * 0.97f, "over shoulder: camera %.2f m behind the near head (%.2f m away), lens now %.0f mm",
        behind, distance(cam.pos, a.eyes()), cam.focal_mm);
  check(cn::side_of_line(cam.pos, a.base, b.base) == 1, "over shoulder: camera on the right of the line, as asked");
  cn::CameraPair pr = cn::reverse_pair(a, b, o, cn::lens(50), ASPECT);
  check(cn::same_side(pr.a, pr.b, a, b), "180 degree rule: shot and reverse shot stand on the same side of the line");
  Vec2 ea, eb;
  pr.a.project(a.eyes(), ASPECT, ea);
  pr.b.project(b.eyes(), ASPECT, eb);
  check(eb.x > 0.5f && ea.x < 0.5f && std::fabs((eb.x - 0.5f) + (ea.x - 0.5f)) < 0.01f,
        "reverse pair: b at x %.3f and a at x %.3f mirror each other, so eyelines meet", eb.x, ea.x);
  Camera wrong = cn::over_shoulder(b, a, o, cn::lens(50), ASPECT);  // same `side` number, opposite side of the line
  check(!cn::same_side(pr.b, wrong, a, b), "180 degree rule: crossing the line is detected");

  cn::TwoShot t;
  cam = cn::two_shot(a, b, t, cn::lens(40), ASPECT);
  Vec2 sa, sb2;
  vis = cam.project(a.eyes(), ASPECT, sa) && cam.project(b.eyes(), ASPECT, sb2);
  check(vis && sa.x < sb2.x && sb2.x - sa.x <= 0.36f * 1.01f && sa.x > 0.05f && sb2.x < 0.95f,
        "two-shot: a at x %.3f, b at x %.3f, no more than 0.36 apart", sa.x, sb2.x);
  check(cn::side_of_line(cam.pos, a.base, b.base) == 1, "two-shot: camera on the right of the line");
  cn::ScreenBox ba = cn::screen_box(cam, a, ASPECT), bb = cn::screen_box(cam, b, ASPECT);
  check(ba.lo.y > 0.0f && bb.lo.y > 0.0f && ba.lo.x > 0 && bb.hi.x < 1, "two-shot: both heads inside the frame (tops at %.3f and %.3f)", ba.lo.y, bb.lo.y);
}

static void test_moves() {
  Camera c0 = cn::lens(35, 2.8f);
  c0.pos = Vec3(1, 1.5f, 5); c0.target = Vec3(0, 1, 0);
  Vec3 f0 = normalize(c0.target - c0.pos), g0 = normalize(Vec3(f0.x, 0, f0.z)), r0 = normalize(cross(f0, Vec3(0, 1, 0)));
  float d0 = distance(c0.pos, c0.target);
  Vec3 centre(0, 1, 0);
  struct Move { const char* name; std::function<Camera(float)> at; };
  std::vector<Move> moves = {
      {"dolly", [&](float u) { return cn::dolly(c0, 2.0f, u); }},
      {"truck", [&](float u) { return cn::truck(c0, 1.5f, u); }},
      {"crane", [&](float u) { return cn::crane(c0, 2.0f, u); }},
      {"push_in", [&](float u) { return cn::push_in(c0, 1.0f, u); }},
      {"pull_out", [&](float u) { return cn::pull_out(c0, 1.0f, u); }},
      {"push_in_on", [&](float u) { return cn::push_in_on(c0, Vec3(1.5f, 1.2f, 0.5f), 1.0f, u); }},
      {"pull_out_from", [&](float u) { return cn::pull_out_from(c0, Vec3(1.5f, 1.2f, 0.5f), 1.0f, u); }},
      {"pan", [&](float u) { return cn::pan(c0, radians(30.0f), u); }},
      {"tilt", [&](float u) { return cn::tilt(c0, radians(10.0f), u); }},
      {"arc", [&](float u) { return cn::arc(c0, centre, radians(90.0f), u); }},
      {"zoom", [&](float u) { return cn::zoom(c0, 85.0f, u); }},
      {"dolly_zoom", [&](float u) { return cn::dolly_zoom(c0, 85.0f, u); }},
      {"whip_pan", [&](float u) { return cn::whip_pan(c0, radians(180.0f), u); }},
  };
  for (const Move& m : moves) {
    Camera mid = m.at(0.5f);
    check(same_cam(m.at(0.0f), c0) && !same_cam(mid, c0), "%s: u = 0 is the start camera, and u = 0.5 is not", m.name);
  }
  // Each end camera, worked out separately.
  Camera e = cn::dolly(c0, 2.0f, 1.0f);
  check(length(e.pos - (c0.pos + g0 * 2.0f)) < 1e-5f && length(e.target - (c0.target + g0 * 2.0f)) < 1e-5f && e.pos.y == c0.pos.y,
        "dolly end: 2 m forward along the ground, height unchanged");
  near(length(cn::dolly(c0, 2.0f, 0.5f, ease::linear).pos - c0.pos), 1.0, 1e-5, "dolly with linear easing is half way at u = 0.5");
  e = cn::truck(c0, 1.5f, 1.0f);
  check(length(e.pos - (c0.pos + r0 * 1.5f)) < 1e-5f && length(e.target - (c0.target + r0 * 1.5f)) < 1e-5f, "truck end: 1.5 m to camera right");
  e = cn::crane(c0, 2.0f, 1.0f);
  check(std::fabs(e.pos.y - 3.5f) < 1e-6f && e.target == c0.target && e.pos.x == c0.pos.x, "crane end: 2 m up, still looking at the target");
  e = cn::crane(c0, 2.0f, 1.0f, ease::smooth, false);
  check(std::fabs(e.target.y - 3.0f) < 1e-6f, "pedestal end: the target rises with the camera");
  e = cn::push_in(c0, 1.0f, 1.0f);
  check(std::fabs(distance(e.pos, c0.target) - (d0 - 1.0f)) < 1e-5f && e.target == c0.target && length(cross(e.pos - c0.pos, f0)) < 1e-5f,
        "push-in end: 1 m closer along the line of sight");
  e = cn::pull_out(c0, 1.0f, 1.0f);
  near(distance(e.pos, c0.target), d0 + 1.0, 1e-5, "pull-out end: distance to target");
  e = cn::push_in(c0, 100.0f, 1.0f);
  near(distance(e.pos, c0.target), 0.05, 1e-4, "push-in stops 5 cm short of the target");
  // Push in on a subject composed off centre: the page's quick start, eyes on the left third.
  {
    cn::Subject hero = cn::Subject::person_at(Vec3(0, 0, 0), 1.75f);
    cn::Framing q;
    q.size = cn::ShotSize::MediumCloseUp; q.screen_x = cn::left_third; q.azimuth = radians(-30.0f);
    const Camera start = cn::frame(hero, q, cn::lens(50, 2.8f));
    Vec2 s0, s1, s2;
    start.project(hero.eyes(), ASPECT, s0);
    cn::push_in(start, 0.4f, 1.0f).project(hero.eyes(), ASPECT, s1);
    check(std::fabs(s0.x - 0.335) < 0.002 && std::fabs(s1.x - 0.260) < 0.003,
          "push_in along the lens axis: eyes framed at x = %.3f slide to %.3f over 0.4 m (reported 0.335 to 0.260)", s0.x, s1.x);
    double drift = 0, turn = 0;
    for (int i = 0; i <= 20; ++i) {
      Camera c = cn::push_in_on(start, hero.eyes(), 0.4f, (float)i / 20.0f);
      c.project(hero.eyes(), ASPECT, s2);
      drift = std::max(drift, (double)std::max(std::fabs(s2.x - s0.x), std::fabs(s2.y - s0.y)));
      turn = std::max(turn, (double)length(normalize(c.target - c.pos) - normalize(start.target - start.pos)));
    }
    check(drift < 1e-4 && turn < 1e-6, "push_in_on: eyes stay at (%.3f, %.3f) all the way, largest drift %.6f; the view does not turn", s0.x, s0.y, drift);
    Camera end = cn::push_in_on(start, hero, 0.4f, 1.0f);
    float before = distance(start.pos, hero.eyes());
    near(distance(end.pos, hero.eyes()), before - 0.4, 1e-5, "push_in_on end: 0.4 m closer to the eyes");
    near(distance(end.pos, end.target), dot(hero.eyes() - end.pos, normalize(end.target - end.pos)), 1e-4,
         "push_in_on end: the target is still at the depth of the eyes, so they stay in focus");
    near(cn::measured_height(end, hero, ASPECT) / cn::measured_height(start, hero, ASPECT), 1.38, 0.08, "push_in_on end: the figure is larger by about the ratio of the distances");
    Camera fixed = start;
    fixed.focus = 1.2f;
    near(cn::push_in_on(fixed, hero, 0.4f, 1.0f).focus, 1.2 - dot(end.pos - start.pos, normalize(start.target - start.pos)), 1e-5,
         "push_in_on: a set focus distance shortens by the depth the camera gained");
    near(distance(cn::push_in_on(start, hero, 100.0f, 1.0f).pos, hero.eyes()), 0.05, 1e-4, "push_in_on stops 5 cm short of the point");
    Camera back = cn::pull_out_from(start, hero, 0.4f, 1.0f);
    back.project(hero.eyes(), ASPECT, s2);
    check(std::fabs(distance(back.pos, hero.eyes()) - (before + 0.4f)) < 1e-5f && std::fabs(s2.x - s0.x) < 1e-4f && std::fabs(s2.y - s0.y) < 1e-4f,
          "pull_out_from end: 0.4 m further from the eyes, which stay at (%.3f, %.3f)", s2.x, s2.y);
    // A subject on the lens axis: the two moves are the same move.
    Camera centred = cn::lens(35);
    centred.pos = Vec3(0, 1.6f, 4); centred.target = Vec3(0, 1.6f, 0);
    Camera a = cn::push_in(centred, 1.0f, 0.7f), b = cn::push_in_on(centred, centred.target, 1.0f, 0.7f);
    check(length(a.pos - b.pos) < 1e-6f && length(a.target - b.target) < 1e-5f, "push_in_on a point on the lens axis is push_in");
  }
  e = cn::pan(c0, radians(30.0f), 1.0f);
  Vec3 f1 = normalize(e.target - e.pos);
  float turned = wrap_deg(degrees(cn::azimuth_of(f0) - cn::azimuth_of(f1)));
  check(e.pos == c0.pos && std::fabs(turned - 30.0f) < 1e-3f && dot(f1, r0) > 0 && std::fabs(f1.y - f0.y) < 1e-6f,
        "pan end: turned %.3f deg to the right about its own position", turned);
  e = cn::tilt(c0, radians(10.0f), 1.0f);
  f1 = normalize(e.target - e.pos);
  near(degrees(cn::elevation_of(f1) - cn::elevation_of(f0)), 10.0, 1e-3, "tilt end: degrees upward");
  near(degrees(cn::elevation_of(normalize(cn::tilt(c0, radians(170.0f), 1.0f).target - c0.pos))), 89.0, 1e-2, "tilt stops 1 degree short of straight up");
  e = cn::arc(c0, centre, radians(90.0f), 1.0f);
  float swung = wrap_deg(degrees(cn::azimuth_of(e.pos - centre) - cn::azimuth_of(c0.pos - centre)));
  check(std::fabs(distance(e.pos, centre) - distance(c0.pos, centre)) < 1e-5f && std::fabs(swung - 90.0f) < 1e-3f &&
            length(e.target - centre) < 1e-5f && std::fabs(e.pos.y - c0.pos.y) < 1e-6f,
        "arc end: swung %.3f deg round the subject at the same distance and height", swung);
  check(dot(cn::arc(c0, centre, radians(10.0f), 1.0f).pos - c0.pos, r0) > 0, "arc: a positive angle carries the camera to its right");
  near(cn::zoom(c0, 85.0f, 1.0f).focal_mm, 85.0, 1e-4, "zoom end: focal length");
  e = cn::whip_pan(c0, radians(180.0f), 1.0f);
  f1 = normalize(e.target - e.pos);
  check(std::fabs(f1.x + g0.x * length(Vec3(f0.x, 0, f0.z))) < 1e-5f && std::fabs(f1.z + f0.z) < 1e-5f, "whip pan end: facing the other way");
  // Rack focus and blend.
  near(cn::rack_focus(c0, 1.5f, 6.0f, 0.0f).focus, 1.5, 0, "rack focus start");
  near(cn::rack_focus(c0, 1.5f, 6.0f, 1.0f).focus, 6.0, 0, "rack focus end");
  near(cn::rack_focus(c0, 1.5f, 6.0f, 0.5f).focus, 2.4, 1e-4, "rack focus half way moves evenly in 1/distance");
  near(cn::rack_focus(c0, Vec3(0, 1, 0), Vec3(-1, 1, -5), 1.0f).focus, dot(Vec3(-1, 1, -5) - c0.pos, f0), 1e-4, "rack focus to a point: its depth");
  Camera c1 = c0;
  c1.pos = Vec3(-3, 2, 2); c1.target = Vec3(0, 1.2f, 0.5f); c1.focal_mm = 60; c1.focus = 2.5f; c1.roll = 0.1f;
  check(same_cam(cn::blend(c0, c1, 0.0f), c0) && same_cam(cn::blend(c0, c1, 1.0f), c1), "blend: exactly the first camera at u = 0 and the second at u = 1");
  near(cn::blend(c0, c1, 0.5f, ease::linear).focal_mm, 47.5, 1e-4, "blend half way: focal length");

  // Dolly zoom: the subject keeps its size while the lens goes from 24 to 120 mm.
  cn::Subject who = cn::Subject::person_at(Vec3(0, 0, 0));
  Vec3 bg1(-2, 0, -12), bg2(2, 0, -12);
  Vec2 p1, p2;
  // Level camera aimed at the subject: the plain rule (distance in step with focal length) is exact.
  Camera z0 = cn::lens(24);
  z0.pos = Vec3(0, 0.9f, 1.6f); z0.target = Vec3(0, 0.9f, 0);
  double h0 = cn::measured_height(z0, who, ASPECT), worst = 0;
  z0.project(bg1, ASPECT, p1); z0.project(bg2, ASPECT, p2);
  double bg0 = p2.x - p1.x;
  for (int i = 0; i <= 40; ++i) {
    Camera z = cn::dolly_zoom(z0, 120.0f, (float)i / 40.0f, ease::linear);
    worst = std::max(worst, std::fabs(cn::measured_height(z, who, ASPECT) - h0) / h0);
  }
  check(worst <= 0.005 && h0 > 0.5, "dolly zoom 24 -> 120 mm, level camera: subject height %.3f changes by at most %.4f%% (limit 0.5%%)", h0, worst * 100);
  Camera z1 = cn::dolly_zoom(z0, 120.0f, 1.0f);
  z1.project(bg1, ASPECT, p1); z1.project(bg2, ASPECT, p2);
  check(z1.focal_mm == 120.0f && std::fabs(distance(z1.pos, z1.target) / distance(z0.pos, z0.target) - 5.0f) < 1e-3f && (p2.x - p1.x) / bg0 > 2.0,
        "dolly zoom end: 120 mm, five times as far, background %.2f times larger", (p2.x - p1.x) / bg0);
  // Tilted, off-centre framing: the version that is told the subject holds it exactly.
  cn::Framing fr;
  fr.size = cn::ShotSize::Full; fr.screen_x = cn::left_third; fr.elevation = radians(20.0f); fr.azimuth = radians(25.0f);
  Camera t0 = cn::frame(who, fr, cn::lens(24), ASPECT);
  h0 = cn::measured_height(t0, who, ASPECT);
  worst = 0;
  double plain = 0;
  for (int i = 0; i <= 40; ++i) {
    float u = (float)i / 40.0f;
    worst = std::max(worst, std::fabs(cn::measured_height(cn::dolly_zoom(t0, who, 120.0f, u, ease::linear, ASPECT), who, ASPECT) - h0) / h0);
    plain = std::max(plain, std::fabs(cn::measured_height(cn::dolly_zoom(t0, 120.0f, u, ease::linear), who, ASPECT) - h0) / h0);
  }
  check(worst <= 0.005, "dolly zoom on a subject, camera 20 deg above: height changes by at most %.4f%% (the plain rule drifts %.1f%%)", worst * 100, plain * 100);
  check(same_cam(cn::dolly_zoom(t0, who, 120.0f, 0.0f), t0) && cn::dolly_zoom(t0, who, 120.0f, 1.0f).focal_mm == 120.0f, "dolly zoom on a subject: start camera at u = 0, 120 mm at u = 1");
}

static void test_handheld() {
  Camera c0 = cn::lens(35);
  c0.pos = Vec3(0, 1.6f, 4); c0.target = Vec3(0, 1.4f, 0);
  check(same_cam(cn::handheld(c0, 3.7, cn::Hold::LockedOff), c0), "handheld: a locked-off camera does not move");
  const cn::Hold holds[3] = {cn::Hold::Tripod, cn::Hold::Shoulder, cn::Hold::Running};
  const char* names[3] = {"tripod", "shoulder", "running"};
  double prev_rms = 0;
  for (int h = 0; h < 3; ++h) {
    cn::ShakeSpec sp = cn::shake_spec(holds[h]);
    Vec3 mr = sp.max_rot(), mp = sp.max_pos();
    double bound[6] = {mr.x, mr.y, mr.z, mp.x, mp.y, mp.z};
    double sum[6] = {0}, sq[6] = {0}, peak[6] = {0}, step_a[6] = {0}, step_b[6] = {0};
    const int N = 60000;
    const double dt = 1.0 / 48.0;
    for (int i = 0; i < N; ++i) {
      double t = i * dt;
      cn::ShakeSample s = cn::handheld_offsets(t, sp, 7), s1 = cn::handheld_offsets(t + 1e-3, sp, 7), s2 = cn::handheld_offsets(t + 5e-4, sp, 7);
      double v[6] = {s.rot.x, s.rot.y, s.rot.z, s.pos.x, s.pos.y, s.pos.z};
      double v1[6] = {s1.rot.x, s1.rot.y, s1.rot.z, s1.pos.x, s1.pos.y, s1.pos.z};
      double v2[6] = {s2.rot.x, s2.rot.y, s2.rot.z, s2.pos.x, s2.pos.y, s2.pos.z};
      for (int k = 0; k < 6; ++k) {
        sum[k] += v[k]; sq[k] += v[k] * v[k];
        peak[k] = std::max(peak[k], std::fabs(v[k]));
        step_a[k] = std::max(step_a[k], std::fabs(v1[k] - v[k]));
        step_b[k] = std::max(step_b[k], std::fabs(v2[k] - v[k]));
      }
    }
    bool bounded = true, zero_mean = true, continuous = true, alive = true;
    double worst_mean = 0, worst_step = 0;
    for (int k = 0; k < 6; ++k) {
      if (bound[k] <= 0) { bounded = bounded && peak[k] == 0; continue; }
      bounded = bounded && peak[k] <= bound[k] * 1.0001;
      double mean = sum[k] / N / bound[k];
      worst_mean = std::max(worst_mean, std::fabs(mean));
      zero_mean = zero_mean && std::fabs(mean) < 0.02;
      // Continuous: a millisecond moves it by under 4% of its range, and half the time moves it about half as far.
      worst_step = std::max(worst_step, step_a[k] / bound[k]);
      continuous = continuous && step_a[k] < 0.04 * bound[k] && step_b[k] < 0.62 * step_a[k];
      alive = alive && std::sqrt(sq[k] / N) > 0.08 * bound[k];
    }
    check(bounded, "handheld %s: every offset stays within its stated limit over 20 minutes", names[h]);
    check(zero_mean, "handheld %s: zero on average (worst mean %.4f of the limit)", names[h], worst_mean);
    check(continuous, "handheld %s: continuous (largest change in 1 ms is %.4f of the limit, halves with the step)", names[h], worst_step);
    double rms = std::sqrt(sq[0] / N);
    check(alive && rms > prev_rms, "handheld %s: it does move, pan rms %.4f deg, more than the steadier hold", names[h], degrees((float)rms));
    prev_rms = rms;
  }
  cn::ShakeSample a = cn::handheld_offsets(12.345, cn::shake_spec(cn::Hold::Shoulder), 3), b = cn::handheld_offsets(12.345, cn::shake_spec(cn::Hold::Shoulder), 3),
                  c = cn::handheld_offsets(12.345, cn::shake_spec(cn::Hold::Shoulder), 4);
  check(a.rot == b.rot && a.pos == b.pos && !(a.rot == c.rot), "handheld: the same time and seed give the same offsets, another seed gives others");
  // An hour in, it is still smooth: time is split in double precision.
  cn::ShakeSpec sh = cn::shake_spec(cn::Hold::Shoulder);
  double worst = 0;
  for (int i = 0; i < 2000; ++i) {
    double t = 3600.0 + i * 0.01;
    worst = std::max(worst, (double)std::fabs(cn::handheld_offsets(t + 1e-4, sh, 1).rot.x - cn::handheld_offsets(t, sh, 1).rot.x));
  }
  check(worst < 0.004 * sh.max_rot().x, "handheld: still smooth an hour into the film (0.1 ms step %.5f of the limit)", worst / sh.max_rot().x);
  Camera hc = cn::handheld(c0, 5.0, cn::Hold::Shoulder, 9);
  float ang = safe_acos(dot(normalize(hc.target - hc.pos), normalize(c0.target - c0.pos)));
  check(distance(hc.pos, c0.pos) <= length(sh.max_pos()) && ang <= length(sh.max_rot()) && ang > 0, "handheld camera: moved %.1f mm and turned %.3f deg, within limits",
        distance(hc.pos, c0.pos) * 1000, degrees(ang));
  check(same_cam(cn::handheld(c0, 5.0, cn::Hold::Shoulder, 9, 0.0f), c0), "handheld: amount 0 leaves the camera alone");
}

static void test_focus_exposure() {
  // 50 mm at f/2.8 focused at 3 m, circle of confusion 0.030 mm (full frame). By hand, in millimetres:
  //   H    = 50^2 / (2.8 * 0.03) + 50          = 29761.905 + 50 = 29811.905
  //   near = 3000 * 29761.905 / (29811.905 + 3000 - 100) = 89285714 / 32711.905 = 2729.46
  //   far  = 3000 * 29761.905 / (29811.905 - 3000)       = 89285714 / 26811.905 = 3330.08
  near(cn::coc_mm(36), 0.030, 1e-6, "circle of confusion for full frame, mm");
  near(cn::hyperfocal_m(50, 2.8f, 0.030f), 29.8119, 2e-3, "hyperfocal distance, 50 mm f/2.8, m");
  cn::DofLimits d = cn::dof_limits(50, 2.8f, 3.0f, 0.030f);
  near(d.near_m, 2.72946, 5e-4, "near limit, 50 mm f/2.8 at 3 m, m");
  near(d.far_m, 3.33008, 5e-4, "far limit, 50 mm f/2.8 at 3 m, m");
  near(d.depth(), 0.60062, 1e-3, "depth of field, m");
  // By definition the blur at either limit is one circle of confusion.
  near(cn::blur_mm(50, 2.8f, 3.0f, d.near_m), 0.030, 1e-4, "blur at the near limit, mm");
  near(cn::blur_mm(50, 2.8f, 3.0f, d.far_m), 0.030, 1e-4, "blur at the far limit, mm");
  // 2500 * 3000 / (2.8 * 6000 * 2950) = 0.15133 mm for a point at 6 m.
  near(cn::blur_mm(50, 2.8f, 3.0f, 6.0f), 0.15133, 1e-4, "blur of a point at 6 m, mm");
  cn::DofLimits dh = cn::dof_limits(50, 2.8f, 29.8119f + 0.01f, 0.030f);
  check(std::isinf(dh.far_m) && std::fabs(dh.near_m - 29.8119f / 2) < 0.01f, "focused at the hyperfocal distance: sharp from %.3f m to infinity", dh.near_m);
  check(std::isinf(cn::dof_limits(50, 0.0f, 3.0f).far_m) && cn::dof_limits(50, 0.0f, 3.0f).near_m == 0, "a pinhole is sharp everywhere");
  Camera cam = cn::lens(50, 2.8f);
  cam.pos = Vec3(0, 0, 0); cam.target = Vec3(0, 0, -1); cam.focus = 3.0f;
  near(cn::dof_limits(cam).near_m, 2.72946, 5e-4, "near limit read from a Camera");
  // blur_frac against Camera::ray: two rays from opposite edges of the lens meet at 3 m and are one
  // aperture apart at 6 m; the frame there is as wide as the rays through its left and right edges.
  Ray ra = cam.ray(0.5f, 0.5f, ASPECT, Vec2(1, 0)), rb = cam.ray(0.5f, 0.5f, ASPECT, Vec2(-1, 0));
  Ray rl = cam.ray(0.0f, 0.5f, ASPECT), rr = cam.ray(1.0f, 0.5f, ASPECT);
  auto at_depth = [](const Ray& r, float z) { return r.o + r.d * ((-z - r.o.z) / r.d.z); };
  float spot = distance(at_depth(ra, 6), at_depth(rb, 6)), wide = distance(at_depth(rl, 6), at_depth(rr, 6));
  near(cn::blur_frac(cam, 6.0f), spot / wide, 1e-5, "blur as a share of frame width matches rays traced through Camera::ray");
  near(cn::fstop_for_blur(cam, 6.0f, cn::blur_frac(cam, 6.0f)), 2.8, 1e-3, "f-stop for that blur");
  float n_inf = cn::fstop_for_blur(cam, INF, 0.01f);
  Camera c2 = cam;
  c2.fstop = n_inf;
  near(cn::blur_frac(c2, 1e7f), 0.01, 1e-5, "f-stop for a background at infinity blurred to 1% of the width");
  float fs = 0, fn = cn::fstop_to_hold(50, 2.0f, 4.0f, 0.030f, &fs);
  cn::DofLimits dk = cn::dof_limits(50, fn, fs, 0.030f);
  check(std::fabs(fs - 2.6667f) < 1e-3f && std::fabs(dk.near_m - 2.0f) < 0.03f && std::fabs(dk.far_m - 4.0f) < 0.08f,
        "f/%.1f focused at %.2f m holds %.2f to %.2f m (asked 2 to 4)", fn, fs, dk.near_m, dk.far_m);
  Camera off = cn::lens(35);
  off.pos = Vec3(0, 0, 0); off.target = Vec3(0, 0, -1);
  near(cn::focus_on(off, Vec3(1, 0.5f, -4)).focus, 4.0, 1e-5, "focus on a point: its depth along the axis, not its distance");
  Scene sc;
  sc.add("ball", shape::sphere(0.5f, 8, 4), Material::diffuse(Vec3(0.5f)), Mat4::translate(Vec3(2, 0, -7)));
  near(cn::focus_on(off, sc, "ball").focus, 7.0, 1e-4, "focus on a named object");

  // Exposure. f/16 at 1/100 s: log2(256 * 100) = 14.644.
  near(cn::ev(16, 0.01f), 14.6439, 1e-3, "EV of f/16 at 1/100 s");
  near(cn::ev100(16, 0.01f, 100), 14.6439, 1e-3, "EV100 at ISO 100 (sunny 16)");
  near(cn::ev100(16, 0.01f, 400), 12.6439, 1e-3, "EV100 at ISO 400 is two stops lower");
  near(cn::ev100(2.8f, cn::shutter_seconds(24, 180), 800), std::log2(7.84 * 48) - 3, 1e-3, "EV100 of f/2.8, 180 degrees at 24 fps, ISO 800");
  near(cn::shutter_seconds(24, 180), 1.0 / 48.0, 1e-7, "shutter time at 24 fps and 180 degrees");
  near(cn::stops_between(2.8f, 4.0f), 1.029, 2e-3, "f/2.8 to f/4 in stops");
  Image img(64, 36, 3, 0.09f);
  near(cn::exposure_compensation(img), 1.0, 1e-3, "a frame at 0.09 wants +1 stop");
  img.fill(0.72f);
  near(cn::exposure_compensation(img), -2.0, 1e-3, "a frame at 0.72 wants -2 stops");
  for (int y = 0; y < 36; ++y)
    for (int x = 0; x < 64; ++x) img.set(x, y, Vec3(x < 32 ? 0.09f : 0.36f));
  near(cn::exposure_compensation(img), 0.0, 1e-3, "half 0.09 and half 0.36 averages to mid grey in stops");
  img.fill(0.18f);
  for (int x = 0; x < 20; ++x) img.set(x, 0, Vec3(80.0f));  // a lamp in shot: under 1% of the pixels
  near(cn::exposure_compensation(img), 0.0, 0.02, "a small lamp in shot does not move the reading");
  img.fill(0.0f);
  near(cn::exposure_compensation(img), 0.0, 0, "a black frame asks for nothing");
  near(cn::exposure_compensation(Image(8, 8, 3, 0.36f), 0.18f) + std::log2(cn::stops_to_gain(1.0f)), 0.0, 1e-4, "stops_to_gain(1) is a factor of two");
}

static void test_motion() {
  Camera l35 = cn::lens(35);
  double hfov = 2.0 * std::atan(18.0 / 35.0);  // 54.43 degrees
  near(degrees(cn::max_pan_speed(l35)), degrees((float)hfov) / 7.0, 1e-3, "seven-second rule on a 35 mm lens, deg/s");
  near(degrees(cn::max_pan_speed(l35)), 7.776, 2e-3, "that is 7.78 deg/s");
  near(cn::min_pan_seconds(radians(90.0f), l35), 90.0 / 7.776, 5e-3, "a 90 degree pan on a 35 mm lens needs 11.6 s");
  near(cn::max_pan_speed(l35, 48) / cn::max_pan_speed(l35, 24), 2.0, 1e-5, "48 fps allows twice the pan speed");
  near(cn::max_pan_speed(cn::lens(70)) / cn::max_pan_speed(l35), std::atan(18.0 / 70.0) / std::atan(18.0 / 35.0), 1e-5, "a longer lens must pan slower");
  near(cn::pan_cross_seconds(cn::max_pan_speed(l35), l35), 7.0, 1e-4, "at the limit a point crosses the frame in 7 s");
  check(cn::judge_pan(radians(5.0f), l35) == cn::PanFeel::Smooth && cn::judge_pan(radians(40.0f), l35) == cn::PanFeel::Judder &&
            cn::judge_pan(radians(400.0f), l35) == cn::PanFeel::Whip,
        "5 deg/s is smooth, 40 deg/s judders, 400 deg/s is a whip");
  // At the limit the centre of a 1920 px picture slides (0.13572 / 24) * (35 / 36) * 1920 = 10.56 px a frame.
  near(cn::pan_px_per_frame(cn::max_pan_speed(l35), l35, 1920), 10.556, 5e-3, "pixels per frame at the limit, 1920 wide");
  near(cn::motion_blur_px(1920.0f), 40.0, 1e-4, "blur of 1920 px/s at 180 degrees and 24 fps, px");
  near(cn::motion_blur_px(1920.0f, 90), 20.0, 1e-4, "at 90 degrees, px");
  near(cn::motion_blur_px(1920.0f, 180, 48), 20.0, 1e-4, "at 48 fps, px");
  near(cn::frames_per_beat(120), 12.0, 1e-6, "frames per beat at 120 bpm");
  near(cn::frames_per_beat(90), 16.0, 1e-6, "frames per beat at 90 bpm");
  near(cn::frames_per_beat(128, 30), 14.0625, 1e-5, "frames per beat at 128 bpm and 30 fps");
  check(cn::beat_frame(7, 100) == 101 && cn::beat_frame(8, 100) == 115 && cn::beat_frame(100, 100) == 1440,
        "beat frames at 100 bpm round each beat and never drift (7 -> 101, 8 -> 115, 100 -> 1440)");
  near(cn::snap_bpm(118), 120.0, 1e-4, "118 bpm snaps to 120, which is 12 whole frames");
}

static void test_light() {
  // Colour temperature.
  bool unit = true;
  for (float k : {1900.0f, 3200.0f, 5600.0f, 6500.0f, 10000.0f}) unit = unit && std::fabs(luminance(cn::kelvin(k)) - 1.0f) < 1e-5f;
  check(unit, "kelvin(): luminance is 1 at every temperature");
  Vec3 w = cn::kelvin(5600), tu = cn::kelvin(3200), sh = cn::kelvin(10000);
  check(length(w - Vec3(1)) < 1e-5f && tu.x > tu.y && tu.y > tu.z && sh.z > sh.y && sh.y > sh.x,
        "kelvin(): 5600 is white for a daylight camera, 3200 is orange (%.2f %.2f %.2f), 10000 is blue (%.2f %.2f %.2f)", tu.x, tu.y, tu.z, sh.x, sh.y, sh.z);
  near(length(cn::kelvin(3200, 3200) - Vec3(1)), 0, 1e-5, "kelvin(): tungsten is white for a tungsten-balanced camera");

  // Light arithmetic against brute force.
  Light q = Light::quad(Vec3(1, 3, 2), Vec3(0, 1, 0), 1.2f, 0.8f, Vec3(1), 5.0f);
  Vec3 p(0.3f, 0.9f, -0.2f), n = normalize(Vec3(0.2f, 1, 0.3f));
  double brute = quad_sum(q, p, n);
  near(luminance(cn::irradiance(q, p, n)), brute, 0.003 * brute, "irradiance of a quad light, off axis and tilted, against a 65536-patch sum");
  Vec3 lowp(0.9f, 2.9f, 1.0f), lown = normalize(Vec3(-1, 0.2f, -0.2f));
  brute = quad_sum(q, lowp, lown);
  near(luminance(cn::irradiance(q, lowp, lown)), brute, 0.01 * brute + 1e-4, "irradiance of a quad partly below the surface's horizon");
  near(luminance(cn::irradiance(q, Vec3(2, 5, 3), Vec3(0, -1, 0))), 0.0, 0, "a quad lights nothing behind it");
  Light pt = Light::point(Vec3(0, 2, 0), Vec3(1), 8.0f);
  near(luminance(cn::irradiance(pt, Vec3(0, 0, 0), Vec3(0, 1, 0))), 2.0, 1e-5, "point light: intensity / distance^2");
  Light sn = Light::sun(Vec3(0, -1, 0), Vec3(1), 3.0f);
  near(luminance(cn::irradiance(sn, Vec3(0), normalize(Vec3(0, 1, 1)))), 3.0 * std::cos(PI / 4), 1e-5, "sun: irradiance times cosine");
  Light dk;
  dk.kind = Light::Disk; dk.pos = Vec3(0, 2, 0); dk.dir = Vec3(0, -1, 0); dk.radius = 0.5f; dk.intensity = 4; dk.color = Vec3(1);
  near(luminance(cn::irradiance(dk, Vec3(0), Vec3(0, 1, 0))), 4.0 * PI * 0.25 / (4.0 + 0.25), 0.005, "disk light on its axis: pi L r^2 / (d^2 + r^2)");

  // Three-point rig.
  cn::Subject who = cn::Subject::person_at(Vec3(0, 0, 0));
  cn::Framing fr;
  Camera cam = cn::frame(who, fr, 50.0f, ASPECT);
  Vec3 aim = who.eyes(), r, u, f;
  cam.basis(r, u, f);
  for (float stops : {1.0f, 2.0f, 3.0f}) {
    Scene sc;
    cn::ThreePoint tp;
    tp.ratio_stops = stops; tp.back_stops = 1;
    cn::ThreePointIds ids = cn::three_point(sc, who, cam, tp);
    const Light& key = sc.lights[(size_t)ids.key];
    const Light& fill = sc.lights[(size_t)ids.fill];
    const Light& back = sc.lights[(size_t)ids.back];
    double ek = quad_sum(key, aim, normalize(key.pos - aim)), ef = quad_sum(fill, aim, normalize(fill.pos - aim));
    near(ek / ef, std::pow(2.0, stops), 0.01 * std::pow(2.0, stops), "three-point: key over fill irradiance at the subject");
    if (stops == 2.0f) {
      near(ek, PI, 0.01 * PI, "three-point: key irradiance is pi, so white facing the key renders 1.0");
      near(luminance(back.color) * back.intensity / length2(back.pos - aim), 2 * PI, 1e-3, "three-point: back light one stop over the key");
      check(dot(key.pos - aim, r) > 0 && dot(fill.pos - aim, r) < 0 && key.pos.y > aim.y && key.pos.y > fill.pos.y,
            "three-point: key on camera right and high, fill on camera left and lower");
      check(dot(back.pos - aim, cam.pos - aim) < 0 && back.pos.y > aim.y, "three-point: back light behind the subject and above");
      near(degrees(safe_acos(dot(normalize(Vec3(key.pos.x - aim.x, 0, key.pos.z - aim.z)), normalize(Vec3(cam.pos.x - aim.x, 0, cam.pos.z - aim.z))))),
           40.0, 0.01, "three-point: key 40 degrees round from the camera");
      near(luminance(cn::white_card(sc, aim, normalize(key.pos - aim))) - luminance(cn::sky_irradiance(sc.sky, normalize(key.pos - aim))) * INV_PI
               - luminance(cn::irradiance(fill, aim, normalize(key.pos - aim))) * INV_PI,
           1.0, 0.01, "three-point: a white card facing the key renders 1.0 from the key alone");
    }
  }
  {
    Scene sc;
    int ri = cn::rim_light(sc, who, cam, -1, 1.0f);
    const Light& rim = sc.lights[(size_t)ri];
    Vec3 at = who.at(0.85f);
    near(luminance(cn::irradiance(rim, at, normalize(rim.pos - at))), 2 * PI, 1e-3, "rim: one stop over key level at the subject");
    check(dot(rim.pos - at, cam.pos - at) < 0 && dot(rim.pos - at, r) < 0, "rim: behind the subject, on camera left as asked");
    int oi = cn::overhead_softbox(sc, who);
    const Light& oh = sc.lights[(size_t)oi];
    near(quad_sum(oh, who.top(), Vec3(0, 1, 0)), PI, 0.01 * PI, "overhead soft box: irradiance pi on top of the subject");
    check(oh.dir.y < -0.999f && oh.pos.y > who.top().y && length(oh.u) * 2 >= who.height, "overhead soft box: above, facing down, at least as wide as the subject is tall");
  }

  // Sun and sky.
  const cn::TimeOfDay tods[5] = {cn::TimeOfDay::Noon, cn::TimeOfDay::GoldenHour, cn::TimeOfDay::BlueHour, cn::TimeOfDay::Overcast, cn::TimeOfDay::Moonlight};
  for (cn::TimeOfDay tod : tods) {
    cn::SunSky p = cn::sun_sky_preset(tod);
    Scene sc;
    float el = p.sun_is_key ? p.elevation + radians(3.0f) : p.elevation, az = radians(-110.0f);
    cn::SunSkyIds ids = cn::sun_sky(sc, tod, el, az);
    const Light& sun = sc.lights[(size_t)ids.sun];
    if (p.sun_is_key) {
      check(std::fabs(cn::elevation_of(-sun.dir) - el) < 1e-4f && std::fabs(cn::azimuth_of(-sun.dir) - az) < 1e-4f &&
                length(sc.sky.sun_dir - (-sun.dir)) < 1e-5f && std::fabs(length(sun.dir) - 1.0f) < 1e-5f,
            "%s: sun direction matches elevation %.1f and azimuth %.1f deg", p.name, degrees(el), degrees(az));
      Vec3 nk = -sun.dir;
      double card = (luminance(sun.color) * sun.intensity + sky_sum(sc.sky, nk)) / PI;
      near(card, 1.0, 0.02, strf("%s: white card facing the sun renders 1.0 (sun %.2f + sky)", p.name, sun.intensity).c_str());
    } else {
      check(std::fabs(cn::azimuth_of(-sun.dir) - az) < 1e-4f && cn::elevation_of(-sun.dir) >= radians(19.9f) && length(sc.sky.sun_dir - cn::dir_from_angles(az, el)) < 1e-5f,
            "%s: the sky's lean comes from the sun's azimuth, above the horizon", p.name);
      double card = (luminance(sun.color) * sun.intensity * std::max(0.0f, -sun.dir.y) + sky_sum(sc.sky, Vec3(0, 1, 0))) / PI;
      near(card, 1.0, 0.02, strf("%s: white card facing up renders 1.0 (sky is the key)", p.name).c_str());
    }
    near(sc.fog.density, 3.912 / p.visibility_m, 1e-7, strf("%s: fog density from visibility", p.name).c_str());
  }
  {
    Scene sc;
    cn::SunSkyIds ids = cn::sun_sky(sc, cn::TimeOfDay::Noon, radians(45.0f), radians(0.0f), 0.5f, 0.0f);
    const Light& sun = sc.lights[(size_t)ids.sun];
    near(luminance(cn::white_card(sc, Vec3(0), -sun.dir)), 0.5, 0.01, "noon at level 0.5: white card facing the sun renders 0.5");
    check(sc.fog.density == 0, "world_scale 0 leaves the air clear");
    check(std::fabs(sun.dir.x) < 1e-6f && std::fabs(sun.dir.y + std::sin(radians(45.0f))) < 1e-6f && std::fabs(sun.dir.z + std::cos(radians(45.0f))) < 1e-6f,
          "sun at azimuth 0, elevation 45: light travels along (0, -0.707, -0.707)");
    Scene g, m;
    const Light& gs = g.lights[(size_t)cn::sun_sky(g, cn::TimeOfDay::GoldenHour).sun];
    const Light& ms = m.lights[(size_t)cn::sun_sky(m, cn::TimeOfDay::Moonlight).sun];
    check(gs.color.x > gs.color.y && gs.color.y > gs.color.z && ms.color.z > ms.color.x && length(sun.color - Vec3(1)) < 1e-4f,
          "noon sun is white, golden hour sun is warm, moonlight is blue");
    check(g.sky.horizon.x > g.sky.horizon.z && g.sky.zenith.z > g.sky.zenith.x && gs.dir.y > -0.2f, "golden hour: low sun, warm horizon under a blue zenith");
  }

  // Sweep and product shot.
  Mesh sw = cn::sweep_mesh(6, 4, 3, 5, 1.5f);
  Aabb bb = sw.bounds();
  check(std::fabs(bb.lo.y) < 1e-6f && std::fabs(bb.hi.y - 5) < 1e-5f && std::fabs(bb.lo.z + 3) < 1e-5f && std::fabs(bb.hi.z - 4) < 1e-6f &&
            std::fabs(bb.lo.x + 3) < 1e-6f && std::fabs(bb.hi.x - 3) < 1e-6f,
        "sweep: floor at y = 0 out to z = +4, wall at z = -3 up to y = 5, 6 m wide");
  bool unit_n = true, wound = true, smooth = true;
  for (Vec3 v : sw.n) unit_n = unit_n && std::fabs(length(v) - 1.0f) < 1e-5f && v.y >= -1e-6f && v.z >= -1e-6f;
  for (size_t i = 0; i + 2 < sw.idx.size(); i += 3) {
    Vec3 a = sw.p[sw.idx[i]], b = sw.p[sw.idx[i + 1]], c = sw.p[sw.idx[i + 2]];
    Vec3 fn = normalize(cross(b - a, c - a));
    for (int k = 0; k < 3; ++k) {
      float d = dot(fn, sw.n[sw.idx[i + (size_t)k]]);
      wound = wound && d > 0.0f;
      smooth = smooth && d > 0.99f;
    }
  }
  check(unit_n && wound && smooth && sw.tris() > 100 && sw.uv.size() == sw.p.size(),
        "sweep: %d triangles, unit normals facing up and forward, winding agrees, no crease over 8 degrees", sw.tris());
  // On the curve every vertex is 1.5 m from the curve's axis.
  bool round = true;
  for (Vec3 v : sw.p)
    if (v.z < -1.5f - 1e-4f && v.y < 1.5f - 1e-4f) round = round && std::fabs(std::sqrt(sqr(v.z + 1.5f) + sqr(v.y - 1.5f)) - 1.5f) < 1e-4f;
  check(round, "sweep: the join is a quarter circle of the radius asked for");
  {
    Scene sc;
    cn::Subject thing = cn::Subject::object_at(Vec3(1, 0, 2), 0.3f, 0.2f);
    cn::Framing pf;
    pf.size = cn::ShotSize::Full; pf.azimuth = radians(40.0f); pf.elevation = radians(15.0f);
    Camera pc = cn::frame(thing, pf, 85.0f, ASPECT);
    cn::ProductIds ids = cn::product_shot(sc, thing, pc);
    Aabb wb = cn::world_box(sc, ids.sweep);
    const Mesh& mesh = *sc.meshes[(size_t)sc.objects[(size_t)ids.sweep].mesh];
    // The top edge of the wall, in the world: it must be behind the subject as the camera sees it.
    Vec3 wall_top = xf_point(sc.objects[(size_t)ids.sweep].xf, mesh.p.back());
    Vec3 toc = normalize(Vec3(pc.pos.x - thing.base.x, 0, pc.pos.z - thing.base.z));
    check(ids.sweep >= 0 && sc.lights.size() == 2 && std::fabs(wb.lo.y - thing.base.y) < 1e-5f && dot(wall_top - thing.base, toc) < -0.5f,
          "product shot: sweep under the subject with its wall behind it from the camera, two lights");
    near(quad_sum(sc.lights[(size_t)ids.key], thing.top(), Vec3(0, 1, 0)), PI, 0.01 * PI, "product shot: overhead key gives irradiance pi on top");
    Vec3 fa = thing.centre();
    const Light& pfill = sc.lights[(size_t)ids.fill];
    near(quad_sum(pfill, fa, normalize(pfill.pos - fa)), PI / 4, 0.01 * PI / 4, "product shot: fill two stops under the key");
    // The backdrop fills the frame: rays through the four corners of the picture all meet the sweep's box.
    cn::ScreenBox swb = cn::screen_box(pc, wb, ASPECT);
    check(swb.lo.x < 0 && swb.hi.x > 1 && swb.lo.y < 0 && swb.hi.y > 1, "product shot: the sweep's outline covers the whole frame");
  }
  // Practicals.
  Light candle = cn::practical(cn::Practical::Candle, Vec3(0, 1, 0));
  near(luminance(cn::irradiance(candle, Vec3(0.30f, 1, 0), Vec3(-1, 0, 0))), PI, 1e-3, "candle: white reads 1.0 at its 0.30 m reach");
  check(candle.color.x > candle.color.y && candle.color.y > candle.color.z && candle.kind == Light::Point, "candle: warm point light");
  near(cn::practical(cn::Practical::Bulb, Vec3(0), 1.0f).intensity / cn::practical(cn::Practical::Bulb, Vec3(0)).intensity, 2.0, 1e-5, "practical: +1 stop doubles it");
  double fsum = 0, fmin = 9, fmax = 0;
  for (int i = 0; i < 20000; ++i) {
    double v = cn::flicker(i * 0.013, 5);
    fsum += v; fmin = std::min(fmin, v); fmax = std::max(fmax, v);
  }
  check(fmin >= 0.7 && fmax <= 1.3 && std::fabs(fsum / 20000 - 1.0) < 0.01 && fmax - fmin > 0.2, "flicker: stays in 0.7..1.3 (%.3f..%.3f), mean %.4f", fmin, fmax, fsum / 20000);
}

int main() {
  Timer timer;
  test_framing();
  test_two_subjects();
  test_moves();
  test_handheld();
  test_focus_exposure();
  test_motion();
  test_light();
  std::printf("%d checks, %d failed, %.2f s\n", g_count, g_fail, timer.seconds());
  return g_fail ? 1 : 0;
}
