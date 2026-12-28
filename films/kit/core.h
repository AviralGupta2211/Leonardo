// Leonardo film kit · core.h
// Math, random numbers, threads, images and colour. No dependencies beyond the C++17 standard library.
//
// Conventions used by the whole kit:
//   * Right-handed world, +Y up, metres, seconds, radians (degrees only where a lens or shutter says so).
//   * Colour is scene-linear with Rec.709 primaries until the display transform. Use srgb()/hex() for
//     colours picked by eye.
//   * Images are row-major, origin top-left, y down, pixel centres at +0.5.
//   * Everything random comes from a seeded hash, never from the clock, so a frame renders the same
//     way every time and on any number of threads.
#pragma once

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <limits>
#include <memory>
#include <string>
#include <thread>
#include <vector>

namespace lk {

// kit_revision is the revision of everything in the kit that decides a rendered, denoised or
// simulated number. It is part of the identity of every saved pass and clip (film.h) and of every
// bake (rigid.h), so a file written by an older kit is made again and never taken for current.
// Raise it with any change to the kit that can alter such a number.
// kit_look_revision is the same for what the kit makes of a saved pass: the grade, the lens
// effects, overlays and the encode. It is part of a clip's identity only, so raising it has every
// clip graded again from its saved passes and nothing rendered again.
// tests/revision_test.cpp fails while the kit's headers differ from the ones recorded in
// kit/REVISION, which is the moment to decide whether either has to rise.
constexpr int kit_revision = 2;
constexpr int kit_look_revision = 1;

// ---------------------------------------------------------------------------------------------
// Scalars
// ---------------------------------------------------------------------------------------------
constexpr float PI = 3.14159265358979323846f;
constexpr float TAU = 6.28318530717958647692f;
constexpr float INV_PI = 0.31830988618379067154f;
constexpr float INF = std::numeric_limits<float>::infinity();

inline float radians(float deg) { return deg * (PI / 180.0f); }
inline float degrees(float rad) { return rad * (180.0f / PI); }
template <class T> inline T sqr(T x) { return x * x; }
inline float clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }
inline int clampi(int x, int lo, int hi) { return x < lo ? lo : (x > hi ? hi : x); }
inline float saturate(float x) { return clampf(x, 0.0f, 1.0f); }
inline float lerp(float a, float b, float t) { return a + (b - a) * t; }
inline double lerp(double a, double b, double t) { return a + (b - a) * t; }
inline float fract(float x) { return x - std::floor(x); }
inline float signf(float x) { return x < 0.0f ? -1.0f : 1.0f; }
inline float safe_sqrt(float x) { return std::sqrt(std::max(0.0f, x)); }
inline float safe_acos(float x) { return std::acos(clampf(x, -1.0f, 1.0f)); }
// 0 at a, 1 at b, smooth in between. Works for a > b too.
inline float smoothstep(float a, float b, float x) {
  float t = saturate((x - a) / (b - a));
  return t * t * (3.0f - 2.0f * t);
}
inline float smootherstep(float a, float b, float x) {
  float t = saturate((x - a) / (b - a));
  return t * t * t * (t * (t * 6.0f - 15.0f) + 10.0f);
}
// Map x from [a,b] to [c,d] without clamping.
inline float remap(float x, float a, float b, float c, float d) { return c + (d - c) * ((x - a) / (b - a)); }
inline float remap_clamped(float x, float a, float b, float c, float d) {
  return c + (d - c) * saturate((x - a) / (b - a));
}

// ---------------------------------------------------------------------------------------------
// Vectors
// ---------------------------------------------------------------------------------------------
struct Vec2 {
  float x = 0, y = 0;
  constexpr Vec2() = default;
  constexpr explicit Vec2(float v) : x(v), y(v) {}
  constexpr Vec2(float x_, float y_) : x(x_), y(y_) {}
  float& operator[](int i) { return i == 0 ? x : y; }
  float operator[](int i) const { return i == 0 ? x : y; }
};
inline Vec2 operator+(Vec2 a, Vec2 b) { return {a.x + b.x, a.y + b.y}; }
inline Vec2 operator-(Vec2 a, Vec2 b) { return {a.x - b.x, a.y - b.y}; }
inline Vec2 operator*(Vec2 a, Vec2 b) { return {a.x * b.x, a.y * b.y}; }
inline Vec2 operator/(Vec2 a, Vec2 b) { return {a.x / b.x, a.y / b.y}; }
inline Vec2 operator*(Vec2 a, float s) { return {a.x * s, a.y * s}; }
inline Vec2 operator*(float s, Vec2 a) { return {a.x * s, a.y * s}; }
inline Vec2 operator/(Vec2 a, float s) { return {a.x / s, a.y / s}; }
inline Vec2 operator-(Vec2 a) { return {-a.x, -a.y}; }
inline Vec2& operator+=(Vec2& a, Vec2 b) { a.x += b.x; a.y += b.y; return a; }
inline Vec2& operator-=(Vec2& a, Vec2 b) { a.x -= b.x; a.y -= b.y; return a; }
inline Vec2& operator*=(Vec2& a, float s) { a.x *= s; a.y *= s; return a; }
inline float dot(Vec2 a, Vec2 b) { return a.x * b.x + a.y * b.y; }
inline float length(Vec2 a) { return std::sqrt(dot(a, a)); }
inline Vec2 normalize(Vec2 a) { float l = length(a); return l > 0 ? a / l : Vec2(0, 0); }
inline Vec2 lerp(Vec2 a, Vec2 b, float t) { return a + (b - a) * t; }
inline Vec2 perp(Vec2 a) { return {-a.y, a.x}; }

struct Vec3 {
  float x = 0, y = 0, z = 0;
  constexpr Vec3() = default;
  constexpr explicit Vec3(float v) : x(v), y(v), z(v) {}
  constexpr Vec3(float x_, float y_, float z_) : x(x_), y(y_), z(z_) {}
  float& operator[](int i) { return i == 0 ? x : (i == 1 ? y : z); }
  float operator[](int i) const { return i == 0 ? x : (i == 1 ? y : z); }
};
inline Vec3 operator+(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 operator-(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 operator*(Vec3 a, Vec3 b) { return {a.x * b.x, a.y * b.y, a.z * b.z}; }
inline Vec3 operator/(Vec3 a, Vec3 b) { return {a.x / b.x, a.y / b.y, a.z / b.z}; }
inline Vec3 operator*(Vec3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline Vec3 operator*(float s, Vec3 a) { return {a.x * s, a.y * s, a.z * s}; }
inline Vec3 operator/(Vec3 a, float s) { float r = 1.0f / s; return {a.x * r, a.y * r, a.z * r}; }
inline Vec3 operator-(Vec3 a) { return {-a.x, -a.y, -a.z}; }
inline Vec3& operator+=(Vec3& a, Vec3 b) { a.x += b.x; a.y += b.y; a.z += b.z; return a; }
inline Vec3& operator-=(Vec3& a, Vec3 b) { a.x -= b.x; a.y -= b.y; a.z -= b.z; return a; }
inline Vec3& operator*=(Vec3& a, Vec3 b) { a.x *= b.x; a.y *= b.y; a.z *= b.z; return a; }
inline Vec3& operator*=(Vec3& a, float s) { a.x *= s; a.y *= s; a.z *= s; return a; }
inline Vec3& operator/=(Vec3& a, float s) { float r = 1.0f / s; a.x *= r; a.y *= r; a.z *= r; return a; }
inline bool operator==(Vec3 a, Vec3 b) { return a.x == b.x && a.y == b.y && a.z == b.z; }
inline bool operator!=(Vec3 a, Vec3 b) { return !(a == b); }
inline float dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(Vec3 a, Vec3 b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline float length2(Vec3 a) { return dot(a, a); }
inline float length(Vec3 a) { return std::sqrt(dot(a, a)); }
inline float distance(Vec3 a, Vec3 b) { return length(a - b); }
// Returns the zero vector for a zero input instead of NaN.
inline Vec3 normalize(Vec3 a) { float l = length(a); return l > 0 ? a / l : Vec3(0, 0, 0); }
inline Vec3 lerp(Vec3 a, Vec3 b, float t) { return a + (b - a) * t; }
inline Vec3 vmin(Vec3 a, Vec3 b) { return {std::min(a.x, b.x), std::min(a.y, b.y), std::min(a.z, b.z)}; }
inline Vec3 vmax(Vec3 a, Vec3 b) { return {std::max(a.x, b.x), std::max(a.y, b.y), std::max(a.z, b.z)}; }
inline Vec3 vabs(Vec3 a) { return {std::fabs(a.x), std::fabs(a.y), std::fabs(a.z)}; }
inline Vec3 vclamp(Vec3 a, float lo, float hi) { return {clampf(a.x, lo, hi), clampf(a.y, lo, hi), clampf(a.z, lo, hi)}; }
inline Vec3 vpow(Vec3 a, float e) { return {std::pow(a.x, e), std::pow(a.y, e), std::pow(a.z, e)}; }
inline Vec3 vexp(Vec3 a) { return {std::exp(a.x), std::exp(a.y), std::exp(a.z)}; }
inline float max_comp(Vec3 a) { return std::max(a.x, std::max(a.y, a.z)); }
inline float min_comp(Vec3 a) { return std::min(a.x, std::min(a.y, a.z)); }
inline bool is_finite(Vec3 a) { return std::isfinite(a.x) && std::isfinite(a.y) && std::isfinite(a.z); }
// d points toward the surface, n points away from it.
inline Vec3 reflect(Vec3 d, Vec3 n) { return d - n * (2.0f * dot(d, n)); }
// d points toward the surface, eta = n_incident / n_transmitted. Returns false on total internal reflection.
inline bool refract(Vec3 d, Vec3 n, float eta, Vec3& out) {
  float cosi = -dot(d, n);
  float k = 1.0f - eta * eta * (1.0f - cosi * cosi);
  if (k < 0.0f) return false;
  out = d * eta + n * (eta * cosi - std::sqrt(k));
  return true;
}
inline Vec3 face_forward(Vec3 n, Vec3 toward) { return dot(n, toward) < 0.0f ? -n : n; }

struct Vec4 {
  float x = 0, y = 0, z = 0, w = 0;
  constexpr Vec4() = default;
  constexpr Vec4(float x_, float y_, float z_, float w_) : x(x_), y(y_), z(z_), w(w_) {}
  constexpr Vec4(Vec3 v, float w_) : x(v.x), y(v.y), z(v.z), w(w_) {}
  Vec3 xyz() const { return {x, y, z}; }
};

// An orthonormal frame around a unit normal (Duff et al. 2017, branchless).
struct Onb {
  Vec3 t, b, n;
  Onb() = default;
  explicit Onb(Vec3 normal) : n(normal) {
    float s = std::copysign(1.0f, n.z);
    float a = -1.0f / (s + n.z);
    float c = n.x * n.y * a;
    t = Vec3(1.0f + s * n.x * n.x * a, s * c, -s * n.x);
    b = Vec3(c, s + n.y * n.y * a, -n.y);
  }
  Vec3 to_world(Vec3 v) const { return t * v.x + b * v.y + n * v.z; }
  Vec3 to_local(Vec3 v) const { return {dot(v, t), dot(v, b), dot(v, n)}; }
};

// ---------------------------------------------------------------------------------------------
// Quaternions and matrices
// ---------------------------------------------------------------------------------------------
struct Quat {
  float x = 0, y = 0, z = 0, w = 1;
  constexpr Quat() = default;
  constexpr Quat(float x_, float y_, float z_, float w_) : x(x_), y(y_), z(z_), w(w_) {}
  static Quat axis_angle(Vec3 axis, float angle) {
    Vec3 a = normalize(axis);
    float s = std::sin(angle * 0.5f);
    return {a.x * s, a.y * s, a.z * s, std::cos(angle * 0.5f)};
  }
  // Yaw about +Y, then pitch about +X, then roll about +Z (applied roll first to the vector).
  static Quat euler(float yaw, float pitch, float roll);
  // Shortest rotation taking unit vector a to unit vector b.
  static Quat from_to(Vec3 a, Vec3 b);
};
inline Quat operator*(Quat a, Quat b) {
  return {a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y, a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
          a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w, a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z};
}
inline Quat conjugate(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }
inline Quat normalize(Quat q) {
  float l = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
  return l > 0 ? Quat{q.x / l, q.y / l, q.z / l, q.w / l} : Quat{};
}
inline Vec3 rotate(Quat q, Vec3 v) {
  Vec3 u(q.x, q.y, q.z);
  Vec3 t = cross(u, v) * 2.0f;
  return v + t * q.w + cross(u, t);
}
inline Quat Quat::euler(float yaw, float pitch, float roll) {
  return axis_angle({0, 1, 0}, yaw) * axis_angle({1, 0, 0}, pitch) * axis_angle({0, 0, 1}, roll);
}
inline Quat Quat::from_to(Vec3 a, Vec3 b) {
  float d = dot(a, b);
  if (d < -0.999999f) {
    Vec3 axis = cross(Vec3(1, 0, 0), a);
    if (length2(axis) < 1e-6f) axis = cross(Vec3(0, 1, 0), a);
    return axis_angle(axis, PI);
  }
  Vec3 c = cross(a, b);
  return normalize(Quat{c.x, c.y, c.z, 1.0f + d});
}
inline Quat slerp(Quat a, Quat b, float t) {
  float d = a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w;
  if (d < 0) { b = {-b.x, -b.y, -b.z, -b.w}; d = -d; }
  if (d > 0.9995f) {
    return normalize(Quat{lerp(a.x, b.x, t), lerp(a.y, b.y, t), lerp(a.z, b.z, t), lerp(a.w, b.w, t)});
  }
  float th = std::acos(d), s = std::sin(th);
  float wa = std::sin((1 - t) * th) / s, wb = std::sin(t * th) / s;
  return {a.x * wa + b.x * wb, a.y * wa + b.y * wb, a.z * wa + b.z * wb, a.w * wa + b.w * wb};
}

// Row-major 4x4. A point transforms as p' = M * [p, 1].
struct Mat4 {
  float m[4][4];
  static Mat4 identity() {
    Mat4 r;
    for (int i = 0; i < 4; ++i)
      for (int j = 0; j < 4; ++j) r.m[i][j] = i == j ? 1.0f : 0.0f;
    return r;
  }
  static Mat4 translate(Vec3 t) {
    Mat4 r = identity();
    r.m[0][3] = t.x; r.m[1][3] = t.y; r.m[2][3] = t.z;
    return r;
  }
  static Mat4 scale(Vec3 s) {
    Mat4 r = identity();
    r.m[0][0] = s.x; r.m[1][1] = s.y; r.m[2][2] = s.z;
    return r;
  }
  static Mat4 scale(float s) { return scale(Vec3(s)); }
  // Columns are the images of the local x, y, z axes; origin is the image of the local origin.
  static Mat4 frame(Vec3 x, Vec3 y, Vec3 z, Vec3 origin) {
    Mat4 r = identity();
    r.m[0][0] = x.x; r.m[1][0] = x.y; r.m[2][0] = x.z;
    r.m[0][1] = y.x; r.m[1][1] = y.y; r.m[2][1] = y.z;
    r.m[0][2] = z.x; r.m[1][2] = z.y; r.m[2][2] = z.z;
    r.m[0][3] = origin.x; r.m[1][3] = origin.y; r.m[2][3] = origin.z;
    return r;
  }
  static Mat4 rotate(Quat q) {
    return frame(lk::rotate(q, Vec3(1, 0, 0)), lk::rotate(q, Vec3(0, 1, 0)), lk::rotate(q, Vec3(0, 0, 1)), Vec3(0));
  }
  static Mat4 rotate(Vec3 axis, float angle) { return rotate(Quat::axis_angle(axis, angle)); }
  static Mat4 rotate_x(float a) { return rotate(Vec3(1, 0, 0), a); }
  static Mat4 rotate_y(float a) { return rotate(Vec3(0, 1, 0), a); }
  static Mat4 rotate_z(float a) { return rotate(Vec3(0, 0, 1), a); }
  // Place an object at origin with its local +Z along forward and its local +Y as close to up as possible.
  static Mat4 aim(Vec3 origin, Vec3 forward, Vec3 up = Vec3(0, 1, 0)) {
    Vec3 z = normalize(forward);
    Vec3 x = cross(up, z);
    if (length2(x) < 1e-10f) x = cross(Vec3(1, 0, 0), z);
    x = normalize(x);
    Vec3 y = cross(z, x);
    return frame(x, y, z, origin);
  }
  // Translation * rotation * scale.
  static Mat4 trs(Vec3 t, Quat r, Vec3 s);
  Vec3 translation() const { return {m[0][3], m[1][3], m[2][3]}; }
};
inline Mat4 operator*(const Mat4& a, const Mat4& b) {
  Mat4 r;
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j)
      r.m[i][j] = a.m[i][0] * b.m[0][j] + a.m[i][1] * b.m[1][j] + a.m[i][2] * b.m[2][j] + a.m[i][3] * b.m[3][j];
  return r;
}
inline Mat4 Mat4::trs(Vec3 t, Quat r, Vec3 s) { return translate(t) * rotate(r) * scale(s); }
inline Vec3 xf_point(const Mat4& M, Vec3 p) {
  return {M.m[0][0] * p.x + M.m[0][1] * p.y + M.m[0][2] * p.z + M.m[0][3],
          M.m[1][0] * p.x + M.m[1][1] * p.y + M.m[1][2] * p.z + M.m[1][3],
          M.m[2][0] * p.x + M.m[2][1] * p.y + M.m[2][2] * p.z + M.m[2][3]};
}
inline Vec3 xf_dir(const Mat4& M, Vec3 d) {
  return {M.m[0][0] * d.x + M.m[0][1] * d.y + M.m[0][2] * d.z, M.m[1][0] * d.x + M.m[1][1] * d.y + M.m[1][2] * d.z,
          M.m[2][0] * d.x + M.m[2][1] * d.y + M.m[2][2] * d.z};
}
// Transform a normal with the inverse of the object-to-world matrix (uses its transpose). Not normalised.
inline Vec3 xf_normal(const Mat4& Minv, Vec3 n) {
  return {Minv.m[0][0] * n.x + Minv.m[1][0] * n.y + Minv.m[2][0] * n.z,
          Minv.m[0][1] * n.x + Minv.m[1][1] * n.y + Minv.m[2][1] * n.z,
          Minv.m[0][2] * n.x + Minv.m[1][2] * n.y + Minv.m[2][2] * n.z};
}
inline Mat4 lerp(const Mat4& a, const Mat4& b, float t) {
  Mat4 r;
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j) r.m[i][j] = a.m[i][j] + (b.m[i][j] - a.m[i][j]) * t;
  return r;
}
inline bool operator==(const Mat4& a, const Mat4& b) { return std::memcmp(a.m, b.m, sizeof(a.m)) == 0; }
inline bool operator!=(const Mat4& a, const Mat4& b) { return !(a == b); }
// General inverse. Returns identity for a singular matrix.
inline Mat4 inverse(const Mat4& M) {
  const float* a = &M.m[0][0];
  float inv[16];
  inv[0] = a[5] * a[10] * a[15] - a[5] * a[11] * a[14] - a[9] * a[6] * a[15] + a[9] * a[7] * a[14] + a[13] * a[6] * a[11] - a[13] * a[7] * a[10];
  inv[4] = -a[4] * a[10] * a[15] + a[4] * a[11] * a[14] + a[8] * a[6] * a[15] - a[8] * a[7] * a[14] - a[12] * a[6] * a[11] + a[12] * a[7] * a[10];
  inv[8] = a[4] * a[9] * a[15] - a[4] * a[11] * a[13] - a[8] * a[5] * a[15] + a[8] * a[7] * a[13] + a[12] * a[5] * a[11] - a[12] * a[7] * a[9];
  inv[12] = -a[4] * a[9] * a[14] + a[4] * a[10] * a[13] + a[8] * a[5] * a[14] - a[8] * a[6] * a[13] - a[12] * a[5] * a[10] + a[12] * a[6] * a[9];
  inv[1] = -a[1] * a[10] * a[15] + a[1] * a[11] * a[14] + a[9] * a[2] * a[15] - a[9] * a[3] * a[14] - a[13] * a[2] * a[11] + a[13] * a[3] * a[10];
  inv[5] = a[0] * a[10] * a[15] - a[0] * a[11] * a[14] - a[8] * a[2] * a[15] + a[8] * a[3] * a[14] + a[12] * a[2] * a[11] - a[12] * a[3] * a[10];
  inv[9] = -a[0] * a[9] * a[15] + a[0] * a[11] * a[13] + a[8] * a[1] * a[15] - a[8] * a[3] * a[13] - a[12] * a[1] * a[11] + a[12] * a[3] * a[9];
  inv[13] = a[0] * a[9] * a[14] - a[0] * a[10] * a[13] - a[8] * a[1] * a[14] + a[8] * a[2] * a[13] + a[12] * a[1] * a[10] - a[12] * a[2] * a[9];
  inv[2] = a[1] * a[6] * a[15] - a[1] * a[7] * a[14] - a[5] * a[2] * a[15] + a[5] * a[3] * a[14] + a[13] * a[2] * a[7] - a[13] * a[3] * a[6];
  inv[6] = -a[0] * a[6] * a[15] + a[0] * a[7] * a[14] + a[4] * a[2] * a[15] - a[4] * a[3] * a[14] - a[12] * a[2] * a[7] + a[12] * a[3] * a[6];
  inv[10] = a[0] * a[5] * a[15] - a[0] * a[7] * a[13] - a[4] * a[1] * a[15] + a[4] * a[3] * a[13] + a[12] * a[1] * a[7] - a[12] * a[3] * a[5];
  inv[14] = -a[0] * a[5] * a[14] + a[0] * a[6] * a[13] + a[4] * a[1] * a[14] - a[4] * a[2] * a[13] - a[12] * a[1] * a[6] + a[12] * a[2] * a[5];
  inv[3] = -a[1] * a[6] * a[11] + a[1] * a[7] * a[10] + a[5] * a[2] * a[11] - a[5] * a[3] * a[10] - a[9] * a[2] * a[7] + a[9] * a[3] * a[6];
  inv[7] = a[0] * a[6] * a[11] - a[0] * a[7] * a[10] - a[4] * a[2] * a[11] + a[4] * a[3] * a[10] + a[8] * a[2] * a[7] - a[8] * a[3] * a[6];
  inv[11] = -a[0] * a[5] * a[11] + a[0] * a[7] * a[9] + a[4] * a[1] * a[11] - a[4] * a[3] * a[9] - a[8] * a[1] * a[7] + a[8] * a[3] * a[5];
  inv[15] = a[0] * a[5] * a[10] - a[0] * a[6] * a[9] - a[4] * a[1] * a[10] + a[4] * a[2] * a[9] + a[8] * a[1] * a[6] - a[8] * a[2] * a[5];
  float det = a[0] * inv[0] + a[1] * inv[4] + a[2] * inv[8] + a[3] * inv[12];
  if (det == 0.0f || !std::isfinite(det)) return Mat4::identity();
  float r = 1.0f / det;
  Mat4 out;
  for (int i = 0; i < 16; ++i) (&out.m[0][0])[i] = inv[i] * r;
  return out;
}

// Translation, rotation, scale. Interpolates properly, which a matrix does not.
struct Transform {
  Vec3 t{0, 0, 0};
  Quat r{};
  Vec3 s{1, 1, 1};
  Mat4 matrix() const { return Mat4::trs(t, r, s); }
};
inline Transform lerp(const Transform& a, const Transform& b, float u) {
  return {lerp(a.t, b.t, u), slerp(a.r, b.r, u), lerp(a.s, b.s, u)};
}

// ---------------------------------------------------------------------------------------------
// Boxes and rays
// ---------------------------------------------------------------------------------------------
struct Aabb {
  Vec3 lo{INF, INF, INF}, hi{-INF, -INF, -INF};
  void grow(Vec3 p) { lo = vmin(lo, p); hi = vmax(hi, p); }
  void grow(const Aabb& b) { lo = vmin(lo, b.lo); hi = vmax(hi, b.hi); }
  bool empty() const { return lo.x > hi.x; }
  Vec3 centre() const { return (lo + hi) * 0.5f; }
  Vec3 size() const { return hi - lo; }
  float area() const {
    if (empty()) return 0;
    Vec3 e = hi - lo;
    return 2.0f * (e.x * e.y + e.y * e.z + e.z * e.x);
  }
};
inline Aabb xf_aabb(const Mat4& M, const Aabb& b) {
  Aabb r;
  if (b.empty()) return r;
  for (int i = 0; i < 8; ++i)
    r.grow(xf_point(M, Vec3(i & 1 ? b.hi.x : b.lo.x, i & 2 ? b.hi.y : b.lo.y, i & 4 ? b.hi.z : b.lo.z)));
  return r;
}

struct Ray {
  Vec3 o, d;
  float tmin = 1e-4f, tmax = INF;
  float time = 0;  // 0 at shutter open, 1 at shutter close
  Vec3 at(float t) const { return o + d * t; }
};

// ---------------------------------------------------------------------------------------------
// Random numbers
// ---------------------------------------------------------------------------------------------
inline uint32_t hash32(uint32_t x) {  // lowbias32
  x ^= x >> 16; x *= 0x7feb352dU;
  x ^= x >> 15; x *= 0x846ca68bU;
  x ^= x >> 16;
  return x;
}
inline uint32_t hash_combine(uint32_t a, uint32_t b) { return hash32(a ^ (b + 0x9e3779b9U + (a << 6) + (a >> 2))); }
inline uint32_t hash4(uint32_t a, uint32_t b, uint32_t c = 0, uint32_t d = 0) {
  return hash_combine(hash_combine(hash_combine(hash32(a + 0x68bc21ebU), b), c), d);
}
// Uniform in [0, 1).
inline float u01(uint32_t bits) { return (bits >> 8) * (1.0f / 16777216.0f); }
inline float hash01(uint32_t a, uint32_t b = 0, uint32_t c = 0, uint32_t d = 0) { return u01(hash4(a, b, c, d)); }
inline uint32_t hash_str(const char* s) {
  uint32_t h = 2166136261U;
  while (*s) { h ^= (uint8_t)*s++; h *= 16777619U; }
  return hash32(h);
}

// PCG32. Small, fast, good enough for rendering and simulation.
struct Rng {
  uint64_t state = 0x853c49e6748fea9bULL, inc = 0xda3e39cb94b95bdbULL;
  Rng() = default;
  explicit Rng(uint64_t seed, uint64_t stream = 1) { reseed(seed, stream); }
  void reseed(uint64_t seed, uint64_t stream = 1) {
    state = 0;
    inc = (stream << 1) | 1;
    next();
    state += seed;
    next();
  }
  uint32_t next() {
    uint64_t old = state;
    state = old * 6364136223846793005ULL + inc;
    uint32_t xs = (uint32_t)(((old >> 18) ^ old) >> 27), rot = (uint32_t)(old >> 59);
    return (xs >> rot) | (xs << ((32 - rot) & 31));
  }
  float f() { return u01(next()); }                          // [0, 1)
  float range(float a, float b) { return a + (b - a) * f(); }
  int below(int n) { return n > 0 ? (int)(((uint64_t)next() * (uint64_t)n) >> 32) : 0; }
  Vec2 v2() { float a = f(); return {a, f()}; }
  Vec3 v3() { float a = f(), b = f(); return {a, b, f()}; }
  float normal() {  // mean 0, deviation 1
    float u = std::max(f(), 1e-7f), v = f();
    return std::sqrt(-2.0f * std::log(u)) * std::cos(TAU * v);
  }
};
// A generator whose sequence depends only on the four numbers given. Use (seed, frame, pixel, sample).
inline Rng rng_for(uint32_t a, uint32_t b = 0, uint32_t c = 0, uint32_t d = 0) {
  uint32_t h = hash4(a, b, c, d);
  return Rng(((uint64_t)h << 32) | hash32(h ^ 0xa511e9b3U), hash_combine(h, 0x9e3779b9U));
}

// Sampling helpers. u is a pair of uniform numbers in [0, 1).
inline Vec2 sample_disk(Vec2 u) {  // concentric mapping, uniform over the unit disk
  float a = 2 * u.x - 1, b = 2 * u.y - 1;
  if (a == 0 && b == 0) return {0, 0};
  float r, phi;
  if (std::fabs(a) > std::fabs(b)) { r = a; phi = (PI / 4) * (b / a); }
  else { r = b; phi = (PI / 2) - (PI / 4) * (a / b); }
  return {r * std::cos(phi), r * std::sin(phi)};
}
inline Vec3 sample_cosine_hemisphere(Vec2 u) {  // local frame, +Z is the normal; pdf = cos / pi
  Vec2 d = sample_disk(u);
  return {d.x, d.y, safe_sqrt(1 - d.x * d.x - d.y * d.y)};
}
inline Vec3 sample_sphere(Vec2 u) {  // uniform over the unit sphere; pdf = 1 / (4 pi)
  float z = 1 - 2 * u.x, r = safe_sqrt(1 - z * z), phi = TAU * u.y;
  return {r * std::cos(phi), r * std::sin(phi), z};
}
inline Vec3 sample_cone(Vec2 u, float cos_max) {  // uniform within a cone about +Z; pdf = 1 / (2 pi (1 - cos_max))
  float z = 1 - u.x * (1 - cos_max), r = safe_sqrt(1 - z * z), phi = TAU * u.y;
  return {r * std::cos(phi), r * std::sin(phi), z};
}

// ---------------------------------------------------------------------------------------------
// Threads
// ---------------------------------------------------------------------------------------------
inline int& thread_count_ref() {
  static int n = std::max(1, (int)std::thread::hardware_concurrency());
  return n;
}
inline int num_threads() { return thread_count_ref(); }
inline void set_threads(int n) { thread_count_ref() = std::max(1, n); }

// Calls fn(i, worker) for every i in [begin, end). Work is handed out in blocks of `grain`.
// The result must not depend on which worker runs which i.
template <class F> inline void parallel_for(int begin, int end, F&& fn, int grain = 1) {
  int n = end - begin;
  if (n <= 0) return;
  grain = std::max(1, grain);
  int T = std::min(num_threads(), (n + grain - 1) / grain);
  if (T <= 1) {
    for (int i = begin; i < end; ++i) fn(i, 0);
    return;
  }
  std::atomic<int> next{begin};
  auto work = [&](int worker) {
    for (;;) {
      int i0 = next.fetch_add(grain);
      if (i0 >= end) break;
      int i1 = std::min(end, i0 + grain);
      for (int i = i0; i < i1; ++i) fn(i, worker);
    }
  };
  std::vector<std::thread> pool;
  pool.reserve(T - 1);
  for (int w = 1; w < T; ++w) pool.emplace_back(work, w);
  work(0);
  for (auto& t : pool) t.join();
}

struct Timer {
  std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
  double seconds() const { return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); }
  void reset() { t0 = std::chrono::steady_clock::now(); }
};

inline std::string strf(const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  va_list ap2;
  va_copy(ap2, ap);
  int n = std::vsnprintf(nullptr, 0, fmt, ap);
  va_end(ap);
  std::string s(n > 0 ? (size_t)n : 0, '\0');
  if (n > 0) std::vsnprintf(&s[0], (size_t)n + 1, fmt, ap2);
  va_end(ap2);
  return s;
}

// ---------------------------------------------------------------------------------------------
// Colour
// ---------------------------------------------------------------------------------------------
// The sRGB transfer functions (IEC 61966-2-1). encode: linear light to display value.
inline float srgb_encode(float x) {
  x = saturate(x);
  return x <= 0.0031308f ? 12.92f * x : 1.055f * std::pow(x, 1.0f / 2.4f) - 0.055f;
}
inline float srgb_decode(float x) {
  return x <= 0.04045f ? x / 12.92f : std::pow((x + 0.055f) / 1.055f, 2.4f);
}
inline Vec3 srgb_encode(Vec3 c) { return {srgb_encode(c.x), srgb_encode(c.y), srgb_encode(c.z)}; }
inline Vec3 srgb_decode(Vec3 c) { return {srgb_decode(c.x), srgb_decode(c.y), srgb_decode(c.z)}; }
// A colour picked by eye (display values 0..1) as scene-linear.
inline Vec3 srgb(float r, float g, float b) { return {srgb_decode(r), srgb_decode(g), srgb_decode(b)}; }
// 0xRRGGBB as scene-linear.
inline Vec3 hex(uint32_t rgb) {
  return srgb(((rgb >> 16) & 255) / 255.0f, ((rgb >> 8) & 255) / 255.0f, (rgb & 255) / 255.0f);
}
inline float luminance(Vec3 c) { return 0.2126f * c.x + 0.7152f * c.y + 0.0722f * c.z; }
// Hue in turns [0, 1), saturation and value in [0, 1]. Returns display-referred RGB; wrap in srgb_decode for linear.
inline Vec3 hsv(float h, float s, float v) {
  h = fract(h) * 6.0f;
  float c = v * s, x = c * (1 - std::fabs(std::fmod(h, 2.0f) - 1)), m = v - c;
  Vec3 r = h < 1 ? Vec3(c, x, 0) : h < 2 ? Vec3(x, c, 0) : h < 3 ? Vec3(0, c, x) : h < 4 ? Vec3(0, x, c) : h < 5 ? Vec3(x, 0, c) : Vec3(c, 0, x);
  return r + Vec3(m);
}
// Colour of a black body at the given temperature, scene-linear Rec.709, scaled so the largest channel is 1.
// Planck's law integrated against the CIE 1931 fits of Wyman, Sloan and Shirley (2013).
inline Vec3 blackbody(float kelvin) {
  kelvin = clampf(kelvin, 500.0f, 100000.0f);
  double X = 0, Y = 0, Z = 0;
  for (int i = 0; i < 80; ++i) {
    double wl = 380.0 + 5.0 * i;  // nanometres
    double l = wl * 1e-9;
    double planck = 1.0 / (std::pow(l, 5.0) * (std::exp(1.4387769e-2 / (l * kelvin)) - 1.0));
    auto g = [](double x, double mu, double s1, double s2) {
      double t = (x - mu) / (x < mu ? s1 : s2);
      return std::exp(-0.5 * t * t);
    };
    double xb = 1.056 * g(wl, 599.8, 37.9, 31.0) + 0.362 * g(wl, 442.0, 16.0, 26.7) - 0.065 * g(wl, 501.1, 20.4, 26.2);
    double yb = 0.821 * g(wl, 568.8, 46.9, 40.5) + 0.286 * g(wl, 530.9, 16.3, 31.1);
    double zb = 1.217 * g(wl, 437.0, 11.8, 36.0) + 0.681 * g(wl, 459.0, 26.0, 13.8);
    X += planck * xb; Y += planck * yb; Z += planck * zb;
  }
  Vec3 rgb((float)(3.2406 * X - 1.5372 * Y - 0.4986 * Z), (float)(-0.9689 * X + 1.8758 * Y + 0.0415 * Z),
           (float)(0.0557 * X - 0.2040 * Y + 1.0570 * Z));
  rgb = vmax(rgb, Vec3(0));
  float m = max_comp(rgb);
  return m > 0 ? rgb / m : Vec3(1);
}

// ---------------------------------------------------------------------------------------------
// Images
// ---------------------------------------------------------------------------------------------
// A float image with c channels per pixel. RGB images are scene-linear unless a function says otherwise.
struct Image {
  int w = 0, h = 0, c = 3;
  std::vector<float> d;
  Image() = default;
  Image(int w_, int h_, int c_ = 3, float fill = 0.0f) : w(w_), h(h_), c(c_), d((size_t)w_ * h_ * c_, fill) {}
  bool empty() const { return d.empty(); }
  void resize(int w_, int h_, int c_ = 3, float fill = 0.0f) { w = w_; h = h_; c = c_; d.assign((size_t)w * h * c, fill); }
  float* px(int x, int y) { return &d[((size_t)y * w + x) * c]; }
  const float* px(int x, int y) const { return &d[((size_t)y * w + x) * c]; }
  float& at(int x, int y, int ch = 0) { return d[((size_t)y * w + x) * c + ch]; }
  float at(int x, int y, int ch = 0) const { return d[((size_t)y * w + x) * c + ch]; }
  Vec3 rgb(int x, int y) const { const float* p = px(x, y); return {p[0], p[1], p[2]}; }
  void set(int x, int y, Vec3 v) { float* p = px(x, y); p[0] = v.x; p[1] = v.y; p[2] = v.z; }
  void add(int x, int y, Vec3 v) { float* p = px(x, y); p[0] += v.x; p[1] += v.y; p[2] += v.z; }
  void fill(float v) { std::fill(d.begin(), d.end(), v); }
  // Bilinear lookup of the first three channels. (fx, fy) are in pixels; the edge is clamped.
  Vec3 sample(float fx, float fy) const {
    fx = clampf(fx - 0.5f, 0.0f, (float)(w - 1));
    fy = clampf(fy - 0.5f, 0.0f, (float)(h - 1));
    int x0 = (int)fx, y0 = (int)fy, x1 = std::min(x0 + 1, w - 1), y1 = std::min(y0 + 1, h - 1);
    float tx = fx - x0, ty = fy - y0;
    return lerp(lerp(rgb(x0, y0), rgb(x1, y0), tx), lerp(rgb(x0, y1), rgb(x1, y1), tx), ty);
  }
};

// 8-bit conversion. If encode is true the image is scene-linear and gets the sRGB curve; otherwise the
// values are already display-encoded and are only scaled and rounded.
inline std::vector<uint8_t> to_rgb8(const Image& img, bool encode = true) {
  std::vector<uint8_t> out((size_t)img.w * img.h * 3);
  for (int y = 0; y < img.h; ++y)
    for (int x = 0; x < img.w; ++x) {
      const float* p = img.px(x, y);
      for (int k = 0; k < 3; ++k) {
        float v = img.c >= 3 ? p[k] : p[0];
        if (!std::isfinite(v)) v = 0;
        v = encode ? srgb_encode(v) : saturate(v);
        out[((size_t)y * img.w + x) * 3 + k] = (uint8_t)(v * 255.0f + 0.5f);
      }
    }
  return out;
}

namespace detail {
inline uint32_t crc32(const uint8_t* p, size_t n, uint32_t crc = 0) {
  static uint32_t table[256];
  static bool ready = false;
  if (!ready) {
    for (uint32_t i = 0; i < 256; ++i) {
      uint32_t c = i;
      for (int k = 0; k < 8; ++k) c = c & 1 ? 0xedb88320U ^ (c >> 1) : c >> 1;
      table[i] = c;
    }
    ready = true;
  }
  crc = ~crc;
  for (size_t i = 0; i < n; ++i) crc = table[(crc ^ p[i]) & 255] ^ (crc >> 8);
  return ~crc;
}
inline void put_be32(std::vector<uint8_t>& v, uint32_t x) {
  v.push_back((uint8_t)(x >> 24)); v.push_back((uint8_t)(x >> 16)); v.push_back((uint8_t)(x >> 8)); v.push_back((uint8_t)x);
}
inline void png_chunk(std::vector<uint8_t>& out, const char* tag, const std::vector<uint8_t>& data) {
  put_be32(out, (uint32_t)data.size());
  size_t start = out.size();
  out.insert(out.end(), tag, tag + 4);
  out.insert(out.end(), data.begin(), data.end());
  put_be32(out, crc32(&out[start], out.size() - start));
}
}  // namespace detail

// Writes an 8-bit RGB PNG from raw bytes. The data is stored without compression, which keeps this
// writer tiny; use ffmpeg to recompress stills that need to be small.
inline bool write_png_rgb8(const std::string& path, const uint8_t* rgb, int w, int h) {
  std::vector<uint8_t> raw;
  raw.reserve((size_t)h * (w * 3 + 1));
  for (int y = 0; y < h; ++y) {
    raw.push_back(0);
    raw.insert(raw.end(), rgb + (size_t)y * w * 3, rgb + (size_t)(y + 1) * w * 3);
  }
  std::vector<uint8_t> z;
  z.push_back(0x78); z.push_back(0x01);
  size_t pos = 0;
  while (pos < raw.size()) {
    size_t n = std::min<size_t>(65535, raw.size() - pos);
    z.push_back(pos + n == raw.size() ? 1 : 0);
    z.push_back((uint8_t)(n & 255)); z.push_back((uint8_t)(n >> 8));
    z.push_back((uint8_t)(~n & 255)); z.push_back((uint8_t)((~n >> 8) & 255));
    z.insert(z.end(), raw.begin() + (long)pos, raw.begin() + (long)(pos + n));
    pos += n;
  }
  uint32_t a = 1, b = 0;
  for (uint8_t v : raw) { a = (a + v) % 65521; b = (b + a) % 65521; }
  detail::put_be32(z, (b << 16) | a);
  std::vector<uint8_t> out = {0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a};
  std::vector<uint8_t> ihdr;
  detail::put_be32(ihdr, (uint32_t)w);
  detail::put_be32(ihdr, (uint32_t)h);
  ihdr.push_back(8); ihdr.push_back(2); ihdr.push_back(0); ihdr.push_back(0); ihdr.push_back(0);
  detail::png_chunk(out, "IHDR", ihdr);
  // sRGB chunk: the bytes are sRGB-encoded, perceptual intent.
  detail::png_chunk(out, "sRGB", std::vector<uint8_t>{0});
  detail::png_chunk(out, "IDAT", z);
  detail::png_chunk(out, "IEND", {});
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return false;
  bool ok = std::fwrite(out.data(), 1, out.size(), f) == out.size();
  std::fclose(f);
  return ok;
}
// Writes an image as an 8-bit PNG. encode=true applies the sRGB curve to scene-linear data.
inline bool write_png(const std::string& path, const Image& img, bool encode = true) {
  std::vector<uint8_t> bytes = to_rgb8(img, encode);
  return write_png_rgb8(path, bytes.data(), img.w, img.h);
}
// Writes a float image without loss (PFM, little-endian). One- and three-channel images only.
inline bool write_pfm(const std::string& path, const Image& img) {
  FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return false;
  int ch = img.c >= 3 ? 3 : 1;
  std::fprintf(f, "%s\n%d %d\n-1.0\n", ch == 3 ? "PF" : "Pf", img.w, img.h);
  std::vector<float> row((size_t)img.w * ch);
  for (int y = img.h - 1; y >= 0; --y) {  // PFM stores the bottom row first
    for (int x = 0; x < img.w; ++x)
      for (int k = 0; k < ch; ++k) row[(size_t)x * ch + k] = img.at(x, y, k);
    std::fwrite(row.data(), sizeof(float), row.size(), f);
  }
  std::fclose(f);
  return true;
}

}  // namespace lk
