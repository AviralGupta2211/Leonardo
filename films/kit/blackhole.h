// Leonardo film kit · blackhole.h
// A renderer for one non-rotating (Schwarzschild) black hole with a thin accretion disk and a lensed
// star field. Light paths are bent exactly, not faked with a screen-space warp.
//
//   lk::bh::Config hole;                       // defaults: hole at the origin, rs = 1 m, disk in the XZ plane
//   hole.disk.relativity = 0.6f;               // 1 is physical Doppler and redshift, 0 turns them off
//   film.render = lk::bh::renderer(hole);      // a lk::RenderFn; the camera comes from the shot as usual
//
// How it works. In the plane of a ray, u = rs / r obeys u'' = -u + 1.5 u^2 as a function of the angle
// phi swept around the hole. Seen from a camera at radius r0 the whole path depends only on the angle
// alpha between the ray and the direction to the hole. For each frame a table is built over alpha
// (very fine near the critical angle, where rays circle the hole) and phi, by direct integration.
// Every pixel sample then needs only a few lookups: the radius at each crossing of the disk plane,
// and the direction in which the ray finally leaves. All lengths inside this file are in units of rs.
#pragma once

#include <mutex>

#include "core.h"
#include "scene.h"

namespace lk {
namespace bh {

constexpr double PI_D = 3.14159265358979323846;
// Critical impact parameter in units of rs: 3 * sqrt(3) / 2. Rays that pass closer are captured.
constexpr double B_CRIT = 2.59807621135331594;

// ---------------------------------------------------------------------------------------------
// Physics, in units of rs
// ---------------------------------------------------------------------------------------------
// Impact parameter of a ray that leaves radius r at angle alpha from the direction to the hole,
// as measured by an observer at rest there.
inline double impact_parameter(double r, double alpha) { return r * std::sin(alpha) / std::sqrt(1.0 - 1.0 / r); }

// Angular radius of the shadow for an observer at rest at radius r (Synge 1966). Rays closer than
// this to the direction of the hole fall in.
inline double shadow_angle(double r) {
  double s = std::min(1.0, B_CRIT * std::sqrt(std::max(0.0, 1.0 - 1.0 / r)) / r);
  return r >= 1.5 ? std::asin(s) : PI_D - std::asin(s);
}

// Frequency ratio observed / emitted for light from disk matter on a circular orbit at radius r,
// received by an observer at rest at radius r_obs. b_axial is the photon's angular momentum about
// the disk axis per unit energy, positive when the photon turns the same way as the disk.
// Matter coming toward the viewer has b_axial > 0 and is blue-shifted.
inline double redshift_factor(double r, double r_obs, double b_axial) {
  double omega = std::sqrt(0.5 / (r * r * r));  // orbital angular velocity in coordinate time
  double den = std::max(0.02, 1.0 - omega * b_axial);
  return std::sqrt(std::max(1e-4, 1.0 - 1.5 / r)) / (std::sqrt(std::max(1e-6, 1.0 - 1.0 / r_obs)) * den);
}

inline void rk4_step(double& u, double& v, double h) {
  auto f = [](double x) { return -x + 1.5 * x * x; };
  double k1u = v, k1v = f(u);
  double k2u = v + 0.5 * h * k1v, k2v = f(u + 0.5 * h * k1u);
  double k3u = v + 0.5 * h * k2v, k3v = f(u + 0.5 * h * k2u);
  double k4u = v + h * k3v, k4v = f(u + h * k3u);
  u += h / 6.0 * (k1u + 2 * k2u + 2 * k3u + k4u);
  v += h / 6.0 * (k1v + 2 * k2v + 2 * k3v + k4v);
}

struct Trace {
  bool captured = false;
  double phi = 0;     // angle swept when the ray crossed the horizon, or its direction at infinity
  double u_max = 0;   // largest u = rs / r reached; 1 / u_max is the closest approach
  double u_stop = 0;  // u at phi_stop, if the ray got that far (negative if it had already ended)
};

// The reference integrator: fourth-order Runge-Kutta from (u, du/dphi) until the ray reaches the
// horizon (u = 1) or infinity (u = 0). If phi_stop >= 0 the value of u there is reported too.
inline Trace trace_uv(double u, double v, double h = 1e-3, double phi_stop = -1.0) {
  Trace tr;
  tr.u_max = u;
  tr.u_stop = -1;
  double phi = 0;
  bool want = phi_stop >= 0;
  if (want && phi_stop == 0) { tr.u_stop = u; want = false; }
  for (long guard = 0; guard < 50000000; ++guard) {
    double step = std::min(h, 0.01 / (std::fabs(v) + 1e-300));
    bool last = false;
    if (want && phi + step >= phi_stop) { step = phi_stop - phi; last = true; }
    double u0 = u;
    rk4_step(u, v, step);
    tr.u_max = std::max(tr.u_max, u);
    if (u >= 1.0 || u <= 0.0) {
      double edge = u >= 1.0 ? 1.0 : 0.0;
      double f = (edge - u0) / (u - u0);
      tr.captured = u >= 1.0;
      tr.phi = phi + step * f;
      tr.u_max = std::min(tr.u_max, 1.0);
      return tr;
    }
    phi += step;
    if (last) { tr.u_stop = u; want = false; }
  }
  tr.phi = phi;
  return tr;
}

// A ray from radius r0 at angle alpha from the direction to the hole.
inline Trace trace(double r0, double alpha, double h = 1e-3, double phi_stop = -1.0) {
  double u0 = 1.0 / r0, s = std::sin(alpha);
  if (s < 1e-12) {
    Trace tr;
    tr.captured = std::cos(alpha) > 0;
    tr.u_max = tr.captured ? 1.0 : u0;
    tr.u_stop = -1;
    return tr;
  }
  return trace_uv(u0, u0 * std::sqrt(1.0 - u0) * std::cos(alpha) / s, h, phi_stop);
}

// Total bending of a ray that comes in from infinity with impact parameter b and leaves again.
// Returns infinity if the ray is captured.
inline double deflection(double b, double h = 1e-3) {
  Trace tr = trace_uv(1e-12, 1.0 / b, h);
  return tr.captured ? std::numeric_limits<double>::infinity() : tr.phi - PI_D;
}

// ---------------------------------------------------------------------------------------------
// The path table for one camera radius
// ---------------------------------------------------------------------------------------------
// Rows are values of alpha, columns are steps of phi. Each entry holds u * sin(alpha) and its phi
// derivative; the factor sin(alpha) makes the entries vary gently from row to row. Rows crowd
// toward the critical angle with spacing that shrinks geometrically, because the number of turns a
// ray makes grows with the logarithm of its distance from that angle.
struct PathTable {
  double r0 = 0, u0 = 0, alpha_c = 0;
  double d0c = 0, d0e = 0;          // width of the fine zone on the captured and escaping sides
  double dx = 0.02;                 // log spacing of rows inside the fine zones
  int n_cf = 192, n_near = 800, n_ef = 640;
  int rows_c = 0, rows_e = 0;       // captured-side rows come first, then escaping-side rows
  int cols = 0;
  double dphi = 0, phi_max = 0;
  std::vector<double> alpha;        // per row
  std::vector<float> phi_end;       // per row: angle at the horizon, or the direction at infinity
  std::vector<float> w, dw;         // rows * cols
  int rows() const { return rows_c + rows_e; }
};

struct RowRef {
  int row = 0;          // blend rows `row` and `row + 1`
  float f = 0;
  bool escaped = false;
};

inline PathTable build_table(double r0, int orders = 5) {
  PathTable T;
  T.r0 = std::max(r0, 1.0001);
  T.u0 = 1.0 / T.r0;
  T.alpha_c = shadow_angle(T.r0);
  T.d0c = std::min(0.2, 0.5 * T.alpha_c);
  T.d0e = std::min(0.2, 0.5 * (PI_D - T.alpha_c));
  T.rows_c = T.n_cf + T.n_near + 1;
  T.rows_e = T.n_near + T.n_ef + 1;
  const int per_pi = 48;
  T.cols = std::max(1, orders) * per_pi + 1;
  T.dphi = PI_D / per_pi;
  T.phi_max = T.dphi * (T.cols - 1);
  int R = T.rows();
  T.alpha.resize((size_t)R);
  T.phi_end.resize((size_t)R);
  T.w.resize((size_t)R * T.cols);
  T.dw.resize((size_t)R * T.cols);
  for (int i = 0; i < R; ++i) {
    double a;
    if (i < T.rows_c) {
      int c = i;
      if (c <= T.n_cf) a = (T.alpha_c - T.d0c) * c / T.n_cf;
      else a = T.alpha_c - T.d0c * std::exp(-(c - T.n_cf) * T.dx);
    } else {
      int e = i - T.rows_c;
      if (e <= T.n_near) a = T.alpha_c + T.d0e * std::exp(-(T.n_near - e) * T.dx);
      else a = T.alpha_c + T.d0e + (PI_D - T.alpha_c - T.d0e) * (e - T.n_near) / T.n_ef;
    }
    T.alpha[(size_t)i] = std::min(std::max(a, 1e-7), PI_D - 1e-7);
  }
  parallel_for(0, R, [&](int i, int) {
    double a = T.alpha[(size_t)i], sa = std::sin(a), ca = std::cos(a);
    double u = T.u0, v = T.u0 * std::sqrt(1.0 - T.u0) * ca / sa;
    float* w = &T.w[(size_t)i * T.cols];
    float* dw = &T.dw[(size_t)i * T.cols];
    w[0] = (float)(u * sa);
    dw[0] = (float)(v * sa);
    double end = -1;   // angle at which the ray ended
    int after = -1;    // table columns written since the ray ended
    bool frozen = false;
    for (int c = 1; c < T.cols; ++c) {
      if (!frozen) {
        int n = (int)std::min(4096.0, std::max(8.0, std::ceil(std::fabs(v) * T.dphi / 0.02)));
        double h = T.dphi / n, phi = T.dphi * (c - 1);
        for (int k = 0; k < n; ++k) {
          double u_prev = u;
          rk4_step(u, v, h);
          if (end < 0 && (u >= 1.0 || u <= 0.0)) {
            double edge = u >= 1.0 ? 1.0 : 0.0;
            end = phi + h * (k + (edge - u_prev) / (u - u_prev));
            after = 0;
          }
          // Past the horizon the equation blows up; stop before it does.
          if (u > 2.0) { u = 2.0; v = 0; frozen = true; break; }
          if (u < -1.0) { u = -1.0; v = 0; frozen = true; break; }
        }
        // Two columns beyond the end are kept as the smooth continuation of the path, so that a
        // neighbouring row which ends a little later can still be blended with this one.
        if (after >= 0 && ++after > 2) { v = 0; frozen = true; }
      }
      w[c] = (float)(u * sa);
      dw[c] = (float)(v * sa);
    }
    if (end < 0) {
      // The ray is still circling at the end of the table. Follow it to its end without storing.
      Trace tr = trace_uv(u, v, T.dphi / 8);
      end = T.phi_max + tr.phi;
    }
    T.phi_end[(size_t)i] = (float)end;
  }, 16);
  return T;
}

inline RowRef find_row(const PathTable& T, double alpha) {
  RowRef rr;
  if (alpha < T.alpha_c) {
    double d = T.alpha_c - alpha, cf;
    if (d >= T.d0c) cf = alpha / (T.alpha_c - T.d0c) * T.n_cf;
    else cf = T.n_cf + std::log(T.d0c / d) / T.dx;
    cf = std::min(std::max(cf, 0.0), (double)(T.rows_c - 1));
    int i = std::min((int)cf, T.rows_c - 2);
    rr.row = i;
    rr.f = (float)(cf - i);
  } else {
    double d = alpha - T.alpha_c, ef;
    if (d <= T.d0e) ef = d > 0 ? T.n_near - std::log(T.d0e / d) / T.dx : 0.0;
    else ef = T.n_near + (d - T.d0e) / (PI_D - T.alpha_c - T.d0e) * T.n_ef;
    ef = std::min(std::max(ef, 0.0), (double)(T.rows_e - 1));
    int i = std::min((int)ef, T.rows_e - 2);
    rr.row = T.rows_c + i;
    rr.f = (float)(ef - i);
    rr.escaped = true;
  }
  return rr;
}

// u = rs / r along the ray at angle phi, with its derivatives in phi and in alpha. Cubic in phi,
// linear between rows. A value <= 0 means the ray has already left; >= 1 means it has fallen in.
inline void path_at(const PathTable& T, const RowRef& rr, double sin_a, double cos_a, double phi, double& u, double& du_dphi,
                    double& du_dalpha) {
  double x = std::min(std::max(phi / T.dphi, 0.0), (double)(T.cols - 1) - 1e-9);
  int c = (int)x;
  float s = (float)(x - c), s2 = s * s, dp = (float)T.dphi;
  float h00 = (1 + 2 * s) * (1 - s) * (1 - s), h10 = s * (1 - s) * (1 - s), h01 = s2 * (3 - 2 * s), h11 = s2 * (s - 1);
  const float* w0 = &T.w[(size_t)rr.row * T.cols + c];
  const float* d0 = &T.dw[(size_t)rr.row * T.cols + c];
  const float* w1 = w0 + T.cols;
  const float* d1 = d0 + T.cols;
  float a = h00 * w0[0] + h10 * dp * d0[0] + h01 * w0[1] + h11 * dp * d0[1];
  float b = h00 * w1[0] + h10 * dp * d1[0] + h01 * w1[1] + h11 * dp * d1[1];
  float da = d0[0] + (d0[1] - d0[0]) * s, db = d1[0] + (d1[1] - d1[0]) * s;
  double inv = 1.0 / std::max(sin_a, 1e-7);
  u = (a + (b - a) * rr.f) * inv;
  du_dphi = (da + (db - da) * rr.f) * inv;
  double span = T.alpha[(size_t)rr.row + 1] - T.alpha[(size_t)rr.row];
  du_dalpha = ((b - a) / span - u * cos_a) * inv;
}

// The fast method as a function, for tests and for anyone who wants the numbers: u at angle phi
// along the ray that leaves the table's radius at angle alpha.
inline double fast_u(const PathTable& T, double alpha, double phi) {
  RowRef rr = find_row(T, alpha);
  double u, a, b;
  path_at(T, rr, std::sin(alpha), std::cos(alpha), phi, u, a, b);
  return u;
}
// Whether that ray escapes, and the angle at which it ends (see Trace::phi).
inline bool fast_end(const PathTable& T, double alpha, double& phi_end, double* dphi_dalpha = nullptr) {
  RowRef rr = find_row(T, alpha);
  double p0 = T.phi_end[(size_t)rr.row], p1 = T.phi_end[(size_t)rr.row + 1];
  phi_end = p0 + (p1 - p0) * rr.f;
  if (dphi_dalpha) *dphi_dalpha = (p1 - p0) / (T.alpha[(size_t)rr.row + 1] - T.alpha[(size_t)rr.row]);
  return rr.escaped;
}

// Tables are a pure function of (radius, orders), so the most recent one is kept for the next frame.
inline std::shared_ptr<const PathTable> table_for(double r0, int orders) {
  static std::mutex m;
  static std::shared_ptr<const PathTable> last;
  {
    std::lock_guard<std::mutex> lock(m);
    if (last && last->r0 == std::max(r0, 1.0001) && last->cols == std::max(1, orders) * 48 + 1) return last;
  }
  auto t = std::make_shared<const PathTable>(build_table(r0, orders));
  std::lock_guard<std::mutex> lock(m);
  last = t;
  return t;
}

// ---------------------------------------------------------------------------------------------
// What to draw
// ---------------------------------------------------------------------------------------------
struct Disk {
  bool on = true;
  float r_in = 3.0f;          // inner edge in rs; 3 is the innermost stable orbit
  float r_out = 12.0f;        // outer edge in rs
  float soft_in = 0.35f;      // width of the inner fade, rs
  float soft_out = 3.5f;      // width of the outer fade, rs
  float temperature = 5800;   // kelvin at the inner edge, before any shift
  float temp_falloff = 0.75f; // temperature goes as r^-temp_falloff (0.75 for a standard thin disk)
  float brightness = 1.7f;    // radiance near the inner edge, scene-linear
  float falloff = 1.4f;       // brightness goes as r^-falloff
  float opacity = 0.96f;      // how much the densest parts hide what is behind them
  // Strength of Doppler shift, beaming and gravitational redshift. 1 is physical: the approaching
  // side is far brighter and bluer than the receding side. 0 gives the symmetric film look.
  float relativity = 0.6f;
  float beaming = 4.0f;       // brightness goes as (frequency shift)^beaming; 4 for total radiance
  float period = 14.0f;       // seconds for one orbit at the inner edge; outer parts orbit slower (Kepler)
  int spin = 1;               // +1 turns counter-clockwise seen from the tip of the axis, -1 the other way
  float streaks = 1.0f;       // amount of turbulent structure, 0 is a smooth disk
  uint32_t seed = 7;
};

struct Stars {
  bool on = true;
  float cell_deg = 0.8f;      // the sky is cut into cells this wide, about two stars in each
  float brightness = 1.0f;
  float size_px = 0.75f;      // blur of a star in pixels; below about 0.6 they begin to twinkle
  float disc_px = 0.3f;       // apparent size of the star itself in pixels: sets how long lensed arcs grow
  float band = 1.0f;          // strength of the faint galactic band, 0 removes it
  Vec3 band_normal{0.42f, 0.87f, 0.25f}; // pole of the galactic plane
  uint32_t seed = 11;
};

struct Sphere {
  Vec3 centre{0, 0, 0};       // world position
  float radius = 1;           // world units
  Vec3 color{0.5f, 0.5f, 0.55f};
  Vec3 emission{0, 0, 0};
};

struct Config {
  Vec3 center{0, 0, 0};       // world position of the hole
  float rs = 1.0f;            // Schwarzschild radius in world units
  Vec3 axis{0, 1, 0};         // normal of the disk plane
  Disk disk;
  Stars stars;
  // Optional sky. Receives the direction a ray leaves in, after bending, and returns radiance.
  // It is point-sampled, so it should be smooth. Added to the stars; turn stars.on off to replace them.
  std::function<Vec3(Vec3 dir)> background;
  std::vector<Sphere> spheres;      // drawn with ids 2, 3, ...
  Vec3 light_dir{0.3f, 0.4f, 0.85f}; // direction toward the light that shades the spheres
  float light = 2.5f;                // its irradiance
  float disk_light = 1.0f;           // how strongly the disk lights the spheres
  int orders = 5;                   // disk-plane crossings followed per ray: 1 direct, 2 adds the lensed images, 3+ the photon ring
  float exposure = 1.0f;            // multiplies everything
  float fps = 24;                   // used only to keep fast texture from strobing when there is no shutter
  Vec3 guide_disk{0.95f, 0.55f, 0.15f}, guide_sky{0.05f, 0.06f, 0.10f};
};

// ---------------------------------------------------------------------------------------------
// Small tools: colour of a black body from a table, and smooth noise
// ---------------------------------------------------------------------------------------------
inline Vec3 blackbody_fast(float kelvin) {
  static const std::vector<Vec3> lut = [] {
    std::vector<Vec3> t(257);
    for (int i = 0; i <= 256; ++i) t[(size_t)i] = blackbody(800.0f * std::pow(50.0f, i / 256.0f));
    return t;
  }();
  float x = std::log(clampf(kelvin, 800.0f, 39999.0f) / 800.0f) * (256.0f / 3.912023f);
  int i = clampi((int)x, 0, 255);
  return lerp(lut[(size_t)i], lut[(size_t)i + 1], x - (float)i);
}

inline float noise3(Vec3 p, uint32_t seed) {
  float fx = std::floor(p.x), fy = std::floor(p.y), fz = std::floor(p.z);
  int ix = (int)fx, iy = (int)fy, iz = (int)fz;
  float x = p.x - fx, y = p.y - fy, z = p.z - fz;
  x = x * x * (3 - 2 * x); y = y * y * (3 - 2 * y); z = z * z * (3 - 2 * z);
  uint32_t hx[2] = {hash_combine(seed, (uint32_t)ix), hash_combine(seed, (uint32_t)(ix + 1))};
  uint32_t hxy[2][2];
  for (int a = 0; a < 2; ++a)
    for (int b = 0; b < 2; ++b) hxy[a][b] = hash_combine(hx[a], (uint32_t)(iy + b));
  auto h = [&](int a, int b, int c) { return u01(hash_combine(hxy[a][b], (uint32_t)(iz + c))); };
  float a = lerp(lerp(h(0, 0, 0), h(1, 0, 0), x), lerp(h(0, 1, 0), h(1, 1, 0), x), y);
  float b = lerp(lerp(h(0, 0, 1), h(1, 0, 1), x), lerp(h(0, 1, 1), h(1, 1, 1), x), y);
  return lerp(a, b, z) * 2 - 1;
}

// ---------------------------------------------------------------------------------------------
// The disk
// ---------------------------------------------------------------------------------------------
// Everything about the disk that does not change during a frame.
struct DiskPrep {
  Disk d;
  float omega_in = 0;       // angular speed at the inner edge, radians per second of story time
  double time = 0;          // story time used for the texture
  float smear = 0;          // seconds over which fast texture is averaged
  int n = 2048;
  float cell = 0;
  std::vector<float> cov, bri;  // running integrals of coverage and of brightness over radius
};

inline DiskPrep prepare_disk(const Disk& in, double time, float smear) {
  DiskPrep P;
  P.d = in;
  Disk& d = P.d;
  d.r_in = std::max(d.r_in, 1.6f);
  d.r_out = std::max(d.r_out, d.r_in + 0.1f);
  d.soft_in = clampf(d.soft_in, 1e-3f, d.r_out - d.r_in);
  d.soft_out = clampf(d.soft_out, 1e-3f, d.r_out - d.r_in);
  P.omega_in = TAU / std::max(1e-3f, d.period);
  P.time = time;
  P.smear = smear;
  P.cell = (d.r_out - d.r_in) / P.n;
  P.cov.assign((size_t)P.n + 1, 0.0f);
  P.bri.assign((size_t)P.n + 1, 0.0f);
  double ac = 0, ab = 0;
  for (int i = 0; i < P.n; ++i) {
    for (int k = 0; k < 4; ++k) {
      float r = d.r_in + (i + (k + 0.5f) / 4) * P.cell;
      float e = smoothstep(d.r_in, d.r_in + d.soft_in, r) * (1.0f - smoothstep(d.r_out - d.soft_out, d.r_out, r));
      ac += e * P.cell / 4;
      ab += e * std::pow(r / d.r_in, -d.falloff) * P.cell / 4;
    }
    P.cov[(size_t)i + 1] = (float)ac;
    P.bri[(size_t)i + 1] = (float)ab;
  }
  return P;
}

inline float running(const std::vector<float>& t, float x) {  // x in table cells
  x = clampf(x, 0.0f, (float)(t.size() - 1));
  int i = std::min((int)x, (int)t.size() - 2);
  return t[(size_t)i] + (t[(size_t)i + 1] - t[(size_t)i]) * (x - (float)i);
}

// Streaks. The disk is cut into rings; each ring carries a random pattern around its circumference
// and turns rigidly at the orbital speed of its own radius, so neighbouring rings slide past each
// other the way sheared gas does. A point blends the two rings it lies between. Five sizes of ring
// are summed. Because every ring is a plain function of time, any frame can be drawn on its own and
// the pattern never winds up. fr and ft are the size of the pixel on the disk (radial, and along
// the orbit, in rs); a layer finer than that is faded out instead of being allowed to alias.
// Returns the signal in `sum` and the summed squared amplitudes in `var`, which the caller uses to
// keep the mean brightness the same whether the detail is resolved or filtered away.
inline void disk_streaks(const DiskPrep& P, float r, float turns, float fr, float ft, float& sum, float& var) {
  struct Layer { float ring; int m; float amp; };
  static const Layer layers[5] = {{1.9f, 5, 0.34f}, {0.62f, 11, 0.30f}, {0.21f, 23, 0.27f}, {0.075f, 48, 0.22f}, {0.027f, 96, 0.16f}};
  sum = 0;
  var = 0;
  for (int o = 0; o < 5; ++o) {
    const Layer& L = layers[o];
    float arc = TAU * r / (float)L.m;
    float fade = (1.0f - smoothstep(0.4f, 1.3f, fr / L.ring)) * (1.0f - smoothstep(0.4f, 1.3f, ft / arc));
    if (fade <= 0) continue;
    float x = r / L.ring, fx = std::floor(x);
    int j = (int)fx;
    float sx = x - fx;
    sx = sx * sx * (3 - 2 * sx);
    float val[2];
    for (int k = 0; k < 2; ++k) {
      int ring = j + k;
      float rr = std::max((float)ring * L.ring, 0.5f * P.d.r_in);
      float q = rr / P.d.r_in;
      double om = P.omega_in / (q * std::sqrt(q));
      double a = ((double)turns - P.d.spin * om * P.time / (double)TAU) * L.m;
      a -= std::floor(a / L.m) * L.m;
      int i0 = (int)a;
      float fa = (float)(a - i0);
      fa = fa * fa * (3 - 2 * fa);
      uint32_t s = hash_combine(P.d.seed * 977u + (uint32_t)o, (uint32_t)ring);
      float v0 = u01(hash_combine(s, (uint32_t)(i0 % L.m))), v1 = u01(hash_combine(s, (uint32_t)((i0 + 1) % L.m)));
      val[k] = v0 + (v1 - v0) * fa;
    }
    float nz = (val[0] + (val[1] - val[0]) * sx) * 2 - 1;
    sum += L.amp * fade * nz;
    var += L.amp * L.amp * fade * fade;
  }
}

// ---------------------------------------------------------------------------------------------
// The sky
// ---------------------------------------------------------------------------------------------
struct StarPrep {
  Stars s;
  int bands = 150;
  float delta = 0;                 // band height, radians
  std::vector<int> cells;          // cells per band
  float sig_px = 0, sig_star = 0;  // blur of the pixel and of the star, radians
  float flux = 0;                  // solid angle that turns a star's brightness into flux
  Vec3 pole, core;
  Vec3 mean;                       // radiance of the whole field averaged out
};

inline float band_profile(const StarPrep& S, Vec3 e) {
  float sl = dot(e, S.pole);
  return std::exp(-sl * sl / (0.24f * 0.24f));
}

inline StarPrep prepare_stars(const Stars& in, float pixel_angle) {
  StarPrep S;
  S.s = in;
  float cell = radians(clampf(in.cell_deg, 0.25f, 10.0f));
  S.bands = std::max(4, (int)std::lround(PI / cell));
  S.delta = PI / (float)S.bands;
  S.cells.resize((size_t)S.bands);
  for (int i = 0; i < S.bands; ++i) {
    float lat = -PI / 2 + ((float)i + 0.5f) * S.delta;
    S.cells[(size_t)i] = std::max(1, (int)std::lround(TAU * std::cos(lat) / S.delta));
  }
  S.sig_px = std::max(0.3f, in.size_px) * pixel_angle;
  S.sig_star = std::max(0.02f, in.disc_px) * pixel_angle;
  S.flux = TAU * (S.sig_px * S.sig_px + S.sig_star * S.sig_star);
  S.pole = normalize(in.band_normal);
  if (length2(S.pole) == 0) S.pole = Vec3(0, 1, 0);
  S.core = Onb(S.pole).t;
  // On average 1.8 stars per cell with a mean brightness factor of about 5.6 (see star_field).
  S.mean = Vec3(1.0f, 0.95f, 0.9f) * (1.8f / (S.delta * S.delta) * 5.6f * 0.004f * in.brightness * S.flux);
  return S;
}

// Radiance of the star field toward direction e. The pixel's footprint on the sky is an ellipse with
// standard deviations sr along er and st along et (unit tangents at e, radians). A star is a small
// Gaussian; seen through the footprint it stays a Gaussian, which is what makes a lensed star stretch
// into an arc and brighten, without ever becoming smaller than a pixel on screen.
inline Vec3 star_field(const StarPrep& S, Vec3 e, Vec3 er, Vec3 et, float jr, float jt) {
  float sr = std::sqrt(S.sig_star * S.sig_star + jr * jr * S.sig_px * S.sig_px);
  float st = std::sqrt(S.sig_star * S.sig_star + jt * jt * S.sig_px * S.sig_px);
  float cap = S.delta / 3.0f;
  float big = std::max(sr, st);
  float richness = lerp(0.35f, 1.7f, band_profile(S, e));
  // A footprint wider than a cell holds many stars: show their average instead of looking them up.
  float resolved = 1.0f - smoothstep(0.5f * cap, cap, big);
  Vec3 out = S.mean * (richness * (1.0f - resolved));
  if (resolved <= 0) return out;
  float sr_c = std::min(sr, cap), st_c = std::min(st, cap);
  float y = clampf(e.y, -1.0f, 1.0f);
  float cl = std::max(1e-4f, std::sqrt(1 - y * y));
  float lat = std::asin(y), lon = std::atan2(e.z, e.x);
  Vec3 east = Vec3(-e.z, 0, e.x) / cl, north = cross(east, e);
  float ae = dot(er, east), an = dot(er, north), be = dot(et, east), bn = dot(et, north);
  float reach = std::min(3.0f * std::max(sr_c, st_c), S.delta);
  int i0 = clampi((int)std::floor((lat - reach + PI / 2) / S.delta), 0, S.bands - 1);
  int i1 = clampi((int)std::floor((lat + reach + PI / 2) / S.delta), 0, S.bands - 1);
  Vec3 sum(0);
  for (int i = i0; i <= i1; ++i) {
    int M = S.cells[(size_t)i];
    float cw = TAU / (float)M;
    float lo = -PI / 2 + (float)i * S.delta;
    float cb = std::max(0.02f, std::min(std::cos(lo), std::cos(lo + S.delta)));
    float rl = reach / cb;
    int j0 = 0, j1 = M - 1;
    if (2 * rl < TAU - cw) {
      j0 = (int)std::floor((lon + PI - rl) / cw);
      j1 = (int)std::floor((lon + PI + rl) / cw);
      if (j1 - j0 >= M) { j0 = 0; j1 = M - 1; }
    }
    for (int j = j0; j <= j1; ++j) {
      int jw = ((j % M) + M) % M;
      uint32_t hc = hash_combine(hash_combine(S.s.seed, (uint32_t)i), (uint32_t)jw);
      for (uint32_t k = 0; k < 3; ++k) {
        uint32_t h = hash_combine(hc, k);
        if ((h & 0xffffu) > 39321u) continue;  // four slots in ten are empty, so the field clumps like a real one
        float lat_s = lo + u01(hash32(h ^ 0x2c1b3c6du)) * S.delta;
        float dn = lat_s - lat;
        if (std::fabs(dn) > reach) continue;
        float lon_s = -PI + ((float)jw + u01(hash32(h ^ 0x1234567u))) * cw;
        float de = lon_s - lon;
        if (de > PI) de -= TAU;
        if (de < -PI) de += TAU;
        de *= cl;
        float dr = (de * ae + dn * an) / sr_c, dt = (de * be + dn * bn) / st_c;
        float q = dr * dr + dt * dt;
        if (q > 12.0f) continue;
        // Brightness follows a power law, like real star counts: many faint stars, a few bright ones.
        float u3 = std::max(u01(hash32(h ^ 0x9e3779b9u)), 1e-6f);
        float f = std::min(std::pow(u3, -0.9f), 600.0f);
        float u4 = u01(hash32(h ^ 0x51ed270bu));
        Vec3 col = lerp(blackbody_fast(3300.0f + 9500.0f * u4), Vec3(1.0f), 0.25f);
        sum += col * (f * std::exp(-0.5f * q));
      }
    }
  }
  float norm = 0.004f * S.s.brightness * S.flux / (TAU * sr * st);
  return out + sum * (norm * richness * resolved);
}

// The faint band of unresolved stars and dust. foot is the footprint on the sky in radians.
inline Vec3 galactic_band(const StarPrep& S, Vec3 e, float foot) {
  float b = band_profile(S, e);
  if (b < 0.004f || S.s.band <= 0) return Vec3(0);
  float toward = dot(e, S.core);
  float dust = 0, amp = 0.55f, freq = 3.5f;
  for (int o = 0; o < 3; ++o) {
    float fade = 1.0f - smoothstep(0.25f, 1.0f, foot * freq);
    if (fade > 0) dust += amp * fade * noise3(e * freq + Vec3(7.3f, 1.1f, 4.7f), S.s.seed + 31u * (uint32_t)o);
    amp *= 0.55f; freq *= 2.3f;
  }
  float glow = b * (0.55f + 0.9f * std::exp(-(1.0f - toward) * 2.5f)) * std::max(0.0f, 1.0f + 1.1f * dust);
  Vec3 tint = lerp(Vec3(0.62f, 0.72f, 1.0f), Vec3(1.0f, 0.82f, 0.62f), saturate(0.5f + 0.6f * toward));
  return tint * (0.016f * S.s.band * S.s.brightness * glow);
}

// ---------------------------------------------------------------------------------------------
// One ray
// ---------------------------------------------------------------------------------------------
struct View {
  Vec3 pos, right, up, fwd;   // camera position relative to the hole in rs, and its axes
  float half_w = 0, half_h = 0;
  Vec2 shift;
};

inline View make_view(const Camera& cam, float aspect, Vec3 center, float rs) {
  View v;
  cam.basis(v.right, v.up, v.fwd);
  v.pos = (cam.pos - center) / rs;
  v.half_w = cam.sensor_mm / (2.0f * cam.focal_mm);
  v.half_h = v.half_w / aspect;
  v.shift = cam.shift;
  return v;
}
inline View mix_view(const View& a, const View& b, float t) {
  View v = a;
  v.pos = lerp(a.pos, b.pos, t);
  v.right = normalize(lerp(a.right, b.right, t));
  v.up = normalize(lerp(a.up, b.up, t));
  v.fwd = normalize(lerp(a.fwd, b.fwd, t));
  v.half_w = lerp(a.half_w, b.half_w, t);
  v.half_h = lerp(a.half_h, b.half_h, t);
  v.shift = lerp(a.shift, b.shift, t);
  return v;
}

struct Ctx {
  const Config* cfg = nullptr;
  const PathTable* table = nullptr;
  DiskPrep disk;
  StarPrep stars;
  Vec3 axis, ex, ez;      // disk normal and two axes in its plane
  float pixel = 0;        // angle of one pixel at the centre of the frame, radians
  std::vector<Sphere> spheres;  // centres relative to the hole, in rs
  Vec3 light_dir;
};

struct Hit {
  Vec3 color{0, 0, 0};
  int id = 0;             // 0 sky or hole, 1 disk, 2+ spheres
  float depth = INF;      // straight-line distance to the first thing seen, in rs
  Vec3 normal{0, 0, 0};
  bool hole = false;      // the ray fell in without meeting anything opaque
};

// Follows one ray from `pos` (relative to the hole, in rs) in unit direction d and returns what it sees.
// `pixel` is the angle one pixel covers there; `flat` asks for guide colours and skips the sky.
inline Hit shade_ray(const Ctx& C, Vec3 pos, Vec3 d, float pixel, bool flat = false) {
  Hit out;
  const PathTable& T = *C.table;
  const Config& cfg = *C.cfg;
  float r0 = length(pos);
  Vec3 n = pos / r0;
  double cos_a = -(double)dot(d, n);
  Vec3 tv = d + n * (float)cos_a;
  double sin_a = length(tv);
  Vec3 t = sin_a > 1e-9 ? tv / (float)sin_a : Onb(n).t;
  Vec3 wn = cross(n, t);
  double alpha = std::atan2(sin_a, cos_a);
  RowRef rr = find_row(T, alpha);
  float nA = dot(n, C.axis), tA = dot(t, C.axis), wA = dot(wn, C.axis);
  double phi1 = std::atan2(-(double)nA, (double)tA);
  while (phi1 < 1e-4) phi1 += PI_D;  // the crossing at the camera itself does not count
  double b = sin_a / (T.u0 * std::sqrt(1.0 - T.u0));
  float trans = 1.0f;
  float dbeta = pixel / (float)std::max(sin_a, 1e-4);
  float phib = nA * wA / std::max(1e-9f, nA * nA + tA * tA);

  // Spheres: walk the bent path in short straight pieces and test each piece. Only the stretch of
  // the path that faces the sphere is walked: seen from the hole, the sphere covers a small range
  // of the angle phi in the ray's plane, once per turn.
  float sphere_phi = INF;
  int sphere_i = -1;
  Vec3 sphere_p, sphere_n;
  for (size_t si = 0; si < C.spheres.size(); ++si) {
    const Sphere& sp = C.spheres[si];
    float off = dot(sp.centre, wn);
    if (std::fabs(off) >= sp.radius) continue;  // the ray's plane misses it
    float cn = dot(sp.centre, n), ct = dot(sp.centre, t);
    float rho = std::sqrt(cn * cn + ct * ct), rin = std::sqrt(sp.radius * sp.radius - off * off);
    double lim = std::min({(double)T.phi_end[(size_t)rr.row] + 0.2, T.phi_max - 1e-6, (double)sphere_phi});
    double mid = std::atan2((double)ct, (double)cn), half = rho > rin * 1.001f ? std::asin((double)(rin / rho)) : PI_D;
    bool found = false;
    for (int wind = -1; wind <= 2 && !found; ++wind) {
      double a = std::max(0.0, mid - half + 2 * PI_D * wind), bnd = std::min(lim, mid + half + 2 * PI_D * wind);
      if (a >= bnd) continue;
      int steps = std::max(3, (int)std::ceil((bnd - a) / (PI_D / 96)));
      double step = (bnd - a) / steps, u, a1, a2;
      Vec3 prev = pos;
      if (a > 0) {
        path_at(T, rr, sin_a, cos_a, a, u, a1, a2);
        if (u >= 1.0 || u <= 1e-5) continue;
        prev = (n * (float)std::cos(a) + t * (float)std::sin(a)) * (float)(1.0 / u);
      }
      for (int k = 1; k <= steps; ++k) {
        double phi = a + step * k;
        path_at(T, rr, sin_a, cos_a, phi, u, a1, a2);
        if (u >= 1.0) break;
        bool gone = u <= 1e-5;
        Vec3 dir = n * (float)std::cos(phi) + t * (float)std::sin(phi);
        Vec3 cur = gone ? prev + dir * 1e5f : dir * (float)(1.0 / u);
        Vec3 seg = cur - prev, oc = prev - sp.centre;
        float A = dot(seg, seg), B = dot(oc, seg), Cq = dot(oc, oc) - sp.radius * sp.radius;
        float disc = B * B - A * Cq;
        if (disc > 0 && A > 0) {
          float sroot = (-B - std::sqrt(disc)) / A;
          if (sroot >= 0 && sroot <= 1) {
            sphere_phi = (float)(phi - step * (1 - sroot));
            sphere_i = (int)si;
            sphere_p = prev + seg * sroot;
            sphere_n = normalize(sphere_p - sp.centre);
            found = true;
            break;
          }
        }
        if (gone) break;
        prev = cur;
      }
    }
  }

  if (cfg.disk.on) {
    const Disk& D = C.disk.d;
    for (int k = 0; k < cfg.orders; ++k) {
      double phi = phi1 + k * PI_D;
      if (phi >= T.phi_max - 1e-6 || phi > sphere_phi) break;
      double u, up, ua;
      path_at(T, rr, sin_a, cos_a, phi, u, up, ua);
      if (u <= 1e-7 || u >= 1.0) break;
      float r = (float)(1.0 / u);
      // Size of the pixel on the disk: along the radius, and along the orbit.
      float sp = (float)std::sin(phi), cp = (float)std::cos(phi);
      float dr_a = r * r * (float)ua * pixel, dr_b = r * r * (float)up * phib * dbeta;
      float fr = std::sqrt(dr_a * dr_a + dr_b * dr_b);
      float ft = r * std::sqrt(phib * phib + sp * sp) * dbeta;
      float fr_e = std::max(fr, 2.0f * C.disk.cell);
      float lo = (r - 0.5f * fr_e - D.r_in) / C.disk.cell, hi = (r + 0.5f * fr_e - D.r_in) / C.disk.cell;
      float cov = (running(C.disk.cov, hi) - running(C.disk.cov, lo)) / fr_e;
      if (cov <= 1e-5f) continue;
      float bri = (running(C.disk.bri, hi) - running(C.disk.bri, lo)) / fr_e;
      Vec3 e = n * cp + t * sp;
      if (out.id == 0 && (cov * D.opacity > 0.12f)) {
        out.id = 1;
        out.depth = length(e * r - pos);
        out.normal = nA >= 0 ? C.axis : -C.axis;
      }
      if (flat) {
        if (out.id != 1) continue;
        out.color = cfg.guide_disk;
        return out;
      }
      float rc = clampf(r, D.r_in, D.r_out);
      float q = rc / D.r_in;
      // Frequency shift from the orbital motion and from climbing out of the well.
      double g = redshift_factor(rc, T.r0, -D.spin * b * (double)wA);
      float ge = std::exp(clampf(D.relativity, 0.0f, 1.0f) * (float)std::log(g));
      float turns = std::atan2(dot(e, C.ez), dot(e, C.ex)) * (1.0f / TAU);
      float sum = 0, var = 0;
      if (D.streaks > 0) {
        float speed = C.disk.omega_in / (q * std::sqrt(q)) * rc;  // rs per second along the orbit
        disk_streaks(C.disk, rc, turns, fr_e, ft + speed * C.disk.smear, sum, var);
        sum *= D.streaks;
        var *= D.streaks * D.streaks;
      }
      const float kappa = 1.9f;
      float tex = std::exp(kappa * sum - 0.5f * kappa * kappa * var * 0.2f);
      float temp = D.temperature * std::pow(q, -D.temp_falloff) * ge * (1.0f + 0.10f * sum);
      float gain = std::pow(ge, D.beaming);
      float a = saturate(D.opacity * cov * saturate(0.9f + 0.9f * sum));
      Vec3 emit = blackbody_fast(temp) * (D.brightness * bri * tex * gain);
      out.color += emit * trans;
      trans *= 1.0f - a;
      if (trans < 0.003f) { trans = 0; break; }
    }
  }
  if (flat && out.id == 0 && sphere_i < 0) {
    out.hole = !rr.escaped;
    out.color = rr.escaped ? cfg.guide_sky : Vec3(0);
    return out;
  }

  if (sphere_i >= 0) {
    const Sphere& sp = C.spheres[(size_t)sphere_i];
    if (out.id == 0) {
      out.id = 2 + sphere_i;
      out.depth = length(sphere_p - pos);
      out.normal = sphere_n;
    }
    if (flat) { out.color = sp.color; return out; }
    // Lit by one distant light and by the disk, which is treated as a glow at the hole.
    Vec3 to_hole = normalize(-sphere_p);
    float key = std::max(0.0f, dot(sphere_n, C.light_dir)) * cfg.light * INV_PI;
    float glow = std::max(0.0f, dot(sphere_n, to_hole)) * cfg.disk_light * cfg.disk.brightness * 40.0f / std::max(1.0f, length2(sphere_p)) * INV_PI;
    Vec3 warm = blackbody_fast(cfg.disk.temperature * 0.8f);
    out.color += (sp.color * (Vec3(key) + warm * glow) + sp.emission) * trans;
    return out;
  }

  if (!rr.escaped) {
    out.hole = out.id == 0;
    return out;
  }
  if (trans <= 0) return out;
  // The ray leaves for the sky in the direction it has at infinity.
  double p0 = T.phi_end[(size_t)rr.row], p1 = T.phi_end[(size_t)rr.row + 1];
  double pe = p0 + (p1 - p0) * rr.f;
  float se = (float)std::sin(pe), ce = (float)std::cos(pe);
  Vec3 e = n * ce + t * se;
  Vec3 sky(0);
  if (cfg.stars.on) {
    Vec3 er = t * ce - n * se;
    float jr = (float)((p1 - p0) / (T.alpha[(size_t)rr.row + 1] - T.alpha[(size_t)rr.row]));
    float jt = se / (float)std::max(sin_a, 1e-6);
    float scale = pixel / C.pixel;  // pixels toward the frame edge cover a smaller angle
    sky += star_field(C.stars, e, er, wn, jr * scale, jt * scale);
    sky += galactic_band(C.stars, e, std::max(std::fabs(jr), std::fabs(jt)) * pixel);
  }
  if (cfg.background) sky += cfg.background(e);
  out.color += sky * trans;
  return out;
}

// ---------------------------------------------------------------------------------------------
// The renderer
// ---------------------------------------------------------------------------------------------
inline void render(const Config& cfg, const RenderJob& job, Frame& frame) {
  Timer timer;
  int W = job.width, H = job.height;
  if (frame.w != W || frame.h != H) frame.alloc(W, H);
  float aspect = (float)W / (float)H;
  bool guide = job.mode == Mode::Guide;
  bool blur = !guide && job.q.motion_blur && job.shutter_seconds > 0;
  View v0 = make_view(job.cam, aspect, cfg.center, cfg.rs);
  View v1 = blur ? make_view(job.cam_end, aspect, cfg.center, cfg.rs) : v0;
  bool cam_moves = blur && (v0.pos != v1.pos || v0.fwd != v1.fwd || v0.up != v1.up || v0.half_w != v1.half_w);

  Ctx C;
  C.cfg = &cfg;
  // One table serves the frame: the camera's radius is taken at the middle of the exposure.
  double r_cam = length(lerp(v0.pos, v1.pos, 0.5f));
  std::shared_ptr<const PathTable> table = table_for(r_cam, cfg.orders);
  C.table = table.get();
  C.axis = normalize(cfg.axis);
  if (length2(C.axis) == 0) C.axis = Vec3(0, 1, 0);
  Onb onb(C.axis);
  C.ex = onb.t;
  C.ez = cross(C.axis, C.ex);
  C.pixel = 2.0f * v0.half_w / (float)W;
  double t_mid = job.time + (blur ? 0.5 * job.shutter_seconds : 0.0);
  float smear = std::max((float)job.shutter_seconds, 1.0f / std::max(1.0f, cfg.fps));
  C.disk = prepare_disk(cfg.disk, t_mid, smear);
  C.stars = prepare_stars(cfg.stars, C.pixel);
  C.light_dir = normalize(cfg.light_dir);
  for (const Sphere& s : cfg.spheres) {
    Sphere q = s;
    q.centre = (s.centre - cfg.center) / cfg.rs;
    q.radius = s.radius / cfg.rs;
    C.spheres.push_back(q);
  }

  int spp = guide ? 1 : std::max(1, job.q.spp);
  int grid = (int)std::ceil(std::sqrt((float)spp));
  auto ray_dir = [](const View& v, float sx, float sy) {
    float px = (2.0f * (sx + v.shift.x) - 1.0f) * v.half_w, py = (1.0f - 2.0f * (sy + v.shift.y)) * v.half_h;
    return normalize(v.fwd + v.right * px + v.up * py);
  };
  std::atomic<uint64_t> rays{0};
  parallel_for(0, H, [&](int y, int) {
    for (int x = 0; x < W; ++x) {
      uint32_t pix = (uint32_t)(y * W + x);
      // The centre ray decides what the pixel is, for the id, depth and normal buffers.
      Vec3 dc = ray_dir(v0, ((float)x + 0.5f) / (float)W, ((float)y + 0.5f) / (float)H);
      Hit hc = shade_ray(C, v0.pos, dc, C.pixel * dot(dc, v0.fwd), true);
      frame.id.at(x, y) = (float)hc.id;
      frame.depth.at(x, y) = hc.id > 0 ? hc.depth * cfg.rs : INF;
      frame.normal.set(x, y, hc.normal);
      float* m = frame.motion.px(x, y);
      m[0] = 0; m[1] = 0;
      if (guide) {
        // Guide colours are keys picked by eye; decoded here so the driver's sRGB encoding returns them exactly.
        Vec3 key = srgb_decode(hc.color);
        frame.color.set(x, y, key);
        frame.half_a.set(x, y, key);
        frame.half_b.set(x, y, key);
        frame.albedo.set(x, y, key);
        continue;
      }
      Vec3 sum_a(0), sum_b(0);
      int na = 0, nb = 0;
      for (int s = 0; s < spp; ++s) {
        // Sample positions depend on the pixel and the sample only, so a still camera gives a still picture.
        uint32_t h = hash4(job.seed, pix, (uint32_t)s, 0x5bd1u);
        float jx = ((float)(s % grid) + u01(h)) / (float)grid;
        float jy = ((float)((s / grid) % grid) + u01(hash32(h ^ 0x2545f491u))) / (float)grid;
        float sx = ((float)x + jx) / (float)W, sy = ((float)y + jy) / (float)H;
        Hit hit;
        if (cam_moves) {
          View v = mix_view(v0, v1, ((float)s + u01(hash32(h ^ 0x68e31da4u))) / (float)spp);
          Vec3 d = ray_dir(v, sx, sy);
          hit = shade_ray(C, v.pos, d, C.pixel * dot(d, v.fwd));
        } else {
          Vec3 d = ray_dir(v0, sx, sy);
          hit = shade_ray(C, v0.pos, d, C.pixel * dot(d, v0.fwd));
        }
        Vec3 c = hit.color * cfg.exposure;
        if (!is_finite(c)) c = Vec3(0);
        if (s & 1) { sum_b += c; ++nb; }
        else { sum_a += c; ++na; }
      }
      Vec3 mean = (sum_a + sum_b) / (float)spp;
      Vec3 a = sum_a / (float)std::max(1, na);
      frame.color.set(x, y, mean);
      frame.half_a.set(x, y, a);
      frame.half_b.set(x, y, nb > 0 ? sum_b / (float)nb : a);
      frame.albedo.set(x, y, vclamp(mean, 0.0f, 1.0f));
    }
    rays += (uint64_t)W * (uint64_t)(spp + 1);
  }, 4);
  frame.rays = rays.load();
  frame.seconds = timer.seconds();
}

// A lk::RenderFn for film.render. The configuration is copied; to change it per frame, call
// lk::bh::render from your own function instead.
inline RenderFn renderer(const Config& cfg) {
  return [cfg](const RenderJob& job, Frame& frame) { render(cfg, job, frame); };
}

// ---------------------------------------------------------------------------------------------
// A quick look for stills and tests: glow, a filmic curve and the sRGB encoding. The kit's post
// module does the real bloom and grade; this exists so a frame can be judged without it.
// ---------------------------------------------------------------------------------------------
inline Image blur_image(const Image& src, float sigma) {
  if (sigma < 0.3f) return src;
  int rad = std::max(1, (int)std::ceil(sigma * 2.5f));
  std::vector<float> k((size_t)rad + 1);
  float norm = 0;
  for (int i = 0; i <= rad; ++i) {
    k[(size_t)i] = std::exp(-0.5f * (float)(i * i) / (sigma * sigma));
    norm += i == 0 ? k[0] : 2 * k[(size_t)i];
  }
  Image tmp(src.w, src.h, 3), out(src.w, src.h, 3);
  parallel_for(0, src.h, [&](int y, int) {
    for (int x = 0; x < src.w; ++x) {
      Vec3 a(0);
      for (int i = -rad; i <= rad; ++i) a += src.rgb(clampi(x + i, 0, src.w - 1), y) * k[(size_t)std::abs(i)];
      tmp.set(x, y, a / norm);
    }
  }, 8);
  parallel_for(0, src.h, [&](int y, int) {
    for (int x = 0; x < src.w; ++x) {
      Vec3 a(0);
      for (int i = -rad; i <= rad; ++i) a += tmp.rgb(x, clampi(y + i, 0, src.h - 1)) * k[(size_t)std::abs(i)];
      out.set(x, y, a / norm);
    }
  }, 8);
  return out;
}

// Scene-linear in, display-encoded out (write it with write_png(path, image, false)).
inline Image quick_look(const Image& linear, float exposure = 1.0f, float glow = 0.35f) {
  int W = linear.w, H = linear.h;
  Image out(W, H, 3);
  Image wide, tight;
  if (glow > 0) {
    // The glow is built at quarter size, which is plenty for something this soft.
    int w4 = std::max(1, W / 4), h4 = std::max(1, H / 4);
    Image small(w4, h4, 3);
    for (int y = 0; y < h4; ++y)
      for (int x = 0; x < w4; ++x) {
        Vec3 a(0);
        int cnt = 0;
        for (int j = 0; j < 4; ++j)
          for (int i = 0; i < 4; ++i) {
            int sx = x * 4 + i, sy = y * 4 + j;
            if (sx < W && sy < H) { a += vmax(linear.rgb(sx, sy), Vec3(0)); ++cnt; }
          }
        small.set(x, y, vclamp(a / (float)std::max(1, cnt), 0.0f, 50.0f));
      }
    tight = blur_image(small, 0.004f * (float)W);
    wide = blur_image(small, 0.02f * (float)W);
  }
  parallel_for(0, H, [&](int y, int) {
    for (int x = 0; x < W; ++x) {
      Vec3 c = vmax(linear.rgb(x, y), Vec3(0));
      if (glow > 0) {
        float fx = ((float)x + 0.5f) / 4.0f, fy = ((float)y + 0.5f) / 4.0f;
        c = c + (tight.sample(fx, fy) * 0.6f + wide.sample(fx, fy) * 0.4f) * glow;
      }
      c = c * exposure;
      auto curve = [](float v) { return saturate((v * (2.51f * v + 0.03f)) / (v * (2.43f * v + 0.59f) + 0.14f)); };
      out.set(x, y, srgb_encode(Vec3(curve(c.x), curve(c.y), curve(c.z))));
    }
  }, 8);
  return out;
}

}  // namespace bh
}  // namespace lk
