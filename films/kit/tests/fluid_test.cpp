// Tests for kit/fluid.h. One line per check, starting "ok" or "FAIL". Returns non-zero on any failure.
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -I films films/kit/tests/fluid_test.cpp -o films/build/tests/fluid_test
#include "kit/fluid.h"
#include "kit/sketch.h"

using namespace lk;
using namespace lk::fluid;

static int g_fail = 0;
static void check(bool ok, const char* fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  std::vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", buf);
  if (!ok) ++g_fail;
}

static uint32_t hash_bytes(const void* p, size_t n, uint32_t h = 2166136261u) {
  const uint8_t* b = (const uint8_t*)p;
  for (size_t i = 0; i < n; ++i) { h ^= b[i]; h *= 16777619u; }
  return h;
}
static uint32_t hash_bake(const WaterBake& b) {
  uint32_t h = 2166136261u;
  for (const WaterFrame& f : b.frames) {
    h = hash_bytes(&f.h_scale, sizeof(float), h);
    h = hash_bytes(&f.v_scale, sizeof(float), h);
    h = hash_bytes(f.row.data(), f.row.size() * sizeof(uint32_t), h);
    h = hash_bytes(f.first.data(), f.first.size() * sizeof(uint16_t), h);
    h = hash_bytes(f.cells.data(), f.cells.size() * sizeof(uint16_t), h);
  }
  return h;
}
static uint32_t hash_mesh(const Mesh& m) {
  uint32_t h = hash_bytes(m.p.data(), m.p.size() * sizeof(Vec3));
  h = hash_bytes(m.n.data(), m.n.size() * sizeof(Vec3), h);
  h = hash_bytes(m.uv.data(), m.uv.size() * sizeof(Vec2), h);
  return hash_bytes(m.idx.data(), m.idx.size() * sizeof(uint32_t), h);
}

// A steep, bumpy valley with a reservoir behind a wall: the hard case for wet and dry fronts.
static WaterParams valley() {
  WaterParams p;
  p.nx = 96; p.nz = 64;
  p.lo = Vec2(-12, -8); p.hi = Vec2(12, 8);
  p.terrain = [](float x, float z) {
    return 0.45f * std::fabs(z) + 0.18f * (12.0f - x) + 0.35f * std::sin(1.7f * x) * std::cos(2.3f * z);
  };
  p.surface = [](float x, float) { return x < -6.0f ? 6.2f : -100.0f; };
  Wall dam;
  dam.a = Vec2(-6, -9); dam.b = Vec2(-6, 9); dam.thickness = 0.5f; dam.top = 9; dam.remove_at = 0.2;
  p.walls.push_back(dam);
  p.duration = 3.0;
  p.record_fps = 24;
  return p;
}

static void test_conservation() {
  WaterParams p;
  p.nx = 64; p.nz = 64;
  p.lo = Vec2(-10, -10); p.hi = Vec2(10, 10);
  p.terrain = [](float x, float z) { return 0.02f * (x * x + z * z) + 0.3f * std::sin(1.3f * x) * std::cos(0.9f * z); };
  p.surface = [](float x, float) { return x < -3.0f ? 3.0f : 0.8f; };
  p.duration = 3.0;
  WaterSolver s;
  s.init(p);
  double v0 = s.volume(), worst = 0;
  float lowest = 0;
  bool finite = true;
  for (int k = 0; k < 72; ++k) {
    s.advance(1.0 / 24);
    worst = std::max(worst, std::fabs(s.volume() - v0) / v0);
    for (size_t c = 0; c < s.h.size(); ++c) {
      lowest = std::min(lowest, s.h[c]);
      finite = finite && std::isfinite(s.h[c]) && std::isfinite(s.hu[c]) && std::isfinite(s.hv[c]);
    }
  }
  check(worst < 1e-3, "closed basin keeps its volume: worst drift %.2e of %.1f m3 over %lld steps (limit 1e-3)", worst, v0, s.steps);
  check(lowest >= 0 && finite, "closed basin: depth never negative (lowest %g), all values finite", lowest);
  WaterBake b = bake_water(p);
  double b0 = b.volume(0), b1 = b.volume(3.0), bm = b.volume(1.5104);
  check(std::fabs(b1 - b0) / b0 < 1e-3 && std::fabs(bm - b0) / b0 < 1e-3 && std::fabs(b0 - v0) / v0 < 1e-3,
        "recorded volume: start %.2f, middle %.2f, end %.2f m3 (solver %.2f)", b0, bm, b1, v0);
}

static void test_lake_at_rest() {
  WaterParams p;
  p.nx = 64; p.nz = 64;
  p.lo = Vec2(-10, -10); p.hi = Vec2(10, 10);
  p.manning = 0;
  // Bumps that stand out of the water as islands, a sloping shore, and a submerged wall.
  p.terrain = [](float x, float z) { return 1.2f * std::sin(0.7f * x) * std::cos(0.5f * z) + 0.05f * x + (std::fabs(z - 3.0f) < 0.4f ? 0.3f : 0.0f); };
  p.surface = [](float, float) { return 0.5f; };
  WaterSolver s;
  s.init(p);
  int wet0 = 0;
  for (float d : s.h) wet0 += d > 0 ? 1 : 0;
  s.advance(2.0);
  float vmax = 0, wmax = 0;
  for (size_t c = 0; c < s.h.size(); ++c) {
    if (s.h[c] <= 1e-3f) continue;
    vmax = std::max(vmax, std::max(std::fabs(s.hu[c]), std::fabs(s.hv[c])) / s.h[c]);
    wmax = std::max(wmax, std::fabs(s.h[c] + s.bed[c] - 0.5f));
  }
  check(wet0 > 500 && wet0 < 3600, "lake at rest: %d of 4096 cells wet, the rest islands and shore", wet0);
  check(vmax < 1e-3f && wmax < 1e-4f, "lake at rest stays still: fastest %.2e m/s, surface off by %.2e m after %lld steps", vmax, wmax, s.steps);
}

static void test_ritter() {
  WaterParams p;
  p.nx = 480; p.nz = 4;
  p.lo = Vec2(-10, -0.1f); p.hi = Vec2(14, 0.1f);
  p.manning = 0;
  p.dry = 1e-6f;
  p.surface = [](float x, float) { return x < 0 ? 1.0f : -1.0f; };
  Wall dam;
  dam.a = Vec2(0, -1); dam.b = Vec2(0, 1); dam.thickness = 0.05f; dam.top = 2; dam.remove_at = 0.25;
  p.walls.push_back(dam);
  WaterSolver s;
  s.init(p);
  auto front = [&]() {
    int last = 0;
    for (int i = 0; i < s.nx; ++i)
      if (s.h[(size_t)s.nx + i] > 1e-4f) last = i;
    return s.cell_x(last) + 0.5f * s.dx;
  };
  s.advance(0.25);
  float x_held = front();
  s.advance(0.5);
  float x1 = front();
  s.advance(1.0);
  float x2 = front();
  float speed = (x2 - x1) / 1.0f, ritter = 2.0f * std::sqrt(9.81f * 1.0f);
  check(x_held < 0.0f, "the wall holds the reservoir until it is removed (front at %.2f m)", x_held);
  check(std::fabs(speed - ritter) / ritter < 0.10f, "dam break on a dry bed: front speed %.3f m/s, Ritter 2 sqrt(g h0) = %.3f (%.1f%% off, limit 10%%)",
        speed, ritter, 100 * (speed - ritter) / ritter);
  // The whole profile against Ritter's parabola, 1.5 s after the break. The dam's upstream face is at -0.05.
  double err = 0, norm = 0;
  float t = 1.5f, c0 = std::sqrt(9.81f);
  for (int i = 0; i < s.nx; ++i) {
    float x = s.cell_x(i) + 0.05f, exact = x < -c0 * t ? 1.0f : x > 2 * c0 * t ? 0.0f : sqr(2 * c0 - x / t) / (9 * 9.81f);
    err += std::fabs(s.h[(size_t)s.nx + i] - exact);
    norm += exact;
  }
  check(err / norm < 0.03, "dam break profile: mean depth error %.2f%% of the Ritter solution (limit 3%%)", 100 * err / norm);
}

static void test_steep_valley(WaterBake& keep) {
  WaterParams p = valley();
  WaterSolver s;
  s.init(p);
  double v0 = s.volume(), worst = 0;
  float lowest = 0, fastest = 0;
  bool finite = true;
  for (int k = 0; k < 72; ++k) {
    s.advance(1.0 / 24);
    worst = std::max(worst, std::fabs(s.volume() - v0) / v0);
    for (size_t c = 0; c < s.h.size(); ++c) {
      lowest = std::min(lowest, s.h[c]);
      finite = finite && std::isfinite(s.h[c]) && std::isfinite(s.hu[c]) && std::isfinite(s.hv[c]);
      if (s.h[c] > p.dry) fastest = std::max(fastest, std::fabs(s.hu[c]) / s.h[c]);
    }
  }
  check(lowest >= 0 && finite, "dam break down a steep bumpy valley: depth never negative (lowest %g), all finite, %lld steps", lowest, s.steps);
  check(worst < 1e-3, "steep valley keeps its volume: worst drift %.2e of %.1f m3 (limit 1e-3)", worst, v0);
  check(fastest < 40.0f, "steep valley: no runaway speeds (fastest %.1f m/s)", fastest);

  // A source adds what it says it adds.
  WaterParams q = p;
  q.walls.clear();
  q.surface = nullptr;
  q.terrain = [](float x, float z) { return 0.02f * (x * x + z * z); };
  Source tap;
  tap.pos = Vec2(0, 0); tap.radius = 1.5f; tap.rate = 12.0f; tap.t0 = 0; tap.t1 = 1.0;
  q.sources.push_back(tap);
  WaterSolver s2;
  s2.init(q);
  s2.advance(2.0);
  check(std::fabs(s2.volume() - 12.0) / 12.0 < 0.01, "a source of 12 m3/s for one second leaves %.3f m3", s2.volume());

  // The same run through the recorder, on one thread and on two: identical bytes.
  set_threads(1);
  WaterBake a = bake_water(p);
  set_threads(2);
  WaterBake b = bake_water(p);
  uint32_t ha = hash_bake(a), hb = hash_bake(b);
  check(ha == hb && a.frames.size() == 73, "two bakes, on 1 and on 2 threads, give identical bytes (%08x, %zu steps recorded)", ha, a.frames.size());

  // Lookups: at a recorded step the sample is the solver's value to within the 16-bit step; half
  // way between two steps it is their mean.
  float worst_d = 0, worst_mid = 0, hstep = 0;
  for (int k = 0; k < 40; ++k) {
    int i = 8 + (k * 7) % 80, j = 4 + (k * 5) % 56;
    float x = b.cell_x(i), z = b.cell_z(j);
    worst_d = std::max(worst_d, std::fabs(b.sample(x, z, 3.0).depth - s.h[(size_t)j * s.nx + i]));
    float d0 = b.sample(x, z, 40.0 / 24).depth, d1 = b.sample(x, z, 41.0 / 24).depth, dm = b.sample(x, z, 40.5 / 24).depth;
    worst_mid = std::max(worst_mid, std::fabs(dm - 0.5f * (d0 + d1)));
  }
  hstep = b.frames.back().h_scale;
  check(worst_d <= 0.51f * hstep + 1e-6f && worst_mid < 1e-5f,
        "lookup: recorded depth within %.1e m of the solver (16-bit step %.1e), midpoint in time is the mean (%.1e)", worst_d, hstep, worst_mid);
  WaterSample far = b.sample(1e6f, -1e6f, 99.0);
  check(std::isfinite(far.depth) && std::isfinite(far.height), "lookup outside the grid and after the end is clamped, not garbage");
  keep = std::move(b);
}

static void test_water_mesh(const WaterBake& b) {
  Mesh m;
  m.version = 7;
  WaterMeshOpts o;
  water_mesh(b, 1.3, m, o);
  bool up = true, unit = true, deep = true, foam_ok = true;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 fn = cross(m.p[m.idx[i + 1]] - m.p[m.idx[i]], m.p[m.idx[i + 2]] - m.p[m.idx[i]]);
    up = up && fn.y > 0;
  }
  float foam_max = 0;
  for (size_t i = 0; i < m.p.size(); ++i) {
    unit = unit && std::fabs(length(m.n[i]) - 1) < 1e-3f && m.n[i].y > 0;
    deep = deep && m.uv[i].y >= o.min_depth * 0.999f;
    foam_ok = foam_ok && m.uv[i].x >= 0 && m.uv[i].x <= 1;
    foam_max = std::max(foam_max, m.uv[i].x);
  }
  // Area of the mesh against the area of cells deeper than the threshold.
  double area = 0;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 a = m.p[m.idx[i]], bb = m.p[m.idx[i + 1]], c = m.p[m.idx[i + 2]];
    area += 0.5 * std::fabs((bb.x - a.x) * (c.z - a.z) - (bb.z - a.z) * (c.x - a.x));
  }
  WaterFields f = b.fields(1.3);
  double wet = 0;
  for (float d : f.depth) wet += d > o.min_depth ? b.dx * b.dz : 0.0;
  check(m.tris() > 500 && m.n.size() == m.p.size() && m.uv.size() == m.p.size(), "water mesh: %d triangles, %zu vertices with normals and uv", m.tris(), m.p.size());
  check(up && unit, "water mesh: every triangle faces up, normals are unit length");
  check(deep && foam_ok && foam_max > 0.3f, "water mesh: only where deeper than %.2f m; uv = (foam 0..1, depth), strongest foam %.2f", o.min_depth, foam_max);
  check(std::fabs(area - wet) / wet < 0.08, "water mesh covers the wet area: %.1f m2 against %.1f m2 of wet cells", area, wet);
  uint64_t v1 = m.version;
  uint32_t h1 = hash_mesh(m);
  water_mesh(b, 1.3, m, o);
  check(v1 == 8 && m.version == 9 && hash_mesh(m) == h1, "water mesh: version bumped on every rewrite (7, 8, 9), same bytes for the same time");
  Mesh dry;
  water_mesh(b, 0.0, dry, o);
  float xmax = -INF;
  for (Vec3 v : dry.p) xmax = std::max(xmax, v.x);
  check(dry.tris() > 0 && xmax < -5.5f, "water mesh before the break ends at the dam (furthest vertex x = %.2f)", xmax);
}

static void test_ocean() {
  // Dispersion: follow the phase of one train with a Fourier projection over one wavelength.
  for (float L : {50.0f, 3.0f}) {
    for (float chop : {0.0f, 0.85f}) {
      Ocean o;
      o.choppiness = chop;
      float heading = 0.3f;
      o.add_wave(L, L * 0.01f, heading, 0.0f);
      double k = TAU / L, dt = L > 10 ? 2.0 : 0.4;
      auto phase = [&](double t) {
        double C = 0, S = 0;
        for (int i = 0; i < 256; ++i) {
          double s = L * i / 256.0;
          double hgt = o.at(s * std::cos(heading), s * std::sin(heading), t).pos.y;
          C += hgt * std::cos(k * s);
          S += hgt * std::sin(k * s);
        }
        return std::atan2(S, C);
      };
      double speed = (phase(dt) - phase(0)) / (k * dt), want = std::sqrt(9.81 * L / TAU);
      check(std::fabs(speed - want) / want < 1e-3, "dispersion: a %.0f m train (choppiness %.2f) travels at %.4f m/s, sqrt(gL/2pi) = %.4f", L, chop, speed, want);
    }
  }
  OceanParams p;
  p.significant_height = 2.5f;
  p.wind_dir = 0.7f;
  Ocean sea = Ocean::make(p);
  check(std::fabs(sea.significant_height() - 2.5f) < 1e-3f && sea.waves.size() == 96, "ocean: %zu trains, heights sum to Hs = %.4f m", sea.waves.size(), sea.significant_height());
  bool sorted = true, disp_ok = true;
  for (size_t i = 0; i < sea.waves.size(); ++i) {
    if (i > 0) sorted = sorted && sea.waves[i].wavelength < sea.waves[i - 1].wavelength;
    disp_ok = disp_ok && std::fabs(sea.waves[i].omega * sea.waves[i].omega - 9.81 * sea.waves[i].k) < 1e-4 * 9.81 * sea.waves[i].k;
  }
  check(sorted && disp_ok, "ocean: trains run from %.1f m to %.2f m, no two alike, each with omega^2 = g k", sea.waves.front().wavelength, sea.waves.back().wavelength);
  // Statistics measured on the surface itself.
  Rng rng(5);
  double sum = 0, sum2 = 0, esum = 0, esum2 = 0, foam = 0, inv_err = 0, nerr = 0;
  int n = 20000, ne = 4000;
  for (int i = 0; i < n; ++i) {
    double x = rng.range(-3000, 3000), z = rng.range(-3000, 3000), t = rng.range(0, 600);
    OceanPoint q = sea.displace(x, z, t);
    sum += q.disp.y; sum2 += (double)q.disp.y * q.disp.y;
    foam += q.foam > 0.5f ? 1 : 0;
    if (i < ne) {
      OceanPoint e = sea.at(x, z, t);
      esum += e.pos.y; esum2 += (double)e.pos.y * e.pos.y;
      inv_err = std::max(inv_err, (double)std::fabs(e.pos.x - (float)x) + std::fabs(e.pos.z - (float)z));
      // The analytic normal against one built from neighbouring points.
      float h = 0.01f;
      Vec3 ax = sea.displace(x + h, z, t).pos - sea.displace(x - h, z, t).pos, az = sea.displace(x, z + h, t).pos - sea.displace(x, z - h, t).pos;
      Vec3 fd = normalize(cross(az, ax));
      if (fd.y < 0) fd = -fd;
      nerr = std::max(nerr, (double)length(fd - q.normal));
    }
  }
  double mean = sum / n, hs = 4 * std::sqrt(sum2 / n - mean * mean);
  double emean = esum / ne, ehs = 4 * std::sqrt(esum2 / ne - emean * emean);
  check(std::fabs(hs - 2.5) / 2.5 < 0.15 && std::fabs(mean) < 0.1, "ocean statistics: measured Hs %.3f m for 2.5 asked (%.1f%% off, limit 15%%), mean %.3f", hs, 100 * (hs - 2.5) / 2.5, mean);
  check(std::fabs(ehs - 2.5) / 2.5 < 0.15, "ocean statistics at fixed world points: Hs %.3f m (%.1f%% off)", ehs, 100 * (ehs - 2.5) / 2.5);
  check(inv_err < 0.02, "ocean: at(x, z) lands on the asked position within %.1e m", inv_err);
  check(nerr < 0.03, "ocean: analytic normal matches finite differences (worst %.1e)", nerr);
  double cover = foam / n;
  check(cover > 0.0005 && cover < 0.15, "ocean foam from the Jacobian covers %.2f%% of the sea", 100 * cover);
  Ocean calm = sea;
  calm.choppiness = 0;
  OceanPoint c0 = calm.displace(12, 34, 5);
  check(c0.jacobian == 1.0f && c0.foam == 0 && c0.disp.x == 0, "ocean with choppiness 0 has no sideways motion and no foam");
  // Band limit: asking only for long waves gives a smoother surface, never a rougher one.
  double rough = 0, smooth = 0;
  for (int i = 0; i < 2000; ++i) {
    double x = rng.range(-500, 500), z = rng.range(-500, 500);
    rough += 1 - sea.displace(x, z, 3.0).normal.y;
    smooth += 1 - sea.displace(x, z, 3.0, 20.0f).normal.y;
  }
  check(smooth < 0.5 * rough, "ocean: leaving out trains under 20 m more than halves the mean tilt (%.4f against %.4f)", smooth / 2000, rough / 2000);

  // The mesh for a camera view.
  Camera cam;
  cam.pos = Vec3(0, 6, 0);
  cam.target = Vec3(30, 2, 12);
  cam.focal_mm = 28;
  OceanMeshOpts mo;
  mo.segments = 96; mo.rings = 160;
  Mesh m;
  set_threads(1);
  ocean_mesh(sea, cam, 2.0, 16.0f / 9.0f, m, mo);
  uint32_t h1 = hash_mesh(m);
  set_threads(2);
  ocean_mesh(sea, cam, 2.0, 16.0f / 9.0f, m, mo);
  check(hash_mesh(m) == h1 && m.version == 2, "ocean mesh: same bytes on 1 and 2 threads, version bumped");
  int up = 0;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3)
    up += cross(m.p[m.idx[i + 1]] - m.p[m.idx[i]], m.p[m.idx[i + 2]] - m.p[m.idx[i]]).y > 0 ? 1 : 0;
  check(up > 0.995 * m.tris(), "ocean mesh: %d triangles, %.2f%% face up", m.tris(), 100.0 * up / m.tris());
  // Every ray below the horizon must find the sea.
  Scene sc;
  sc.add("sea", m, Material::diffuse(Vec3(0.1f, 0.3f, 0.5f)));
  sketch::Prepared prep = sketch::prepare(sc);
  int rays = 0, hits = 0;
  for (int y = 0; y < 27; ++y)
    for (int x = 0; x < 48; ++x) {
      Ray r = cam.ray((x + 0.5f) / 48, (y + 0.5f) / 27, 16.0f / 9.0f);
      if (r.d.y > -0.004f) continue;
      ++rays;
      hits += sketch::trace(prep, r).found() ? 1 : 0;
    }
  check(rays > 500 && hits == rays, "ocean mesh fills the view: %d of %d rays below the horizon hit it", hits, rays);
  // Looking straight down gives a full disc.
  cam.pos = Vec3(5, 40, 5);
  cam.target = Vec3(5.1f, 0, 5);
  ocean_mesh(sea, cam, 2.0, 16.0f / 9.0f, m, mo);
  Aabb box = m.bounds();
  check(box.lo.x < -100 && box.hi.x > 100 && box.lo.z < -100 && box.hi.z > 100, "ocean mesh looking straight down surrounds the camera");
}

static void test_smoke() {
  SmokeParams p;
  p.nx = 24; p.ny = 36; p.nz = 24;
  p.lo = Vec3(-1, 0, -1); p.hi = Vec3(1, 3, 1);
  SmokeSource src;
  src.pos = Vec3(0, 0.3f, 0);
  src.radius = 0.3f;
  p.sources.push_back(src);
  p.duration = 2.0;
  SmokeSolver s;
  s.init(p);
  for (int k = 0; k < 12; ++k) s.step(1.0f / 24);
  s.add_sources(1.0f / 24);
  s.add_forces(1.0f / 24);
  double d0 = s.divergence_rms();
  s.project();
  double d1 = s.divergence_rms();
  check(d1 < 0.25 * d0, "smoke: the pressure step cuts the divergence from %.3f to %.3f 1/s (to %.0f%%, limit 25%%)", d0, d1, 100 * d1 / d0);
  bool sane = true;
  for (size_t c = 0; c < s.den.size(); ++c) sane = sane && s.den[c] >= 0 && std::isfinite(s.den[c]) && std::isfinite(s.vy[c]);
  check(sane, "smoke: density never negative, everything finite");

  set_threads(1);
  std::shared_ptr<SmokeBake> a = bake_smoke(p);
  set_threads(2);
  std::shared_ptr<SmokeBake> b = bake_smoke(p);
  check(a->density_grids == b->density_grids && a->density_scale == b->density_scale && b->density_grids.size() == 49,
        "smoke: two bakes, on 1 and on 2 threads, give identical bytes (%zu grids, %.2f MB)", b->density_grids.size(), b->bytes() / 1048576.0);
  auto mass_height = [&](size_t g, double& mass) {
    double m = 0, my = 0;
    for (int k = 0; k < b->nz; ++k)
      for (int j = 0; j < b->ny; ++j)
        for (int i = 0; i < b->nx; ++i) {
          double d = b->density_grids[g][((size_t)k * b->ny + j) * b->nx + i] * b->density_scale[g] / 255.0;
          m += d; my += d * (b->lo.y + (j + 0.5) * b->cell.y);
        }
    mass = m;
    return m > 0 ? my / m : 0.0;
  };
  double m1 = 0, m2 = 0;
  double y1 = mass_height(12, m1), y2 = mass_height(48, m2);
  check(m2 > m1 && m1 > 0 && y2 > y1 + 0.3, "smoke rises: centre of mass at %.2f m after 0.5 s, %.2f m after 2 s", y1, y2);

  // The sampler: exact at a cell centre on a recorded step, the mean half way between two cells and
  // half way between two steps, zero outside the box.
  int ci = 12, cj = 8, ck = 12;
  size_t cell = ((size_t)ck * b->ny + cj) * b->nx + ci;
  Vec3 c0 = b->lo + Vec3((ci + 0.5f) * b->cell.x, (cj + 0.5f) * b->cell.y, (ck + 0.5f) * b->cell.z), c1 = c0 + Vec3(b->cell.x, 0, 0);
  double t30 = 30.0 / 24, t31 = 31.0 / 24;
  float stored = b->density_grids[30][cell] * b->density_scale[30] / 255.0f;
  float at0 = b->density(c0, t30), at1 = b->density(c1, t30), mid = b->density((c0 + c1) * 0.5f, t30);
  float later = b->density(c0, t31), between = b->density(c0, 0.5 * (t30 + t31));
  check(stored > 0 && std::fabs(at0 - stored) < 1e-5f && std::fabs(mid - 0.5f * (at0 + at1)) < 1e-4f && std::fabs(between - 0.5f * (at0 + later)) < 1e-4f,
        "smoke sampler: cell centre %.4f = stored %.4f; midpoints in space and in time are the means", at0, stored);
  check(b->density(Vec3(5, 1, 0), 1.0) == 0 && b->density(Vec3(0, -0.1f, 0), 1.0) == 0, "smoke sampler: zero outside the box");
  Volume vol = smoke_volume(b, 1.23);
  Rng rng(9);
  bool bounded = true, same = true;
  for (int i = 0; i < 2000; ++i) {
    Vec3 q(rng.range(-1, 1), rng.range(0, 3), rng.range(-1, 1));
    float d = vol.density(q);
    bounded = bounded && d <= vol.density_max * 1.0001f && d >= 0;
    same = same && d == b->density(q, 1.23);
  }
  check(bounded && same && vol.density_max > 0 && !vol.bounds.empty(), "smoke volume plugs into scene.h: density() matches the bake and stays under density_max %.3f", vol.density_max);
  double cells = (double)b->nx * b->ny * b->nz * 48 / b->bake_seconds;
  check(cells > 1e5, "smoke speed (2 threads, shared machine): %.1f million cell steps per second", cells / 1e6);
}

static void test_speed() {
  WaterParams p = valley();
  p.nx = 192; p.nz = 128;
  p.duration = 1.5;
  set_threads(2);
  WaterBake b = bake_water(p);
  double cells = (double)b.nx * b.nz * (double)b.solver_steps / b.bake_seconds;
  double stored = 0;
  for (const WaterFrame& f : b.frames) stored += (double)f.cells.size() / 4;
  check(cells > 2e5, "speed (2 threads, shared machine): %.1f million cell steps per second; %lld steps for %.1f s of water on %dx%d",
        cells / 1e6, b.solver_steps, b.duration(), b.nx, b.nz);
  check(b.bytes() < (size_t)b.nx * b.nz * 8 * b.frames.size() + (size_t)b.nx * b.nz * 8 + 65536,
        "memory: %.2f MB for %zu recorded steps (%.0f%% of cells stored, 8 bytes each); all wet at 512x512 for 10 s would be %.0f MB",
        b.bytes() / 1048576.0, b.frames.size(), 100.0 * stored / ((double)b.nx * b.nz * b.frames.size()), 512.0 * 512 * 8 * 241 / 1048576.0);
}

int main() {
  Timer timer;
  test_conservation();
  test_lake_at_rest();
  test_ritter();
  WaterBake b;
  test_steep_valley(b);
  test_water_mesh(b);
  test_ocean();
  test_smoke();
  test_speed();
  std::printf("%s fluid_test: %d failed, %.1f s\n", g_fail ? "FAIL" : "ok  ", g_fail, timer.seconds());
  return g_fail ? 1 : 0;
}
