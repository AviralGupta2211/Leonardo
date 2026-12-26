// Leonardo film kit · fluid.h
// Water and smoke: shallow water over terrain, a deep-water ocean, and a smoke solver.
//
// The kit's rule is that any frame can be computed on its own. So the two simulations here run once
// (call them from Film::build), keep every recorded step in compact form, and are then looked up by
// time. The ocean needs no simulation at all: it is a closed-form function of position and time.
//
//   lk::fluid::WaterParams wp;  wp.terrain = ...;  wp.surface = ...;  wp.walls.push_back(dam);
//   lk::fluid::WaterBake flood = lk::fluid::bake_water(wp);            // once, in Film::build
//   lk::fluid::water_mesh(flood, f.story, *scene.meshes[water_mesh]);  // every frame, in Film::animate
//
//   lk::fluid::Ocean sea = lk::fluid::Ocean::make(op);
//   lk::fluid::ocean_mesh(sea, cam, f.story, 16.0f / 9.0f, *scene.meshes[sea_mesh]);
#pragma once

#include "scene.h"

namespace lk {
namespace fluid {

namespace detail {
inline float minmod(float a, float b) {
  if (a > 0 && b > 0) return a < b ? a : b;
  if (a < 0 && b < 0) return a > b ? a : b;
  return 0.0f;
}
// The slope across a cell from its two neighbours, limited so that no new peak can appear.
// theta 1 is the most cautious, 2 the sharpest.
inline float slope(float lo, float mid, float hi, float theta) {
  float a = mid - lo, b = hi - mid;
  return minmod(theta * minmod(a, b), 0.5f * (a + b));
}
// Runs fn(j) for every row. Small grids stay on one thread, where starting threads would cost more
// than the work. Each row writes only its own outputs, so the result never depends on the threads.
template <class F> inline void rows(int n, int per_row, F&& fn) {
  if ((long long)n * per_row < 32768 || num_threads() <= 1) {
    for (int j = 0; j < n; ++j) fn(j);
    return;
  }
  parallel_for(0, n, [&](int j, int) { fn(j); }, 4);
}
// The flow through one cell face (Harten-Lax-van Leer with the hydrostatic reconstruction of Audusse
// et al. 2004). L and R are the water depth h, surface height w, speed across the face un and speed
// along it ut on the two sides. fm is the volume flow, fl and fr the push the face gives the left
// and right cell, ft the sideways momentum carried across.
inline void face_flux(float hL, float wL, float unL, float utL, float hR, float wR, float unR, float utR, float g,
                      float& fm, float& fl, float& fr, float& ft) {
  // Only the water above the higher of the two beds can cross.
  float zs = std::max(wL - hL, wR - hR);
  float hl = std::max(0.0f, wL - zs), hr = std::max(0.0f, wR - zs);
  float F0 = 0, F1 = 0;
  if (hl > 0 || hr > 0) {
    float cl = std::sqrt(g * hl), cr = std::sqrt(g * hr);
    float sl, sr;
    if (hl <= 0) { sl = unR - 2 * cr; sr = unR + cr; }        // dry on the left: the front runs at 2c
    else if (hr <= 0) { sl = unL - cl; sr = unL + 2 * cl; }   // dry on the right
    else {
      float us = 0.5f * (unL + unR) + cl - cr, cs = 0.5f * (cl + cr) + 0.25f * (unL - unR);
      sl = std::min(unL - cl, us - cs);
      sr = std::max(unR + cr, us + cs);
    }
    float ml = hl * unL, mr = hr * unR;
    float pl = ml * unL + 0.5f * g * hl * hl, pr = mr * unR + 0.5f * g * hr * hr;
    if (sl >= 0) { F0 = ml; F1 = pl; }
    else if (sr <= 0) { F0 = mr; F1 = pr; }
    else {
      float inv = 1.0f / (sr - sl);
      F0 = (sr * ml - sl * mr + sl * sr * (hr - hl)) * inv;
      F1 = (sr * pl - sl * pr + sl * sr * (mr - ml)) * inv;
    }
  }
  fm = F0;
  fl = F1 + 0.5f * g * (hL * hL - hl * hl);
  fr = F1 + 0.5f * g * (hR * hR - hr * hr);
  ft = F0 * (F0 >= 0 ? utL : utR);
}
inline float dist_to_segment(Vec2 p, Vec2 a, Vec2 b) {
  Vec2 ab = b - a;
  float l2 = dot(ab, ab);
  float t = l2 > 0 ? saturate(dot(p - a, ab) / l2) : 0.0f;
  return length(p - (a + ab * t));
}
}  // namespace detail

// ---------------------------------------------------------------------------------------------
// Shallow water over terrain
// ---------------------------------------------------------------------------------------------
// A barrier that holds water back until it is taken away: a dam, a gate, a levee.
struct Wall {
  Vec2 a, b;                  // the two ends of its centre line, world (x, z)
  float thickness = 1;        // metres; it always blocks at least one cell
  float top = 10;             // world height of its crest
  double remove_at = 1e30;    // story time at which it goes
  double lower_seconds = 0;   // 0 removes it at once; otherwise the crest sinks over this many seconds
  // How much of the wall is still standing at time t: 1 whole, 0 gone.
  float standing(double t) const {
    if (t < remove_at) return 1.0f;
    if (lower_seconds <= 0) return 0.0f;
    return 1.0f - saturate((float)((t - remove_at) / lower_seconds));
  }
};

// Water added (or with a negative rate, taken away) around a point.
struct Source {
  Vec2 pos;                   // world (x, z)
  float radius = 2;           // metres
  float rate = 1;             // cubic metres per second; negative drains
  double t0 = 0, t1 = 1e30;   // active between these times
};

struct WaterParams {
  int nx = 256, nz = 256;           // cells along x and z, at most 65535 each
  Vec2 lo{-50, -50}, hi{50, 50};    // the rectangle of ground covered: (x, z) of two opposite corners
  std::function<float(float x, float z)> terrain;  // ground height; level at 0 when unset
  std::function<float(float x, float z)> surface;  // starting water surface height; below the ground means dry
  std::vector<Wall> walls;
  std::vector<Source> sources;
  bool open[4] = {false, false, false, false};  // let water leave through the -x, +x, -z, +z edge; closed edges are walls
  float gravity = 9.81f;
  float manning = 0.025f;     // roughness of the bed: 0 is frictionless, 0.03 a natural channel, 0.06 scrub
  float cfl = 0.35f;          // step size as a fraction of the fastest wave crossing a cell
  float dry = 1e-4f;          // metres; thinner water keeps its volume but stops moving
  float theta = 1.3f;         // limiter: 1 smoothest, 2 sharpest
  double duration = 10;       // seconds to record
  double record_fps = 24;     // recorded steps per second; lookups blend between them
  int max_substeps = 400;     // most solver steps per recorded step; speeds are capped to keep to it
  float foam_gain = 1.5f;     // foam made per second for each 1/s of squeezing beyond foam_squeeze
  float foam_squeeze = 0.6f;  // 1/s; flow that converges faster than this turns white (fronts, bores)
  float rapid_speed = 6.0f;   // m/s; water faster than this starts to carry some foam of its own
  float rapid_foam = 0.35f;   // the foam level water at twice rapid_speed settles at
  float foam_life = 2.5f;     // seconds for foam to fade to about a third
};

// The solver. bake_water() drives it; a test can step it by hand and read the state.
// Scheme: finite volumes on cell centres, second order in space (limited slopes of depth, surface
// height and velocity), hydrostatic reconstruction at every face so still water stays still on any
// bed, Harten-Lax-van Leer fluxes, two-stage Runge-Kutta in time, and an outflow limiter that keeps
// every depth at or above zero without losing volume.
struct WaterSolver {
  WaterParams P;
  int nx = 0, nz = 0;
  float dx = 1, dz = 1;
  double time = 0;
  long long steps = 0;
  float speed_cap = INF;                    // set by advance() when the step floor is reached
  std::vector<float> bed0, bed;             // ground without and with the standing walls
  std::vector<float> h, hu, hv, foam;       // depth, depth times velocity (x and z), foam 0..1
  std::vector<float> u, v, w;               // scratch: velocity and surface height
  std::vector<float> sxh, sxw, sxu, sxv, szh, szw, szu, szv;
  std::vector<float> Fm, Fl, Fr, Ft, Gm, Gl, Gr, Gt, lim;
  std::vector<float> h1, hu1, hv1, h2, hu2, hv2, ftmp;
  std::vector<std::pair<uint32_t, uint16_t>> wall_cells;   // (cell, wall)
  std::vector<float> wall_state;
  struct Tap { uint32_t cell; float weight; };
  std::vector<std::vector<Tap>> taps;                      // per source: cells and their share

  float cell_x(int i) const { return P.lo.x + ((float)i + 0.5f) * dx; }
  float cell_z(int j) const { return P.lo.y + ((float)j + 0.5f) * dz; }

  void init(const WaterParams& p) {
    P = p;
    nx = clampi(p.nx, 2, 65535);
    nz = clampi(p.nz, 2, 65535);
    dx = (p.hi.x - p.lo.x) / (float)nx;
    dz = (p.hi.y - p.lo.y) / (float)nz;
    time = 0;
    steps = 0;
    speed_cap = INF;
    size_t n = (size_t)nx * nz;
    bed0.assign(n, 0.0f);
    for (int j = 0; j < nz; ++j)
      for (int i = 0; i < nx; ++i)
        if (P.terrain) bed0[(size_t)j * nx + i] = P.terrain(cell_x(i), cell_z(j));
    wall_cells.clear();
    for (size_t k = 0; k < P.walls.size(); ++k) {
      const Wall& wl = P.walls[k];
      // Half a cell on each side is the least that leaves no gap for water to slip through.
      float r = std::max(0.5f * wl.thickness, 0.5001f * std::max(dx, dz));
      for (int j = 0; j < nz; ++j)
        for (int i = 0; i < nx; ++i)
          if (detail::dist_to_segment(Vec2(cell_x(i), cell_z(j)), wl.a, wl.b) <= r)
            wall_cells.push_back({(uint32_t)((size_t)j * nx + i), (uint16_t)k});
    }
    wall_state.assign(P.walls.size(), -1.0f);
    bed = bed0;
    apply_walls(0.0);
    h.assign(n, 0.0f);
    if (P.surface)
      for (int j = 0; j < nz; ++j)
        for (int i = 0; i < nx; ++i) {
          size_t c = (size_t)j * nx + i;
          h[c] = std::max(0.0f, P.surface(cell_x(i), cell_z(j)) - bed[c]);
        }
    hu.assign(n, 0.0f); hv.assign(n, 0.0f); foam.assign(n, 0.0f); ftmp.assign(n, 0.0f);
    for (std::vector<float>* a : {&u, &v, &w, &sxh, &sxw, &sxu, &sxv, &szh, &szw, &szu, &szv, &lim, &h1, &hu1, &hv1, &h2, &hu2, &hv2})
      a->assign(n, 0.0f);
    for (std::vector<float>* a : {&Fm, &Fl, &Fr, &Ft}) a->assign((size_t)(nx + 1) * nz, 0.0f);
    for (std::vector<float>* a : {&Gm, &Gl, &Gr, &Gt}) a->assign((size_t)nx * (nz + 1), 0.0f);
    taps.assign(P.sources.size(), {});
    for (size_t k = 0; k < P.sources.size(); ++k) {
      const Source& s = P.sources[k];
      double sum = 0;
      float r = std::max(s.radius, 1e-3f);
      for (int j = 0; j < nz; ++j)
        for (int i = 0; i < nx; ++i) {
          float d = length(Vec2(cell_x(i), cell_z(j)) - s.pos) / r;
          if (d >= 1) continue;
          float wgt = sqr(1 - d * d);
          taps[k].push_back({(uint32_t)((size_t)j * nx + i), wgt});
          sum += wgt;
        }
      if (taps[k].empty()) {  // smaller than a cell: use the cell it sits in
        int i = clampi((int)((s.pos.x - P.lo.x) / dx), 0, nx - 1), j = clampi((int)((s.pos.y - P.lo.y) / dz), 0, nz - 1);
        taps[k].push_back({(uint32_t)((size_t)j * nx + i), 1.0f});
        sum = 1;
      }
      for (Tap& t : taps[k]) t.weight = (float)(t.weight / (sum * dx * dz));  // metres of depth per cubic metre
    }
  }

  // Raises the bed under every wall that still stands at time t.
  void apply_walls(double t) {
    bool changed = false;
    for (size_t k = 0; k < P.walls.size(); ++k) {
      float s = P.walls[k].standing(t);
      if (s != wall_state[k]) { wall_state[k] = s; changed = true; }
    }
    if (!changed) return;
    bed = bed0;
    for (const auto& wc : wall_cells) {
      float rise = std::max(0.0f, P.walls[wc.second].top - bed0[wc.first]) * wall_state[wc.second];
      bed[wc.first] = std::max(bed[wc.first], bed0[wc.first] + rise);
    }
  }

  // Cubic metres of water in the grid.
  double volume() const {
    double sum = 0;
    for (float d : h) sum += d;
    return sum * dx * dz;
  }

  // The fastest any wave moves, in metres per second.
  float max_wave_speed() const {
    std::vector<float> row_max((size_t)nz, 0.0f);
    const float g = P.gravity, dry = P.dry;
    detail::rows(nz, nx, [&](int j) {
      float m = 0;
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * nx + i;
        float hh = h[c];
        if (hh <= dry) continue;
        float a = std::max(std::fabs(hu[c]), std::fabs(hv[c])) / hh + std::sqrt(g * hh);
        m = a > m ? a : m;
      }
      row_max[(size_t)j] = m;
    });
    float m = 0;
    for (float a : row_max) m = std::max(m, a);
    return m;
  }

  // One Euler stage: out = in + dt * (what the fluxes and the bed slope do to in).
  void stage(const std::vector<float>& H, const std::vector<float>& HU, const std::vector<float>& HV,
             std::vector<float>& HO, std::vector<float>& HUO, std::vector<float>& HVO, float dt) {
    const float g = P.gravity, dry = P.dry, th = P.theta;
    const size_t W = (size_t)nx, FW = (size_t)nx + 1;
    const float idx = 1.0f / dx, idz = 1.0f / dz;
    detail::rows(nz, nx, [&](int j) {  // velocity and surface height
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i;
        float hh = H[c];
        if (hh > dry) { u[c] = HU[c] / hh; v[c] = HV[c] / hh; }
        else { u[c] = 0; v[c] = 0; }
        w[c] = hh + bed[c];
      }
    });
    detail::rows(nz, nx, [&](int j) {  // limited slopes; cells on the edge stay flat
      bool zin = j > 0 && j < nz - 1;
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i;
        if (i > 0 && i < nx - 1) {
          sxh[c] = detail::slope(H[c - 1], H[c], H[c + 1], th);
          sxw[c] = detail::slope(w[c - 1], w[c], w[c + 1], th);
          sxu[c] = detail::slope(u[c - 1], u[c], u[c + 1], th);
          sxv[c] = detail::slope(v[c - 1], v[c], v[c + 1], th);
        } else { sxh[c] = sxw[c] = sxu[c] = sxv[c] = 0; }
        if (zin) {
          szh[c] = detail::slope(H[c - W], H[c], H[c + W], th);
          szw[c] = detail::slope(w[c - W], w[c], w[c + W], th);
          szu[c] = detail::slope(u[c - W], u[c], u[c + W], th);
          szv[c] = detail::slope(v[c - W], v[c], v[c + W], th);
        } else { szh[c] = szw[c] = szu[c] = szv[c] = 0; }
      }
    });
    detail::rows(nz, nx, [&](int j) {  // faces between columns: face k lies between cells k-1 and k
      for (int k = 0; k <= nx; ++k) {
        float hL = 0, wL = 0, uL = 0, vL = 0, hR = 0, wR = 0, uR = 0, vR = 0;
        if (k > 0) {
          size_t c = (size_t)j * W + (size_t)k - 1;
          hL = H[c] + 0.5f * sxh[c]; wL = w[c] + 0.5f * sxw[c]; uL = u[c] + 0.5f * sxu[c]; vL = v[c] + 0.5f * sxv[c];
        }
        if (k < nx) {
          size_t c = (size_t)j * W + (size_t)k;
          hR = H[c] - 0.5f * sxh[c]; wR = w[c] - 0.5f * sxw[c]; uR = u[c] - 0.5f * sxu[c]; vR = v[c] - 0.5f * sxv[c];
        }
        // At the edge of the grid the missing side mirrors the inside (a wall), or copies it where
        // the edge is open and the water is leaving.
        if (k == 0) { hL = hR; wL = wR; vL = vR; uL = (P.open[0] && uR < 0) ? uR : -uR; }
        if (k == nx) { hR = hL; wR = wL; vR = vL; uR = (P.open[1] && uL > 0) ? uL : -uL; }
        size_t f = (size_t)j * FW + (size_t)k;
        detail::face_flux(hL, wL, uL, vL, hR, wR, uR, vR, g, Fm[f], Fl[f], Fr[f], Ft[f]);
      }
    });
    detail::rows(nz + 1, nx, [&](int k) {  // faces between rows: face k lies between rows k-1 and k
      for (int i = 0; i < nx; ++i) {
        float hL = 0, wL = 0, uL = 0, vL = 0, hR = 0, wR = 0, uR = 0, vR = 0;
        if (k > 0) {
          size_t c = (size_t)(k - 1) * W + i;
          hL = H[c] + 0.5f * szh[c]; wL = w[c] + 0.5f * szw[c]; uL = u[c] + 0.5f * szu[c]; vL = v[c] + 0.5f * szv[c];
        }
        if (k < nz) {
          size_t c = (size_t)k * W + i;
          hR = H[c] - 0.5f * szh[c]; wR = w[c] - 0.5f * szw[c]; uR = u[c] - 0.5f * szu[c]; vR = v[c] - 0.5f * szv[c];
        }
        if (k == 0) { hL = hR; wL = wR; uL = uR; vL = (P.open[2] && vR < 0) ? vR : -vR; }
        if (k == nz) { hR = hL; wR = wL; uR = uL; vR = (P.open[3] && vL > 0) ? vL : -vL; }
        size_t f = (size_t)k * W + i;
        detail::face_flux(hL, wL, vL, uL, hR, wR, vR, uR, g, Gm[f], Gl[f], Gr[f], Gt[f]);
      }
    });
    detail::rows(nz, nx, [&](int j) {  // the share of its outflow each cell can afford this step
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i, f = (size_t)j * FW + i;
        float out = dt * idx * (std::max(0.0f, Fm[f + 1]) + std::max(0.0f, -Fm[f])) +
                    dt * idz * (std::max(0.0f, Gm[c + W]) + std::max(0.0f, -Gm[c]));
        lim[c] = out > H[c] ? H[c] / out : 1.0f;
      }
    });
    detail::rows(nz, nx, [&](int j) {  // update; each face flow is scaled by the cell it leaves
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i, f = (size_t)j * FW + i;
        float mE = Fm[f + 1], mW = Fm[f], mN = Gm[c + W], mS = Gm[c];
        float aE = mE > 0 ? lim[c] : (i + 1 < nx ? lim[c + 1] : 1.0f);
        float aW = mW < 0 ? lim[c] : (i > 0 ? lim[c - 1] : 1.0f);
        float aN = mN > 0 ? lim[c] : (j + 1 < nz ? lim[c + W] : 1.0f);
        float aS = mS < 0 ? lim[c] : (j > 0 ? lim[c - W] : 1.0f);
        float hh = H[c];
        float mu = hh > dry ? HU[c] : 0.0f, mv = hh > dry ? HV[c] : 0.0f;
        float nh = hh - dt * ((aE * mE - aW * mW) * idx + (aN * mN - aS * mS) * idz);
        // The last term is the push of the sloping bed inside the cell.
        mu -= dt * ((aE * Fl[f + 1] - aW * Fr[f]) * idx + (aN * Gt[c + W] - aS * Gt[c]) * idz + g * hh * (sxw[c] - sxh[c]) * idx);
        mv -= dt * ((aE * Ft[f + 1] - aW * Ft[f]) * idx + (aN * Gl[c + W] - aS * Gr[c]) * idz + g * hh * (szw[c] - szh[c]) * idz);
        HO[c] = nh > 0 ? nh : 0.0f;
        HUO[c] = mu;
        HVO[c] = mv;
      }
    });
  }

  // Advances the water by dt seconds. dt must respect the wave speed; advance() picks it for you.
  void step(float dt) {
    apply_walls(time);
    stage(h, hu, hv, h1, hu1, hv1, dt);
    stage(h1, hu1, hv1, h2, hu2, hv2, dt);
    const float g = P.gravity, dry = P.dry, n2 = P.manning * P.manning, cap = speed_cap;
    detail::rows(nz, nx, [&](int j) {  // average the two stages, then friction and the dry rule
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * nx + i;
        float hh = 0.5f * (h[c] + h2[c]);
        float mu = 0.5f * ((h[c] > dry ? hu[c] : 0.0f) + hu2[c]), mv = 0.5f * ((h[c] > dry ? hv[c] : 0.0f) + hv2[c]);
        if (hh <= dry) { mu = 0; mv = 0; }
        else {
          float sp = std::sqrt(mu * mu + mv * mv) / hh;
          // Manning friction, taken implicitly so that thin water cannot be dragged backwards.
          float k = 1.0f / (1.0f + dt * g * n2 * sp / (hh * std::cbrt(hh)));
          float room = std::max(0.0f, cap - std::sqrt(g * hh));
          if (sp * k > room) k = room / sp;
          mu *= k; mv *= k;
        }
        h[c] = hh; hu[c] = mu; hv[c] = mv;
      }
    });
    for (size_t k = 0; k < P.sources.size(); ++k) {
      const Source& s = P.sources[k];
      if (time < s.t0 || time >= s.t1) continue;
      for (const Tap& t : taps[k]) h[t.cell] = std::max(0.0f, h[t.cell] + dt * s.rate * t.weight);
    }
    foam_step(dt);
    time += dt;
    ++steps;
  }

  // Foam rides with the water, appears where the flow is squeezed (an advancing front, a bore, a
  // jet meeting still water) or runs very fast, and fades.
  void foam_step(float dt) {
    const float dry = P.dry, idx = 1.0f / dx, idz = 1.0f / dz;
    const float keep = std::exp(-dt / std::max(1e-3f, P.foam_life));
    const size_t W = (size_t)nx;
    detail::rows(nz, nx, [&](int j) {
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i;
        if (h[c] > dry) { u[c] = hu[c] / h[c]; v[c] = hv[c] / h[c]; } else { u[c] = 0; v[c] = 0; }
      }
    });
    detail::rows(nz, nx, [&](int j) {
      for (int i = 0; i < nx; ++i) {
        size_t c = (size_t)j * W + i;
        if (h[c] <= dry) { ftmp[c] = 0; continue; }
        // Where this water was one step ago.
        float fx = clampf((float)i - u[c] * dt * idx, 0.0f, (float)(nx - 1));
        float fz = clampf((float)j - v[c] * dt * idz, 0.0f, (float)(nz - 1));
        int i0 = std::min((int)fx, nx - 2), j0 = std::min((int)fz, nz - 2);
        float tx = fx - (float)i0, tz = fz - (float)j0;
        size_t b = (size_t)j0 * W + i0;
        float carried = lerp(lerp(foam[b], foam[b + 1], tx), lerp(foam[b + W], foam[b + W + 1], tx), tz);
        float ue = i + 1 < nx ? u[c + 1] : 0.0f, uw = i > 0 ? u[c - 1] : 0.0f;
        float vn = j + 1 < nz ? v[c + W] : 0.0f, vs = j > 0 ? v[c - W] : 0.0f;
        float squeeze = -0.5f * ((ue - uw) * idx + (vn - vs) * idz);
        float speed = std::sqrt(u[c] * u[c] + v[c] * v[c]);
        float fo = (carried + dt * P.foam_gain * std::max(0.0f, squeeze - P.foam_squeeze)) * keep;
        float rapid = P.rapid_foam * saturate((speed - P.rapid_speed) / std::max(1e-3f, P.rapid_speed));
        if (fo < rapid) fo += (rapid - fo) * std::min(1.0f, 2.0f * dt);
        ftmp[c] = saturate(fo);
      }
    });
    foam.swap(ftmp);
  }

  // The next time after t at which a wall starts or finishes going, or a source turns on or off.
  double next_event(double t) const {
    double e = 1e300;
    auto consider = [&](double when) { if (when > t && when < e) e = when; };
    for (const Wall& wl : P.walls) { consider(wl.remove_at); consider(wl.remove_at + wl.lower_seconds); }
    for (const Source& s : P.sources) { consider(s.t0); consider(s.t1); }
    return e;
  }

  // Runs for `seconds`, choosing each step from the fastest wave. Steps end exactly on wall and
  // source times. Never takes more than about P.max_substeps steps: past that, speeds are capped so
  // the step stays safe.
  void advance(double seconds) {
    double left = seconds;
    const float cell = std::min(dx, dz);
    const float floor_dt = (float)(seconds / std::max(1, P.max_substeps));
    while (left > 1e-9 * std::max(1.0, seconds)) {
      float a = max_wave_speed();
      float dt = a > 0 ? P.cfl * cell / a : (float)left;
      if (dt < floor_dt) { dt = floor_dt; speed_cap = P.cfl * cell / dt; } else { speed_cap = INF; }
      // Water arriving on dry ground or a sinking wall changes things faster than the waves say.
      for (const Source& s : P.sources)
        if (time >= s.t0 && time < s.t1) dt = std::min(dt, 0.02f);
      for (const Wall& wl : P.walls)
        if (time >= wl.remove_at && time < wl.remove_at + wl.lower_seconds) dt = std::min(dt, (float)(wl.lower_seconds / 12));
      if (dt >= left) dt = (float)left;
      else if (dt > 0.5 * left) dt = (float)(0.5 * left);  // two even steps instead of a sliver at the end
      double event = next_event(time);
      bool to_event = event - time <= (double)dt;
      if (to_event) dt = (float)(event - time);
      step(dt);
      if (to_event) time = event;
      left -= dt;
    }
  }
};

// One recorded step: 16 bits each for depth, the two velocity components and foam, kept only
// between the first and last wet cell of every row.
struct WaterFrame {
  float h_scale = 0, v_scale = 0;     // metres, and metres per second, per count
  std::vector<uint32_t> row;          // nz + 1 offsets into `cells`, counted in cells
  std::vector<uint16_t> first;        // first stored column of each row
  std::vector<uint16_t> cells;        // depth, u, v, foam for every stored cell
};

struct WaterSample {
  float depth = 0;    // metres of water
  float height = 0;   // world height of the surface (the ground where dry)
  float bed = 0;      // world height of the ground
  float foam = 0;     // 0..1
  Vec2 vel;           // metres per second along x and z
};

// Dense fields at one time, one value per cell, row-major with z as the row.
struct WaterFields {
  std::vector<float> depth, foam, u, v, bed;
};

// A finished simulation: every recorded step, looked up by time.
struct WaterBake {
  int nx = 0, nz = 0;
  Vec2 lo, hi;
  float dx = 1, dz = 1;
  double fps = 30;
  std::vector<float> bed;                                  // ground height without walls
  std::vector<Wall> walls;
  std::vector<std::pair<uint32_t, uint16_t>> wall_cells;   // (cell, wall)
  std::vector<WaterFrame> frames;
  double bake_seconds = 0;     // how long the simulation took
  long long solver_steps = 0;

  double duration() const { return frames.empty() ? 0.0 : (double)(frames.size() - 1) / fps; }
  float cell_x(int i) const { return lo.x + ((float)i + 0.5f) * dx; }
  float cell_z(int j) const { return lo.y + ((float)j + 0.5f) * dz; }
  // Bytes held by the recording.
  size_t bytes() const {
    size_t n = bed.size() * sizeof(float) + wall_cells.size() * sizeof(wall_cells[0]);
    for (const WaterFrame& f : frames)
      n += f.row.size() * sizeof(uint32_t) + f.first.size() * sizeof(uint16_t) + f.cells.size() * sizeof(uint16_t) + sizeof(WaterFrame);
    return n;
  }

  void record(const WaterSolver& s) {
    WaterFrame f;
    float hmax = 0, vmax = 0;
    size_t n = (size_t)nx * nz;
    std::vector<float> uu(n, 0.0f), vv(n, 0.0f);
    for (size_t c = 0; c < n; ++c) {
      hmax = std::max(hmax, s.h[c]);
      if (s.h[c] > s.P.dry) {
        uu[c] = s.hu[c] / s.h[c]; vv[c] = s.hv[c] / s.h[c];
        vmax = std::max(vmax, std::max(std::fabs(uu[c]), std::fabs(vv[c])));
      }
    }
    f.h_scale = hmax > 0 ? hmax / 65535.0f : 1.0f;
    f.v_scale = vmax > 0 ? vmax / 32767.0f : 1.0f;
    f.row.assign((size_t)nz + 1, 0);
    f.first.assign((size_t)nz, 0);
    float ih = 1.0f / f.h_scale, iv = 1.0f / f.v_scale;
    for (int j = 0; j < nz; ++j) {
      const float* hr = &s.h[(size_t)j * nx];
      int a = nx, b = -1;
      for (int i = 0; i < nx; ++i)
        if (hr[i] * ih >= 0.5f) { if (a == nx) a = i; b = i; }
      f.row[(size_t)j] = (uint32_t)(f.cells.size() / 4);
      if (b < 0) continue;
      f.first[(size_t)j] = (uint16_t)a;
      for (int i = a; i <= b; ++i) {
        size_t c = (size_t)j * nx + i;
        f.cells.push_back((uint16_t)std::min(65535.0f, hr[i] * ih + 0.5f));
        f.cells.push_back((uint16_t)(int16_t)std::lrint(clampf(uu[c] * iv, -32767.0f, 32767.0f)));
        f.cells.push_back((uint16_t)(int16_t)std::lrint(clampf(vv[c] * iv, -32767.0f, 32767.0f)));
        f.cells.push_back((uint16_t)(saturate(s.foam[c]) * 65535.0f + 0.5f));
      }
    }
    f.row[(size_t)nz] = (uint32_t)(f.cells.size() / 4);
    f.cells.shrink_to_fit();
    frames.push_back(std::move(f));
  }

  // The four values stored for cell (i, j) of frame k, or nullptr where nothing is stored.
  const uint16_t* stored(size_t k, int i, int j) const {
    const WaterFrame& f = frames[k];
    int rel = i - (int)f.first[(size_t)j];
    if (rel < 0 || (uint32_t)rel >= f.row[(size_t)j + 1] - f.row[(size_t)j]) return nullptr;
    return &f.cells[((size_t)f.row[(size_t)j] + (size_t)rel) * 4];
  }
  // Which two recorded steps bracket time t, and how far between them it lies.
  void bracket(double t, size_t& k0, size_t& k1, float& a) const {
    double ft = std::min(std::max(t * fps, 0.0), (double)(frames.size() - 1));
    k0 = (size_t)ft;
    k1 = std::min(k0 + 1, frames.size() - 1);
    a = (float)(ft - (double)k0);
  }
  // Ground height of a cell at time t, walls included.
  void bed_at(double t, std::vector<float>& out) const {
    out = bed;
    for (const auto& wc : wall_cells) {
      float rise = std::max(0.0f, walls[wc.second].top - bed[wc.first]) * walls[wc.second].standing(t);
      out[wc.first] = std::max(out[wc.first], bed[wc.first] + rise);
    }
  }

  // Every cell at time t, blended between the two nearest recorded steps.
  WaterFields fields(double t) const {
    WaterFields o;
    size_t n = (size_t)nx * nz;
    o.depth.assign(n, 0.0f); o.foam.assign(n, 0.0f); o.u.assign(n, 0.0f); o.v.assign(n, 0.0f);
    bed_at(t, o.bed);
    if (frames.empty()) return o;
    size_t k0, k1;
    float a;
    bracket(t, k0, k1, a);
    for (int pass = 0; pass < 2; ++pass) {
      const WaterFrame& f = frames[pass == 0 ? k0 : k1];
      float wgt = pass == 0 ? 1.0f - a : a;
      if (wgt <= 0) continue;
      float hs = f.h_scale * wgt, vs = f.v_scale * wgt, fs = wgt / 65535.0f;
      for (int j = 0; j < nz; ++j) {
        const uint16_t* p = f.cells.data() + (size_t)f.row[(size_t)j] * 4;
        size_t count = f.row[(size_t)j + 1] - f.row[(size_t)j];
        size_t c = (size_t)j * nx + f.first[(size_t)j];
        for (size_t q = 0; q < count; ++q, ++c, p += 4) {
          o.depth[c] += (float)p[0] * hs;
          o.u[c] += (float)(int16_t)p[1] * vs;
          o.v[c] += (float)(int16_t)p[2] * vs;
          o.foam[c] += (float)p[3] * fs;
        }
      }
    }
    return o;
  }

  // The water at a world position and time: bilinear between cells, linear between recorded steps.
  WaterSample sample(float x, float z, double t) const {
    WaterSample o;
    if (frames.empty() || nx < 2 || nz < 2) return o;
    float fx = clampf((x - lo.x) / dx - 0.5f, 0.0f, (float)(nx - 1));
    float fz = clampf((z - lo.y) / dz - 0.5f, 0.0f, (float)(nz - 1));
    int i0 = std::min((int)fx, nx - 2), j0 = std::min((int)fz, nz - 2);
    float tx = fx - (float)i0, tz = fz - (float)j0;
    size_t k0, k1;
    float a;
    bracket(t, k0, k1, a);
    for (int corner = 0; corner < 4; ++corner) {
      int i = i0 + (corner & 1), j = j0 + (corner >> 1);
      float wc = ((corner & 1) ? tx : 1 - tx) * ((corner >> 1) ? tz : 1 - tz);
      size_t c = (size_t)j * nx + i;
      float ground = bed[c];
      for (const auto& w : wall_cells)
        if (w.first == c) ground = std::max(ground, bed[c] + std::max(0.0f, walls[w.second].top - bed[c]) * walls[w.second].standing(t));
      o.bed += wc * ground;
      for (int pass = 0; pass < 2; ++pass) {
        size_t k = pass == 0 ? k0 : k1;
        float wgt = wc * (pass == 0 ? 1.0f - a : a);
        const uint16_t* p = wgt > 0 ? stored(k, i, j) : nullptr;
        if (!p) continue;
        const WaterFrame& f = frames[k];
        o.depth += wgt * (float)p[0] * f.h_scale;
        o.vel.x += wgt * (float)(int16_t)p[1] * f.v_scale;
        o.vel.y += wgt * (float)(int16_t)p[2] * f.v_scale;
        o.foam += wgt * (float)p[3] / 65535.0f;
      }
    }
    o.height = o.bed + o.depth;
    return o;
  }

  // Cubic metres of water at time t.
  double volume(double t) const {
    WaterFields f = fields(t);
    double sum = 0;
    for (float d : f.depth) sum += d;
    return sum * dx * dz;
  }
};

// Runs the whole simulation and records it. Call once, from Film::build.
inline WaterBake bake_water(const WaterParams& p) {
  Timer timer;
  WaterSolver s;
  s.init(p);
  WaterBake b;
  b.nx = s.nx; b.nz = s.nz; b.lo = p.lo; b.hi = p.hi; b.dx = s.dx; b.dz = s.dz;
  b.fps = p.record_fps > 0 ? p.record_fps : 30.0;
  b.bed = s.bed0;
  b.walls = p.walls;
  b.wall_cells = s.wall_cells;
  int n = (int)std::floor(std::max(0.0, p.duration) * b.fps + 1e-6) + 1;
  b.frames.reserve((size_t)n);
  for (int k = 0; k < n; ++k) {
    b.record(s);
    if (k + 1 < n) s.advance(1.0 / b.fps);
  }
  b.solver_steps = s.steps;
  b.bake_seconds = timer.seconds();
  return b;
}

struct WaterMeshOpts {
  float min_depth = 0.03f;   // metres; the surface is drawn only where the water is deeper than this
  int stride = 1;            // use every n-th cell, for a lighter mesh
  float tuck = 0.05f;        // metres the rim is pushed down, so the water's edge sits in the ground, not above it
  int smooth = 1;            // passes of a small blur over the surface before meshing
};

// Rewrites `out` as the water surface at time t and bumps its version. The surface is cut along the
// line where the depth equals min_depth, so the shore and the advancing front are smooth curves, not
// cell steps. Normals are smooth. uv.x carries foam (0..1) and uv.y the depth in metres.
inline void water_mesh(const WaterBake& b, double t, Mesh& out, const WaterMeshOpts& o = WaterMeshOpts()) {
  uint64_t version = out.version + 1;
  out.p.clear(); out.n.clear(); out.uv.clear(); out.idx.clear();
  out.version = version;
  if (b.frames.empty()) return;
  WaterFields f = b.fields(t);
  int st = std::max(1, o.stride);
  int gx = (b.nx - 1) / st + 1, gz = (b.nz - 1) / st + 1;
  size_t gn = (size_t)gx * gz;
  std::vector<float> depth(gn), foam(gn), ground(gn);
  for (int j = 0; j < gz; ++j)
    for (int i = 0; i < gx; ++i) {
      size_t c = (size_t)(j * st) * b.nx + (size_t)(i * st), g = (size_t)j * gx + i;
      depth[g] = f.depth[c]; foam[g] = f.foam[c]; ground[g] = f.bed[c];
    }
  // A light blur of the surface height where wet takes out cell-sized ripples without moving the shore.
  for (int pass = 0; pass < o.smooth; ++pass) {
    std::vector<float> d2 = depth;
    for (int j = 1; j + 1 < gz; ++j)
      for (int i = 1; i + 1 < gx; ++i) {
        size_t g = (size_t)j * gx + i;
        if (depth[g] <= o.min_depth) continue;
        float sum = 0, wsum = 0;
        for (int q = 0; q < 9; ++q) {
          size_t k = g + (size_t)(q % 3 - 1) + (size_t)(q / 3 - 1) * gx;
          if (depth[k] <= o.min_depth) continue;
          float wq = (q % 3 == 1 ? 2.0f : 1.0f) * (q / 3 == 1 ? 2.0f : 1.0f);
          sum += wq * (depth[k] + ground[k]);
          wsum += wq;
        }
        d2[g] = std::max(o.min_depth * 1.001f, sum / wsum - ground[g]);
      }
    depth.swap(d2);
  }
  const float cut = o.min_depth, fade = std::max(4.0f * o.min_depth, o.min_depth + 1e-4f);
  auto add_vertex = [&](float x, float z, float gr, float d, float fo) {
    // Near the rim the surface dips a little, ending just under the ground it meets.
    float y = gr + d - o.tuck * (1.0f - smoothstep(cut, fade, d));
    out.p.push_back(Vec3(x, y, z));
    out.uv.push_back(Vec2(saturate(fo), d));
    return (int)out.p.size() - 1;
  };
  std::vector<int> vid(gn, -1), ex(gn, -1), ez(gn, -1);  // corner vertices; cuts on the edge toward +x and toward +z
  auto corner = [&](int i, int j) {
    size_t g = (size_t)j * gx + i;
    if (vid[g] < 0) vid[g] = add_vertex(b.cell_x(i * st), b.cell_z(j * st), ground[g], depth[g], foam[g]);
    return vid[g];
  };
  // The point on the edge from (i, j) toward +x (or +z) where the depth passes through `cut`.
  auto crossing = [&](int i, int j, bool along_x) {
    size_t g = (size_t)j * gx + i, g2 = along_x ? g + 1 : g + (size_t)gx;
    std::vector<int>& slot = along_x ? ex : ez;
    if (slot[g] < 0) {
      float s = saturate((cut - depth[g]) / (depth[g2] - depth[g]));
      float x = b.cell_x(i * st) + (along_x ? s * b.dx * (float)st : 0.0f), z = b.cell_z(j * st) + (along_x ? 0.0f : s * b.dz * (float)st);
      slot[g] = add_vertex(x, z, lerp(ground[g], ground[g2], s), cut, lerp(foam[g], foam[g2], s));
    }
    return slot[g];
  };
  for (int j = 0; j + 1 < gz; ++j)
    for (int i = 0; i + 1 < gx; ++i) {
      // Corners in the order that faces up: (i,j), (i,j+1), (i+1,j+1), (i+1,j).
      const int ci[4] = {i, i, i + 1, i + 1}, cj[4] = {j, j + 1, j + 1, j};
      bool in[4];
      int count = 0;
      for (int k = 0; k < 4; ++k) {
        in[k] = depth[(size_t)cj[k] * gx + ci[k]] > cut;
        count += in[k] ? 1 : 0;
      }
      if (count == 0) continue;
      int poly[8], np = 0;
      for (int k = 0; k < 4; ++k) {
        int k2 = (k + 1) & 3;
        if (in[k]) poly[np++] = corner(ci[k], cj[k]);
        if (in[k] != in[k2]) {
          // Edges 0 and 2 run along z, edges 1 and 3 along x; each is owned by its lower corner.
          bool along_x = (k & 1) != 0;
          int ei = std::min(ci[k], ci[k2]), ej = std::min(cj[k], cj[k2]);
          poly[np++] = crossing(ei, ej, along_x);
        }
      }
      for (int k = 1; k + 1 < np; ++k) {
        out.idx.push_back((uint32_t)poly[0]);
        out.idx.push_back((uint32_t)poly[k]);
        out.idx.push_back((uint32_t)poly[k + 1]);
      }
    }
  out.n.assign(out.p.size(), Vec3(0));
  for (size_t i = 0; i + 2 < out.idx.size(); i += 3) {
    Vec3 a = out.p[out.idx[i]], bb = out.p[out.idx[i + 1]], c = out.p[out.idx[i + 2]];
    Vec3 fn = cross(bb - a, c - a);
    out.n[out.idx[i]] += fn; out.n[out.idx[i + 1]] += fn; out.n[out.idx[i + 2]] += fn;
  }
  for (Vec3& v : out.n) v = length2(v) > 0 ? normalize(v) : Vec3(0, 1, 0);
}

// A top-down picture of the water at time t, one pixel per cell, +z down the picture.
// what 0: the ground in grey with the water depth in blue. what 1: foam, white on the wet area.
// what 2: speed. For checking a bake by eye.
inline Image water_picture(const WaterBake& b, double t, int what = 0) {
  Image img(b.nx, b.nz, 3);
  WaterFields f = b.fields(t);
  float zlo = INF, zhi = -INF, dmax = 1e-6f, vmax = 1e-6f;
  for (size_t c = 0; c < f.bed.size(); ++c) {
    zlo = std::min(zlo, b.bed[c]); zhi = std::max(zhi, b.bed[c]);
    dmax = std::max(dmax, f.depth[c]);
    vmax = std::max(vmax, std::sqrt(f.u[c] * f.u[c] + f.v[c] * f.v[c]));
  }
  for (int j = 0; j < b.nz; ++j)
    for (int i = 0; i < b.nx; ++i) {
      size_t c = (size_t)j * b.nx + i;
      float gz = zhi > zlo ? (f.bed[c] - zlo) / (zhi - zlo) : 0.5f;
      // Light from the upper left, so slopes read.
      float sx = i > 0 && i + 1 < b.nx ? (f.bed[c + 1] - f.bed[c - 1]) / (2 * b.dx) : 0.0f;
      float sz = j > 0 && j + 1 < b.nz ? (f.bed[c + (size_t)b.nx] - f.bed[c - (size_t)b.nx]) / (2 * b.dz) : 0.0f;
      float shade = clampf(0.75f - 0.5f * (sx + sz), 0.3f, 1.2f);
      Vec3 col = Vec3(0.25f + 0.5f * gz) * shade;
      float d = f.depth[c];
      if (d > 1e-3f) {
        if (what == 0) col = lerp(Vec3(0.45f, 0.75f, 0.95f), Vec3(0.02f, 0.08f, 0.35f), std::sqrt(saturate(d / dmax)));
        else if (what == 1) col = lerp(Vec3(0.03f, 0.10f, 0.25f), Vec3(1.0f), saturate(f.foam[c]));
        else col = hsv(0.66f - 0.66f * saturate(std::sqrt(f.u[c] * f.u[c] + f.v[c] * f.v[c]) / vmax), 0.9f, 0.9f);
      }
      img.set(i, j, col);
    }
  return img;
}

// Water for a mesh made by water_mesh or ocean_mesh: clear and reflective where calm, white and
// rough where uv.x says there is foam.
inline Material water_material(Vec3 tint = Vec3(0.55f, 0.75f, 0.80f), Vec3 foam_color = Vec3(0.92f, 0.95f, 0.96f)) {
  Material m;
  m.name = "water";
  m.base_color = Vec3(1);
  m.transmission = 1;
  m.ior = 1.333f;
  m.roughness = 0.04f;
  m.transmission_color = tint;
  m.shader = [foam_color](const ShadeCtx& c, Surface& s) {
    float foam = smoothstep(0.15f, 0.75f, c.uv.x);
    s.base_color = lerp(s.base_color, foam_color, foam);
    s.transmission *= 1.0f - foam;
    s.roughness = lerp(s.roughness, 0.7f, foam);
  };
  return m;
}

// ---------------------------------------------------------------------------------------------
// Ocean
// ---------------------------------------------------------------------------------------------
// A deep-water sea as a sum of trochoidal (Gerstner) wave trains drawn from a wind spectrum. It is
// a plain function of position and time, so nothing is stored and any instant can be asked for.
// No two trains share a wavelength or a heading, so the pattern never repeats.
struct OceanParams {
  float significant_height = 2.0f;  // metres: the mean height of the highest third of the waves, four times the surface's standard deviation
  float wind_dir = 0;               // heading the waves travel toward: 0 is +X, pi/2 is +Z
  float peak_wavelength = 0;        // metres between the dominant crests; 0 picks a fully developed sea (about 39 times the height)
  float peak_sharpness = 1.0f;      // 1 is an old, fully developed sea (Pierson-Moskowitz); 3.3 a young wind sea (JONSWAP)
  float spread = 12.0f;             // how tightly headings follow the wind: 2 is confused, 12 a wind sea, 60 a long swell
  float min_wavelength = 0.6f;      // metres; the shortest train
  int waves = 96;                   // number of trains; the cost of one lookup is proportional to it
  float choppiness = 0.85f;         // 0 gives rounded sine waves, 1 the sharp crests of real deep-water waves
  float foam = 0;                   // more (positive) or fewer (negative) whitecaps; one unit is a big change
  float depth = 0;                  // metres of water for the wave speed; 0 means deep
  float gravity = 9.81f;
  uint32_t seed = 1;
};

struct OceanWave {
  double kx = 0, kz = 0;      // wave vector, radians per metre
  double omega = 0;           // radians per second
  double phase = 0;
  float amp = 0;              // metres
  float k = 0;                // length of the wave vector
  float wavelength = 0;
  float dx = 1, dz = 0;       // unit heading
  float lag_c[2] = {1, 1}, lag_s[2] = {0, 0};  // cos and sin of omega times the two foam look-back times
};

struct OceanPoint {
  Vec3 pos;            // where the water that rests at (x0, z0) is now; y is the height above the mean level
  Vec3 disp;           // pos minus the rest position: (sideways x, height, sideways z)
  Vec3 normal;         // unit, pointing up
  float jacobian = 1;  // area of a patch of surface relative to rest; near 0 the crest is folding over
  float foam = 0;      // 0..1, from the Jacobian now and a moment ago
};

struct Ocean {
  std::vector<OceanWave> waves;   // longest first
  float choppiness = 0.85f;
  float gravity = 9.81f;
  float depth = 0;
  float foam_start = 0.62f;       // Jacobian below this starts to foam
  float foam_full = 0.30f;        // Jacobian at or below this is all foam
  float foam_lag[2] = {0.6f, 1.4f};     // seconds; foam left where a crest broke this long ago...
  float foam_keep[2] = {0.7f, 0.4f};    // ...still shows this strongly

  // Adds one train. heading in radians (0 travels toward +X, pi/2 toward +Z).
  void add_wave(float wavelength, float amplitude, float heading, float phase = 0) {
    OceanWave w;
    w.wavelength = wavelength;
    w.k = TAU / wavelength;
    w.dx = std::cos(heading); w.dz = std::sin(heading);
    w.kx = (double)w.k * w.dx; w.kz = (double)w.k * w.dz;
    // Dispersion: omega^2 = g k tanh(k depth), which is g k in deep water.
    double gk = (double)gravity * w.k;
    w.omega = std::sqrt(depth > 0 ? gk * std::tanh((double)w.k * depth) : gk);
    w.phase = phase;
    w.amp = amplitude;
    for (int q = 0; q < 2; ++q) {
      w.lag_c[q] = (float)std::cos(w.omega * foam_lag[q]);
      w.lag_s[q] = (float)std::sin(w.omega * foam_lag[q]);
    }
    auto it = std::upper_bound(waves.begin(), waves.end(), w, [](const OceanWave& a, const OceanWave& b) { return a.wavelength > b.wavelength; });
    waves.insert(it, w);
  }

  // Sets the foam thresholds from how much this sea's surface stretches and squeezes: foam starts
  // where the Jacobian is `start` standard deviations below 1 and is full at `full`. With the
  // defaults a few percent of the sea carries some foam and about half a percent is white.
  void tune_foam(float start = 1.9f, float full = 3.0f) {
    double var = 0;
    for (const OceanWave& w : waves) var += 0.5 * sqr((double)w.amp * w.k * choppiness);
    float sd = (float)std::sqrt(var);
    if (sd <= 0) return;
    foam_start = 1.0f - start * sd;
    foam_full = 1.0f - full * sd;
  }

  // Four times the standard deviation of the surface height, from the trains themselves.
  float significant_height() const {
    double m0 = 0;
    for (const OceanWave& w : waves) m0 += 0.5 * (double)w.amp * w.amp;
    return (float)(4.0 * std::sqrt(m0));
  }
  // Speed of the crests of train i, metres per second.
  float phase_speed(size_t i) const { return (float)(waves[i].omega / waves[i].k); }

  static Ocean make(const OceanParams& p) {
    Ocean o;
    o.choppiness = p.choppiness;
    o.gravity = p.gravity;
    o.depth = p.depth;
    int n = std::max(1, p.waves);
    float hs = std::max(1e-4f, p.significant_height);
    // A fully developed sea: peak frequency 0.4 sqrt(g / Hs), which puts the crests about 39 Hs apart.
    double peak_l = p.peak_wavelength > 0 ? p.peak_wavelength : 39.0 * hs;
    double wp = std::sqrt((double)p.gravity * TAU / peak_l);
    double w_lo = 0.62 * wp, w_hi = std::sqrt((double)p.gravity * TAU / std::max(1e-3f, std::min(p.min_wavelength, (float)peak_l * 0.5f)));
    if (w_hi < w_lo * 1.5) w_hi = w_lo * 1.5;
    Rng rng(p.seed, 77);
    struct Pick { double w, amp2; float heading, phase; };
    std::vector<Pick> picks;
    double m0 = 0;
    // The spectrum on a fine ladder of frequencies with equal ratio between rungs.
    const int fine = 4096;
    const double lr = std::log(w_hi / w_lo);
    std::vector<double> energy((size_t)fine), cum((size_t)fine + 1, 0.0);
    double total = 0;
    for (int i = 0; i < fine; ++i) {
      double w = w_lo * std::exp(lr * (i + 0.5) / fine);
      double r = wp / w;
      double sv = std::exp(-1.25 * r * r * r * r) / (w * w * w * w * w);
      double sig = w <= wp ? 0.07 : 0.09;
      sv *= std::pow((double)std::max(1.0f, p.peak_sharpness), std::exp(-sqr(w - wp) / (2 * sig * sig * wp * wp)));
      energy[(size_t)i] = sv * w * lr / fine;  // S(w) dw for this rung
      total += energy[(size_t)i];
    }
    // Band edges: half the trains are spread by ratio, so short ripples are covered, and half by
    // energy, so the big waves near the peak are made of many trains and do not look regular.
    for (int i = 0; i < fine; ++i) cum[(size_t)i + 1] = cum[(size_t)i] + 0.5 / fine + 0.5 * energy[(size_t)i] / total;
    int rung = 0;
    for (int i = 0; i < n; ++i) {
      double c1 = (double)(i + 1) / n;
      int r0 = rung;
      while (rung < fine && cum[(size_t)rung + 1] <= c1 + 1e-12) ++rung;
      if (i == n - 1) rung = fine;
      if (rung == r0) { if (rung >= fine) break; ++rung; }
      double e0 = w_lo * std::exp(lr * r0 / fine), e1 = w_lo * std::exp(lr * rung / fine);
      double band = 0;
      for (int q = r0; q < rung; ++q) band += energy[(size_t)q];
      double w = e0 + (e1 - e0) * (0.25 + 0.5 * rng.f());
      double amp2 = 2.0 * band;
      // Headings: tight around the wind at the peak, wider for the short waves (Mitsuyasu's
      // cos^2s spread). Drawn by rejection from a stream that depends only on the seed.
      double sp = (double)p.spread * (w <= wp ? std::pow(w / wp, 5.0) : std::pow(w / wp, -2.5));
      sp = std::max(sp, 1.5);
      float off = 0;
      for (int tries = 0; tries < 64; ++tries) {
        off = (rng.f() * 2 - 1) * PI;
        if (rng.f() <= std::pow(std::max(0.0, std::cos(0.5 * (double)off)), 2.0 * sp)) break;
      }
      picks.push_back({w, amp2, p.wind_dir + off, rng.f() * TAU});
      m0 += 0.5 * amp2;
    }
    // Scale so the sea has exactly the height asked for.
    double scale = m0 > 0 ? sqr((double)hs / 4.0) / m0 : 0.0;
    for (const Pick& k : picks) {
      double wavenumber = k.w * k.w / p.gravity;  // deep water
      if (p.depth > 0)                             // finite depth: solve w^2 = g k tanh(k d)
        for (int it = 0; it < 30; ++it) wavenumber = k.w * k.w / (p.gravity * std::tanh(wavenumber * p.depth));
      o.add_wave((float)(TAU / wavenumber), (float)std::sqrt(k.amp2 * scale), k.heading, k.phase);
    }
    o.tune_foam(1.9f - p.foam, 3.0f - p.foam);
    return o;
  }

  // The water that rests at (x0, z0), at time t: where it is, the surface normal there and foam.
  // Trains shorter than min_wavelength are left out and those up to twice that are faded, which is
  // how a coarse mesh or a distant pixel avoids aliasing.
  OceanPoint displace(double x0, double z0, double t, float min_wavelength = 0) const {
    float hx = 0, hy = 0, hz = 0;                 // displacement
    float jxx = 0, jzz = 0, jxz = 0, yx = 0, yz = 0;
    float lxx[2] = {0, 0}, lzz[2] = {0, 0}, lxz[2] = {0, 0};
    for (const OceanWave& w : waves) {
      if (w.wavelength <= min_wavelength) break;
      float fade = min_wavelength > 0 ? std::min(1.0f, (w.wavelength - min_wavelength) / min_wavelength) : 1.0f;
      double th = w.kx * x0 + w.kz * z0 - w.omega * t + w.phase;
      th -= 6.283185307179586 * std::floor(th * 0.15915494309189535);
      float s = std::sin((float)th), c = std::cos((float)th);
      float a = w.amp * fade, q = a * choppiness, ak = q * w.k;
      hx -= q * w.dx * s;
      hz -= q * w.dz * s;
      hy += a * c;
      jxx += ak * w.dx * w.dx * c;
      jzz += ak * w.dz * w.dz * c;
      jxz += ak * w.dx * w.dz * c;
      yx -= a * w.k * w.dx * s;
      yz -= a * w.k * w.dz * s;
      for (int g = 0; g < 2; ++g) {
        // cos of the phase this train had foam_lag[g] seconds ago.
        float cl = c * w.lag_c[g] - s * w.lag_s[g];
        lxx[g] += ak * w.dx * w.dx * cl;
        lzz[g] += ak * w.dz * w.dz * cl;
        lxz[g] += ak * w.dx * w.dz * cl;
      }
    }
    OceanPoint o;
    o.disp = Vec3(hx, hy, hz);
    o.pos = Vec3((float)x0 + hx, hy, (float)z0 + hz);
    Vec3 tx(1 - jxx, yx, -jxz), tz(-jxz, yz, 1 - jzz);
    Vec3 nn = cross(tz, tx);
    if (nn.y < 0) nn = -nn;
    o.normal = length2(nn) > 0 ? normalize(nn) : Vec3(0, 1, 0);
    o.jacobian = (1 - jxx) * (1 - jzz) - jxz * jxz;
    float fo = saturate((foam_start - o.jacobian) / (foam_start - foam_full));
    for (int g = 0; g < 2; ++g) {
      float jl = (1 - lxx[g]) * (1 - lzz[g]) - lxz[g] * lxz[g];
      fo = std::max(fo, foam_keep[g] * saturate((foam_start - jl) / (foam_start - foam_full)));
    }
    o.foam = fo;
    return o;
  }

  // The surface straight above world position (x, z): finds the resting point whose water is there
  // now. pos.y is the height.
  OceanPoint at(double x, double z, double t, float min_wavelength = 0, int iterations = 4) const {
    double x0 = x, z0 = z;
    OceanPoint p;
    for (int i = 0; i < iterations; ++i) {
      p = displace(x0, z0, t, min_wavelength);
      x0 = x - (double)p.disp.x;
      z0 = z - (double)p.disp.z;
    }
    p = displace(x0, z0, t, min_wavelength);
    return p;
  }
  float height(double x, double z, double t) const { return at(x, z, t).disp.y; }
};

struct OceanMeshOpts {
  int segments = 256;      // vertices across the view
  int rings = 448;         // vertices from near to far
  float near = 0;          // metres from the point under the camera to the first ring; 0 chooses from the view
  float far = 4000;        // metres to the last ring that carries waves
  float margin = 0.12f;    // radians added to each side of the view
  float sea_level = 0;     // world height of the mean surface
  bool horizon = true;     // add one flat ring far out so the sea meets the sky
};

// Rewrites `out` as the sea seen from `cam` at time t and bumps its version. The grid is a fan of
// rings around the point under the camera, covering the view and a margin, with cells that grow in
// proportion to distance; each vertex carries only the waves its cell can show. Angles are tied to
// the world, so a pan does not slide the grid over the water. uv.x is foam, uv.y the height in metres.
inline void ocean_mesh(const Ocean& sea, const Camera& cam, double t, float aspect, Mesh& out, const OceanMeshOpts& o = OceanMeshOpts()) {
  uint64_t version = out.version + 1;
  out.p.clear(); out.n.clear(); out.uv.clear(); out.idx.clear();
  out.version = version;
  Vec3 right, up, fwd;
  cam.basis(right, up, fwd);
  float height = std::max(0.25f, std::fabs(cam.pos.y - o.sea_level));
  float hs = sea.significant_height();
  // How wide the view is on the water, and how close its nearest point lies.
  float heading = std::atan2(fwd.z, fwd.x), half = 0, nearest = INF;
  for (int k = 0; k < 32; ++k) {
    float s = (float)(k % 8) / 7.0f;
    int edge = k / 8;
    float sx = edge == 0 ? s : edge == 1 ? s : edge == 2 ? 0.0f : 1.0f, sy = edge == 0 ? 0.0f : edge == 1 ? 1.0f : s;
    Vec3 d = cam.ray(sx, sy, aspect).d;
    float flat = std::sqrt(d.x * d.x + d.z * d.z);
    if (flat > 1e-4f) {
      float da = std::atan2(d.z, d.x) - heading;
      da -= TAU * std::floor(da / TAU + 0.5f);
      half = std::max(half, std::fabs(da));
    }
    // A ray that reaches the wave troughs or crests soonest.
    if (d.y < -1e-4f) nearest = std::min(nearest, flat * std::max(0.0f, height - hs) / -d.y);
  }
  Vec2 film;
  float zdepth = 0;
  bool looking_down = cam.project(cam.pos - Vec3(0, 1, 0), aspect, film, &zdepth) && film.x > -0.2f && film.x < 1.2f && film.y > -0.2f && film.y < 1.2f;
  bool full = looking_down || half + o.margin >= PI * 0.95f;
  int S = std::max(8, o.segments), R = std::max(4, o.rings);
  float sector = full ? TAU : 2 * (half + o.margin);
  float dphi = sector / (float)S;
  // Start on a multiple of the angular step so the grid does not turn with the camera.
  float phi0 = full ? 0.0f : std::floor((heading - 0.5f * sector) / dphi) * dphi;
  float r_far = std::max(o.far, 10.0f);
  float r_near = o.near > 0 ? o.near : clampf(0.6f * nearest - 2 * hs, 0.05f * height, 0.5f * r_far);
  if (full && o.near <= 0) r_near = std::min(r_near, 0.25f * height);
  float growth = std::pow(r_far / r_near, 1.0f / (float)(R - 1));
  int cols = S + 1;
  int ring_count = R + (o.horizon ? 1 : 0);
  out.p.resize((size_t)cols * ring_count);
  out.n.resize(out.p.size());
  out.uv.resize(out.p.size());
  double cx = cam.pos.x, cz = cam.pos.z;
  parallel_for(0, ring_count, [&](int k, int) {
    bool flat_ring = k >= R;
    float r = flat_ring ? r_far * 40.0f : r_near * std::pow(growth, (float)k);
    float cell = r * std::max(dphi, growth - 1.0f);
    for (int s = 0; s < cols; ++s) {
      float phi = phi0 + dphi * (float)(full && s == S ? 0 : s);
      double x0 = cx + (double)r * std::cos(phi), z0 = cz + (double)r * std::sin(phi);
      size_t v = (size_t)k * cols + s;
      if (flat_ring) {
        out.p[v] = Vec3((float)x0, o.sea_level, (float)z0);
        out.n[v] = Vec3(0, 1, 0);
        out.uv[v] = Vec2(0, 0);
        continue;
      }
      // Waves fade out toward the last ring so the flat one beyond joins without a step.
      float edge = flat_ring ? 0.0f : 1.0f - smoothstep(0.7f, 1.0f, r / r_far);
      OceanPoint pt = sea.displace(x0, z0, t, 2.0f * cell);
      Vec3 d = pt.disp * edge;
      out.p[v] = Vec3((float)x0 + d.x, o.sea_level + d.y, (float)z0 + d.z);
      out.n[v] = normalize(lerp(Vec3(0, 1, 0), pt.normal, edge));
      out.uv[v] = Vec2(pt.foam * edge, d.y);
    }
  }, 8);
  for (int k = 0; k + 1 < ring_count; ++k)
    for (int s = 0; s < S; ++s) {
      uint32_t a = (uint32_t)(k * cols + s), b = a + 1, c = a + (uint32_t)cols, d = c + 1;
      out.idx.insert(out.idx.end(), {a, b, d, a, d, c});
    }
  if (full) {  // close the hole under the camera
    OceanPoint pt = sea.displace(cx, cz, t, 2.0f * r_near);
    uint32_t centre = (uint32_t)out.p.size();
    out.p.push_back(Vec3((float)cx + pt.disp.x, o.sea_level + pt.disp.y, (float)cz + pt.disp.z));
    out.n.push_back(pt.normal);
    out.uv.push_back(Vec2(pt.foam, pt.disp.y));
    for (int s = 0; s < S; ++s) out.idx.insert(out.idx.end(), {centre, (uint32_t)(s + 1), (uint32_t)s});
  }
}

// A shader for the sea that works out the surface under every pixel from the wave trains
// themselves, down to waves about two pixels long, so ripples far finer than the mesh still catch
// the light, and foam is drawn per pixel. Costs one pass over the trains per iteration per hit.
// The Ocean must outlive the material.
inline Material ocean_material(const Ocean* sea, float sea_level = 0, Vec3 tint = Vec3(0.35f, 0.62f, 0.72f),
                               Vec3 foam_color = Vec3(0.92f, 0.95f, 0.96f), int iterations = 2) {
  Material m = water_material(tint, foam_color);
  m.name = "ocean";
  m.shader = [sea, sea_level, foam_color, iterations](const ShadeCtx& c, Surface& s) {
    (void)sea_level;
    OceanPoint pt = sea->at(c.p.x, c.p.z, c.time, 2.0f * c.footprint, iterations);
    s.normal = pt.normal;
    float foam = smoothstep(0.15f, 0.75f, pt.foam);
    s.base_color = lerp(s.base_color, foam_color, foam);
    s.transmission *= 1.0f - foam;
    s.roughness = lerp(s.roughness, 0.7f, foam);
  };
  return m;
}

// ---------------------------------------------------------------------------------------------
// Smoke
// ---------------------------------------------------------------------------------------------
// Where smoke comes from: a ball in which density and heat are held at set values, like a burner.
struct SmokeSource {
  Vec3 pos;
  float radius = 0.4f;        // metres
  float density = 1;          // density held inside
  float heat = 1;             // heat held inside; heat makes the smoke rise
  Vec3 velocity{0, 0, 0};     // a push given to the air inside, metres per second
  double t0 = 0, t1 = 1e30;   // active between these times
  float flicker = 0.35f;      // 0..1, how much the output wanders from moment to moment
};

struct SmokeParams {
  int nx = 48, ny = 72, nz = 48;    // cells
  Vec3 lo{-2, 0, -2}, hi{2, 6, 2};  // the box of air simulated; smoke that reaches the top leaves
  std::vector<SmokeSource> sources;
  float buoyancy = 4.0f;       // upward acceleration per unit of heat, m/s^2
  float weight = 0.25f;        // downward acceleration per unit of density
  float vorticity = 1.5f;      // how strongly small swirls are put back after the grid blurs them; 0 is off
  float fade = 0.12f;          // share of the density lost per second
  float cooling = 0.55f;       // share of the heat lost per second
  float turbulence = 0.6f;     // random stirring inside the sources, metres per second
  Vec3 wind{0, 0, 0};          // carries everything sideways, metres per second
  double duration = 6;         // seconds to record
  double fps = 24;             // recorded grids per second
  int substeps = 1;            // solver steps per recorded grid
  int pressure_iterations = 32;
  bool record_heat = false;    // also keep 8-bit heat grids, for fire that glows
  uint32_t seed = 1;
};

// The solver: semi-Lagrangian advection (midpoint back-trace), buoyancy, vorticity confinement and
// a pressure projection (red-black successive over-relaxation) on a cell-centred grid, after Stam
// 1999 and Fedkiw et al. 2001. Walls on the sides and floor, open at the top.
struct SmokeSolver {
  SmokeParams P;
  int nx = 0, ny = 0, nz = 0;
  Vec3 cell;
  double time = 0;
  long long steps = 0;
  std::vector<float> vx, vy, vz, den, heat;
  std::vector<float> ax, ay, az, ad, ah, pr, dv, wx, wy, wz, wm;  // scratch

  size_t at(int i, int j, int k) const { return ((size_t)k * ny + j) * nx + i; }
  Vec3 centre(int i, int j, int k) const {
    return P.lo + Vec3(((float)i + 0.5f) * cell.x, ((float)j + 0.5f) * cell.y, ((float)k + 0.5f) * cell.z);
  }
  void init(const SmokeParams& p) {
    P = p;
    // Even counts: the pressure solve colours the cells in two sets, which needs even loops.
    nx = std::max(4, p.nx + (p.nx & 1)); ny = std::max(4, p.ny + (p.ny & 1)); nz = std::max(4, p.nz + (p.nz & 1));
    cell = Vec3((p.hi.x - p.lo.x) / (float)nx, (p.hi.y - p.lo.y) / (float)ny, (p.hi.z - p.lo.z) / (float)nz);
    time = 0;
    steps = 0;
    size_t n = (size_t)nx * ny * nz;
    for (std::vector<float>* a : {&vx, &vy, &vz, &den, &heat, &ax, &ay, &az, &ad, &ah, &pr, &dv, &wx, &wy, &wz, &wm}) a->assign(n, 0.0f);
  }
  // Trilinear lookup at a position given in cells (0 is the centre of the first cell).
  float tri(const std::vector<float>& f, float x, float y, float z) const {
    x = clampf(x, 0.0f, (float)(nx - 1)); y = clampf(y, 0.0f, (float)(ny - 1)); z = clampf(z, 0.0f, (float)(nz - 1));
    int i = std::min((int)x, nx - 2), j = std::min((int)y, ny - 2), k = std::min((int)z, nz - 2);
    float tx = x - (float)i, ty = y - (float)j, tz = z - (float)k;
    const float* a = &f[at(i, j, k)];
    size_t sy = (size_t)nx, sz = (size_t)nx * ny;
    float c00 = lerp(a[0], a[1], tx), c10 = lerp(a[sy], a[sy + 1], tx);
    float c01 = lerp(a[sz], a[sz + 1], tx), c11 = lerp(a[sz + sy], a[sz + sy + 1], tx);
    return lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz);
  }

  void add_sources(float dt) {
    for (size_t q = 0; q < P.sources.size(); ++q) {
      const SmokeSource& s = P.sources[q];
      if (time < s.t0 || time >= s.t1) continue;
      // The rate wanders smoothly in time; the wander depends only on the seed and the clock.
      double ft = time * 7.0;
      uint32_t t0i = (uint32_t)std::floor(ft);
      float u = (float)(ft - std::floor(ft));
      float wob = lerp(hash01(P.seed, (uint32_t)q, t0i), hash01(P.seed, (uint32_t)q, t0i + 1), u * u * (3 - 2 * u)) * 2 - 1;
      float level = std::max(0.0f, 1.0f + s.flicker * wob);
      bool push = length2(s.velocity) > 0;
      int i0 = clampi((int)((s.pos.x - s.radius - P.lo.x) / cell.x), 0, nx - 1), i1 = clampi((int)((s.pos.x + s.radius - P.lo.x) / cell.x) + 1, 0, nx - 1);
      int j0 = clampi((int)((s.pos.y - s.radius - P.lo.y) / cell.y), 0, ny - 1), j1 = clampi((int)((s.pos.y + s.radius - P.lo.y) / cell.y) + 1, 0, ny - 1);
      int k0 = clampi((int)((s.pos.z - s.radius - P.lo.z) / cell.z), 0, nz - 1), k1 = clampi((int)((s.pos.z + s.radius - P.lo.z) / cell.z) + 1, 0, nz - 1);
      for (int k = k0; k <= k1; ++k)
        for (int j = j0; j <= j1; ++j)
          for (int i = i0; i <= i1; ++i) {
            float d = length(centre(i, j, k) - s.pos) / std::max(1e-4f, s.radius);
            if (d >= 1) continue;
            float wgt = 1.0f - smoothstep(0.55f, 1.0f, d);  // full in the core, soft at the rim
            size_t c = at(i, j, k);
            den[c] = std::max(den[c], s.density * level * wgt);
            heat[c] = std::max(heat[c], s.heat * level * wgt);
            if (push) {
              float b = std::min(1.0f, 10.0f * dt) * wgt;
              vx[c] = lerp(vx[c], s.velocity.x, b); vy[c] = lerp(vy[c], s.velocity.y, b); vz[c] = lerp(vz[c], s.velocity.z, b);
            }
            // A little random stirring starts the billows; it comes from a hash of the cell and step.
            uint32_t hsh = hash4(P.seed, (uint32_t)c, (uint32_t)steps, 0x51u);
            float amp = P.turbulence * wgt * std::sqrt(std::min(1.0f, 24.0f * dt));
            vx[c] += amp * (u01(hsh) - 0.5f);
            vy[c] += amp * (u01(hash32(hsh)) - 0.5f);
            vz[c] += amp * (u01(hash32(hsh ^ 0x9e3779b9u)) - 0.5f);
          }
    }
  }

  // Buoyancy, then vorticity confinement: a force that spins each swirl up around its own axis.
  void add_forces(float dt) {
    const float B = P.buoyancy, Wt = P.weight;
    detail::rows(nz, nx * ny, [&](int k) {
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          size_t c = at(i, j, k);
          vy[c] += dt * (B * heat[c] - Wt * den[c]);
        }
    });
    if (P.vorticity <= 0) return;
    const size_t sy = (size_t)nx, sz = (size_t)nx * ny;
    const Vec3 inv(0.5f / cell.x, 0.5f / cell.y, 0.5f / cell.z);
    detail::rows(nz, nx * ny, [&](int k) {
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          size_t c = at(i, j, k);
          if (i == 0 || j == 0 || k == 0 || i == nx - 1 || j == ny - 1 || k == nz - 1) { wx[c] = wy[c] = wz[c] = wm[c] = 0; continue; }
          float cx = (vz[c + sy] - vz[c - sy]) * inv.y - (vy[c + sz] - vy[c - sz]) * inv.z;
          float cy = (vx[c + sz] - vx[c - sz]) * inv.z - (vz[c + 1] - vz[c - 1]) * inv.x;
          float cz = (vy[c + 1] - vy[c - 1]) * inv.x - (vx[c + sy] - vx[c - sy]) * inv.y;
          wx[c] = cx; wy[c] = cy; wz[c] = cz;
          wm[c] = std::sqrt(cx * cx + cy * cy + cz * cz);
        }
    });
    const float eps = P.vorticity * std::min(cell.x, std::min(cell.y, cell.z));
    detail::rows(nz, nx * ny, [&](int k) {
      if (k < 2 || k > nz - 3) return;
      for (int j = 2; j < ny - 2; ++j)
        for (int i = 2; i < nx - 2; ++i) {
          size_t c = at(i, j, k);
          Vec3 grad((wm[c + 1] - wm[c - 1]) * inv.x, (wm[c + sy] - wm[c - sy]) * inv.y, (wm[c + sz] - wm[c - sz]) * inv.z);
          float len = length(grad);
          if (len < 1e-6f) continue;
          Vec3 f = cross(grad / len, Vec3(wx[c], wy[c], wz[c])) * eps;
          vx[c] += dt * f.x; vy[c] += dt * f.y; vz[c] += dt * f.z;
        }
    });
  }

  // Velocity with the wall rule applied: nothing passes the sides or the floor; the top is open.
  float wall_vx(int i, int j, int k) const { return (i < 0 || i >= nx) ? -vx[at(clampi(i, 0, nx - 1), j, k)] : vx[at(i, j, k)]; }
  float wall_vy(int i, int j, int k) const { return j < 0 ? -vy[at(i, 0, k)] : j >= ny ? vy[at(i, ny - 1, k)] : vy[at(i, j, k)]; }
  float wall_vz(int i, int j, int k) const { return (k < 0 || k >= nz) ? -vz[at(i, j, clampi(k, 0, nz - 1))] : vz[at(i, j, k)]; }
  float divergence(int i, int j, int k) const {
    return (wall_vx(i + 1, j, k) - wall_vx(i - 1, j, k)) * (0.5f / cell.x) + (wall_vy(i, j + 1, k) - wall_vy(i, j - 1, k)) * (0.5f / cell.y) +
           (wall_vz(i, j, k + 1) - wall_vz(i, j, k - 1)) * (0.5f / cell.z);
  }
  // Root mean square of the divergence: how far the air is from neither piling up nor thinning.
  double divergence_rms() const {
    double sum = 0;
    for (int k = 0; k < nz; ++k)
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) sum += sqr((double)divergence(i, j, k));
    return std::sqrt(sum / ((double)nx * ny * nz));
  }

  // Removes the part of the velocity that would compress the air. The pressure equation is built
  // from the same centred differences as divergence() and the gradient below, so the result has
  // zero divergence by that same measure once the iteration has converged. Walls mirror the
  // pressure; the open top holds it at zero. Cells are relaxed in two colours so that the order
  // of the work, and therefore the result, does not depend on the threads.
  void project() {
    const size_t sy = (size_t)nx, sz = (size_t)nx * ny;
    const float cxx = 0.25f / (cell.x * cell.x), cyy = 0.25f / (cell.y * cell.y), czz = 0.25f / (cell.z * cell.z);
    const float diag = 2.0f * (cxx + cyy + czz);
    detail::rows(nz, nx * ny, [&](int k) {
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) { dv[at(i, j, k)] = divergence(i, j, k); pr[at(i, j, k)] = 0; }
    });
    // Each cell is tied to the cells two away, and at a wall to its neighbour. Along one axis that
    // is a single loop 0, 2, 4, ... n-2, n-1, n-3, ... 3, 1; alternate colours around it.
    auto colour_of = [](int i) { return (i & 1) ? 1 ^ (((i - 1) >> 1) & 1) : ((i >> 1) & 1); };
    auto mirror = [](int i, int n) { return i < 0 ? -1 - i : (i >= n ? 2 * n - 1 - i : i); };
    const float relax = 1.6f;
    for (int it = 0; it < P.pressure_iterations; ++it)
      for (int colour = 0; colour < 2; ++colour)
        detail::rows(nz, nx * ny, [&](int k) {
          int kc = colour_of(k);
          size_t kb = at(0, 0, mirror(k - 2, nz)), kf = at(0, 0, mirror(k + 2, nz));
          for (int j = 0; j < ny; ++j) {
            int jc = colour_of(j);
            size_t jd = (size_t)mirror(j - 2, ny) * sy, ju = (size_t)mirror(j + 2, ny) * sy;
            float top_sign = j + 2 < ny ? 1.0f : -1.0f;
            size_t row = at(0, j, k);
            for (int i = 0; i < nx; ++i) {
              if (((colour_of(i) + jc + kc) & 1) != colour) continue;
              size_t c = row + (size_t)i;
              float sum = cxx * (pr[row + (size_t)mirror(i - 2, nx)] + pr[row + (size_t)mirror(i + 2, nx)]) +
                          cyy * (pr[(size_t)k * sz + jd + (size_t)i] + top_sign * pr[(size_t)k * sz + ju + (size_t)i]) +
                          czz * (pr[kb + (size_t)j * sy + (size_t)i] + pr[kf + (size_t)j * sy + (size_t)i]);
              pr[c] += relax * ((sum - dv[c]) / diag - pr[c]);
            }
          }
        });
    detail::rows(nz, nx * ny, [&](int k) {
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          size_t c = at(i, j, k);
          float pw = i > 0 ? pr[c - 1] : pr[c], pe = i < nx - 1 ? pr[c + 1] : pr[c];
          float pd = j > 0 ? pr[c - sy] : pr[c], pu = j < ny - 1 ? pr[c + sy] : -pr[c];
          float pb = k > 0 ? pr[c - sz] : pr[c], pf = k < nz - 1 ? pr[c + sz] : pr[c];
          ax[c] = vx[c] - (pe - pw) * (0.5f / cell.x);
          ay[c] = vy[c] - (pu - pd) * (0.5f / cell.y);
          az[c] = vz[c] - (pf - pb) * (0.5f / cell.z);
        }
    });
    vx.swap(ax); vy.swap(ay); vz.swap(az);
  }

  // Carries velocity, density and heat along the flow: each cell takes the value found a step upstream.
  void advect(float dt) {
    const Vec3 s(dt / cell.x, dt / cell.y, dt / cell.z);
    const Vec3 wind = P.wind;
    const float keep_d = std::exp(-P.fade * dt), keep_h = std::exp(-P.cooling * dt);
    detail::rows(nz, nx * ny, [&](int k) {
      for (int j = 0; j < ny; ++j)
        for (int i = 0; i < nx; ++i) {
          size_t c = at(i, j, k);
          float x = (float)i, y = (float)j, z = (float)k;
          // Midpoint rule: look up the velocity half a step back, then go a full step with it.
          float mx = x - 0.5f * s.x * (vx[c] + wind.x), my = y - 0.5f * s.y * (vy[c] + wind.y), mz = z - 0.5f * s.z * (vz[c] + wind.z);
          float bx = x - s.x * (tri(vx, mx, my, mz) + wind.x), by = y - s.y * (tri(vy, mx, my, mz) + wind.y), bz = z - s.z * (tri(vz, mx, my, mz) + wind.z);
          ax[c] = tri(vx, bx, by, bz); ay[c] = tri(vy, bx, by, bz); az[c] = tri(vz, bx, by, bz);
          // Air entering through the open top or with the wind is clean.
          bool outside = bx < -0.5f || bx > (float)nx - 0.5f || by > (float)ny - 0.5f || bz < -0.5f || bz > (float)nz - 0.5f;
          ad[c] = outside ? 0.0f : tri(den, bx, by, bz) * keep_d;
          ah[c] = outside ? 0.0f : tri(heat, bx, by, bz) * keep_h;
        }
    });
    vx.swap(ax); vy.swap(ay); vz.swap(az); den.swap(ad); heat.swap(ah);
  }

  void step(float dt) {
    add_sources(dt);
    add_forces(dt);
    project();
    advect(dt);
    time += dt;
    ++steps;
  }
};

// A finished smoke simulation: one 8-bit density grid per recorded step.
struct SmokeBake {
  int nx = 0, ny = 0, nz = 0;
  Vec3 lo, hi, cell;
  double fps = 24;
  std::vector<std::vector<uint8_t>> density_grids, heat_grids;
  std::vector<float> density_scale, heat_scale;   // the value a byte of 255 stands for, per grid
  double bake_seconds = 0;

  double duration() const { return density_grids.empty() ? 0.0 : (double)(density_grids.size() - 1) / fps; }
  size_t bytes() const {
    size_t n = 0;
    for (const auto& g : density_grids) n += g.size();
    for (const auto& g : heat_grids) n += g.size();
    return n;
  }
  static void pack(const std::vector<float>& f, std::vector<std::vector<uint8_t>>& grids, std::vector<float>& scales) {
    float top = 0;
    for (float v : f) top = std::max(top, v);
    float scale = top > 0 ? top : 1.0f;
    std::vector<uint8_t> g(f.size());
    for (size_t i = 0; i < f.size(); ++i) g[i] = (uint8_t)(saturate(f[i] / scale) * 255.0f + 0.5f);
    grids.push_back(std::move(g));
    scales.push_back(scale);
  }
  float lookup(const std::vector<std::vector<uint8_t>>& grids, const std::vector<float>& scales, Vec3 p, double t) const {
    if (grids.empty()) return 0;
    if (p.x < lo.x || p.y < lo.y || p.z < lo.z || p.x > hi.x || p.y > hi.y || p.z > hi.z) return 0;
    float x = clampf((p.x - lo.x) / cell.x - 0.5f, 0.0f, (float)(nx - 1));
    float y = clampf((p.y - lo.y) / cell.y - 0.5f, 0.0f, (float)(ny - 1));
    float z = clampf((p.z - lo.z) / cell.z - 0.5f, 0.0f, (float)(nz - 1));
    int i = std::min((int)x, nx - 2), j = std::min((int)y, ny - 2), k = std::min((int)z, nz - 2);
    float tx = x - (float)i, ty = y - (float)j, tz = z - (float)k;
    double ft = std::min(std::max(t * fps, 0.0), (double)(grids.size() - 1));
    size_t g0 = (size_t)ft, g1 = std::min(g0 + 1, grids.size() - 1);
    float a = (float)(ft - (double)g0);
    size_t c = ((size_t)k * ny + j) * nx + i, sy = (size_t)nx, sz = (size_t)nx * ny;
    float out = 0;
    for (int pass = 0; pass < 2; ++pass) {
      float wgt = pass == 0 ? 1.0f - a : a;
      if (wgt <= 0) continue;
      const uint8_t* q = grids[pass == 0 ? g0 : g1].data() + c;
      float c00 = lerp((float)q[0], (float)q[1], tx), c10 = lerp((float)q[sy], (float)q[sy + 1], tx);
      float c01 = lerp((float)q[sz], (float)q[sz + 1], tx), c11 = lerp((float)q[sz + sy], (float)q[sz + sy + 1], tx);
      out += wgt * lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz) * (scales[pass == 0 ? g0 : g1] / 255.0f);
    }
    return out;
  }
  // Smoke density at a world position and time: trilinear in space, linear in time, zero outside the box.
  float density(Vec3 p, double t) const { return lookup(density_grids, density_scale, p, t); }
  float heat(Vec3 p, double t) const { return lookup(heat_grids, heat_scale, p, t); }
  // The largest density any lookup at time t can return.
  float density_max(double t) const {
    if (density_scale.empty()) return 0;
    double ft = std::min(std::max(t * fps, 0.0), (double)(density_scale.size() - 1));
    size_t g0 = (size_t)ft, g1 = std::min(g0 + 1, density_scale.size() - 1);
    return std::max(density_scale[g0], density_scale[g1]);
  }
};

// Runs the whole smoke simulation and records it. Call once, from Film::build.
inline std::shared_ptr<SmokeBake> bake_smoke(const SmokeParams& p) {
  Timer timer;
  SmokeSolver s;
  s.init(p);
  auto b = std::make_shared<SmokeBake>();
  b->nx = s.nx; b->ny = s.ny; b->nz = s.nz; b->lo = p.lo; b->hi = p.hi; b->cell = s.cell;
  b->fps = p.fps > 0 ? p.fps : 24.0;
  int n = (int)std::floor(std::max(0.0, p.duration) * b->fps + 1e-6) + 1, sub = std::max(1, p.substeps);
  for (int k = 0; k < n; ++k) {
    SmokeBake::pack(s.den, b->density_grids, b->density_scale);
    if (p.record_heat) SmokeBake::pack(s.heat, b->heat_grids, b->heat_scale);
    if (k + 1 < n)
      for (int q = 0; q < sub; ++q) s.step((float)(1.0 / (b->fps * sub)));
  }
  b->bake_seconds = timer.seconds();
  return b;
}

// The smoke at time t as a scene volume. Set it into Scene::volumes each frame, from Film::animate.
// `thickness` is the extinction per metre that a density of 1 stands for.
inline Volume smoke_volume(const std::shared_ptr<const SmokeBake>& bake, double t, float thickness = 6.0f, Vec3 albedo = Vec3(0.75f)) {
  Volume v;
  v.name = "smoke";
  v.bounds.lo = bake->lo;
  v.bounds.hi = bake->hi;
  v.density = [bake, t](Vec3 p) { return bake->density(p, t); };
  v.density_scale = thickness;
  v.density_max = bake->density_max(t);
  v.albedo = albedo;
  return v;
}

}  // namespace fluid
}  // namespace lk
