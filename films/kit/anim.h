// Leonardo film kit · anim.h
// Motion as plain functions of time: easing, keyframe tracks, splines, smooth noise and camera moves.
//
// Rule for the whole kit: every frame must be computable on its own. Nothing here keeps state between
// frames, so any shot or frame can be rendered alone and gives the same picture as in a full run.
// A simulation is the one exception: run it once, store every frame, and look the frame up.
#pragma once

#include "core.h"

namespace lk {

// ---------------------------------------------------------------------------------------------
// Easing. Each takes progress u in [0, 1] and returns eased progress. Inputs are clamped.
// ---------------------------------------------------------------------------------------------
namespace ease {
inline float linear(float u) { return saturate(u); }
inline float in_quad(float u) { u = saturate(u); return u * u; }
inline float out_quad(float u) { u = saturate(u); return 1 - (1 - u) * (1 - u); }
inline float in_out_quad(float u) { u = saturate(u); return u < 0.5f ? 2 * u * u : 1 - 2 * (1 - u) * (1 - u); }
inline float in_cubic(float u) { u = saturate(u); return u * u * u; }
inline float out_cubic(float u) { u = saturate(u); float v = 1 - u; return 1 - v * v * v; }
inline float in_out_cubic(float u) { u = saturate(u); float v = 1 - u; return u < 0.5f ? 4 * u * u * u : 1 - 4 * v * v * v; }
inline float in_quart(float u) { u = saturate(u); return u * u * u * u; }
inline float out_quart(float u) { u = saturate(u); float v = 1 - u; return 1 - v * v * v * v; }
inline float in_out_sine(float u) { u = saturate(u); return 0.5f - 0.5f * std::cos(PI * u); }
inline float in_expo(float u) { u = saturate(u); return u <= 0 ? 0 : std::pow(2.0f, 10 * u - 10); }
inline float out_expo(float u) { u = saturate(u); return u >= 1 ? 1 : 1 - std::pow(2.0f, -10 * u); }
// Fast in the middle, soft at both ends. The usual choice for a whip pan.
inline float in_out_expo(float u) {
  u = saturate(u);
  if (u <= 0) return 0;
  if (u >= 1) return 1;
  return u < 0.5f ? 0.5f * std::pow(2.0f, 20 * u - 10) : 1 - 0.5f * std::pow(2.0f, -20 * u + 10);
}
// Smoothstep and its smoother cousin: zero velocity at both ends.
inline float smooth(float u) { u = saturate(u); return u * u * (3 - 2 * u); }
inline float smoother(float u) { u = saturate(u); return u * u * u * (u * (u * 6 - 15) + 10); }
// Overshoots the target a little and settles. For a mechanical move that should feel as if it has weight.
inline float out_back(float u, float overshoot = 1.70158f) {
  u = saturate(u) - 1;
  return 1 + u * u * ((overshoot + 1) * u + overshoot);
}
// Pulls back before going. Anticipation.
inline float in_back(float u, float overshoot = 1.70158f) {
  u = saturate(u);
  return u * u * ((overshoot + 1) * u - overshoot);
}
// A damped spring that starts at 0 and settles at 1. Closed form, so it needs no state.
// frequency in cycles over the unit interval, damping 0..1 where 1 is critically damped.
inline float spring(float u, float frequency = 3.0f, float damping = 0.5f) {
  u = std::max(0.0f, u);
  float w = TAU * frequency;
  if (damping >= 1.0f) return 1 - std::exp(-w * u) * (1 + w * u);
  float wd = w * std::sqrt(1 - damping * damping);
  return 1 - std::exp(-damping * w * u) * (std::cos(wd * u) + (damping * w / wd) * std::sin(wd * u));
}
// Bounces to rest at 1.
inline float out_bounce(float u) {
  u = saturate(u);
  const float n = 7.5625f, d = 2.75f;
  if (u < 1 / d) return n * u * u;
  if (u < 2 / d) { u -= 1.5f / d; return n * u * u + 0.75f; }
  if (u < 2.5f / d) { u -= 2.25f / d; return n * u * u + 0.9375f; }
  u -= 2.625f / d;
  return n * u * u + 0.984375f;
}
}  // namespace ease

using EaseFn = float (*)(float);

// Progress of time t through the interval [t0, t1], clamped to [0, 1]. Combine with an easing:
//   float k = ease::smooth(span(t, 1.0, 2.5));
inline float span(double t, double t0, double t1) {
  if (t1 <= t0) return t >= t1 ? 1.0f : 0.0f;
  return saturate((float)((t - t0) / (t1 - t0)));
}
// 0 before t0, rises to 1 by t0 + attack, holds, falls to 0 over `release` ending at t1.
inline float pulse(double t, double t0, double t1, double attack, double release) {
  return ease::smooth(span(t, t0, t0 + attack)) * (1.0f - ease::smooth(span(t, t1 - release, t1)));
}

// ---------------------------------------------------------------------------------------------
// Keyframe tracks
// ---------------------------------------------------------------------------------------------
// Values at times, eased between. The easing stored on a key shapes the move that arrives at that key.
//   Track<Vec3> path; path.key(0, a).key(2, b, ease::out_cubic).key(5, c);
//   Vec3 where = path.at(t);
template <class T> struct Track {
  struct Key { double t; T v; EaseFn e; };
  std::vector<Key> keys;
  Track& key(double t, const T& v, EaseFn e = ease::smooth) {
    Key k{t, v, e};
    auto it = std::upper_bound(keys.begin(), keys.end(), t, [](double a, const Key& b) { return a < b.t; });
    keys.insert(it, k);
    return *this;
  }
  bool empty() const { return keys.empty(); }
  T at(double t) const {
    if (keys.empty()) return T();
    if (t <= keys.front().t) return keys.front().v;
    if (t >= keys.back().t) return keys.back().v;
    size_t i = 1;
    while (i < keys.size() && keys[i].t < t) ++i;
    const Key& a = keys[i - 1];
    const Key& b = keys[i];
    float u = (float)((t - a.t) / (b.t - a.t));
    return lerp(a.v, b.v, b.e ? b.e(u) : u);
  }
};

// ---------------------------------------------------------------------------------------------
// Curves
// ---------------------------------------------------------------------------------------------
template <class T> inline T bezier(const T& p0, const T& p1, const T& p2, const T& p3, float u) {
  float v = 1 - u;
  return p0 * (v * v * v) + p1 * (3 * v * v * u) + p2 * (3 * v * u * u) + p3 * (u * u * u);
}
// A smooth curve through every point (centripetal feel with uniform parameter). u in [0, 1] covers the
// whole list. With fewer than two points it returns the point there is.
template <class T> inline T catmull_rom(const std::vector<T>& pts, float u) {
  int n = (int)pts.size();
  if (n == 0) return T();
  if (n == 1) return pts[0];
  float f = saturate(u) * (float)(n - 1);
  int i = std::min((int)f, n - 2);
  float t = f - (float)i;
  const T& p0 = pts[(size_t)std::max(i - 1, 0)];
  const T& p1 = pts[(size_t)i];
  const T& p2 = pts[(size_t)i + 1];
  const T& p3 = pts[(size_t)std::min(i + 2, n - 1)];
  float t2 = t * t, t3 = t2 * t;
  return p0 * (-0.5f * t3 + t2 - 0.5f * t) + p1 * (1.5f * t3 - 2.5f * t2 + 1.0f) + p2 * (-1.5f * t3 + 2.0f * t2 + 0.5f * t) +
         p3 * (0.5f * t3 - 0.5f * t2);
}
// Length of a polyline, and the point a given distance along it. For moving at a steady speed on a path.
inline float path_length(const std::vector<Vec3>& pts) {
  float len = 0;
  for (size_t i = 1; i < pts.size(); ++i) len += distance(pts[i - 1], pts[i]);
  return len;
}
inline Vec3 along_path(const std::vector<Vec3>& pts, float dist) {
  if (pts.empty()) return Vec3(0);
  for (size_t i = 1; i < pts.size(); ++i) {
    float seg = distance(pts[i - 1], pts[i]);
    if (dist <= seg || i + 1 == pts.size()) return lerp(pts[i - 1], pts[i], seg > 0 ? saturate(dist / seg) : 0.0f);
    dist -= seg;
  }
  return pts.back();
}

// ---------------------------------------------------------------------------------------------
// Smooth noise in time
// ---------------------------------------------------------------------------------------------
// Smooth pseudo-random signal in [-1, 1] with about one wiggle per unit of x.
inline float noise1(float x, uint32_t seed = 0) {
  float fl = std::floor(x);
  int i = (int)fl;
  float f = x - fl;
  float u = f * f * f * (f * (f * 6 - 15) + 10);
  float g0 = hash01((uint32_t)i, seed) * 2 - 1, g1 = hash01((uint32_t)(i + 1), seed) * 2 - 1;
  // Gradient noise: slopes at the integers, so the signal passes through zero there and never repeats a value flatly.
  return 2.0f * lerp(g0 * f, g1 * (f - 1), u);
}
// Several octaves of noise1. Each octave doubles the speed and halves the size.
inline float fbm1(float x, int octaves = 3, uint32_t seed = 0) {
  float sum = 0, amp = 0.5f, norm = 0;
  for (int o = 0; o < octaves; ++o) {
    sum += amp * noise1(x, seed + (uint32_t)o * 101u);
    norm += amp;
    x *= 2.0f; amp *= 0.5f;
  }
  return norm > 0 ? sum / norm : 0;
}
// A wandering 3D offset for hand-held or engine shake. amplitude in metres (or radians if you use it
// as angles), frequency in wiggles per second.
inline Vec3 shake(double t, float amplitude, float frequency, uint32_t seed = 0) {
  float x = (float)(t * frequency);
  return Vec3(fbm1(x, 3, seed * 3 + 11), fbm1(x + 37.2f, 3, seed * 3 + 12), fbm1(x + 91.7f, 3, seed * 3 + 13)) * amplitude;
}

// ---------------------------------------------------------------------------------------------
// Camera move helpers. All return a position; aim the camera with cam.target.
// ---------------------------------------------------------------------------------------------
// A point on a sphere around `centre`. azimuth 0 is +Z, increasing toward +X; elevation up from the horizon.
inline Vec3 orbit(Vec3 centre, float radius, float azimuth, float elevation) {
  float ce = std::cos(elevation);
  return centre + Vec3(std::sin(azimuth) * ce, std::sin(elevation), std::cos(azimuth) * ce) * radius;
}
// A follow camera: `back` metres behind a subject that is heading along `heading`, `up` metres above
// it and `side` metres to its right.
inline Vec3 follow(Vec3 subject, Vec3 heading, float back, float up, float side = 0) {
  Vec3 f = normalize(Vec3(heading.x, 0, heading.z));
  if (length2(f) == 0) f = Vec3(0, 0, 1);
  Vec3 r = cross(f, Vec3(0, 1, 0));
  return subject - f * back + Vec3(0, up, 0) + r * side;
}
// Focal length that makes something `height` metres tall fill `fraction` of the frame height from
// `dist` metres away. sensor_mm is the sensor width.
inline float lens_for_height(float height, float dist, float fraction, float aspect, float sensor_mm = 36) {
  float sensor_h = sensor_mm / aspect;
  return sensor_h * dist * fraction / std::max(1e-6f, height);
}
// Distance at which something `height` metres tall fills `fraction` of the frame height with this lens.
inline float distance_for_height(float height, float focal_mm, float fraction, float aspect, float sensor_mm = 36) {
  float sensor_h = sensor_mm / aspect;
  return focal_mm * height / std::max(1e-6f, sensor_h * fraction);
}

}  // namespace lk
