// Tests for proc.h: numbers, not pictures. One line per check, non-zero exit if any fails.
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -I films films/kit/tests/proc_test.cpp -o films/build/tests/proc_test
#include <map>
#include <unordered_map>

#include "kit/proc.h"

using namespace lk;

static int g_fail = 0;
static void check(bool ok, const char* fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  std::vsnprintf(buf, sizeof buf, fmt, ap);
  va_end(ap);
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", buf);
  if (!ok) ++g_fail;
}

struct Stat { double lo = 1e30, hi = -1e30, sum = 0; long n = 0; void add(double v) { lo = std::min(lo, v); hi = std::max(hi, v); sum += v; ++n; } double mean() const { return sum / (double)n; } };

template <class F> static void range_check(const char* name, F f, double lo, double hi, bool zero_mean) {
  Stat s;
  Rng r(11);
  for (int i = 0; i < 150000; ++i) s.add(f(r));
  bool ok = s.lo >= lo && s.hi <= hi && std::isfinite(s.sum) && (!zero_mean || std::fabs(s.mean()) < 0.02) && s.hi - s.lo > 0.3 * (hi - lo);
  check(ok, "%s stays in [%g, %g]: saw [%.3f, %.3f], mean %+.4f", name, lo, hi, s.lo, s.hi, s.mean());
}
static Vec2 rp2(Rng& r) { return (r.v2() * 2.0f - Vec2(1, 1)) * 40.0f; }
static Vec3 rp3(Rng& r) { return (r.v3() * 2.0f - Vec3(1)) * 40.0f; }

// Largest difference between an analytic derivative and a central difference.
template <class F> static double deriv_error3(F f) {
  Rng r(5);
  double worst = 0;
  for (int i = 0; i < 4000; ++i) {
    Vec3 p = (r.v3() * 2.0f - Vec3(1)) * 6.0f;
    noise::N3 n = f(p);
    for (int a = 0; a < 3; ++a) {
      Vec3 hi = p, lo = p;
      hi[a] += 2e-3f; lo[a] -= 2e-3f;
      double fd = ((double)f(hi).v - (double)f(lo).v) / ((double)hi[a] - (double)lo[a]);
      worst = std::max(worst, std::fabs(fd - (double)n.d[a]));
    }
  }
  return worst;
}
template <class F> static double deriv_error2(F f) {
  Rng r(6);
  double worst = 0;
  for (int i = 0; i < 4000; ++i) {
    Vec2 p = (r.v2() * 2.0f - Vec2(1, 1)) * 6.0f;
    noise::N2 n = f(p);
    for (int a = 0; a < 2; ++a) {
      Vec2 hi = p, lo = p;
      hi[a] += 2e-3f; lo[a] -= 2e-3f;
      double fd = ((double)f(hi).v - (double)f(lo).v) / ((double)hi[a] - (double)lo[a]);
      worst = std::max(worst, std::fabs(fd - (double)n.d[a]));
    }
  }
  return worst;
}

// Largest gradient length of a distance function over random points, by central differences.
template <class F> static double max_gradient(F f, float extent = 3.0f) {
  Rng r(9);
  double worst = 0;
  const float h = 2e-3f;
  for (int i = 0; i < 20000; ++i) {
    Vec3 p = (r.v3() * 2.0f - Vec3(1)) * extent;
    double gx = ((double)f(p + Vec3(h, 0, 0)) - (double)f(p - Vec3(h, 0, 0))) / (2.0 * h);
    double gy = ((double)f(p + Vec3(0, h, 0)) - (double)f(p - Vec3(0, h, 0))) / (2.0 * h);
    double gz = ((double)f(p + Vec3(0, 0, h)) - (double)f(p - Vec3(0, 0, h))) / (2.0 * h);
    worst = std::max(worst, std::sqrt(gx * gx + gy * gy + gz * gz));
  }
  return worst;
}
struct Known { Vec3 p; float d; };
template <class F> static void sdf_check(const char* name, F f, std::initializer_list<Known> known, bool exact = true) {
  double worst = 0;
  for (const Known& k : known) worst = std::max(worst, (double)std::fabs(f(k.p) - k.d));
  double g = max_gradient(f);
  check(worst < 2e-4 && g < 1.01, "sdf %s: %s at %d known points (worst error %.1e), gradient at most %.4f", name,
        exact ? "exact" : "bounded", (int)known.size(), worst, g);
}

struct Topo { bool closed = true; long v = 0, e = 0, f = 0; double area = 0, volume = 0; long inward = 0; };
static Topo topology(const Mesh& m, Vec3 centre) {
  Topo t;
  std::unordered_map<uint64_t, int> edges;
  std::vector<char> used(m.p.size(), 0);
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    uint32_t v[3] = {m.idx[i], m.idx[i + 1], m.idx[i + 2]};
    Vec3 a = m.p[v[0]], b = m.p[v[1]], c = m.p[v[2]];
    Vec3 n = cross(b - a, c - a);
    t.area += 0.5 * (double)length(n);
    t.volume += (double)dot(a, cross(b, c)) / 6.0;
    if (dot(n, (a + b + c) / 3.0f - centre) < 0) ++t.inward;
    for (int k = 0; k < 3; ++k) {
      used[v[k]] = 1;
      edges[((uint64_t)v[k] << 32) | v[(k + 1) % 3]]++;
    }
    ++t.f;
  }
  // Closed and consistently wound: every directed edge occurs once and so does its reverse.
  for (const auto& kv : edges) {
    uint64_t rev = (kv.first << 32) | (kv.first >> 32);
    auto it = edges.find(rev);
    if (kv.second != 1 || it == edges.end() || it->second != 1) t.closed = false;
  }
  t.e = (long)edges.size() / 2;
  for (char u : used) t.v += u;
  return t;
}

// Spread of a material's output over a fixed set of points at one footprint.
static double contrast(const Material& m, float footprint) {
  Stat lum, rough, metal, tilt;
  double l2 = 0, r2 = 0, m2 = 0, t2 = 0;
  for (int i = 0; i < 1500; ++i) {
    Rng r = rng_for(77, (uint32_t)i);
    ShadeCtx c;
    c.po = c.p = (r.v3() * 2.0f - Vec3(1)) * 3.0f;
    c.ng = sample_sphere(r.v2());
    c.wo = c.ng;
    c.footprint = footprint;
    Surface s = proc::tex::eval(m, c, c.ng);
    double a = luminance(s.base_color), b = s.roughness, d = s.metallic, e = dot(s.normal, c.ng);
    lum.add(a); rough.add(b); metal.add(d); tilt.add(e);
    l2 += a * a; r2 += b * b; m2 += d * d; t2 += e * e;
  }
  auto sd = [](const Stat& s, double sq) { return std::sqrt(std::max(0.0, sq / (double)s.n - s.mean() * s.mean())); };
  return sd(lum, l2) + sd(rough, r2) + sd(metal, m2) + sd(tilt, t2);
}
static void material_check(const Material& m) {
  bool valid = true;
  Rng r(123);
  for (int i = 0; i < 3000 && valid; ++i) {
    ShadeCtx c;
    c.po = c.p = (r.v3() * 2.0f - Vec3(1)) * (i % 3 == 0 ? 500.0f : 3.0f);
    c.ng = sample_sphere(r.v2());
    c.wo = sample_sphere(r.v2());
    c.uv = r.v2();
    c.footprint = std::pow(10.0f, r.range(-5.5f, 2.0f));
    if (i % 50 == 0) c.footprint = 0;
    Surface s = proc::tex::eval(m, c, c.ng);
    auto unit = [](float v) { return std::isfinite(v) && v >= 0.0f && v <= 1.0f; };
    valid = is_finite(s.base_color) && min_comp(s.base_color) >= 0 && max_comp(s.base_color) <= 1.0f && unit(s.roughness) &&
            unit(s.metallic) && unit(s.specular) && unit(s.clearcoat) && unit(s.clearcoat_roughness) && unit(s.sheen) &&
            unit(s.opacity) && is_finite(s.normal) && std::fabs(length(s.normal) - 1.0f) < 1e-3f && dot(s.normal, c.ng) > 0;
  }
  double near = contrast(m, 1e-4f), mid = contrast(m, 0.02f), far = contrast(m, 30.0f);
  check(valid && near > 1e-3 && mid < near && far < 0.02 * near,
        "material %-13s valid ranges %s; contrast %.4f at 0.1 mm, %.4f at 2 cm, %.5f at 30 m", m.name.c_str(),
        valid ? "yes" : "NO", near, mid, far);
}

template <class F> static double ns_per_call(F f, int n) {
  Timer t;
  float acc = 0;
  for (int i = 0; i < n; ++i) acc += f(i);
  double s = t.seconds();
  if (acc == 12345.678f) std::printf(" ");
  return s * 1e9 / (double)n;
}

int main() {
  set_threads(2);
  Timer total;

  // ---- noise ----
  range_check("perlin 2D", [](Rng& r) { return noise::perlin(rp2(r), 3); }, -1, 1, true);
  range_check("perlin 3D", [](Rng& r) { return noise::perlin(rp3(r), 3); }, -1, 1, true);
  range_check("value 2D", [](Rng& r) { return noise::value(rp2(r), 3); }, -1, 1, true);
  range_check("value 3D", [](Rng& r) { return noise::value(rp3(r), 3); }, -1, 1, true);
  range_check("fbm 2D", [](Rng& r) { return noise::fbm(rp2(r), 5, 3); }, -1, 1, true);
  range_check("fbm 3D", [](Rng& r) { return noise::fbm(rp3(r), 5, 3); }, -1, 1, true);
  range_check("ridged 3D", [](Rng& r) { return noise::ridged(rp3(r), 5, 3); }, 0, 1, false);
  range_check("billow 3D", [](Rng& r) { return noise::billow(rp3(r), 5, 3); }, 0, 1, false);
  range_check("worley_fbm", [](Rng& r) { return noise::worley_fbm(rp3(r), 3, 3); }, 0, 1, false);
  range_check("perlin_worley", [](Rng& r) { return noise::perlin_worley(rp3(r), 3); }, 0, 1, false);
  {
    double e2 = deriv_error2([](Vec2 p) { return noise::perlin_d(p, 4); });
    double e3 = deriv_error3([](Vec3 p) { return noise::perlin_d(p, 4); });
    double f2 = deriv_error2([](Vec2 p) { return noise::fbm_d(p, 4, 4); });
    double f3 = deriv_error3([](Vec3 p) { return noise::fbm_d(p, 4, 4); });
    check(e2 < 1e-2 && e3 < 1e-2, "perlin analytic derivative matches finite difference: worst %.1e (2D), %.1e (3D)", e2, e3);
    check(f2 < 3e-2 && f3 < 3e-2, "fbm analytic derivative matches finite difference: worst %.1e (2D), %.1e (3D)", f2, f3);
    Rng r(2);
    bool same = true, value_agrees = true;
    int differs = 0;
    for (int i = 0; i < 2000; ++i) {
      Vec3 p = rp3(r);
      Vec2 q(p.x, p.y);
      same = same && noise::perlin(p, 9) == noise::perlin(p, 9) && noise::fbm(q, 5, 9) == noise::fbm(q, 5, 9) &&
             noise::worley(p, 9).f1 == noise::worley(p, 9).f1 && noise::curl(p, 9) == noise::curl(p, 9);
      value_agrees = value_agrees && std::fabs(noise::perlin(p, 9) - noise::perlin_d(p, 9).v) < 1e-5f;
      if (std::fabs(noise::perlin(p, 9) - noise::perlin(p, 10)) > 1e-3f) ++differs;
    }
    check(same && value_agrees, "the same seed gives the same values, and perlin agrees with perlin_d");
    check(differs > 1900, "a different seed gives different values (%d of 2000 points)", differs);
    bool zero = true;
    for (int i = -3; i <= 3; ++i) zero = zero && noise::perlin(Vec3((float)i, 2, -1), 1) == 0 && noise::perlin(Vec2((float)i, 5), 1) == 0;
    check(zero, "gradient noise is zero at integer points");
  }
  {
    Rng r(3);
    bool ordered = true, in_range = true;
    Stat f1;
    int ids = 0;
    for (int i = 0; i < 100000; ++i) {
      Vec3 p = rp3(r);
      noise::Cell a = noise::worley(p, 1), b = noise::worley(Vec2(p.x, p.y), 1);
      ordered = ordered && a.f1 <= a.f2 && b.f1 <= b.f2;
      in_range = in_range && a.f1 >= 0 && a.f1 <= 1.5f && b.f1 >= 0 && b.f1 <= 1.5f;
      in_range = in_range && std::fabs(distance(a.point, p) - a.f1) < 1e-3f;
      f1.add(a.f1);
      if (noise::worley(p + (a.point - p) * 0.5f, 1).id == a.id) ++ids;
    }
    check(ordered && in_range, "worley: f1 <= f2, f1 in [0, 1.5], f1 is the distance to the reported point (mean f1 %.3f)", f1.mean());
    check(ids == 100000, "worley: the cell id is the same anywhere closer to the same feature point");
  }
  {
    Rng r(4);
    double worst = 0, mag = 0;
    const float h = 2e-3f;
    for (int i = 0; i < 4000; ++i) {
      Vec3 p = (r.v3() * 2.0f - Vec3(1)) * 6.0f;
      double div = ((double)noise::curl(p + Vec3(h, 0, 0), 2).x - (double)noise::curl(p - Vec3(h, 0, 0), 2).x +
                    (double)noise::curl(p + Vec3(0, h, 0), 2).y - (double)noise::curl(p - Vec3(0, h, 0), 2).y +
                    (double)noise::curl(p + Vec3(0, 0, h), 2).z - (double)noise::curl(p - Vec3(0, 0, h), 2).z) / (2.0 * h);
      worst = std::max(worst, std::fabs(div));
      mag += length(noise::curl(p, 2));
    }
    check(worst < 0.05 && mag / 4000 > 0.3, "curl noise has no divergence: worst %.1e against a mean speed of %.2f", worst, mag / 4000);
  }

  // ---- distance functions ----
  const float s2 = std::sqrt(2.0f), s3 = std::sqrt(3.0f), s5 = std::sqrt(5.0f);
  sdf_check("sphere", [](Vec3 p) { return sdf::sphere(p, 1); }, {{{3, 0, 0}, 2}, {{0, 0.25f, 0}, -0.75f}, {{1, 2, 2}, 2}});
  sdf_check("box", [](Vec3 p) { return sdf::box(p, Vec3(1, 2, 3)); },
            {{{2, 0, 0}, 1}, {{2, 3, 0}, s2}, {{2, 3, 4}, s3}, {{0, 0, 0}, -1}, {{0, 1.5f, 0}, -0.5f}});
  sdf_check("round_box", [](Vec3 p) { return sdf::round_box(p, Vec3(1), 0.25f); },
            {{{2, 0, 0}, 1}, {{2, 2, 2}, 1.25f * s3 - 0.25f}, {{0, 0, 0}, -1}});
  sdf_check("torus", [](Vec3 p) { return sdf::torus(p, 2, 0.5f); }, {{{2, 0, 0}, -0.5f}, {{4, 0, 0}, 1.5f}, {{0, 0, 0}, 1.5f}, {{0, 3, 2}, 2.5f}});
  sdf_check("capsule", [](Vec3 p) { return sdf::capsule(p, Vec3(0, -1, 0), Vec3(0, 1, 0), 0.5f); },
            {{{2, 0, 0}, 1.5f}, {{0, 3, 0}, 1.5f}, {{0, 0, 0}, -0.5f}, {{3, 5, 0}, 4.5f}});
  sdf_check("cylinder", [](Vec3 p) { return sdf::cylinder(p, 1, 2); }, {{{3, 0, 0}, 2}, {{0, 5, 0}, 3}, {{2, 3, 0}, s2}, {{0, 0, 0}, -1}});
  sdf_check("cone", [](Vec3 p) { return sdf::cone(p, 1, 0, 1); }, {{{0, 3, 0}, 2}, {{0, -2, 0}, 1}, {{3, -1, 0}, 2}, {{0, 0, 0}, -1 / s5}});
  sdf_check("frustum", [](Vec3 p) { return sdf::cone(p, 2, 1, 1); }, {{{0, 2, 0}, 1}, {{0, 0, 0}, -1}, {{4, -1, 0}, 2}, {{0, 0, 3}, 3.0f / s5}});
  sdf_check("plane", [](Vec3 p) { return sdf::plane(p, Vec3(0, 1, 0), 1); }, {{{5, 3, 2}, 2}, {{0, -1, 0}, -2}});
  sdf_check("ellipsoid", [](Vec3 p) { return sdf::ellipsoid(p, Vec3(3, 1, 2)); }, {{{3, 0, 0}, 0}, {{0, 0, -2}, 0}, {{0, 2, 0}, 1}, {{0, 0, 0}, -1}}, false);
  sdf_check("prism (6)", [](Vec3 p) { return sdf::prism(p, 6, 1, 1); },
            {{{0, 3, 0}, 2}, {{0, 0, 3}, 2}, {{1.5f, 0, 1.5f * s3}, 3 - 0.5f * s3}, {{0, 0, 0}, -0.5f * s3}});
  sdf_check("prism (3)", [](Vec3 p) { return sdf::prism(p, 3, 1, 4); }, {{{0, 0, 3}, 2}, {{0, 0, -3}, 2.5f}, {{0, 0, 0}, -0.5f}});
  {
    // The ellipsoid is a bound: it must never report more than the true distance.
    float far = sdf::ellipsoid(Vec3(6, 0, 0), Vec3(3, 1, 2));
    check(far > 0 && far <= 3.0f, "ellipsoid never overestimates: %.3f reported where the distance is 3", far);
    auto blend = [](Vec3 p) {
      float a = sdf::sphere(sdf::translate(p, Vec3(0.6f, 0, 0)), 1), b = sdf::box(sdf::rotate(p, Vec3(0, 1, 0), 0.5f), Vec3(0.8f));
      float c = sdf::torus(sdf::mirror(p, Vec3(1, 0, 0)), 1.5f, 0.3f);
      return sdf::op_shell(sdf::op_smooth_subtract(sdf::op_smooth_union(a, b, 0.3f), c, 0.2f), 0.1f);
    };
    double g = max_gradient(blend);
    sdf::Rep rep = sdf::repeat(Vec3(5.2f, -0.3f, 7.9f), Vec3(2, 0, 4));
    bool rep_ok = rep.ix == 3 && rep.iy == 0 && rep.iz == 2 && std::fabs(rep.p.x + 0.8f) < 1e-5f && rep.p.y == -0.3f && std::fabs(rep.p.z + 0.1f) < 1e-5f;
    bool ops = sdf::op_union(1, 2) == 1 && sdf::op_intersect(1, 2) == 2 && sdf::op_subtract(1, 2) == 1 && sdf::op_subtract(-1, -2) == 2 &&
               sdf::op_smooth_union(1, 5, 0.5f) == 1 && sdf::op_smooth_union(1, 1, 0.4f) == 0.9f && sdf::op_round(1, 0.25f) == 0.75f;
    Vec3 tw = sdf::twist(Vec3(1, 2, 0), PI / 4);  // a quarter turn at y = 2
    Vec3 mv = sdf::place(Vec3(1, 2, 3), sdf::Rigid{Vec3(1, 0, 0), Quat::axis_angle(Vec3(0, 1, 0), PI / 2)});
    bool xf = std::fabs(tw.x) < 1e-5f && std::fabs(tw.z - 1) < 1e-5f && distance(mv, Vec3(-3, 2, 0)) < 1e-5f &&
              distance(sdf::mirror(Vec3(-2, 1, 1), Vec3(1, 0, 0)), Vec3(2, 1, 1)) < 1e-6f;
    check(g < 1.01 && rep_ok && ops && xf, "operators: blended, shelled, mirrored shape keeps gradient <= 1 (%.4f); repeat ids, twist and rigid placement exact", g);
  }
  {
    sdf::Fn ball = [](Vec3 p) { return sdf::sphere(p - Vec3(0.5f, 0, 0), 1); };
    Aabb search;
    search.lo = Vec3(-4); search.hi = Vec3(4);
    Implicit im = sdf::implicit("ball", ball, search, 2, 0.5f);
    bool holds = im.bounds.lo.x <= -0.5f && im.bounds.hi.x >= 1.5f && im.bounds.lo.y <= -1 && im.bounds.hi.y >= 1 && im.bounds.lo.z <= -1 && im.bounds.hi.z >= 1;
    bool tight = im.bounds.size().x < 3.5f && im.bounds.size().y < 3.5f;
    check(holds && tight && im.material == 2 && std::fabs(im.sdf(Vec3(3.5f, 0, 0)) - 1.0f) < 1e-6f,
          "implicit(): bounds hold the shape and are tight (%.2f wide for a 2 m ball), safety 0.5 halves the distance", im.bounds.size().x);
  }

  // ---- marching cubes ----
  {
    Aabb box;
    box.lo = Vec3(-1.3f); box.hi = Vec3(1.3f);
    Mesh m = sdf::mesh([](Vec3 p) { return sdf::sphere(p, 1); }, box, 48);
    Topo t = topology(m, Vec3(0));
    double area_err = t.area / (4.0 * PI) - 1.0, vol_err = t.volume / (4.0 * PI / 3.0) - 1.0;
    double worst_n = 0;
    for (size_t i = 0; i < m.p.size(); ++i) worst_n = std::max(worst_n, 1.0 - (double)dot(m.n[i], normalize(m.p[i])));
    check(std::fabs(area_err) < 0.02 && std::fabs(vol_err) < 0.02, "marching cubes sphere: %d triangles, area %+.2f%%, volume %+.2f%%", m.tris(), 100 * area_err, 100 * vol_err);
    check(t.closed && t.v - t.e + t.f == 2, "marching cubes sphere: every edge is shared by exactly two triangles (V - E + F = %ld)", t.v - t.e + t.f);
    check(t.inward == 0 && t.volume > 0 && worst_n < 1e-3, "marching cubes sphere: all triangles face outward, gradient normals within %.1e of true", worst_n);
    box.lo = Vec3(-2.7f, -0.8f, -2.7f); box.hi = Vec3(2.7f, 0.8f, 2.7f);
    Topo tt = topology(sdf::mesh([](Vec3 p) { return sdf::torus(p, 2, 0.5f); }, box, 64), Vec3(0));
    double tv = tt.volume / (2.0 * PI * PI * 2.0 * 0.25) - 1.0;
    check(tt.closed && tt.v - tt.e + tt.f == 0 && std::fabs(tv) < 0.02, "marching cubes torus: closed, one hole (V - E + F = %ld), volume %+.2f%%", tt.v - tt.e + tt.f, 100 * tv);
    Mesh rock = proc::rock(5, 0.5f, 28);
    Topo tr = topology(rock, Vec3(0));
    Aabb rb = rock.bounds();
    check(tr.closed && tr.volume > 0.05 && tr.volume < 0.8 && max_comp(rb.size()) < 1.7f && rock.tris() > 500,
          "rock: closed mesh of %d triangles, volume %.3f m^3, %.2f m across", rock.tris(), tr.volume, max_comp(rb.size()));
    Mesh again = proc::rock(5, 0.5f, 28);
    check(again.p.size() == rock.p.size() && std::memcmp(again.p.data(), rock.p.data(), rock.p.size() * sizeof(Vec3)) == 0 && again.idx == rock.idx,
          "rock: the same seed gives the same mesh, byte for byte");
  }

  // ---- terrain ----
  {
    proc::TerrainSpec spec;
    spec.seed = 3;
    proc::Heightmap hm = proc::Heightmap::from(spec, 128, 256);
    float lo0 = hm.min_height(), hi0 = hm.max_height();
    check(lo0 >= 0 && hi0 <= spec.amplitude && hi0 - lo0 > 0.4f * spec.amplitude, "terrain from noise spans %.1f to %.1f m of a %.0f m range", lo0, hi0, spec.amplitude);
    bool q = std::fabs(hm.height(hm.x_of(40), hm.z_of(71)) - hm.at(40, 71)) < 1e-3f && std::fabs(length(hm.normal(3.3f, -20.1f)) - 1) < 1e-5f;
    proc::Heightmap ramp(33, 33, 64, 64);
    ramp.fill([](float x, float) { return 0.5f * x; });
    q = q && std::fabs(ramp.slope(3, 7) - std::atan(0.5f)) < 1e-4f && std::fabs(ramp.height(4.2f, 1) - 2.1f) < 1e-4f &&
        distance(ramp.normal(0, 0), normalize(Vec3(-0.5f, 1, 0))) < 1e-4f;
    check(q, "height, slope and normal queries are exact on a ramp and at grid points");
    proc::Heightmap before = hm;
    double v0 = hm.volume(), relief = v0 - (double)lo0 * 256.0 * 256.0;
    hm.thermal_erode(20, 0.5f);
    double v1 = hm.volume();
    hm.hydraulic_erode(30000, 7);
    double v2 = hm.volume(), moved = 0;
    bool finite = true;
    for (size_t i = 0; i < hm.h.size(); ++i) { finite = finite && std::isfinite(hm.h[i]); moved += std::fabs(hm.h[i] - before.h[i]); }
    moved /= (double)hm.h.size();
    check(finite && hm.min_height() > lo0 - 5 && hm.max_height() < hi0 + 5, "erosion keeps heights finite and in range (%.1f to %.1f m)", hm.min_height(), hm.max_height());
    check(std::fabs(v1 - v0) < 1e-4 * relief, "thermal erosion conserves material: %+.5f%% of the relief", 100 * (v1 - v0) / relief);
    check(std::fabs(v2 - v1) < 0.02 * relief && moved > 0.02, "droplet erosion roughly conserves material: %+.3f%% of the relief, moving %.2f m per sample on average", 100 * (v2 - v1) / relief, moved);
    proc::Heightmap twin = before;
    twin.thermal_erode(20, 0.5f);
    twin.hydraulic_erode(30000, 7);
    check(twin.h == hm.h, "erosion is repeatable: the same seed gives the same map");
    Mesh tm = hm.mesh(2);
    bool up = true;
    for (size_t i = 0; i + 2 < tm.idx.size(); i += 3)
      up = up && cross(tm.p[tm.idx[i + 1]] - tm.p[tm.idx[i]], tm.p[tm.idx[i + 2]] - tm.p[tm.idx[i]]).y > 0;
    check(up && tm.p.size() == 65u * 65u && tm.n.size() == tm.p.size() && tm.uv.size() == tm.p.size(), "terrain mesh: %d triangles, all facing up, with normals and uv", tm.tris());

    // ---- scattering ----
    std::vector<Vec2> pts = proc::poisson_disk(Vec2(-10, -5), Vec2(10, 5), 0.4f, 3);
    double nearest = 1e9;
    bool inside = true;
    for (size_t i = 0; i < pts.size(); ++i) {
      inside = inside && pts[i].x >= -10 && pts[i].x < 10 && pts[i].y >= -5 && pts[i].y < 5;
      for (size_t j = i + 1; j < pts.size(); ++j) nearest = std::min(nearest, (double)length(pts[i] - pts[j]));
    }
    double fill = (double)pts.size() * 0.4 * 0.4 / 200.0;
    std::vector<Vec2> pts2 = proc::poisson_disk(Vec2(-10, -5), Vec2(10, 5), 0.4f, 3);
    bool same = pts2.size() == pts.size() && std::memcmp(pts.data(), pts2.data(), pts.size() * sizeof(Vec2)) == 0;
    check(inside && nearest >= 0.4 && fill > 0.55 && same, "poisson disk: %d points, closest pair %.4f (asked 0.4), %.2f points per r^2, repeatable", (int)pts.size(), nearest, fill);
    proc::ScatterMask mask;
    mask.max_slope = 0.35f; mask.min_height = 8; mask.margin = 10;
    std::vector<Vec3> spots = proc::scatter(hm, 6.0f, 5, mask);
    bool obey = !spots.empty();
    for (const Vec3& s : spots)
      obey = obey && s.y >= 8 && hm.slope(s.x, s.z) <= 0.35f && std::fabs(s.y - hm.height(s.x, s.z)) < 1e-4f && std::fabs(s.x) <= 118 && std::fabs(s.z) <= 118;
    Scene sc;
    int rock_mesh = sc.add_mesh(proc::rock(1, 0.5f, 12)), mat = sc.add_material(Material::diffuse(Vec3(0.4f)));
    int first = proc::add_instances(sc, "rock", {rock_mesh}, mat, spots, 9);
    bool inst = first == 0 && sc.objects.size() == spots.size() && sc.find("rock-0") == 0;
    for (size_t i = 0; i < sc.objects.size(); ++i) {
      float scale = length(xf_dir(sc.objects[i].xf, Vec3(0, 1, 0)));
      inst = inst && distance(sc.objects[i].xf.translation(), spots[i]) < 1e-4f && scale >= 0.8f && scale <= 1.2501f;
    }
    check(obey && inst, "scatter on terrain: %d points obey the slope and height masks; one instance each with scale in range", (int)spots.size());
  }

  // ---- shapes, clouds, stars ----
  {
    proc::Tree tr = proc::tree(4, 6.0f);
    Aabb wb = tr.wood.bounds(), lb = tr.leaves.bounds();
    Mesh b = proc::building(20, 15, 60, 2, 2), city = proc::city_block();
    Aabb bb = b.bounds(), cb = city.bounds();
    check(tr.wood.tris() > 300 && tr.leaves.tris() > 500 && lb.hi.y > 4.5f && lb.hi.y < 9 && wb.lo.y < 0.01f && std::fabs(bb.lo.y) < 1e-4f &&
              bb.hi.y >= 60 && bb.hi.y < 63 && bb.size().x <= 20.01f && cb.size().x > 80 && cb.hi.y <= 83,
          "tree %.1f m tall (%d + %d triangles), building %.1f m, city block %.0f x %.0f m with %d triangles", lb.hi.y,
          tr.wood.tris(), tr.leaves.tris(), bb.hi.y, cb.size().x, cb.size().z, city.tris());
    proc::CloudSpec thin, thick;
    thin.coverage = 0.3f; thick.coverage = 0.7f;
    auto d_thin = proc::cloud_density(thin), d_thick = proc::cloud_density(thick);
    Rng r(8);
    bool ok = true;
    int n_thin = 0, n_thick = 0;
    for (int i = 0; i < 40000; ++i) {
      Vec3 p(r.range(-4000, 4000), r.range(600, 1500), r.range(-4000, 4000));
      float a = d_thin(p), b2 = d_thick(p);
      ok = ok && a >= 0 && a <= thin.density && b2 >= 0 && b2 <= thick.density && ((p.y > 800 && p.y < 1300) || (a == 0 && b2 == 0));
      n_thin += a > 0; n_thick += b2 > 0;
    }
    Volume vol = proc::cloud_volume("clouds", Vec2(-4000, -4000), Vec2(4000, 4000), thick);
    check(ok && n_thick > 2 * n_thin && n_thin > 100 && vol.density_max == thick.density && vol.bounds.lo.y == 800,
          "clouds: density within [0, max], empty outside the layer, coverage 0.3 fills %.1f%% and 0.7 fills %.1f%%", n_thin / 400.0, n_thick / 400.0);
    auto stars = proc::star_field();
    Stat lum;
    bool fine = true;
    int lit = 0;
    for (int i = 0; i < 200000; ++i) {
      Vec3 d = sample_sphere(r.v2());
      Vec3 c = stars(d);
      fine = fine && is_finite(c) && min_comp(c) >= 0 && c == stars(d);
      lum.add(luminance(c));
      lit += luminance(c) > 0.01f;
    }
    check(fine && lit > 200 && lit < 20000 && lum.hi > 0.2, "stars: non-negative and repeatable, %.2f%% of the sky lit, brightest sample %.2f", lit / 2000.0, lum.hi);
  }

  // ---- materials ----
  material_check(proc::checker());
  material_check(proc::brick());
  material_check(proc::tiles());
  material_check(proc::wood());
  material_check(proc::marble());
  material_check(proc::concrete());
  material_check(proc::brushed_metal());
  material_check(proc::rust());
  {
    Material w = proc::worn(Material::plastic(Vec3(0.05f), 0.05f));
    w.name = "worn plastic";
    material_check(w);
  }
  material_check(proc::sand());
  material_check(proc::snow());
  material_check(proc::asphalt());
  material_check(proc::car_paint());
  {
    // Far away a material must equal its own plain fields, which hold the measured average.
    Material m = proc::brick();
    ShadeCtx c;
    c.po = Vec3(0.3f, 1.1f, 0); c.ng = Vec3(0, 0, 1); c.footprint = 5;
    Surface far = proc::tex::eval(m, c, c.ng);
    Vec3 mean(0);
    Rng r(31);
    for (int i = 0; i < 20000; ++i) {
      c.po = Vec3(r.range(-9, 9), r.range(-9, 9), 0); c.footprint = 1e-4f;
      mean += proc::tex::eval(m, c, c.ng).base_color;
    }
    mean = mean / 20000.0f;
    check(far.base_color == m.base_color && distance(mean, far.base_color) < 0.02f,
          "brick far away is the average of brick up close: (%.3f %.3f %.3f) against (%.3f %.3f %.3f)", far.base_color.x,
          far.base_color.y, far.base_color.z, mean.x, mean.y, mean.z);
  }

  // ---- cut shapes: bevel_box, mesh_volume, cut_convex, shard ----
  {
    // Vertices in one place count as one. The number of edges that lack a partner running the other way: 0 for a closed solid.
    auto open_edges = [](const Mesh& m) {
      float tol = 1e-5f * std::max(1e-3f, length(m.bounds().size()));
      std::vector<int> id(m.p.size());
      for (size_t i = 0; i < m.p.size(); ++i) {
        id[i] = (int)i;
        for (size_t j = 0; j < i; ++j)
          if (length2(m.p[i] - m.p[j]) < tol * tol) { id[i] = id[j]; break; }
      }
      std::map<std::pair<int, int>, int> count;
      for (size_t f = 0; f + 2 < m.idx.size(); f += 3)
        for (size_t k = 0; k < 3; ++k) {
          int a = id[m.idx[f + k]], b = id[m.idx[f + (k + 1) % 3]];
          if (a == b) continue;
          ++count[{a, b}];
          --count[{b, a}];
        }
      int open = 0;
      for (const auto& e : count)
        if (e.second != 0) ++open;
      return open;
    };
    // How far any vertex stands outside the plane of any face: 0 for a convex solid wound outwards.
    // Faces thinner than a hundredth of the solid are left out: rounding tilts the plane of a sliver.
    auto proud = [](const Mesh& m) {
      float worst = 0, size = length(m.bounds().size());
      for (size_t f = 0; f + 2 < m.idx.size(); f += 3) {
        Vec3 a = m.p[m.idx[f]], b = m.p[m.idx[f + 1]], c = m.p[m.idx[f + 2]], n = cross(b - a, c - a);
        float len = length(n), longest = std::max(length(b - a), std::max(length(c - b), length(a - c)));
        if (len <= 0.01f * size * longest) continue;
        for (Vec3 q : m.p) worst = std::max(worst, dot(n / len, q - a));
      }
      return worst;
    };
    const Vec3 half(0.1075f, 0.0325f, 0.05125f);  // a brick
    const float box_v = 8 * half.x * half.y * half.z;

    Mesh plain = proc::bevel_box(half, 0);
    check(plain.tris() == 12 && open_edges(plain) == 0 && std::fabs(proc::mesh_volume(plain) / box_v - 1) < 1e-5f,
          "bevel_box with no bevel is the box: %d triangles, %d open edges, volume %.6g against %.6g", plain.tris(), open_edges(plain),
          (double)proc::mesh_volume(plain), (double)box_v);

    const float c = 0.004f;
    Mesh worn = proc::bevel_box(half, c);
    // The box less twelve edge prisms, where they overlap at the corners counted once, less the eight corner cuts.
    const float want_v = box_v - 4 * c * c * (half.x + half.y + half.z) + 16.0f / 3.0f * c * c * c;
    Aabb wb = worn.bounds();
    bool unit_axes = worn.n.size() == worn.p.size(), uv_in = worn.uv.size() == worn.p.size();
    for (Vec3 n : worn.n) unit_axes = unit_axes && std::fabs(length(n) - 1) < 1e-6f && std::fabs(max_comp(vabs(n)) - 1) < 1e-6f;
    for (Vec2 uv : worn.uv) uv_in = uv_in && uv.x >= 0 && uv.x <= 1 && uv.y >= 0 && uv.y <= 1;
    check(worn.p.size() == 24 && worn.tris() == 44 && open_edges(worn) == 0 && proud(worn) < 1e-7f,
          "bevel_box is closed and convex: %zu vertices, %d triangles, %d open edges, %.2g m proud", worn.p.size(), worn.tris(),
          open_edges(worn), (double)proud(worn));
    check(std::fabs(proc::mesh_volume(worn) / want_v - 1) < 1e-4f && distance(wb.lo, -half) < 1e-7f && distance(wb.hi, half) < 1e-7f,
          "bevel_box loses what its bevels cut and keeps its size: volume %.4f%% of the box, wanted %.4f%%", 100.0 * proc::mesh_volume(worn) / box_v,
          100.0 * want_v / box_v);
    check(unit_axes && uv_in, "bevel_box keeps face normals and 0..1 texture coordinates on all 24 vertices%s", "");
    Mesh most = proc::bevel_box(half, 10.0f);
    check(open_edges(most) == 0 && proud(most) < 1e-7f && proc::mesh_volume(most) > 0.3f * box_v,
          "bevel_box holds an oversized bevel to what the box allows: volume %.1f%% of the box", 100.0 * proc::mesh_volume(most) / box_v);

    Mesh inside_out = plain;
    for (size_t f = 0; f + 2 < inside_out.idx.size(); f += 3) std::swap(inside_out.idx[f + 1], inside_out.idx[f + 2]);
    check(std::fabs(proc::mesh_volume(shape::box(Vec3(1, 2, 3))) - 48) < 1e-4f && proc::mesh_volume(inside_out) < 0,
          "mesh_volume: a 2 x 4 x 6 box holds %.4f and a mesh wound inside out is negative (%.3g)",
          (double)proc::mesh_volume(shape::box(Vec3(1, 2, 3))), (double)proc::mesh_volume(inside_out));

    // A plane across the box: each side closed, the two sides add up, the cap marked.
    const Mesh big = shape::box(Vec3(1, 2, 3));
    const Vec3 cut_n = normalize(Vec3(1, 0.3f, -0.2f));
    const float cut_d = 0.35f;
    Mesh lo = proc::cut_convex(big, cut_n, cut_d), hi = proc::cut_convex(big, -cut_n, -cut_d);
    float over = -1e9f;
    for (Vec3 q : lo.p) over = std::max(over, dot(cut_n, q) - cut_d);
    int caps = 0, cap_ok = 0, skin_ok = 0;
    for (size_t i = 0; i < lo.p.size(); ++i) {
      if (lo.uv[i].x > 1.5f) { ++caps; cap_ok += distance(lo.n[i], cut_n) < 1e-6f && std::fabs(dot(cut_n, lo.p[i]) - cut_d) < 1e-5f; }
      else skin_ok += lo.uv[i].x >= -1e-6f && lo.uv[i].x <= 1 + 1e-6f && std::fabs(length(lo.n[i]) - 1) < 1e-5f;
    }
    check(open_edges(lo) == 0 && open_edges(hi) == 0 && proud(lo) < 1e-5f && proud(hi) < 1e-5f && over < 1e-5f,
          "cut_convex leaves two closed convex solids: %d and %d open edges, kept side reaches %.2g m past the plane", open_edges(lo),
          open_edges(hi), (double)over);
    check(std::fabs(proc::mesh_volume(lo) + proc::mesh_volume(hi) - 48) < 1e-3f && proc::mesh_volume(lo) > 1 && proc::mesh_volume(hi) > 1,
          "cut_convex: the two sides add up to the whole: %.4f + %.4f = %.4f of 48", (double)proc::mesh_volume(lo), (double)proc::mesh_volume(hi),
          (double)(proc::mesh_volume(lo) + proc::mesh_volume(hi)));
    check(caps >= 4 && cap_ok == caps && skin_ok == (int)lo.p.size() - caps,
          "cut_convex marks the cap: %d cap vertices carry the plane's normal and cap_uv, %d skin vertices keep theirs", caps, skin_ok);
    // A corner struck off a cube takes a tetrahedron with three legs of t.
    const float t = 0.6f;
    Mesh nipped = proc::cut_convex(shape::box(Vec3(1)), Vec3(1, 1, 1), (3 - t) / std::sqrt(3.0f));
    check(std::fabs(proc::mesh_volume(nipped) - (8 - t * t * t / 6)) < 1e-4f && open_edges(nipped) == 0,
          "cut_convex: a corner cut takes t^3/6: volume %.5f, wanted %.5f", (double)proc::mesh_volume(nipped), (double)(8 - t * t * t / 6));
    Mesh all = proc::cut_convex(big, Vec3(0, 1, 0), 5), none = proc::cut_convex(big, Vec3(0, 1, 0), -5);
    check(all.p.size() == big.p.size() && all.idx == big.idx && none.tris() == 0 && none.p.empty(),
          "cut_convex returns the mesh when the plane misses it and nothing when it is all on the far side: %d and %d triangles", all.tris(),
          none.tris());
    // A plane exactly through eight of a bevelled box's vertices and along its faces' diagonals.
    Mesh through = proc::cut_convex(proc::bevel_box(Vec3(1), 0.25f), Vec3(1, 1, 0), 0);
    check(open_edges(through) == 0 && std::fabs(proc::mesh_volume(through) / proc::mesh_volume(proc::bevel_box(Vec3(1), 0.25f)) - 0.5f) < 1e-4f,
          "cut_convex through vertices and edges still closes: %d open edges, %.3f%% of the solid kept", open_edges(through),
          100.0 * proc::mesh_volume(through) / proc::mesh_volume(proc::bevel_box(Vec3(1), 0.25f)));

    // Shards: closed, convex, inside their box, smaller than it, and the same for the same seed.
    int open_n = 0, out_n = 0, cut_small = 0, slivers = 0;
    float least = 1, most_v = 0, proud_worst = 0;
    for (uint32_t seed = 1; seed <= 300; ++seed) {
      Mesh sh = proc::shard(seed, half);
      float v = proc::mesh_volume(sh) / box_v;
      Aabb b = sh.bounds();
      bool in_box = b.lo.x >= -half.x - 1e-6f && b.lo.y >= -half.y - 1e-6f && b.lo.z >= -half.z - 1e-6f && b.hi.x <= half.x + 1e-6f &&
                    b.hi.y <= half.y + 1e-6f && b.hi.z <= half.z + 1e-6f;
      if (open_edges(sh) != 0) ++open_n;
      if (!in_box || sh.n.size() != sh.p.size()) ++out_n;
      if (v < 0.9f) ++cut_small;
      if (v < 0.02f) ++slivers;
      least = std::min(least, v); most_v = std::max(most_v, v);
      proud_worst = std::max(proud_worst, proud(sh));
    }
    std::printf("note shards: %d not closed, %d outside their box, worst vertex %.3g m proud of a face\n", open_n, out_n, (double)proud_worst);
    check(open_n == 0 && out_n == 0 && slivers == 0 && most_v <= 1 + 1e-5f && cut_small > 240 && proud_worst < 3e-6f,
          "300 shards are closed, convex and inside their box: volume %.0f%% to %.0f%% of the box, %d under 90%%, %.2g m proud at worst",
          100.0 * least, 100.0 * most_v, cut_small, (double)proud_worst);
    Mesh s1 = proc::shard(7, half), s2 = proc::shard(7, half), s3 = proc::shard(8, half);
    bool same = s1.p.size() == s2.p.size() && s1.idx == s2.idx, differs = s1.p.size() != s3.p.size();
    for (size_t i = 0; same && i < s1.p.size(); ++i) same = s1.p[i] == s2.p[i];
    for (size_t i = 0; !differs && i < s1.p.size(); ++i) differs = !(s1.p[i] == s3.p[i]);
    check(same && differs, "shard: the same seed gives the same mesh and another seed another (%zu vertices)", s1.p.size());
    Mesh flake = proc::shard(3, Vec3(0.02f, 0.002f, 0.015f), 4, 0.6f);
    check(open_edges(flake) == 0 && proc::mesh_volume(flake) > 0, "shard of a thin box is a closed flake: %d triangles, %.2f mm thick", flake.tris(),
          1000.0 * flake.bounds().size().y);
  }

  // ---- speed (one thread, shared machine; printed for the record, not checked) ----
  if (std::getenv("LK_SPEED")) {
    const int n = 2000000;
    auto p3 = [](int i) { return Vec3(0.37f * (float)(i & 1023), 0.11f * (float)((i >> 3) & 1023), 0.23f * (float)(i >> 7)); };
    std::printf("speed perlin 2D        %6.1f ns\n", ns_per_call([&](int i) { Vec3 p = p3(i); return noise::perlin(Vec2(p.x, p.y), 1); }, n));
    std::printf("speed perlin 3D        %6.1f ns\n", ns_per_call([&](int i) { return noise::perlin(p3(i), 1); }, n));
    std::printf("speed perlin_d 3D      %6.1f ns\n", ns_per_call([&](int i) { return noise::perlin_d(p3(i), 1).v; }, n));
    std::printf("speed value 3D         %6.1f ns\n", ns_per_call([&](int i) { return noise::value(p3(i), 1); }, n));
    std::printf("speed fbm 3D x5        %6.1f ns\n", ns_per_call([&](int i) { return noise::fbm(p3(i), 5, 1); }, n / 4));
    std::printf("speed ridged 3D x5     %6.1f ns\n", ns_per_call([&](int i) { return noise::ridged(p3(i), 5, 1); }, n / 4));
    std::printf("speed worley 2D        %6.1f ns\n", ns_per_call([&](int i) { Vec3 p = p3(i); return noise::worley(Vec2(p.x, p.y), 1).f1; }, n));
    std::printf("speed worley 3D        %6.1f ns\n", ns_per_call([&](int i) { return noise::worley(p3(i), 1).f1; }, n / 2));
    std::printf("speed curl 3D          %6.1f ns\n", ns_per_call([&](int i) { return noise::curl(p3(i), 1).x; }, n / 2));
    std::printf("speed perlin_worley    %6.1f ns\n", ns_per_call([&](int i) { return noise::perlin_worley(p3(i), 1); }, n / 8));
    std::printf("speed sdf box          %6.1f ns\n", ns_per_call([&](int i) { return sdf::box(p3(i) * 0.01f, Vec3(1, 2, 3)); }, n));
    std::printf("speed sdf cone         %6.1f ns\n", ns_per_call([&](int i) { return sdf::cone(p3(i) * 0.01f, 1, 0.3f, 1); }, n));
    std::printf("speed sdf prism        %6.1f ns\n", ns_per_call([&](int i) { return sdf::prism(p3(i) * 0.01f, 6, 1, 1); }, n));
    auto cloud = proc::cloud_density();
    std::printf("speed cloud density    %6.1f ns (inside the layer)\n", ns_per_call([&](int i) { Vec3 p = p3(i) * 20.0f; p.y = 900 + (float)(i & 255); return cloud(p); }, n / 8));
    auto stars = proc::star_field();
    std::printf("speed star field       %6.1f ns\n", ns_per_call([&](int i) { return stars(normalize(p3(i) - Vec3(190, 60, 3000))).x; }, n / 4));
    Material mats[] = {proc::checker(), proc::brick(), proc::tiles(), proc::wood(), proc::marble(), proc::concrete(), proc::brushed_metal(),
                       proc::rust(), proc::worn(Material::plastic(Vec3(0.1f))), proc::sand(), proc::snow(), proc::asphalt(), proc::car_paint()};
    for (Material& m : mats) {
      double t[3];
      const float fps[3] = {1e-4f, 3e-3f, 1.0f};
      for (int k = 0; k < 3; ++k)
        t[k] = ns_per_call([&](int i) {
          ShadeCtx c;
          c.po = c.p = p3(i) * 0.01f; c.ng = Vec3(0, 1, 0); c.footprint = fps[k];
          return proc::tex::eval(m, c, c.ng).roughness;
        }, n / 10);
      std::printf("speed material %-14s %6.0f ns at 0.1 mm, %6.0f ns at 3 mm, %6.0f ns at 1 m footprint\n", m.name.empty() ? "worn" : m.name.c_str(), t[0], t[1], t[2]);
    }
    Timer t;
    Aabb box;
    box.lo = Vec3(-1.3f); box.hi = Vec3(1.3f);
    Mesh m = sdf::mesh([](Vec3 p) { return sdf::sphere(p, 1); }, box, 96);
    std::printf("speed marching cubes   %6.1f ms for a sphere at 96^3 (%d triangles, 2 threads)\n", t.seconds() * 1e3, m.tris());
    t.reset();
    proc::Heightmap hm = proc::Heightmap::from(proc::TerrainSpec(), 256, 512);
    double t_fill = t.seconds();
    t.reset();
    hm.hydraulic_erode(100000);
    std::printf("speed terrain          %6.1f ms to fill 256^2 from noise, %.1f ms for 100000 droplets\n", t_fill * 1e3, t.seconds() * 1e3);
  }

  std::printf("%s: %d failed, %.2f s\n", g_fail ? "FAILED" : "all passed", g_fail, total.seconds());
  return g_fail ? 1 : 0;
}
