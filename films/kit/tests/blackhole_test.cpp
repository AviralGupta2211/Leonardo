// Checks for blackhole.h. Prints one line per check and returns non-zero if any fails.
#include "kit/blackhole.h"

#include <cstdio>
#include <cstring>
#include <ctime>

static int failures = 0;

static void check(bool ok, const std::string& what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what.c_str());
  if (!ok) ++failures;
}

static bool same(const lk::Image& a, const lk::Image& b) {
  return a.d.size() == b.d.size() && std::memcmp(a.d.data(), b.d.data(), a.d.size() * sizeof(float)) == 0;
}

// Camera on a circle of radius dist (rs) around the hole, elev degrees above the disk plane, looking at it.
static lk::RenderJob job_at(float elev_deg, float dist, float focal, int w, int h, int spp) {
  lk::RenderJob job;
  float e = lk::radians(elev_deg);
  job.cam.pos = lk::Vec3(0, std::sin(e), std::cos(e)) * dist;
  job.cam.target = lk::Vec3(0, 0, 0);
  job.cam.focal_mm = focal;
  job.cam_end = job.cam;
  job.width = w;
  job.height = h;
  job.q.spp = spp;
  job.mode = lk::Mode::Final;
  return job;
}

int main() {
  using namespace lk;
  namespace bh = lk::bh;
  const double PI_D = bh::PI_D;
  set_threads(2);

  // 1. Weak bending: a distant ray turns by 2 rs / b.
  {
    double worst = 0;
    for (double b : {200.0, 500.0, 1000.0, 5000.0}) worst = std::max(worst, std::fabs(bh::deflection(b) / (2.0 / b) - 1.0));
    check(worst < 0.01, strf("deflection of a distant ray is 2 rs / b (worst error %.3f%% for b = 200..5000 rs)", worst * 100));
    // The next term of the series is known too: 2/b + (15 pi / 16) / b^2.
    double b = 50, series = 2 / b + 15 * PI_D / 16 / (b * b);
    check(std::fabs(bh::deflection(b) / series - 1.0) < 2e-3, "deflection at b = 50 rs matches the second-order series within 0.2%");
  }

  // 2. The critical impact parameter separates capture from escape.
  {
    bool ok = true;
    for (double eps : {1e-2, 1e-4, 1e-6}) {
      ok = ok && bh::trace_uv(1e-12, 1.0 / (bh::B_CRIT * (1 - eps))).captured;
      ok = ok && !bh::trace_uv(1e-12, 1.0 / (bh::B_CRIT * (1 + eps))).captured;
    }
    check(ok, "rays inside b = (3 sqrt(3) / 2) rs are captured and rays outside escape, down to 1 part in a million");
    bh::Trace graze = bh::trace_uv(1e-12, 1.0 / (bh::B_CRIT * 1.0001));
    check(std::fabs(1.0 / graze.u_max - 1.5) < 0.02, strf("a ray just outside turns at the photon sphere (closest approach %.4f rs)", 1.0 / graze.u_max));
  }

  // 3. Shadow size seen from radius r: sin(alpha) = (3 sqrt(3) / 2) sqrt(1 - rs/r) rs / r.
  {
    double worst = 0;
    for (double r : {2.0, 3.0, 6.0, 10.0, 30.0, 100.0}) {
      double lo = 0, hi = PI_D;  // captured below, escaping above
      for (int i = 0; i < 44; ++i) {
        double mid = 0.5 * (lo + hi);
        (bh::trace(r, mid, 2e-3).captured ? lo : hi) = mid;
      }
      double formula = std::asin(bh::B_CRIT * std::sqrt(1 - 1 / r) / r);
      worst = std::max(worst, std::fabs(0.5 * (lo + hi) - formula));
      worst = std::max(worst, std::fabs(bh::shadow_angle(r) - formula));
    }
    check(worst < 1e-6, strf("shadow radius from r = 2..100 rs matches the formula (worst error %.1e rad)", worst));
    check(std::fabs(bh::shadow_angle(1.5) - PI_D / 2) < 1e-9, "at the photon sphere the shadow covers exactly half the sky");
  }

  // 4. The table agrees with direct integration.
  {
    double worst_u = 0, worst_end = 0, worst_near = 0;
    int mismatched = 0, tested = 0;
    for (double r0 : {6.0, 30.0}) {
      bh::PathTable T = bh::build_table(r0, 5);
      double ac = T.alpha_c;
      std::vector<double> angles;
      for (int i = 1; i < 120; ++i) angles.push_back(PI_D * i / 120.0);
      for (double d : {3e-1, 1e-1, 3e-2, 1e-2, 1e-3, 1e-4, 1e-5}) { angles.push_back(ac + d * ac); angles.push_back(ac - d * ac); }
      for (double a : angles) {
        bool near = std::fabs(a - ac) < 2e-3 * ac;
        bh::Trace ref = bh::trace(r0, a, 5e-4);
        double pe;
        bool esc = bh::fast_end(T, a, pe);
        ++tested;
        if (esc == ref.captured) { ++mismatched; continue; }
        if (esc) (near ? worst_near : worst_end) = std::max(near ? worst_near : worst_end, std::fabs(pe - ref.phi));
        for (double phi : {0.3, 1.0, 2.0, 3.0, 4.5, 6.0, 9.0}) {
          if (phi >= ref.phi - 0.05) break;
          double u_ref = bh::trace(r0, a, 5e-4, phi).u_stop, u_fast = bh::fast_u(T, a, phi);
          double err = std::fabs(u_fast - u_ref) / std::max(u_ref, 0.02);
          (near ? worst_near : worst_u) = std::max(near ? worst_near : worst_u, err);
        }
      }
    }
    check(mismatched == 0, strf("table and direct integration agree on capture or escape for %d rays", tested));
    check(worst_u < 2e-4, strf("radius along the path agrees with direct integration (worst relative error %.1e)", worst_u));
    check(worst_end < 2e-4, strf("escape direction agrees with direct integration (worst error %.1e rad)", worst_end));
    check(worst_near < 2e-3, strf("still agrees within 0.2%% of the critical angle, where rays circle the hole (worst %.1e)", worst_near));
  }

  // 5. Einstein ring: a source exactly behind the hole appears as a ring.
  {
    double r0 = 400;
    bh::PathTable T = bh::build_table(r0, 5);
    auto ring = [&](bool fast) {
      double lo = T.alpha_c * 1.5, hi = 1.0;  // direction at infinity falls from above pi to below it
      for (int i = 0; i < 40; ++i) {
        double mid = 0.5 * (lo + hi), pe;
        if (fast) bh::fast_end(T, mid, pe);
        else pe = bh::trace(r0, mid, 1e-3).phi;
        (pe > PI_D ? lo : hi) = mid;
      }
      return 0.5 * (lo + hi);
    };
    double a_fast = ring(true), a_ref = ring(false), weak = std::sqrt(2.0 / r0);
    check(std::fabs(a_fast / a_ref - 1) < 1e-4, strf("Einstein ring angle from the table matches direct integration (%.5f vs %.5f rad)", a_fast, a_ref));
    // To first order the ring sits at sqrt(2 rs / r). The next term of the bending moves it out a little:
    // alpha^2 = 2 / r + (15 pi / 16) / (r^2 alpha).
    double second = weak;
    for (int i = 0; i < 20; ++i) second = std::sqrt(2.0 / r0 + 15 * PI_D / 16 / (r0 * r0 * second));
    check(std::fabs(a_ref / second - 1) < 2e-3, strf("and the weak-field prediction with its second-order term (%.5f rad; first order alone gives %.5f)", second, weak));
    {
      double far = 20000, lo = 1e-3, hi = 0.1;
      for (int i = 0; i < 40; ++i) {
        double mid = 0.5 * (lo + hi);
        (bh::trace(far, mid, 2e-3).phi > PI_D ? lo : hi) = mid;
      }
      check(std::fabs(lo / std::sqrt(2.0 / far) - 1) < 0.01, strf("from 20000 rs the ring is at sqrt(2 rs / r) within 1%% (%.6f vs %.6f rad)", lo, std::sqrt(2.0 / far)));
    }

    // In a picture: one small light directly behind the hole must come out as a full ring at that radius.
    bh::Config cfg;
    cfg.disk.on = false;
    cfg.stars.on = false;
    cfg.background = [](Vec3 d) { float c = dot(d, Vec3(0, 0, -1)); return Vec3(c > 0 ? std::exp(-(1 - c) / (2 * 0.02f * 0.02f) * 2) : 0.0f); };
    int N = 201;
    RenderJob job = job_at(0, (float)r0, 36.0f * 0.5f / std::tan(0.2f), N, N, 4);  // half width of the frame is 0.2 rad
    Frame f;
    f.alloc(N, N);
    bh::render(cfg, job, f);
    double expect = std::tan(a_ref) / std::tan(0.2) * N / 2;
    int c = N / 2;
    auto peak = [&](int dx, int dy) {
      int best = 0;
      float bv = -1;
      for (int k = 3; k < c; ++k) {
        float v = f.color.at(c + dx * k, c + dy * k);
        if (v > bv) { bv = v; best = k; }
      }
      return best;
    };
    int pr = peak(1, 0), pl = peak(-1, 0), pu = peak(0, -1), pd = peak(0, 1);
    bool ok = std::fabs(pr - expect) <= 1.5 && std::fabs(pl - expect) <= 1.5 && std::fabs(pu - expect) <= 1.5 && std::fabs(pd - expect) <= 1.5;
    check(ok, strf("a light behind the hole renders as a ring at the predicted radius (%.1f px; found %d %d %d %d)", expect, pr, pl, pu, pd));
    check(f.color.at(c, c) == 0 && f.id.at(c, c) == 0 && f.depth.at(c, c) == INF, "the shadow is black, id 0, depth infinite");
  }

  // 6. Frequency shift of disk matter.
  {
    double worst = 0;
    for (double r : {3.0, 6.0, 20.0, 1000.0}) {
      // Seen from the axis there is no line-of-sight motion: only gravity and time dilation remain.
      worst = std::max(worst, std::fabs(bh::redshift_factor(r, 1e12, 0) - std::sqrt(1 - 1.5 / r)));
      // Emitted straight ahead or straight back along the orbit: gravity times the Doppler factor of
      // special relativity, with the orbital speed a hovering observer measures.
      double v = std::sqrt(0.5 / r / (1 - 1 / r)), b = r / std::sqrt(1 - 1 / r), grav = std::sqrt(1 - 1 / r);
      worst = std::max(worst, std::fabs(bh::redshift_factor(r, 1e12, b) / (grav * std::sqrt((1 + v) / (1 - v))) - 1));
      worst = std::max(worst, std::fabs(bh::redshift_factor(r, 1e12, -b) / (grav * std::sqrt((1 - v) / (1 + v))) - 1));
    }
    check(worst < 1e-9, strf("redshift factor matches sqrt(1 - 3 rs / 2r) and gravity times Doppler (worst error %.1e)", worst));
    check(std::fabs(bh::redshift_factor(1e9, 4.0, 0) - 1 / std::sqrt(0.75)) < 1e-6, "a camera deep in the well sees distant light blue-shifted by 1 / sqrt(1 - rs / r)");
  }

  // 7. The picture has every image of the disk, and the right side is the bright one.
  {
    bh::Config cfg;
    cfg.stars.on = false;
    cfg.disk.relativity = 1;
    cfg.disk.streaks = 0;
    int W = 240, H = 136;
    RenderJob job = job_at(10, 30, 35, W, H, 4);
    Frame f;
    f.alloc(W, H);
    bh::render(cfg, job, f);
    int cx = W / 2;
    // Walk down the centre column: disk (far side lifted over the top), shadow, disk (near side),
    // and below that the image of the underside.
    int top_disk = -1, shadow_top = -1, shadow_bottom = -1;
    for (int y = 0; y < H; ++y) {
      bool disk = f.id.at(cx, y) == 1;
      bool dark = luminance(f.color.rgb(cx, y)) < 1e-4f;
      if (disk && top_disk < 0) top_disk = y;
      if (top_disk >= 0 && dark && shadow_top < 0) shadow_top = y;
      if (shadow_top >= 0 && dark && y < H * 3 / 4) shadow_bottom = y;
    }
    check(top_disk >= 0 && shadow_top > top_disk && shadow_top < H / 2, strf("the far side of the disk arches over the shadow (disk from row %d, shadow from row %d of %d)", top_disk, shadow_top, H));
    // The underside image: light that left the bottom of the disk, seen below the near side.
    double r_cam = 30, elev = lk::radians(10.0f);
    bh::PathTable T = bh::build_table(r_cam, 5);
    // Straight below the shadow on screen the ray crosses the disk plane at phi = elev, elev + pi, elev + 2 pi.
    // Scan outward from the shadow edge and note where each crossing lands inside the disk.
    double lo_a[3] = {9, 9, 9}, hi_a[3] = {0, 0, 0};
    for (int i = 0; i < 4000; ++i) {
      double a = T.alpha_c * (1 + 1e-5 * std::pow(1e5, i / 3999.0));
      for (int k = 0; k < 3; ++k) {
        double u = bh::fast_u(T, a, elev + k * PI_D);
        if (u > 1.0 / cfg.disk.r_out && u < 1.0 / cfg.disk.r_in) { lo_a[k] = std::min(lo_a[k], a); hi_a[k] = std::max(hi_a[k], a); }
      }
    }
    double deg = 180 / PI_D;
    check(hi_a[1] > lo_a[1] && lo_a[1] > hi_a[2] && hi_a[2] > lo_a[2] && lo_a[2] > T.alpha_c,
          strf("below the shadow lie the photon ring (%.3f deg thick) and outside it the underside image (%.2f deg)", (hi_a[2] - lo_a[2]) * deg, (hi_a[1] - lo_a[1]) * deg));
    double a_mid = 0.5 * (lo_a[1] + hi_a[1]);
    check(std::fabs(bh::fast_u(T, a_mid, elev + PI_D) / bh::trace(r_cam, a_mid, 5e-4, elev + PI_D).u_stop - 1) < 1e-3,
          "the underside image is where direct integration puts it");
    float below = 0;
    for (int y = shadow_bottom + 1; y < std::min(H, shadow_bottom + H / 6); ++y) below = std::max(below, luminance(f.color.rgb(cx, y)));
    check(shadow_bottom > H / 2 && below > 0.05f, strf("light from the underside and the near side shows below the shadow (row %d, peak %.2f)", shadow_bottom, below));
    double left = 0, right = 0;
    for (int y = 0; y < H; ++y)
      for (int x = 0; x < W / 2; ++x) { left += luminance(f.color.rgb(x, y)); right += luminance(f.color.rgb(W - 1 - x, y)); }
    check(left > 3 * right, strf("with physical relativity the approaching side is much brighter (%.1f times)", left / right));
    cfg.disk.relativity = 0;
    bh::render(cfg, job, f);
    left = right = 0;
    for (int y = 0; y < H; ++y)
      for (int x = 0; x < W / 2; ++x) { left += luminance(f.color.rgb(x, y)); right += luminance(f.color.rgb(W - 1 - x, y)); }
    check(std::fabs(left / right - 1) < 0.02, strf("with relativity 0 the two sides match (ratio %.3f)", left / right));
    bool finite = true;
    for (float v : f.color.d) finite = finite && std::isfinite(v) && v >= 0;
    check(finite, "every pixel is finite and not negative");
    int disk_px = 0;
    float dmin = INF, dmax = 0;
    for (int y = 0; y < H; ++y)
      for (int x = 0; x < W; ++x)
        if (f.id.at(x, y) == 1) { ++disk_px; dmin = std::min(dmin, f.depth.at(x, y)); dmax = std::max(dmax, f.depth.at(x, y)); }
    check(disk_px > W * H / 20 && dmin > 17.5f && dmin < 19.5f && dmax < 45, strf("disk pixels carry id 1 and a depth between the near edge and the far side (%.1f to %.1f rs)", dmin, dmax));
  }

  // 8. Stars do not flicker: a small camera move changes the picture only a little.
  {
    bh::Config cfg;
    cfg.disk.on = false;
    int W = 160, H = 90;
    RenderJob job = job_at(20, 40, 24, W, H, 4);
    Frame a, b;
    a.alloc(W, H);
    b.alloc(W, H);
    bh::render(cfg, job, a);
    job.cam.pos = job.cam.pos + Vec3(0.002f, 0, 0);  // a move worth a few hundredths of a pixel
    job.cam_end = job.cam;
    bh::render(cfg, job, b);
    double sum = 0, diff = 0, peak = 0;
    for (size_t i = 0; i < a.color.d.size(); ++i) {
      sum += a.color.d[i];
      diff += std::fabs(a.color.d[i] - b.color.d[i]);
      peak = std::max(peak, (double)a.color.d[i]);
    }
    check(sum > 0 && peak > 0.05 && diff / sum < 0.05, strf("stars are stable under a tiny camera move (picture changes by %.2f%%, brightest star %.2f)", 100 * diff / sum, peak));
  }

  // 9. The same bytes on one thread and on four, with the table rebuilt in between.
  {
    bh::Config cfg;
    int W = 160, H = 90;
    RenderJob job = job_at(12, 28, 30, W, H, 4);
    job.cam_end.pos = job.cam.pos + Vec3(0.3f, 0.05f, 0);  // with camera motion blur
    job.shutter_seconds = 1.0 / 48;
    job.time = 3.25;
    Frame a, b;
    a.alloc(W, H);
    b.alloc(W, H);
    set_threads(1);
    bh::render(cfg, job, a);
    bh::table_for(77.0, 5);  // pushes the cached table out
    set_threads(4);
    bh::render(cfg, job, b);
    set_threads(2);
    check(same(a.color, b.color) && same(a.half_a, b.half_a) && same(a.half_b, b.half_b) && same(a.depth, b.depth) && same(a.id, b.id) &&
              same(a.normal, b.normal) && same(a.albedo, b.albedo),
          "one thread and four threads give identical bytes in every buffer");
    double d = 0, s = 0;
    for (size_t i = 0; i < a.color.d.size(); ++i) { d += std::fabs(a.half_a.d[i] - a.half_b.d[i]); s += a.color.d[i]; }
    check(s > 0 && d / s < 0.5, strf("the two half buffers are filled and close to each other (differ by %.1f%%)", 100 * d / s));
  }

  // 10. Speed at full size. The target is under 3 seconds on 4 threads. The machine that runs this is
  // often shared, so the processor time used by this program, divided by the 4 threads, counts too.
  {
    bh::Config cfg;
    RenderJob job = job_at(10, 30, 35, 1920, 1080, 4);
    job.time = 1.0;
    Frame f;
    f.alloc(1920, 1080);
    set_threads(4);
    bh::table_for(55.0, 5);  // so that the table build is inside the measured time
    std::clock_t c0 = std::clock();
    bh::render(cfg, job, f);
    double cpu = (double)(std::clock() - c0) / CLOCKS_PER_SEC / 4.0;
    set_threads(2);
    check(std::min(f.seconds, cpu) < 3.0, strf("1920x1080 at 4 samples on 4 threads: %.2f s by the clock, %.2f s of processor time per thread (target under 3 s)", f.seconds, cpu));
  }

  std::printf("%s\n", failures ? "blackhole_test: FAILED" : "blackhole_test: all checks passed");
  return failures ? 1 : 0;
}
