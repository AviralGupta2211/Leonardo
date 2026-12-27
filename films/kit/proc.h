// Leonardo film kit · proc.h
// Procedural content: where worlds come from when there is no asset library.
//   lk::noise  gradient, value, fractal, Worley and curl noise, all seeded
//   lk::sdf    signed distance shapes and operators, wrapping into Implicit, meshing by marching cubes
//   lk::proc   terrain with erosion, scattering, rocks, trees, buildings, clouds, stars, materials
// Everything is a pure function of its inputs and seeds. See docs/proc.md.
#pragma once

#include "anim.h"
#include "scene.h"

namespace lk {

// ---------------------------------------------------------------------------------------------
// Noise
// ---------------------------------------------------------------------------------------------
namespace noise {

// A value with its derivative with respect to position.
struct N2 { float v = 0; Vec2 d; };
struct N3 { float v = 0; Vec3 d; };

namespace detail {
constexpr uint32_t PX = 0x9E3779B1u, PY = 0x85EBCA77u, PZ = 0xC2B2AE3Du;
// floor() as an integer without a library call. Coordinates must stay within about +-2e9.
inline int ifloor(float x) { int i = (int)x; return i - (x < (float)i ? 1 : 0); }
inline uint32_t mix_seed(uint32_t seed) { return seed * 0x27d4eb2fu + 0x165667b1u; }
inline float fade(float t) { return t * t * t * (t * (t * 6.0f - 15.0f) + 10.0f); }
inline float dfade(float t) { return 30.0f * t * t * (t * (t - 2.0f) + 1.0f); }
// Sixteen unit directions around the circle, none on an axis.
inline constexpr float G2[16][2] = {
    {0.98078528f, 0.19509032f},   {0.83146961f, 0.55557023f},   {0.55557023f, 0.83146961f},   {0.19509032f, 0.98078528f},
    {-0.19509032f, 0.98078528f},  {-0.55557023f, 0.83146961f},  {-0.83146961f, 0.55557023f},  {-0.98078528f, 0.19509032f},
    {-0.98078528f, -0.19509032f}, {-0.83146961f, -0.55557023f}, {-0.55557023f, -0.83146961f}, {-0.19509032f, -0.98078528f},
    {0.19509032f, -0.98078528f},  {0.55557023f, -0.83146961f},  {0.83146961f, -0.55557023f},  {0.98078528f, -0.19509032f}};
// The twelve cube-edge directions of Perlin's improved noise (four repeated), as unit vectors.
constexpr float S = 0.70710678f;
inline constexpr float G3[16][3] = {{S, S, 0},  {-S, S, 0},  {S, -S, 0}, {-S, -S, 0}, {S, 0, S},  {-S, 0, S},
                                    {S, 0, -S}, {-S, 0, -S}, {0, S, S},  {0, -S, S},  {0, S, -S}, {0, -S, -S},
                                    {S, S, 0},  {-S, S, 0},  {0, -S, S}, {0, -S, -S}};
struct Corners3 {
  const float* g[8];  // gradient at each cell corner; bit 0 of the index is +x, bit 1 +y, bit 2 +z
  float n[8];         // gradient dotted with the offset from that corner
  float fx, fy, fz;
};
inline void corners3(Vec3 p, uint32_t seed, Corners3& c) {
  int ix = ifloor(p.x), iy = ifloor(p.y), iz = ifloor(p.z);
  c.fx = p.x - (float)ix; c.fy = p.y - (float)iy; c.fz = p.z - (float)iz;
  uint32_t s = mix_seed(seed);
  uint32_t hx[2] = {(uint32_t)ix * PX, (uint32_t)ix * PX + PX};
  uint32_t hy[2] = {(uint32_t)iy * PY, (uint32_t)iy * PY + PY};
  uint32_t hz[2] = {((uint32_t)iz * PZ) ^ s, ((uint32_t)iz * PZ + PZ) ^ s};
  for (int i = 0; i < 8; ++i) {
    int bx = i & 1, by = (i >> 1) & 1, bz = i >> 2;
    const float* g = G3[hash32(hx[bx] ^ hy[by] ^ hz[bz]) >> 28];
    c.g[i] = g;
    c.n[i] = g[0] * (c.fx - (float)bx) + g[1] * (c.fy - (float)by) + g[2] * (c.fz - (float)bz);
  }
}
}  // namespace detail

// A hash of an integer lattice point, built on lk::hash32. Use it for per-cell random values.
inline uint32_t cell_hash(int x, int y, int z = 0, uint32_t seed = 0) {
  return hash32((uint32_t)x * detail::PX ^ (uint32_t)y * detail::PY ^ (uint32_t)z * detail::PZ ^ detail::mix_seed(seed));
}
inline float cell01(int x, int y, int z = 0, uint32_t seed = 0) { return u01(cell_hash(x, y, z, seed)); }

// Gradient (Perlin) noise in 2D with its analytic derivative. Range [-1, 1], mean 0, zero at
// integer points, about one bump per unit. Standard deviation is about 0.3.
inline N2 perlin_d(Vec2 p, uint32_t seed = 0) {
  using namespace detail;
  int ix = ifloor(p.x), iy = ifloor(p.y);
  float fx = p.x - (float)ix, fy = p.y - (float)iy;
  uint32_t s = mix_seed(seed);
  uint32_t x0 = (uint32_t)ix * PX, x1 = x0 + PX, y0 = ((uint32_t)iy * PY) ^ s, y1 = ((uint32_t)iy * PY + PY) ^ s;
  const float* g00 = G2[hash32(x0 ^ y0) >> 28];
  const float* g10 = G2[hash32(x1 ^ y0) >> 28];
  const float* g01 = G2[hash32(x0 ^ y1) >> 28];
  const float* g11 = G2[hash32(x1 ^ y1) >> 28];
  float a = g00[0] * fx + g00[1] * fy, b = g10[0] * (fx - 1) + g10[1] * fy;
  float c = g01[0] * fx + g01[1] * (fy - 1), d = g11[0] * (fx - 1) + g11[1] * (fy - 1);
  float u = fade(fx), v = fade(fy), du = dfade(fx), dv = dfade(fy);
  float k1 = b - a, k2 = c - a, k4 = a - b - c + d;
  const float norm = 1.41421356f;  // unit gradients reach sqrt(2)/2 at most
  N2 r;
  r.v = (a + u * k1 + v * k2 + u * v * k4) * norm;
  r.d.x = (g00[0] + u * (g10[0] - g00[0]) + v * (g01[0] - g00[0]) + u * v * (g00[0] - g10[0] - g01[0] + g11[0]) +
           du * (k1 + v * k4)) * norm;
  r.d.y = (g00[1] + u * (g10[1] - g00[1]) + v * (g01[1] - g00[1]) + u * v * (g00[1] - g10[1] - g01[1] + g11[1]) +
           dv * (k2 + u * k4)) * norm;
  return r;
}
inline float perlin(Vec2 p, uint32_t seed = 0) { return perlin_d(p, seed).v; }

// Gradient noise in 3D. Range [-1, 1], mean 0, standard deviation about 0.28.
inline float perlin(Vec3 p, uint32_t seed = 0) {
  detail::Corners3 c;
  detail::corners3(p, seed, c);
  float u = detail::fade(c.fx), v = detail::fade(c.fy), w = detail::fade(c.fz);
  float a = lerp(lerp(c.n[0], c.n[1], u), lerp(c.n[2], c.n[3], u), v);
  float b = lerp(lerp(c.n[4], c.n[5], u), lerp(c.n[6], c.n[7], u), v);
  return lerp(a, b, w) * 1.15470054f;  // unit gradients reach sqrt(3)/2 at most
}
inline N3 perlin_d(Vec3 p, uint32_t seed = 0) {
  detail::Corners3 c;
  detail::corners3(p, seed, c);
  float u = detail::fade(c.fx), v = detail::fade(c.fy), w = detail::fade(c.fz);
  float du = detail::dfade(c.fx), dv = detail::dfade(c.fy), dw = detail::dfade(c.fz);
  const float* n = c.n;
  float k1 = n[1] - n[0], k2 = n[2] - n[0], k3 = n[4] - n[0];
  float k4 = n[0] - n[1] - n[2] + n[3], k5 = n[0] - n[2] - n[4] + n[6], k6 = n[0] - n[1] - n[4] + n[5];
  float k7 = -n[0] + n[1] + n[2] - n[3] + n[4] - n[5] - n[6] + n[7];
  // The dot products change with position too: that part is the interpolated corner gradients.
  Vec3 g(0);
  for (int i = 0; i < 8; ++i) {
    float wt = ((i & 1) ? u : 1 - u) * ((i & 2) ? v : 1 - v) * ((i & 4) ? w : 1 - w);
    g.x += wt * c.g[i][0]; g.y += wt * c.g[i][1]; g.z += wt * c.g[i][2];
  }
  const float norm = 1.15470054f;
  N3 r;
  r.v = (n[0] + k1 * u + k2 * v + k3 * w + k4 * u * v + k5 * v * w + k6 * w * u + k7 * u * v * w) * norm;
  r.d = Vec3(g.x + du * (k1 + k4 * v + k6 * w + k7 * v * w), g.y + dv * (k2 + k4 * u + k5 * w + k7 * w * u),
             g.z + dw * (k3 + k5 * v + k6 * u + k7 * u * v)) * norm;
  return r;
}

// Value noise: random values at integer points, smoothly joined. Range [-1, 1], mean 0. Blobbier
// than gradient noise and a little cheaper.
inline float value(Vec2 p, uint32_t seed = 0) {
  using namespace detail;
  int ix = ifloor(p.x), iy = ifloor(p.y);
  float u = fade(p.x - (float)ix), v = fade(p.y - (float)iy);
  uint32_t s = mix_seed(seed);
  uint32_t x0 = (uint32_t)ix * PX, x1 = x0 + PX, y0 = ((uint32_t)iy * PY) ^ s, y1 = ((uint32_t)iy * PY + PY) ^ s;
  float a = lerp(u01(hash32(x0 ^ y0)), u01(hash32(x1 ^ y0)), u), b = lerp(u01(hash32(x0 ^ y1)), u01(hash32(x1 ^ y1)), u);
  return lerp(a, b, v) * 2.0f - 1.0f;
}
inline float value(Vec3 p, uint32_t seed = 0) {
  using namespace detail;
  int ix = ifloor(p.x), iy = ifloor(p.y), iz = ifloor(p.z);
  float u = fade(p.x - (float)ix), v = fade(p.y - (float)iy), w = fade(p.z - (float)iz);
  uint32_t s = mix_seed(seed);
  uint32_t x0 = (uint32_t)ix * PX, x1 = x0 + PX, y0 = (uint32_t)iy * PY, y1 = y0 + PY;
  uint32_t z0 = ((uint32_t)iz * PZ) ^ s, z1 = ((uint32_t)iz * PZ + PZ) ^ s;
  auto h = [](uint32_t k) { return u01(hash32(k)); };
  float a = lerp(lerp(h(x0 ^ y0 ^ z0), h(x1 ^ y0 ^ z0), u), lerp(h(x0 ^ y1 ^ z0), h(x1 ^ y1 ^ z0), u), v);
  float b = lerp(lerp(h(x0 ^ y0 ^ z1), h(x1 ^ y0 ^ z1), u), lerp(h(x0 ^ y1 ^ z1), h(x1 ^ y1 ^ z1), u), v);
  return lerp(a, b, w) * 2.0f - 1.0f;
}

namespace detail {
// Each octave is shifted so that the lattices of different octaves do not line up at the origin.
inline Vec2 oct_shift2(int o) { return Vec2(17.31f * (float)o, -9.73f * (float)o); }
inline Vec3 oct_shift3(int o) { return Vec3(17.31f * (float)o, -9.73f * (float)o, 5.19f * (float)o); }
}  // namespace detail

// Fractal sums of gradient noise. Each octave multiplies frequency by `lacunarity` and amplitude
// by `gain`. The sum is divided by the total amplitude, so the range stays [-1, 1] with mean 0.
template <class V> inline float fbm_t(V p, int octaves, uint32_t seed, float lacunarity, float gain, V (*shift)(int)) {
  float sum = 0, amp = 1, norm = 0, f = 1;
  for (int o = 0; o < octaves; ++o) {
    sum += amp * perlin(p * f + shift(o), seed + (uint32_t)o * 131u);
    norm += amp; f *= lacunarity; amp *= gain;
  }
  return norm > 0 ? sum / norm : 0.0f;
}
inline float fbm(Vec2 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return fbm_t<Vec2>(p, octaves, seed, lacunarity, gain, detail::oct_shift2);
}
inline float fbm(Vec3 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return fbm_t<Vec3>(p, octaves, seed, lacunarity, gain, detail::oct_shift3);
}
// The same sums with analytic derivatives.
inline N2 fbm_d(Vec2 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  N2 r; float amp = 1, norm = 0, f = 1;
  for (int o = 0; o < octaves; ++o) {
    N2 n = perlin_d(p * f + detail::oct_shift2(o), seed + (uint32_t)o * 131u);
    r.v += amp * n.v; r.d += n.d * (amp * f);
    norm += amp; f *= lacunarity; amp *= gain;
  }
  if (norm > 0) { r.v /= norm; r.d = r.d / norm; }
  return r;
}
inline N3 fbm_d(Vec3 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  N3 r; float amp = 1, norm = 0, f = 1;
  for (int o = 0; o < octaves; ++o) {
    N3 n = perlin_d(p * f + detail::oct_shift3(o), seed + (uint32_t)o * 131u);
    r.v += amp * n.v; r.d += n.d * (amp * f);
    norm += amp; f *= lacunarity; amp *= gain;
  }
  if (norm > 0) { r.v /= norm; r.d = r.d / norm; }
  return r;
}
// Ridged fractal: sharp crests where the noise crosses zero, with detail gathered on the crests.
// Range [0, 1]. Good for mountain ranges, veins and lightning.
template <class V> inline float ridged_t(V p, int octaves, uint32_t seed, float lacunarity, float gain, V (*shift)(int)) {
  float sum = 0, amp = 1, norm = 0, f = 1, weight = 1;
  for (int o = 0; o < octaves; ++o) {
    float r = 1.0f - std::fabs(perlin(p * f + shift(o), seed + (uint32_t)o * 131u));
    r = r * r * weight;
    weight = saturate(r * 2.0f);
    sum += amp * r; norm += amp; f *= lacunarity; amp *= gain;
  }
  return norm > 0 ? sum / norm : 0.0f;
}
inline float ridged(Vec2 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return ridged_t<Vec2>(p, octaves, seed, lacunarity, gain, detail::oct_shift2);
}
inline float ridged(Vec3 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return ridged_t<Vec3>(p, octaves, seed, lacunarity, gain, detail::oct_shift3);
}
// Billow: the absolute value of each octave, which gives puffy lumps with creases. Range [0, 1].
template <class V> inline float billow_t(V p, int octaves, uint32_t seed, float lacunarity, float gain, V (*shift)(int)) {
  float sum = 0, amp = 1, norm = 0, f = 1;
  for (int o = 0; o < octaves; ++o) {
    sum += amp * std::fabs(perlin(p * f + shift(o), seed + (uint32_t)o * 131u));
    norm += amp; f *= lacunarity; amp *= gain;
  }
  return norm > 0 ? sum / norm : 0.0f;
}
inline float billow(Vec2 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return billow_t<Vec2>(p, octaves, seed, lacunarity, gain, detail::oct_shift2);
}
inline float billow(Vec3 p, int octaves = 5, uint32_t seed = 0, float lacunarity = 2.0f, float gain = 0.5f) {
  return billow_t<Vec3>(p, octaves, seed, lacunarity, gain, detail::oct_shift3);
}

// Domain warping: returns p pushed around by a smooth random vector of length up to about
// `strength`. Feed the result to any other noise to get swirled, stretched patterns.
inline Vec2 warp(Vec2 p, float strength, int octaves = 3, uint32_t seed = 0) {
  return p + Vec2(fbm(p + Vec2(5.2f, 1.3f), octaves, seed + 7001u), fbm(p + Vec2(-8.3f, 2.8f), octaves, seed + 7002u)) * strength;
}
inline Vec3 warp(Vec3 p, float strength, int octaves = 3, uint32_t seed = 0) {
  return p + Vec3(fbm(p + Vec3(5.2f, 1.3f, -3.1f), octaves, seed + 7001u), fbm(p + Vec3(-8.3f, 2.8f, 4.7f), octaves, seed + 7002u),
                  fbm(p + Vec3(1.7f, -6.1f, 9.2f), octaves, seed + 7003u)) * strength;
}

// Worley (cellular) noise: one feature point in every unit cell. f1 and f2 are the distances to the
// nearest and second nearest points, id is a random number that is constant over each cell of the
// pattern, and point is the nearest feature point. f1 is in [0, 1.5] (mean about 0.45 in 2D and
// 0.55 in 3D) and f1 <= f2 always. jitter 0 gives a regular grid, 1 full randomness.
struct Cell { float f1 = 0, f2 = 0; uint32_t id = 0; Vec3 point; };
inline Cell worley(Vec2 p, uint32_t seed = 0, float jitter = 1.0f) {
  int ix = detail::ifloor(p.x), iy = detail::ifloor(p.y);
  float d1 = 1e9f, d2 = 1e9f;
  Cell out;
  for (int j = -1; j <= 1; ++j)
    for (int i = -1; i <= 1; ++i) {
      uint32_t h = cell_hash(ix + i, iy + j, 0, seed);
      Vec2 q((float)(ix + i) + 0.5f + jitter * ((float)(h & 0xffffu) * (1.0f / 65536.0f) - 0.5f),
             (float)(iy + j) + 0.5f + jitter * ((float)(h >> 16) * (1.0f / 65536.0f) - 0.5f));
      float d = sqr(q.x - p.x) + sqr(q.y - p.y);
      if (d < d1) { d2 = d1; d1 = d; out.id = hash32(h); out.point = Vec3(q.x, q.y, 0); }
      else if (d < d2) d2 = d;
    }
  out.f1 = std::sqrt(d1); out.f2 = std::sqrt(d2);
  return out;
}
inline Cell worley(Vec3 p, uint32_t seed = 0, float jitter = 1.0f) {
  int ix = detail::ifloor(p.x), iy = detail::ifloor(p.y), iz = detail::ifloor(p.z);
  float d1 = 1e9f, d2 = 1e9f;
  Cell out;
  for (int k = -1; k <= 1; ++k)
    for (int j = -1; j <= 1; ++j)
      for (int i = -1; i <= 1; ++i) {
        uint32_t h = cell_hash(ix + i, iy + j, iz + k, seed);
        Vec3 q((float)(ix + i) + 0.5f + jitter * ((float)(h & 1023u) * (1.0f / 1024.0f) - 0.5f),
               (float)(iy + j) + 0.5f + jitter * ((float)((h >> 10) & 1023u) * (1.0f / 1024.0f) - 0.5f),
               (float)(iz + k) + 0.5f + jitter * ((float)(h >> 22) * (1.0f / 1024.0f) - 0.5f));
        float d = length2(q - p);
        if (d < d1) { d2 = d1; d1 = d; out.id = hash32(h); out.point = q; }
        else if (d < d2) d2 = d;
      }
  out.f1 = std::sqrt(d1); out.f2 = std::sqrt(d2);
  return out;
}
// Inverted Worley summed over octaves: 1 at feature points, falling to 0 between them. Range [0, 1].
inline float worley_fbm(Vec3 p, int octaves = 3, uint32_t seed = 0) {
  float sum = 0, amp = 1, norm = 0, f = 1;
  for (int o = 0; o < octaves; ++o) {
    sum += amp * saturate(1.0f - worley(p * f, seed + (uint32_t)o * 131u).f1);
    norm += amp; f *= 2.0f; amp *= 0.5f;
  }
  return norm > 0 ? sum / norm : 0.0f;
}
// Perlin-Worley: gradient noise for the large shapes with Worley lumps pushed into it, the usual
// base for cloud shapes. Range [0, 1].
inline float perlin_worley(Vec3 p, uint32_t seed = 0) {
  float pf = std::fabs(fbm(p, 4, seed)) * 1.6f;  // billowy
  float wf = worley_fbm(p * 2.0f, 3, seed + 911u);
  return saturate(remap(saturate(pf), 0.0f, 1.0f, wf, 1.0f));
}

// Curl noise: a smooth vector field with no sources or sinks, for smoke, dust and anything that
// should swirl without bunching up. It is the curl of three gradient noises, so its divergence is
// exactly zero. Components are mostly within +-2; it is not normalised.
inline Vec3 curl(Vec3 p, uint32_t seed = 0) {
  N3 a = perlin_d(p, seed);
  N3 b = perlin_d(p + Vec3(31.416f, -47.853f, 12.793f), seed + 1u);
  N3 c = perlin_d(p + Vec3(-233.145f, 113.408f, 185.31f), seed + 2u);
  return Vec3(c.d.y - b.d.z, a.d.z - c.d.x, b.d.x - a.d.y);
}

}  // namespace noise

// ---------------------------------------------------------------------------------------------
// Signed distance shapes
// ---------------------------------------------------------------------------------------------
// Each shape is a plain function of the query point: negative inside, positive outside. Combine
// them inside a lambda and hand the lambda to implicit() or mesh().
namespace sdf {

using Fn = std::function<float(Vec3)>;

// Exact distances unless noted. Shapes are centred on the origin with their axis along +Y.
inline float sphere(Vec3 p, float r) { return length(p) - r; }
inline float box(Vec3 p, Vec3 half) {
  Vec3 q = vabs(p) - half;
  return length(vmax(q, Vec3(0))) + std::min(max_comp(q), 0.0f);
}
// A box of the given outer half size whose edges are rounded with radius r.
inline float round_box(Vec3 p, Vec3 half, float r) { return box(p, half - Vec3(r)) - r; }
// Ring radius R, tube radius r, around the Y axis.
inline float torus(Vec3 p, float R, float r) {
  float q = std::sqrt(p.x * p.x + p.z * p.z) - R;
  return std::sqrt(q * q + p.y * p.y) - r;
}
inline float capsule(Vec3 p, Vec3 a, Vec3 b, float r) {
  Vec3 pa = p - a, ba = b - a;
  float h = saturate(dot(pa, ba) / std::max(1e-12f, dot(ba, ba)));
  return length(pa - ba * h) - r;
}
inline float cylinder(Vec3 p, float r, float half_h) {
  float dx = std::sqrt(p.x * p.x + p.z * p.z) - r, dy = std::fabs(p.y) - half_h;
  return std::min(std::max(dx, dy), 0.0f) + std::sqrt(sqr(std::max(dx, 0.0f)) + sqr(std::max(dy, 0.0f)));
}
// A cone or frustum: radius r0 at y = -half_h and r1 at y = +half_h. r1 = 0 gives a point.
inline float cone(Vec3 p, float r0, float r1, float half_h) {
  Vec2 q(std::sqrt(p.x * p.x + p.z * p.z), p.y);
  Vec2 k1(r1, half_h), k2(r1 - r0, 2.0f * half_h);
  Vec2 ca(q.x - std::min(q.x, q.y < 0 ? r0 : r1), std::fabs(q.y) - half_h);
  Vec2 cb = q - k1 + k2 * saturate(dot(k1 - q, k2) / dot(k2, k2));
  float s = (cb.x < 0 && ca.y < 0) ? -1.0f : 1.0f;
  return s * std::sqrt(std::min(dot(ca, ca), dot(cb, cb)));
}
// The half space below the plane through `d * n` with unit normal n.
inline float plane(Vec3 p, Vec3 n, float d = 0) { return dot(p, n) - d; }
// Bounded, not exact: never more than the true distance, and too small by up to the ratio of the
// largest to the smallest radius far along the long axis. Exact for a sphere.
inline float ellipsoid(Vec3 p, Vec3 radii) {
  return (length(p / radii) - 1.0f) * min_comp(radii);
}
// A prism with a regular polygon of `sides` corners as its cross-section. `radius` reaches the
// corners; the first corner points along +Z.
inline float prism(Vec3 p, int sides, float radius, float half_h) {
  float an = PI / (float)std::max(3, sides);
  float ca = std::cos(an), sa = std::sin(an);
  float ang = std::atan2(p.x, p.z);
  float bn = ang - 2.0f * an * std::floor(ang / (2.0f * an)) - an;
  float len = std::sqrt(p.x * p.x + p.z * p.z);
  Vec2 q(len * std::cos(bn) - radius * ca, len * std::fabs(std::sin(bn)) - radius * sa);
  q.y += clampf(-q.y, 0.0f, radius * sa);
  float d2 = length(q) * (q.x < 0 ? -1.0f : 1.0f);
  float dy = std::fabs(p.y) - half_h;
  return std::min(std::max(d2, dy), 0.0f) + std::sqrt(sqr(std::max(d2, 0.0f)) + sqr(std::max(dy, 0.0f)));
}

// Operators on distances. Union and its smooth form stay valid distances bounds; subtraction and
// intersection give a bound that is exact near the surface.
inline float op_union(float a, float b) { return std::min(a, b); }
inline float op_subtract(float a, float b) { return std::max(a, -b); }  // a with b cut out
inline float op_intersect(float a, float b) { return std::max(a, b); }
// Smooth forms blend over a band of width k (metres).
inline float op_smooth_union(float a, float b, float k) {
  float h = std::max(k - std::fabs(a - b), 0.0f) / std::max(k, 1e-9f);
  return std::min(a, b) - h * h * k * 0.25f;
}
inline float op_smooth_intersect(float a, float b, float k) { return -op_smooth_union(-a, -b, k); }
inline float op_smooth_subtract(float a, float b, float k) { return -op_smooth_union(-a, b, k); }
inline float op_round(float d, float r) { return d - r; }                    // grow by r, rounding convex edges
inline float op_shell(float d, float thickness) { return std::fabs(d) - thickness * 0.5f; }  // hollow skin
// Adding a displacement breaks the distance property: pass a safety factor of about
// 1 / (1 + largest slope of the displacement) to implicit().
inline float op_displace(float d, float amount) { return d + amount; }

// Operators on the query point. Apply them to p before calling the shape.
struct Rep { Vec3 p; int ix = 0, iy = 0, iz = 0; uint32_t id = 0; };
// Endless copies on a grid with the given spacing. A zero spacing leaves that axis alone. Exact when
// the shape is centred, symmetric and inside its cell; otherwise use a safety factor.
inline Rep repeat(Vec3 p, Vec3 cell) {
  Rep r;
  r.p = p;
  if (cell.x > 0) { r.ix = (int)std::floor(p.x / cell.x + 0.5f); r.p.x = p.x - cell.x * (float)r.ix; }
  if (cell.y > 0) { r.iy = (int)std::floor(p.y / cell.y + 0.5f); r.p.y = p.y - cell.y * (float)r.iy; }
  if (cell.z > 0) { r.iz = (int)std::floor(p.z / cell.z + 0.5f); r.p.z = p.z - cell.z * (float)r.iz; }
  r.id = noise::cell_hash(r.ix, r.iy, r.iz, 0x5e9u);
  return r;
}
// Copies numbered -count..count on each axis only.
inline Rep repeat_limited(Vec3 p, Vec3 cell, int cx, int cy, int cz) {
  Rep r;
  r.p = p;
  if (cell.x > 0) { r.ix = clampi((int)std::floor(p.x / cell.x + 0.5f), -cx, cx); r.p.x = p.x - cell.x * (float)r.ix; }
  if (cell.y > 0) { r.iy = clampi((int)std::floor(p.y / cell.y + 0.5f), -cy, cy); r.p.y = p.y - cell.y * (float)r.iy; }
  if (cell.z > 0) { r.iz = clampi((int)std::floor(p.z / cell.z + 0.5f), -cz, cz); r.p.z = p.z - cell.z * (float)r.iz; }
  r.id = noise::cell_hash(r.ix, r.iy, r.iz, 0x5e9u);
  return r;
}
// Repetition for copies that differ from cell to cell (heights from the cell id, say). Plain
// repeat() then overestimates near a taller neighbour and rays step through it. This calls
// shape(const Rep&) for the point's own cell and its nearest neighbour along each repeated axis
// (2, 4 or 8 calls) and returns the smallest, capped by the distance to the cells it did not
// visit, which makes it a true bound as long as every copy stays inside its own cell.
// cx, cy, cz limit the copies to -c..c on that axis; a negative limit means endless.
template <class F> inline float repeat_varied(Vec3 p, Vec3 cell, int cx, int cy, int cz, F&& shape) {
  int base[3] = {0, 0, 0}, step[3] = {0, 0, 0};
  const int lim[3] = {cx, cy, cz};
  float d = INF, wall = INF;
  for (int a = 0; a < 3; ++a) {
    if (!(cell[a] > 0)) continue;
    int i = (int)std::floor(p[a] / cell[a] + 0.5f);
    if (lim[a] >= 0) i = clampi(i, -lim[a], lim[a]);
    float local = p[a] - cell[a] * (float)i;
    base[a] = i;
    step[a] = local >= 0 ? 1 : -1;
    wall = std::min(wall, 0.5f * cell[a] + std::fabs(local));
  }
  for (int m = 0; m < 8; ++m) {
    int idx[3];
    bool skip = false;
    for (int a = 0; a < 3 && !skip; ++a) {
      int use = (m >> a) & 1;
      idx[a] = base[a] + use * step[a];
      skip = use && (step[a] == 0 || (lim[a] >= 0 && std::abs(idx[a]) > lim[a]));
    }
    if (skip) continue;
    Rep r;
    r.ix = idx[0]; r.iy = idx[1]; r.iz = idx[2];
    r.p = p - cell * Vec3((float)idx[0], (float)idx[1], (float)idx[2]);
    r.id = noise::cell_hash(r.ix, r.iy, r.iz, 0x5e9u);
    d = std::min(d, shape(r));
  }
  return std::min(d, wall);
}
// Mirror across the plane through the origin with unit normal n: the +n side is copied to the other.
inline Vec3 mirror(Vec3 p, Vec3 n) { return p - n * (2.0f * std::min(0.0f, dot(p, n))); }
// Twist about Y by k radians per metre. Not distance preserving: use a safety factor of about
// 1 / sqrt(1 + (k * widest radius)^2).
inline Vec3 twist(Vec3 p, float k) {
  float c = std::cos(k * p.y), s = std::sin(k * p.y);
  return Vec3(c * p.x - s * p.z, p.y, s * p.x + c * p.z);
}
// Bend the X axis in the XY plane by k radians per metre. Needs a safety factor like twist.
inline Vec3 bend(Vec3 p, float k) {
  float c = std::cos(k * p.x), s = std::sin(k * p.x);
  return Vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
}
// Rigid transforms: these move the shape, so the point goes the opposite way.
inline Vec3 translate(Vec3 p, Vec3 t) { return p - t; }
inline Vec3 rotate(Vec3 p, Quat q) { return lk::rotate(conjugate(q), p); }
inline Vec3 rotate(Vec3 p, Vec3 axis, float angle) { return lk::rotate(Quat::axis_angle(axis, -angle), p); }
struct Rigid { Vec3 t; Quat q; };  // the shape is rotated by q, then moved by t
inline Vec3 place(Vec3 p, const Rigid& r) { return lk::rotate(conjugate(r.q), p - r.t); }

// Gradient of a function by four samples at the corners of a tetrahedron, h apart.
template <class F> inline Vec3 gradient(F&& fn, Vec3 p, float h) {
  const Vec3 k0(1, -1, -1), k1(-1, -1, 1), k2(-1, 1, -1), k3(1, 1, 1);
  return (k0 * fn(p + k0 * h) + k1 * fn(p + k1 * h) + k2 * fn(p + k2 * h) + k3 * fn(p + k3 * h)) / (4.0f * h);
}

// The smallest box, on a grid of res^3 cells over `search`, that is sure to hold the surface.
// `safety` is the factor that makes fn a true lower bound of distance (1 for the shapes above).
inline Aabb find_bounds(const Fn& fn, const Aabb& search, int res = 24, float safety = 1.0f) {
  Vec3 cell = search.size() / (float)res;
  float reach = 0.5f * length(cell);
  Aabb out;
  for (int k = 0; k < res; ++k)
    for (int j = 0; j < res; ++j)
      for (int i = 0; i < res; ++i) {
        Vec3 c = search.lo + cell * Vec3((float)i + 0.5f, (float)j + 0.5f, (float)k + 0.5f);
        if (std::fabs(fn(c)) * safety <= reach) { out.grow(c - cell * 0.5f); out.grow(c + cell * 0.5f); }
      }
  return out.empty() ? search : out;
}
// Wrap a function for the renderer. `search` is any box known to contain the shape; the bounds are
// tightened inside it. safety < 1 scales the reported distance down for functions that are not true
// distances (displaced, twisted, bent or blended shapes), so that marching never steps through.
inline Implicit implicit(const std::string& name, Fn fn, const Aabb& search, int material = 0, float safety = 1.0f) {
  Implicit im;
  im.name = name;
  im.material = material;
  im.bounds = find_bounds(fn, search, 24, safety);
  if (safety == 1.0f) im.sdf = std::move(fn);
  else im.sdf = [fn = std::move(fn), safety](Vec3 p) { return fn(p) * safety; };
  return im;
}

namespace detail {
// Triangles for each of the 256 ways a cube's corners can be inside or outside. Rather than a
// typed-in table, the cases are built from one rule: on every cube face, join the edge where the
// boundary walk enters the solid to the next edge where it leaves. Both cubes that share a face
// apply the same rule to it, so the surface never has a crack.
struct McTable {
  int8_t tri[256][37];   // cube-edge numbers in threes, ended by -1
  int8_t corner[12][2];  // the two corners of each cube edge; edge = axis * 4 + position
};
inline McTable build_mc_table() {
  McTable t;
  for (int axis = 0; axis < 3; ++axis)
    for (int b = 0; b < 4; ++b) {
      int b0 = b & 1, b1 = b >> 1;
      int c0 = axis == 0 ? (b0 << 1 | b1 << 2) : axis == 1 ? (b0 | b1 << 2) : (b0 | b1 << 1);
      t.corner[axis * 4 + b][0] = (int8_t)c0;
      t.corner[axis * 4 + b][1] = (int8_t)(c0 | (1 << axis));
    }
  auto edge_of = [&](int a, int b) {
    for (int e = 0; e < 12; ++e)
      if ((t.corner[e][0] == a && t.corner[e][1] == b) || (t.corner[e][0] == b && t.corner[e][1] == a)) return e;
    return 0;
  };
  // Corners of each face, counter-clockwise seen from outside the cube.
  const int face[6][4] = {{0, 2, 3, 1}, {4, 5, 7, 6}, {0, 4, 6, 2}, {1, 3, 7, 5}, {0, 1, 5, 4}, {2, 6, 7, 3}};
  for (int mask = 0; mask < 256; ++mask) {
    auto in = [&](int c) { return ((mask >> c) & 1) != 0; };
    int next[12];
    for (int e = 0; e < 12; ++e) next[e] = -1;
    for (int f = 0; f < 6; ++f)
      for (int j = 0; j < 4; ++j) {
        int a = face[f][j], b = face[f][(j + 1) & 3];
        if (in(a) || !in(b)) continue;
        int m = j + 1;
        while (!(in(face[f][m & 3]) && !in(face[f][(m + 1) & 3]))) ++m;
        next[edge_of(a, b)] = edge_of(face[f][m & 3], face[f][(m + 1) & 3]);
      }
    int n = 0;
    bool seen[12] = {false, false, false, false, false, false, false, false, false, false, false, false};
    for (int e = 0; e < 12; ++e) {
      if (next[e] < 0 || seen[e]) continue;
      int loop[12], len = 0;
      for (int v = e; !seen[v] && len < 12; v = next[v]) { seen[v] = true; loop[len++] = v; }
      for (int i = 1; i + 1 < len; ++i) {
        t.tri[mask][n++] = (int8_t)loop[0]; t.tri[mask][n++] = (int8_t)loop[i]; t.tri[mask][n++] = (int8_t)loop[i + 1];
      }
    }
    t.tri[mask][n] = -1;
  }
  return t;
}
inline const McTable& mc_table() {
  static const McTable t = build_mc_table();
  return t;
}
}  // namespace detail

// A triangle mesh of the surface fn = 0 inside `bounds`, by marching cubes. `resolution` is the
// number of cells along the longest side of the box. Vertices are shared, triangles face outward,
// and normals come from the gradient of fn, so shading is smoother than the triangles. The surface
// is closed only if it lies wholly inside the box.
inline Mesh mesh(const Fn& fn, const Aabb& bounds, int resolution = 48) {
  Mesh out;
  Vec3 size = bounds.size();
  float h = max_comp(size) / (float)std::max(2, resolution);
  if (!(h > 0)) return out;
  int nx = std::max(1, (int)std::ceil(size.x / h - 1e-4f)), ny = std::max(1, (int)std::ceil(size.y / h - 1e-4f));
  int nz = std::max(1, (int)std::ceil(size.z / h - 1e-4f));
  int px = nx + 1, py = ny + 1;
  const detail::McTable& tab = detail::mc_table();
  std::vector<float> v0((size_t)px * py), v1((size_t)px * py);
  std::vector<int> e0((size_t)px * py * 3, -1), e1((size_t)px * py * 3, -1);
  auto sample_plane = [&](int k, std::vector<float>& v) {
    parallel_for(0, py, [&](int j, int) {
      for (int i = 0; i < px; ++i) v[(size_t)j * px + i] = fn(bounds.lo + Vec3((float)i, (float)j, (float)k) * h);
    }, 4);
  };
  sample_plane(0, v0);
  for (int k = 0; k < nz; ++k) {
    sample_plane(k + 1, v1);
    for (int j = 0; j < ny; ++j)
      for (int i = 0; i < nx; ++i) {
        float val[8];
        int mask = 0;
        for (int c = 0; c < 8; ++c) {
          const std::vector<float>& v = (c & 4) ? v1 : v0;
          val[c] = v[(size_t)(j + ((c >> 1) & 1)) * px + (i + (c & 1))];
          if (val[c] < 0) mask |= 1 << c;
        }
        if (mask == 0 || mask == 255) continue;
        for (const int8_t* t = tab.tri[mask]; *t >= 0; ++t) {
          int e = *t, axis = e >> 2, b0 = e & 1, b1 = (e >> 1) & 1;
          int gi = i, gj = j;
          bool upper = false;  // whether the edge starts on the plane k + 1
          if (axis == 0) { gj += b0; upper = b1 != 0; }
          else if (axis == 1) { gi += b0; upper = b1 != 0; }
          else { gi += b0; gj += b1; }
          int& slot = (upper ? e1 : e0)[((size_t)gj * px + gi) * 3 + axis];
          if (slot < 0) {
            int ca = tab.corner[e][0], cb = tab.corner[e][1];
            float fa = val[ca], fb = val[cb];
            float u = fa != fb ? saturate(fa / (fa - fb)) : 0.5f;
            Vec3 a = Vec3((float)(i + (ca & 1)), (float)(j + ((ca >> 1) & 1)), (float)(k + (ca >> 2)));
            Vec3 b = Vec3((float)(i + (cb & 1)), (float)(j + ((cb >> 1) & 1)), (float)(k + (cb >> 2)));
            slot = (int)out.p.size();
            out.p.push_back(bounds.lo + lerp(a, b, u) * h);
          }
          out.idx.push_back((uint32_t)slot);
        }
      }
    std::swap(v0, v1);
    std::swap(e0, e1);
    std::fill(e1.begin(), e1.end(), -1);
  }
  out.n.resize(out.p.size());
  parallel_for(0, (int)out.p.size(), [&](int i, int) {
    Vec3 g = gradient(fn, out.p[(size_t)i], 0.25f * h);
    out.n[(size_t)i] = length2(g) > 0 ? normalize(g) : Vec3(0, 1, 0);
  }, 256);
  ++out.version;
  return out;
}

}  // namespace sdf

namespace proc {

// ---------------------------------------------------------------------------------------------
// Terrain
// ---------------------------------------------------------------------------------------------
struct TerrainSpec {
  float amplitude = 30;  // metres between the lowest and the highest ground, roughly
  float feature = 120;   // metres across one large hill
  int octaves = 8;
  float ridge = 0.5f;    // 0 rolling hills, 1 sharp mountain ridges
  float warp = 0.25f;    // how much the pattern is swirled
  uint32_t seed = 1;
};
// Height in [0, amplitude] at any point, without building a map.
inline float terrain_height(float x, float z, const TerrainSpec& s) {
  Vec2 p = Vec2(x, z) / s.feature;
  if (s.warp > 0) p = noise::warp(p, s.warp, 2, s.seed + 77u);
  float a = saturate(0.5f + 0.85f * noise::fbm(p, s.octaves, s.seed));  // fbm rarely leaves +-0.6
  float r = noise::ridged(p * 0.8f, s.octaves, s.seed + 31u);
  return s.amplitude * lerp(a, r, s.ridge);
}

// Settings for droplet erosion. Slopes are rise over run; the defaults suit maps of 128 to 512
// samples a side.
struct Erosion {
  float inertia = 0.05f;    // 0 follows the steepest slope exactly, 1 never turns
  float capacity = 0.6f;    // how much soil fast water on a slope can carry
  float min_slope = 0.02f;
  float erode = 0.3f;       // fraction of spare capacity picked up per step
  float deposit = 0.3f;     // fraction of excess soil dropped per step
  float evaporate = 0.02f;
  float gravity = 0.3f;
  int radius = 3;           // soil is taken from a disc this many cells wide
  int max_steps = 48;
};

// A grid of heights over a rectangle centred on the origin, in metres.
class Heightmap {
 public:
  int nx = 0, nz = 0;    // samples along x and z
  float sx = 0, sz = 0;  // size in metres
  std::vector<float> h;  // h[j * nx + i] is the height at x = -sx/2 + i * dx(), z = -sz/2 + j * dz()

  Heightmap() = default;
  Heightmap(int nx_, int nz_, float sx_, float sz_)
      : nx(std::max(2, nx_)), nz(std::max(2, nz_)), sx(sx_), sz(sz_), h((size_t)std::max(2, nx_) * std::max(2, nz_), 0.0f) {}
  // A square map of n by n samples filled from noise.
  static Heightmap from(const TerrainSpec& spec, int n, float size) {
    Heightmap m(n, n, size, size);
    m.fill([&](float x, float z) { return terrain_height(x, z, spec); });
    return m;
  }
  float dx() const { return sx / (float)(nx - 1); }
  float dz() const { return sz / (float)(nz - 1); }
  float x_of(int i) const { return -0.5f * sx + (float)i * dx(); }
  float z_of(int j) const { return -0.5f * sz + (float)j * dz(); }
  // Set every sample from f(x, z).
  template <class F> void fill(F&& f) {
    parallel_for(0, nz, [&](int j, int) {
      for (int i = 0; i < nx; ++i) h[(size_t)j * nx + i] = f(x_of(i), z_of(j));
    }, 4);
  }
  float at(int i, int j) const { return h[(size_t)clampi(j, 0, nz - 1) * nx + clampi(i, 0, nx - 1)]; }
  // Height at any point, bilinear between samples and clamped at the border.
  float height(float x, float z) const {
    float u, v;
    int i, j;
    locate(x, z, i, j, u, v);
    return lerp(lerp(at(i, j), at(i + 1, j), u), lerp(at(i, j + 1), at(i + 1, j + 1), u), v);
  }
  // (dh/dx, dh/dz), smooth across cells.
  Vec2 gradient(float x, float z) const {
    float u, v;
    int i, j;
    locate(x, z, i, j, u, v);
    return lerp(lerp(node_gradient(i, j), node_gradient(i + 1, j), u), lerp(node_gradient(i, j + 1), node_gradient(i + 1, j + 1), u), v);
  }
  Vec3 normal(float x, float z) const {
    Vec2 g = gradient(x, z);
    return normalize(Vec3(-g.x, 1.0f, -g.y));
  }
  // Steepness as an angle in radians: 0 is level ground.
  float slope(float x, float z) const { return std::atan(length(gradient(x, z))); }
  float min_height() const { return h.empty() ? 0.0f : *std::min_element(h.begin(), h.end()); }
  float max_height() const { return h.empty() ? 0.0f : *std::max_element(h.begin(), h.end()); }
  // Volume of ground above height zero, in cubic metres. Erosion should leave it nearly unchanged.
  double volume() const {
    double s = 0;
    for (float v : h) s += v;
    return s * (double)dx() * (double)dz();
  }

  // Thermal erosion: slopes steeper than the talus angle crumble onto their lower neighbours. It
  // softens cliffs into scree and conserves material exactly.
  void thermal_erode(int iterations, float talus = 0.6f, float rate = 0.5f) {
    const int ox[8] = {1, -1, 0, 0, 1, 1, -1, -1}, oz[8] = {0, 0, 1, -1, 1, -1, 1, -1};
    float cell = 0.5f * (dx() + dz()), t = std::tan(talus);
    std::vector<float> delta(h.size());
    for (int it = 0; it < iterations; ++it) {
      std::fill(delta.begin(), delta.end(), 0.0f);
      for (int j = 0; j < nz; ++j)
        for (int i = 0; i < nx; ++i) {
          float here = h[(size_t)j * nx + i], diff[8], total = 0, dmax = 0;
          for (int k = 0; k < 8; ++k) {
            int ii = i + ox[k], jj = j + oz[k];
            diff[k] = 0;
            if (ii < 0 || jj < 0 || ii >= nx || jj >= nz) continue;
            float d = here - h[(size_t)jj * nx + ii] - t * cell * (k < 4 ? 1.0f : 1.41421356f);
            if (d > 0) { diff[k] = d; total += d; dmax = std::max(dmax, d); }
          }
          if (total <= 0) continue;
          float move = 0.5f * rate * dmax;
          delta[(size_t)j * nx + i] -= move;
          for (int k = 0; k < 8; ++k)
            if (diff[k] > 0) delta[(size_t)(j + oz[k]) * nx + (i + ox[k])] += move * diff[k] / total;
        }
      for (size_t k = 0; k < h.size(); ++k) h[k] += delta[k];
    }
    ++version;
  }

  // Hydraulic erosion by droplets: each drop runs downhill, picks soil up where it is fast and
  // steep, and drops it where it slows. This carves gullies and fills valley floors. Drops are
  // processed in order, so the result depends only on the seed.
  void hydraulic_erode(int droplets, uint32_t seed = 1, const Erosion& e = Erosion()) {
    float cell = 0.5f * (dx() + dz());
    int rad = std::max(1, e.radius);
    auto drop_at = [&](int ix, int iz, float u, float v, float amount) {
      h[(size_t)iz * nx + ix] += amount * (1 - u) * (1 - v);
      h[(size_t)iz * nx + ix + 1] += amount * u * (1 - v);
      h[(size_t)(iz + 1) * nx + ix] += amount * (1 - u) * v;
      h[(size_t)(iz + 1) * nx + ix + 1] += amount * u * v;
    };
    // Adds `amount` of height in total over a disc of cells around (ix, iz), most at the centre.
    auto spread = [&](int ix, int iz, float amount) {
      float wsum = 0;
      for (int pass = 0; pass < 2; ++pass)
        for (int b = -rad; b <= rad; ++b)
          for (int a = -rad; a <= rad; ++a) {
            int cx = ix + a, cz = iz + b;
            float w = (float)rad + 0.5f - std::sqrt((float)(a * a + b * b));
            if (w <= 0 || cx < 0 || cz < 0 || cx >= nx || cz >= nz) continue;
            if (pass == 0) wsum += w;
            else h[(size_t)cz * nx + cx] += amount * w / wsum;
          }
    };
    for (int d = 0; d < droplets; ++d) {
      Rng rng = rng_for(seed, (uint32_t)d, 0x64726f70u);
      float px = rng.f() * (float)(nx - 1) * 0.999f, pz = rng.f() * (float)(nz - 1) * 0.999f;
      Vec2 dir(0, 0);
      float speed = 1, water = 1, sed = 0;
      for (int step = 0; step < e.max_steps; ++step) {
        int ix = (int)px, iz = (int)pz;
        float u = px - (float)ix, v = pz - (float)iz;
        const float* r0 = &h[(size_t)iz * nx + ix];
        const float* r1 = r0 + nx;
        Vec2 g((r0[1] - r0[0]) * (1 - v) + (r1[1] - r1[0]) * v, (r1[0] - r0[0]) * (1 - u) + (r1[1] - r0[1]) * u);
        float h_old = lerp(lerp(r0[0], r0[1], u), lerp(r1[0], r1[1], u), v);
        dir = dir * e.inertia - g * (1 - e.inertia);
        float len = length(dir);
        if (len < 1e-12f) break;  // flat ground: the drop soaks in
        dir = dir / len;
        float qx = px + dir.x, qz = pz + dir.y;
        if (qx < 0 || qz < 0 || qx >= (float)(nx - 1) || qz >= (float)(nz - 1)) { sed = 0; break; }  // ran off the map
        int jx = (int)qx, jz = (int)qz;
        float ju = qx - (float)jx, jv = qz - (float)jz;
        const float* s0 = &h[(size_t)jz * nx + jx];
        const float* s1 = s0 + nx;
        float dh = lerp(lerp(s0[0], s0[1], ju), lerp(s1[0], s1[1], ju), jv) - h_old;
        float slope = -dh / cell;
        float cap = std::max(slope, e.min_slope) * speed * water * e.capacity * cell;
        if (sed > cap || dh > 0) {
          // Going uphill fills the hollow behind; otherwise drop part of what cannot be carried.
          float amount = dh > 0 ? std::min(dh, sed) : (sed - cap) * e.deposit;
          sed -= amount;
          drop_at(ix, iz, u, v, amount);
        } else {
          float amount = std::min((cap - sed) * e.erode, -dh);
          spread(ix, iz, -amount);
          sed += amount;
        }
        speed = std::sqrt(std::max(0.0f, speed * speed + slope * e.gravity));
        water *= 1 - e.evaporate;
        px = qx; pz = qz;
      }
      // A drop that stops leaves its load in a low mound where it stands, so soil is only lost
      // off the edge of the map.
      if (sed > 0) spread((int)px, (int)pz, sed);
    }
    ++version;
  }

  // A triangle mesh with smooth normals and texture coordinates. step > 1 skips samples.
  Mesh mesh(int step = 1) const {
    Mesh m;
    std::vector<int> is, js;
    step = std::max(1, step);
    for (int i = 0; i < nx - 1; i += step) is.push_back(i);
    is.push_back(nx - 1);
    for (int j = 0; j < nz - 1; j += step) js.push_back(j);
    js.push_back(nz - 1);
    for (int j : js)
      for (int i : is) {
        Vec2 g = node_gradient(i, j);
        m.p.push_back(Vec3(x_of(i), at(i, j), z_of(j)));
        m.n.push_back(normalize(Vec3(-g.x, 1.0f, -g.y)));
        m.uv.push_back(Vec2((float)i / (float)(nx - 1), (float)j / (float)(nz - 1)));
      }
    uint32_t w = (uint32_t)is.size();
    for (uint32_t j = 0; j + 1 < (uint32_t)js.size(); ++j)
      for (uint32_t i = 0; i + 1 < w; ++i) {
        uint32_t a = j * w + i, b = a + 1, c = a + w, d = c + 1;
        m.idx.insert(m.idx.end(), {a, c, b, b, c, d});
      }
    m.version = version + 1;
    return m;
  }
  uint64_t version = 0;

 private:
  void locate(float x, float z, int& i, int& j, float& u, float& v) const {
    float gx = clampf((x + 0.5f * sx) / dx(), 0.0f, (float)(nx - 1)), gz = clampf((z + 0.5f * sz) / dz(), 0.0f, (float)(nz - 1));
    i = std::min((int)gx, nx - 2); j = std::min((int)gz, nz - 2);
    u = gx - (float)i; v = gz - (float)j;
  }
  Vec2 node_gradient(int i, int j) const {
    int i0 = std::max(i - 1, 0), i1 = std::min(i + 1, nx - 1), j0 = std::max(j - 1, 0), j1 = std::min(j + 1, nz - 1);
    return Vec2((at(i1, j) - at(i0, j)) / ((float)(i1 - i0) * dx()), (at(i, j1) - at(i, j0)) / ((float)(j1 - j0) * dz()));
  }
};

// ---------------------------------------------------------------------------------------------
// Scattering
// ---------------------------------------------------------------------------------------------
// Points in the rectangle [lo, hi) no closer than r to each other and packed about as tightly as
// that allows (Bridson 2007). The same seed gives the same points in the same order.
inline std::vector<Vec2> poisson_disk(Vec2 lo, Vec2 hi, float r, uint32_t seed = 1, int tries = 30) {
  std::vector<Vec2> pts;
  Vec2 size = hi - lo;
  if (!(r > 0) || !(size.x > 0) || !(size.y > 0)) return pts;
  float cell = r / 1.41421356f;
  int gw = (int)(size.x / cell) + 1, gh = (int)(size.y / cell) + 1;
  std::vector<int> grid((size_t)gw * gh, -1), active;
  Rng rng = rng_for(seed, 0x706f6973u);
  auto add = [&](Vec2 p) {
    grid[(size_t)((int)((p.y - lo.y) / cell)) * gw + (int)((p.x - lo.x) / cell)] = (int)pts.size();
    active.push_back((int)pts.size());
    pts.push_back(p);
  };
  add(lo + size * rng.v2());
  while (!active.empty()) {
    int a = rng.below((int)active.size());
    Vec2 base = pts[(size_t)active[(size_t)a]];
    bool found = false;
    for (int t = 0; t < tries && !found; ++t) {
      float ang = TAU * rng.f(), rad = r * std::sqrt(1.0f + 3.0f * rng.f());  // uniform over the ring r..2r
      Vec2 q = base + Vec2(std::cos(ang), std::sin(ang)) * rad;
      if (q.x < lo.x || q.y < lo.y || q.x >= hi.x || q.y >= hi.y) continue;
      int cx = (int)((q.x - lo.x) / cell), cy = (int)((q.y - lo.y) / cell);
      if (cx >= gw || cy >= gh) continue;
      bool ok = true;
      for (int y = std::max(0, cy - 2); y <= std::min(gh - 1, cy + 2) && ok; ++y)
        for (int x = std::max(0, cx - 2); x <= std::min(gw - 1, cx + 2) && ok; ++x) {
          int g = grid[(size_t)y * gw + x];
          if (g >= 0 && sqr(pts[(size_t)g].x - q.x) + sqr(pts[(size_t)g].y - q.y) < r * r) ok = false;
        }
      if (ok) { add(q); found = true; }
    }
    if (!found) { active[(size_t)a] = active.back(); active.pop_back(); }
  }
  return pts;
}

// Where things may stand on a terrain. Slopes are angles in radians.
struct ScatterMask {
  float min_height = -INF, max_height = INF;
  float min_slope = 0, max_slope = 0.6f;
  float margin = 0;  // metres to keep clear at the edge of the map
};
// Poisson-disk points on a height map, kept only where the mask allows. Returns (x, height, z).
inline std::vector<Vec3> scatter(const Heightmap& hm, float spacing, uint32_t seed = 1, const ScatterMask& m = ScatterMask()) {
  std::vector<Vec3> out;
  Vec2 half(0.5f * hm.sx - m.margin, 0.5f * hm.sz - m.margin);
  for (Vec2 q : poisson_disk(-half, half, spacing, seed)) {
    float y = hm.height(q.x, q.y), s = hm.slope(q.x, q.y);
    if (y < m.min_height || y > m.max_height || s < m.min_slope || s > m.max_slope) continue;
    out.push_back(Vec3(q.x, y, q.y));
  }
  return out;
}

struct InstanceSpec {
  float scale_min = 0.8f, scale_max = 1.25f;
  float tilt = 0;  // largest lean away from upright, radians
  float sink = 0;  // metres to bury the base, times the instance's scale
};
// Adds one object per point, each a random pick from `meshes` with a random turn about Y, lean
// and size. Objects are named name-0, name-1, ... Returns the index of the first.
inline int add_instances(Scene& s, const std::string& name, const std::vector<int>& meshes, int material,
                         const std::vector<Vec3>& points, uint32_t seed = 1, const InstanceSpec& is = InstanceSpec()) {
  int first = (int)s.objects.size();
  if (meshes.empty()) return first;
  for (size_t i = 0; i < points.size(); ++i) {
    Rng r = rng_for(seed, (uint32_t)i, 0x696e7374u);
    float sc = r.range(is.scale_min, is.scale_max), yaw = TAU * r.f(), lean_dir = TAU * r.f(), lean = is.tilt * r.f();
    Quat q = Quat::axis_angle(Vec3(std::cos(lean_dir), 0, std::sin(lean_dir)), lean) * Quat::axis_angle(Vec3(0, 1, 0), yaw);
    int mesh = meshes[(size_t)r.below((int)meshes.size())];
    s.add(strf("%s-%d", name.c_str(), (int)i), mesh, material, Mat4::trs(points[i] - Vec3(0, is.sink * sc, 0), q, Vec3(sc)));
  }
  return first;
}

// ---------------------------------------------------------------------------------------------
// Shapes
// ---------------------------------------------------------------------------------------------
// A boulder about `radius` across its half width: an ellipsoid chipped by a few flat cuts and
// roughened with noise, then meshed. Sits around the origin; sink it a little when placing it.
inline Mesh rock(uint32_t seed, float radius = 0.5f, int resolution = 28, float roughness = 0.3f) {
  Rng rng = rng_for(seed, 0x726f636bu);
  Vec3 r = Vec3(rng.range(0.8f, 1.1f), rng.range(0.55f, 0.85f), rng.range(0.8f, 1.1f)) * radius;
  Vec3 cut_n[5];
  float cut_d[5];
  for (int i = 0; i < 5; ++i) {
    cut_n[i] = sample_sphere(rng.v2());
    cut_d[i] = radius * rng.range(0.5f, 0.8f);
  }
  Vec3 off = rng.v3() * 50.0f;
  sdf::Fn fn = [=](Vec3 p) {
    float d = sdf::ellipsoid(p, r);
    for (int i = 0; i < 5; ++i) d = sdf::op_smooth_intersect(d, dot(p, cut_n[i]) - cut_d[i], 0.12f * radius);
    return d + roughness * radius * 0.4f * noise::fbm(p * (1.4f / radius) + off, 4, seed);
  };
  Vec3 ext = r + Vec3(0.3f * radius);
  Aabb box;
  box.lo = -ext; box.hi = ext;
  return sdf::mesh(fn, box, resolution);
}

namespace detail {
// A round tube along a path whose radius runs from r0 at the start to r1 at the end.
inline Mesh limb(const std::vector<Vec3>& path, float r0, float r1, int seg) {
  Mesh m = shape::tube(path, 1.0f, seg);
  int n = (int)path.size();
  for (int k = 0; k < n; ++k) {
    float r = lerp(r0, r1, (float)k / (float)std::max(1, n - 1));
    for (int j = 0; j <= seg; ++j) {
      size_t i = (size_t)k * (size_t)(seg + 1) + (size_t)j;
      m.p[i] = path[(size_t)k] + m.n[i] * r;
    }
  }
  return m;
}
// A lumpy ball of foliage.
inline Mesh blob(Vec3 centre, float r, uint32_t seed) {
  Mesh m = shape::sphere(1.0f, 14, 9);
  for (Vec3& v : m.p) {
    float d = 1.0f + 0.3f * noise::fbm(v * 1.6f + Vec3((float)(seed & 255u)), 3, seed);
    v = centre + v * Vec3(1.0f, 0.8f, 1.0f) * (r * d);
  }
  m.compute_normals();
  return m;
}
}  // namespace detail

// A simple broadleaf tree standing on the origin: trunk and branches in `wood`, foliage in
// `leaves`, so each can take its own material.
struct Tree { Mesh wood, leaves; };
inline Tree tree(uint32_t seed, float height = 6.0f) {
  Tree t;
  Rng r = rng_for(seed, 0x74726565u);
  float trunk_h = height * r.range(0.45f, 0.6f), trunk_r = height * 0.035f;
  Vec3 lean(r.range(-0.1f, 0.1f), 0, r.range(-0.1f, 0.1f));
  std::vector<Vec3> trunk;
  for (int i = 0; i <= 6; ++i) {
    float u = (float)i / 6.0f;
    trunk.push_back(Vec3(lean.x * u * u, u, lean.z * u * u) * trunk_h - Vec3(0, i == 0 ? 0.3f : 0.0f, 0));
  }
  t.wood.append(detail::limb(trunk, trunk_r, trunk_r * 0.6f, 10));
  Vec3 top = trunk.back();
  std::vector<Vec3> tips;
  tips.push_back(top + Vec3(lean.x, 0.3f, lean.z) * height);
  t.wood.append(detail::limb({top, tips[0]}, trunk_r * 0.6f, trunk_r * 0.15f, 8));
  int nb = 5 + r.below(4);
  for (int b = 0; b < nb; ++b) {
    float u = r.range(0.5f, 1.0f), ang = TAU * ((float)b + 0.6f * r.f()) / (float)nb, len = height * r.range(0.2f, 0.36f);
    Vec3 start = catmull_rom(trunk, u), dir = normalize(Vec3(std::cos(ang), r.range(0.3f, 0.9f), std::sin(ang)));
    std::vector<Vec3> path;
    for (int i = 0; i <= 4; ++i) {
      float v = (float)i / 4.0f;
      path.push_back(start + dir * (len * v) + Vec3(0, 0.25f * len * v * v, 0));  // branches curve up toward the light
    }
    t.wood.append(detail::limb(path, trunk_r * 0.45f, trunk_r * 0.1f, 6));
    tips.push_back(path.back());
  }
  for (size_t i = 0; i < tips.size(); ++i)
    t.leaves.append(detail::blob(tips[i], height * r.range(0.14f, 0.21f), seed * 31u + (uint32_t)i));
  t.leaves.append(detail::blob(top + Vec3(0, 0.16f * height, 0), height * 0.24f, seed + 99u));
  return t;
}

// A tower of stacked boxes that step in as they rise. Stands on y = 0, centred on the origin.
inline Mesh building(float width, float depth, float height, uint32_t seed = 1, int setbacks = 2) {
  Mesh m;
  Rng r = rng_for(seed, 0x626c6467u);
  float w = width, d = depth, y = 0, left = height;
  for (int t = 0; t <= setbacks && left > 0; ++t) {
    float th = (t == setbacks || left < 6.0f) ? left : left * r.range(0.4f, 0.65f);
    m.append(shape::box(0.5f * w, 0.5f * th, 0.5f * d), Mat4::translate(Vec3(0, y + 0.5f * th, 0)));
    y += th; left -= th;
    w *= r.range(0.68f, 0.88f); d *= r.range(0.68f, 0.88f);
  }
  // The block on the roof that holds lift motors and air handling.
  m.append(shape::box(0.22f * w, 1.0f, 0.2f * d), Mat4::translate(Vec3(0.1f * w, y + 1.0f, -0.1f * d)));
  return m;
}
struct CitySpec {
  int lots_x = 4, lots_z = 3;
  float lot = 28;      // metres along each side of a lot
  float gap = 4;       // metres between neighbours
  float min_height = 10, max_height = 80;
  uint32_t seed = 1;
};
// One city block as a single mesh: a building on each lot, mostly low with a few towers.
inline Mesh city_block(const CitySpec& c = CitySpec()) {
  Mesh m;
  for (int j = 0; j < c.lots_z; ++j)
    for (int i = 0; i < c.lots_x; ++i) {
      Rng r = rng_for(c.seed, (uint32_t)i, (uint32_t)j, 0x63697479u);
      float u = r.f(), ht = lerp(c.min_height, c.max_height, u * u * u);
      float w = (c.lot - c.gap) * r.range(0.75f, 1.0f), d = (c.lot - c.gap) * r.range(0.75f, 1.0f);
      Vec3 at(((float)i - 0.5f * (float)(c.lots_x - 1)) * c.lot, 0, ((float)j - 0.5f * (float)(c.lots_z - 1)) * c.lot);
      m.append(building(w, d, ht, c.seed * 977u + (uint32_t)(j * c.lots_x + i), ht > 0.5f * c.max_height ? 3 : 1), Mat4::translate(at));
    }
  return m;
}

// ---------------------------------------------------------------------------------------------
// Clouds and stars
// ---------------------------------------------------------------------------------------------
struct CloudSpec {
  float base = 800;        // height of the cloud bottoms, metres
  float thickness = 500;
  float coverage = 0.5f;   // 0 clear sky, 1 overcast
  float feature = 900;     // metres across one cloud
  float density = 0.03f;   // extinction per metre in the thickest parts
  float detail = 0.35f;    // how much the edges are eaten into wisps
  Vec3 offset{0, 0, 0};    // add wind * time here to drift the clouds
  uint32_t seed = 1;
};
// Density for Volume::density: 0 outside the layer, at most spec.density inside.
inline std::function<float(Vec3)> cloud_density(const CloudSpec& c = CloudSpec()) {
  return [c](Vec3 p) {
    float hf = (p.y - c.base) / c.thickness;
    if (hf <= 0 || hf >= 1) return 0.0f;
    float profile = smoothstep(0.0f, 0.1f, hf) * (1.0f - smoothstep(0.4f, 1.0f, hf));  // flat bottoms, rounded tops
    Vec3 q = (p + c.offset) / c.feature;
    // The noise sits mostly between 0.35 and 0.85, so the threshold moves through that band; a
    // cloud reaches full density a quarter of the way above its threshold.
    float d = saturate((noise::perlin_worley(q, c.seed) * profile - lerp(0.85f, 0.35f, saturate(c.coverage))) * 4.0f);
    if (d <= 0) return 0.0f;
    if (c.detail > 0) d = saturate(remap(d, (1.0f - noise::worley_fbm(q * 6.0f, 2, c.seed + 5u)) * c.detail, 1.0f, 0.0f, 1.0f));
    return d * c.density;
  };
}
// A cloud layer over the rectangle lo..hi in x and z, ready to push onto Scene::volumes.
inline Volume cloud_volume(const std::string& name, Vec2 lo, Vec2 hi, const CloudSpec& c = CloudSpec()) {
  Volume v;
  v.name = name;
  v.bounds.lo = Vec3(lo.x, c.base, lo.y);
  v.bounds.hi = Vec3(hi.x, c.base + c.thickness, hi.y);
  v.density = cloud_density(c);
  v.density_max = c.density;
  v.anisotropy = 0.6f;
  return v;
}

struct StarSpec {
  float density = 1;       // 1 is about twenty thousand stars over the whole sky
  float brightness = 1;    // radiance of the brightest stars
  float size = 0.002f;     // angular radius in radians; keep it near one pixel (hfov / width) or stars flicker
  uint32_t seed = 7;
};
// Radiance from direction dir, for Sky::fn with Sky::kind = Custom. Stars have fixed places on the
// sky, a few bright among many faint, tinted from orange to blue-white.
inline std::function<Vec3(Vec3)> star_field(const StarSpec& s = StarSpec()) {
  std::vector<Vec3> tint;
  for (int i = 0; i < 8; ++i) tint.push_back(blackbody(3200.0f + 1400.0f * (float)i));
  float N = 40.0f * std::sqrt(std::max(0.02f, s.density));
  float inv = 1.0f / (2.0f * sqr(s.size * N));
  return [=](Vec3 dir) {
    Vec3 p = normalize(dir) * N, sum(0);
    int ix = noise::detail::ifloor(p.x), iy = noise::detail::ifloor(p.y), iz = noise::detail::ifloor(p.z);
    for (int k = -1; k <= 1; ++k)
      for (int j = -1; j <= 1; ++j)
        for (int i = -1; i <= 1; ++i) {
          uint32_t h = noise::cell_hash(ix + i, iy + j, iz + k, s.seed);
          Vec3 q((float)(ix + i) + (float)(h & 1023u) / 1024.0f, (float)(iy + j) + (float)((h >> 10) & 1023u) / 1024.0f,
                 (float)(iz + k) + (float)(h >> 22) / 1024.0f);
          float len = length(q);
          if (std::fabs(len - N) > 0.5f) continue;  // only cells in a thin shell hold a star, which keeps the sky even
          float d2 = length2(q * (N / len) - p) * inv;
          if (d2 > 12.0f) continue;
          uint32_t h2 = hash32(h);
          float m = u01(h2), m2 = m * m, m8 = m2 * m2 * m2 * m2;
          sum += tint[h2 & 7u] * (s.brightness * (0.02f + 0.98f * m8) * std::exp(-d2));
        }
    return sum;
  };
}

// ---------------------------------------------------------------------------------------------
// Materials
// ---------------------------------------------------------------------------------------------
// Tools for patterns that stay calm in motion. The rule every material here follows: detail smaller
// than the pixel's footprint is replaced by its average, never sampled.
namespace tex {

// How much of a feature `feature` metres across survives a pixel `fp` metres wide: 1 while it
// spans eight pixels or more, 0 once it is down to two.
inline float keep(float feature, float fp) { return 1.0f - smoothstep(0.125f, 0.5f, fp / std::max(feature, 1e-9f)); }

// Fractal noise in [-1, 1] with its gradient per metre. The first octave is `wl` metres across and
// each octave fades out as it shrinks below the footprint, so the sum settles on zero.
inline noise::N3 fbm(Vec3 p, float wl, int octaves, float fp, uint32_t seed, float gain = 0.5f) {
  noise::N3 r;
  float amp = 1, norm = 0;
  for (int o = 0; o < octaves; ++o) {
    norm += amp;
    float k = keep(wl, fp);
    if (k > 0) {
      noise::N3 n = noise::perlin_d(p * (1.0f / wl) + noise::detail::oct_shift3(o), seed + (uint32_t)o * 131u);
      r.v += amp * k * n.v;
      r.d += n.d * (amp * k / wl);
    }
    wl *= 0.5f; amp *= gain;
  }
  r.v /= norm; r.d = r.d / norm;
  return r;
}
// Stripes of period 1 that are 1 for the first `duty` of each period, averaged over a window w
// wide (a box filter, exact).
inline float pulse(float x, float duty, float w) {
  float f = x - std::floor(x);  // work near zero, where floats are fine enough to subtract
  if (w < 1e-4f) return f < duty ? 1.0f : 0.0f;  // a window this narrow is a point sample
  auto integral = [duty](float t) { float fl = std::floor(t); return fl * duty + std::min(t - fl, duty); };
  return saturate((integral(f + 0.5f * w) - integral(f - 0.5f * w)) / w);
}
// Tilt a normal by the slope of a height field: g is the gradient of height in world space.
inline Vec3 bump(Vec3 n, Vec3 g) {
  Vec3 r = n - (g - n * dot(g, n));
  return length2(r) > 0 ? normalize(r) : n;
}
// Flat pattern coordinates in metres on the face the surface mostly points along, with the world
// directions they run in. Walls get u sideways and v up; floors get x and z.
struct Planar { Vec2 uv; Vec3 du, dv; };
inline Planar planar(const ShadeCtx& c) {
  Vec3 a = vabs(c.ng);
  if (a.y >= a.x && a.y >= a.z) return {Vec2(c.po.x, c.po.z), Vec3(1, 0, 0), Vec3(0, 0, 1)};
  if (a.x >= a.z) return {Vec2(c.po.z, c.po.y), Vec3(0, 0, 1), Vec3(0, 1, 0)};
  return {Vec2(c.po.x, c.po.y), Vec3(1, 0, 0), Vec3(0, 1, 0)};
}
// A grid of cells pw by ph metres separated by gaps, as bricks or tiles: how much of the pixel is
// cell rather than gap, the slope of that for a bevel, and which cell it is.
struct Grid { float mask = 1, su = 0, sv = 0; int col = 0, row = 0; };
inline Grid grid(Vec2 uv, float pw, float ph, float gap, float fp, bool bond) {
  Grid g;
  float v = uv.y / ph;
  g.row = (int)std::floor(v);
  float u = uv.x / pw + (bond && (g.row & 1) ? 0.5f : 0.0f);
  g.col = (int)std::floor(u);
  float du = 1.0f - gap / pw, dv = 1.0f - gap / ph;
  float in_u = pulse(u, du, fp / pw), in_v = pulse(v, dv, fp / ph);
  if (bond) in_u = lerp(du, in_u, keep(ph, fp));  // once courses blur together their offsets cancel out
  g.mask = in_u * in_v;
  float bw = std::max(fp, gap);
  auto ind = [](float x, float duty) { return x - std::floor(x) < duty ? 1.0f : 0.0f; };
  g.su = (ind(u + 0.5f * bw / pw, du) - ind(u - 0.5f * bw / pw, du)) / bw * in_v;
  g.sv = (ind(v + 0.5f * bw / ph, dv) - ind(v - 0.5f * bw / ph, dv)) / bw * in_u;
  return g;
}

// The surface a material gives before its shader runs.
inline Surface surface_of(const Material& m) {
  Surface s;
  s.base_color = m.base_color; s.metallic = m.metallic; s.roughness = m.roughness; s.specular = m.specular;
  s.transmission = m.transmission; s.ior = m.ior; s.clearcoat = m.clearcoat; s.clearcoat_roughness = m.clearcoat_roughness;
  s.sheen = m.sheen; s.opacity = m.opacity; s.emission = m.emission;
  return s;
}
// What a renderer does at a hit: copy the material, then run its shader.
inline Surface eval(const Material& m, const ShadeCtx& c, Vec3 normal) {
  Surface s = surface_of(m);
  s.normal = normal;
  if (m.shader) m.shader(c, s);
  return s;
}

// Turns a detail function into a finished material. The detail function writes the surface it
// wants at full detail (filtering its own fine parts). This wrapper measures the average of that
// surface once, stores it in the material's plain fields, and makes the shader fade to it as the
// footprint approaches `coarsest`, the size of the largest feature. Far away the shader costs
// nothing, and guide mode shows the right average colour.
template <class F> inline Material finish(Material m, float coarsest, F detail) {
  Surface base = surface_of(m);
  Vec3 col(0);
  float metal = 0, rough = 0, spec = 0, coat = 0, coat_r = 0, sheen = 0;
  const int N = 2048;
  for (int i = 0; i < N; ++i) {
    Rng r = rng_for(0x6d61742eu, (uint32_t)i);
    ShadeCtx c;
    c.po = c.p = (r.v3() * 2.0f - Vec3(1)) * (coarsest * 40.0f);
    c.ng = sample_sphere(r.v2());
    c.wo = c.ng;
    c.uv = r.v2();
    Surface s = base;
    s.normal = c.ng;
    detail(c, s);
    col += s.base_color; metal += s.metallic; rough += s.roughness; spec += s.specular;
    coat += s.clearcoat; coat_r += s.clearcoat_roughness; sheen += s.sheen;
  }
  float inv = 1.0f / (float)N;
  m.base_color = col * inv; m.metallic = metal * inv; m.roughness = rough * inv; m.specular = spec * inv;
  m.clearcoat = coat * inv; m.clearcoat_roughness = coat_r * inv; m.sheen = sheen * inv;
  m.shader = [coarsest, detail](const ShadeCtx& c, Surface& s) {
    float k = keep(coarsest, c.footprint);
    if (k <= 0) return;  // the plain fields already hold the average
    Surface avg = s;
    detail(c, s);
    if (k < 1) {
      s.base_color = lerp(avg.base_color, s.base_color, k);
      s.metallic = lerp(avg.metallic, s.metallic, k);
      s.roughness = lerp(avg.roughness, s.roughness, k);
      s.specular = lerp(avg.specular, s.specular, k);
      s.clearcoat = lerp(avg.clearcoat, s.clearcoat, k);
      s.clearcoat_roughness = lerp(avg.clearcoat_roughness, s.clearcoat_roughness, k);
      s.sheen = lerp(avg.sheen, s.sheen, k);
      Vec3 n = lerp(avg.normal, s.normal, k);
      s.normal = length2(n) > 0 ? normalize(n) : avg.normal;
    }
  };
  return m;
}

}  // namespace tex

// All sizes are metres in the object's own space, so patterns stay put on moving objects. Flat
// patterns (checker, brick, tiles, wear) are laid on the axis plane the surface faces.

// Squares of two colours, `size` metres each.
inline Material checker(Vec3 a = Vec3(0.75f), Vec3 b = Vec3(0.06f), float size = 0.5f, float roughness = 0.5f) {
  Material m = Material::plastic(a, roughness);
  m.name = "checker";
  return tex::finish(m, 2.0f * size, [=](const ShadeCtx& c, Surface& s) {
    tex::Planar pl = tex::planar(c);
    float w = c.footprint / (2.0f * size);
    float fx = 2.0f * tex::pulse(pl.uv.x / (2.0f * size), 0.5f, w) - 1.0f;
    float fy = 2.0f * tex::pulse(pl.uv.y / (2.0f * size), 0.5f, w) - 1.0f;
    s.base_color = lerp(a, b, 0.5f - 0.5f * fx * fy);
  });
}

struct BrickSpec {
  float width = 0.215f, height = 0.065f, mortar = 0.010f;
  Vec3 color = srgb(0.52f, 0.20f, 0.14f), color2 = srgb(0.36f, 0.15f, 0.12f);  // bricks vary between these
  Vec3 mortar_color = srgb(0.60f, 0.58f, 0.54f);
  float roughness = 0.85f;
  uint32_t seed = 1;
};
// Running-bond brickwork with recessed mortar.
inline Material brick(const BrickSpec& b = BrickSpec()) {
  Material m = Material::diffuse(b.color, b.roughness);
  m.name = "brick";
  float pw = b.width + b.mortar, ph = b.height + b.mortar;
  return tex::finish(m, pw, [=](const ShadeCtx& c, Surface& s) {
    tex::Planar pl = tex::planar(c);
    float fp = c.footprint;
    tex::Grid g = tex::grid(pl.uv, pw, ph, b.mortar, fp, true);
    float r = noise::cell01(g.col, g.row, 0, b.seed);
    float grain = tex::fbm(c.po, 0.03f, 3, fp, b.seed + 5u).v;
    Vec3 bc = lerp(b.color, b.color2, 0.5f + (r - 0.5f) * tex::keep(ph, fp)) * (1.0f + 0.35f * grain);
    s.base_color = lerp(b.mortar_color * (1.0f + 0.25f * grain), bc, g.mask);
    s.roughness = lerp(0.95f, b.roughness, g.mask);
    float kn = tex::keep(4.0f * b.mortar, fp);
    if (kn > 0) s.normal = tex::bump(s.normal, (pl.du * g.su + pl.dv * g.sv) * (0.4f * b.mortar * kn));
  });
}

// Glazed square tiles with grout lines. Each tile sits at a slightly different angle.
inline Material tiles(Vec3 color = srgb(0.85f, 0.84f, 0.80f), float size = 0.3f, float grout = 0.004f,
                      Vec3 grout_color = srgb(0.33f, 0.32f, 0.31f), float roughness = 0.08f, uint32_t seed = 1) {
  Material m = Material::plastic(color, roughness);
  m.name = "tiles";
  return tex::finish(m, size, [=](const ShadeCtx& c, Surface& s) {
    tex::Planar pl = tex::planar(c);
    float fp = c.footprint, kt = tex::keep(size, fp);
    tex::Grid g = tex::grid(pl.uv, size, size, grout, fp, false);
    uint32_t h = noise::cell_hash(g.col, g.row, 0, seed);
    float r1 = u01(h) - 0.5f, r2 = u01(hash32(h)) - 0.5f, r3 = u01(hash32(h ^ 0x9e3779b9u)) - 0.5f;
    s.base_color = lerp(grout_color, color * (1.0f + 0.14f * r1 * kt), g.mask);
    s.roughness = lerp(0.9f, roughness * (1.0f + r2 * kt), g.mask);
    Vec3 tilt = (pl.du * r2 + pl.dv * r3) * (0.012f * kt * g.mask);
    s.normal = tex::bump(s.normal, tilt + (pl.du * g.su + pl.dv * g.sv) * (0.5f * grout * tex::keep(4.0f * grout, fp)));
  });
}

// Wood cut from a log lying along X: growth rings `ring` metres apart, fine grain along the log.
inline Material wood(Vec3 light = srgb(0.70f, 0.50f, 0.30f), Vec3 dark = srgb(0.38f, 0.23f, 0.12f), float ring = 0.009f,
                     float roughness = 0.45f, uint32_t seed = 1) {
  Material m = Material::plastic(light, roughness);
  m.name = "wood";
  return tex::finish(m, 0.4f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    Vec3 p = c.po, q(p.x * 0.08f, p.y, p.z);
    // Rings are circles around a heart a little off to one side, wobbled by noise.
    float rad = std::sqrt(sqr(p.y + 0.07f) + sqr(p.z - 0.21f)) + 0.012f * tex::fbm(q, 0.12f, 3, fp, seed).v;
    float t = rad / ring;
    t -= std::floor(t);
    float band = smoothstep(0.5f, 0.92f, t) * (1.0f - smoothstep(0.92f, 1.0f, t));  // late wood: dark, then a sharp end
    band = lerp(0.25f, band, tex::keep(ring, fp));                                  // 0.25 is the band's average
    float grain = tex::fbm(Vec3(p.x * 0.04f, p.y, p.z), 0.0025f, 2, fp, seed + 3u).v;
    float var = tex::fbm(q, 0.4f, 2, fp, seed + 9u).v;
    s.base_color = lerp(light, dark, saturate(0.85f * band + 0.25f * grain + 0.25f * var + 0.1f));
    s.roughness = saturate(roughness + 0.15f * band + 0.1f * grain);
  });
}

// Polished stone with dark veins about `scale` metres apart.
inline Material marble(Vec3 base = srgb(0.90f, 0.89f, 0.86f), Vec3 vein = srgb(0.22f, 0.23f, 0.26f), float scale = 0.5f,
                       float roughness = 0.12f, uint32_t seed = 1) {
  Material m = Material::plastic(base, roughness);
  m.name = "marble";
  return tex::finish(m, 1.5f * scale, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    float t = dot(c.po, Vec3(0.8f, 0.33f, 0.5f)) / scale + 3.0f * tex::fbm(c.po, 1.5f * scale, 5, fp, seed).v;
    float v = 1.0f - std::fabs(2.0f * (t - std::floor(t)) - 1.0f);  // 1 on the centre line of a vein
    float v2 = v * v, line = lerp(1.0f / 7.0f, v2 * v2 * v2, tex::keep(0.1f * scale, fp));  // 1/7 is the average of v^6
    float cloud = tex::fbm(c.po, 0.6f * scale, 3, fp, seed + 17u).v;
    s.base_color = lerp(base, vein, saturate(0.85f * line + 0.12f * cloud + 0.05f));
    s.roughness = roughness + 0.1f * line;
  });
}

// Cast concrete: blotchy, pitted, slightly uneven.
inline Material concrete(Vec3 color = srgb(0.52f, 0.51f, 0.49f), float scale = 1.0f, uint32_t seed = 1) {
  Material m = Material::diffuse(color, 0.85f);
  m.name = "concrete";
  return tex::finish(m, 0.8f * scale, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    noise::N3 mott = tex::fbm(c.po, 0.8f * scale, 6, fp, seed);
    noise::N3 fine = tex::fbm(c.po, 0.02f * scale, 3, fp, seed + 3u);
    float kp = tex::keep(0.012f * scale, fp), pore = 0;
    if (kp > 0) {
      noise::Cell w = noise::worley(c.po / (0.006f * scale), seed + 5u);
      if ((w.id & 3u) == 0) pore = kp * (1.0f - smoothstep(0.1f, 0.3f, w.f1));  // one cell in four holds an air hole
    }
    s.base_color = color * ((1.0f + 0.28f * mott.v + 0.08f * fine.v) * (1.0f - 0.45f * pore));
    s.roughness = saturate(0.85f + 0.12f * mott.v + 0.1f * pore);
    s.normal = tex::bump(s.normal, fine.d * (0.0012f * scale) + mott.d * (0.002f * scale));
  });
}

// Metal brushed along one axis (0 = X, 1 = Y, 2 = Z). The kit has no anisotropic lobe, so the
// stretched highlight is faked: fine grooves vary roughness and tilt the normal across the brushing.
inline Material brushed_metal(Vec3 color = Vec3(0.78f, 0.78f, 0.80f), float roughness = 0.28f, int axis = 0, uint32_t seed = 1) {
  Material m = Material::metal(color, roughness);
  m.name = "brushed-metal";
  return tex::finish(m, 0.04f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    Vec3 q = c.po;
    q[axis] *= 0.01f;  // each groove is a hundred times longer than it is wide
    noise::N3 n = tex::fbm(q, 0.02f, 6, fp, seed, 0.8f);
    Vec3 g = n.d;
    g[axis] = 0;
    float lost = 1.0f - tex::keep(0.00125f, fp);  // grooves too fine to see still spread the highlight
    s.base_color = color * (1.0f + 0.12f * n.v);
    s.roughness = saturate(roughness * (1.0f + 0.6f * n.v) + 0.12f * lost);
    s.normal = tex::bump(s.normal, g * 0.00025f);
  });
}

// Bare metal with rust spreading over it. amount 0 is clean, 1 is rusted through.
inline Material rust(Vec3 metal = Vec3(0.56f, 0.57f, 0.58f), float amount = 0.5f, float scale = 0.3f, uint32_t seed = 1) {
  Material m = Material::metal(metal, 0.35f);
  m.name = "rust";
  Vec3 dark = srgb(0.23f, 0.08f, 0.04f), bright = srgb(0.60f, 0.27f, 0.09f);
  return tex::finish(m, scale, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    noise::N3 n = tex::fbm(c.po, scale, 6, fp, seed, 0.6f);
    float edge = (0.5f - amount) * 0.8f, soft = 0.05f + 1.5f * fp / scale;  // the edge widens with the pixel
    float mask = smoothstep(edge - soft, edge + soft, n.v);
    float hue = tex::fbm(c.po, 0.35f * scale, 4, fp, seed + 11u).v;
    s.base_color = lerp(metal, lerp(dark, bright, saturate(0.5f + 1.2f * hue)), mask);
    s.metallic = 1.0f - mask;
    s.roughness = lerp(0.35f, 0.92f, mask);
    s.normal = tex::bump(s.normal, n.d * (0.004f * scale * mask));
  });
}

// Wear on top of any material, as roughness only: fine scratches in three directions and greasy
// fingerprints with their ridges. Both vanish with distance, leaving the material as it was.
inline Material worn(Material m, float scratches = 0.5f, float prints = 0.5f, uint32_t seed = 1) {
  std::function<void(const ShadeCtx&, Surface&)> inner = m.shader;
  const float ca[3] = {0.8776f, -0.7374f, -0.1455f}, sa[3] = {0.4794f, 0.6755f, -0.9894f};
  Vec3 dir_c(ca[0], ca[1], ca[2]), dir_s(sa[0], sa[1], sa[2]);
  m.shader = [=](const ShadeCtx& c, Surface& s) {
    if (inner) inner(c, s);
    float fp = c.footprint, add = 0;
    tex::Planar pl = tex::planar(c);
    float ks = tex::keep(0.004f, fp);
    if (scratches > 0 && ks > 0)
      for (int i = 0; i < 3; ++i) {
        Vec2 q(pl.uv.x * dir_c[i] + pl.uv.y * dir_s[i], pl.uv.y * dir_c[i] - pl.uv.x * dir_s[i]);
        // Noise stretched sixty times along the scratch; only its highest crests become scratches.
        add += scratches * 0.45f * ks * smoothstep(0.42f, 0.65f, noise::perlin(Vec2(q.x / 0.002f, q.y / 0.12f), seed + (uint32_t)i));
      }
    if (prints > 0) {
      float smear = smoothstep(0.1f, 0.35f, tex::fbm(Vec3(pl.uv.x, pl.uv.y, 0.37f), 0.09f, 2, fp, seed + 40u).v);
      float kr = tex::keep(0.0012f, fp), ridge = 0.75f;
      if (kr > 0 && smear > 0) {
        noise::Cell w = noise::worley(pl.uv / 0.03f, seed + 41u);
        ridge = lerp(0.75f, 0.5f + 0.5f * std::sin(w.f1 * 60.0f * TAU), kr);  // whorls half a millimetre apart
      }
      add += prints * 0.35f * smear * ridge;
    }
    s.roughness = saturate(s.roughness + add * (1.0f - s.roughness));
  };
  return m;
}

// Dry sand with wind ripples `ripple` metres apart running across the wind direction (radians from +X).
inline Material sand(Vec3 color = srgb(0.76f, 0.63f, 0.42f), float ripple = 0.14f, float ripple_height = 0.012f,
                     float wind = 0.4f, uint32_t seed = 1) {
  Material m = Material::diffuse(color, 0.9f);
  m.name = "sand";
  float cw = std::cos(wind), sw = std::sin(wind);
  return tex::finish(m, 4.0f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint, kr = tex::keep(ripple, fp), crest = 0;
    Vec3 p = c.po, g(0);
    if (kr > 0) {
      float ph = TAU * ((p.x * cw + p.z * sw) / ripple + 1.6f * tex::fbm(Vec3(p.x, 0, p.z), 6.0f * ripple, 3, fp, seed + 2u).v);
      crest = kr * std::sin(ph);
      g = Vec3(cw, 0, sw) * (kr * ripple_height * 0.5f * TAU / ripple * std::cos(ph));
    }
    float dune = tex::fbm(p, 4.0f, 3, fp, seed).v, grain = tex::fbm(p, 0.003f, 2, fp, seed + 4u).v;
    s.base_color = color * (1.0f + 0.10f * dune + 0.06f * crest + 0.18f * grain);
    s.roughness = 0.9f;
    s.normal = tex::bump(s.normal, g);
  });
}

// Fresh snow: soft drifts, a faint blue in the hollows, a few glinting grains up close.
inline Material snow(Vec3 color = Vec3(0.90f, 0.92f, 0.95f), uint32_t seed = 1) {
  Material m = Material::diffuse(color, 0.6f);
  m.name = "snow";
  m.sheen = 0.3f;
  return tex::finish(m, 1.5f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint;
    noise::N3 drift = tex::fbm(c.po, 1.5f, 4, fp, seed), crust = tex::fbm(c.po, 0.06f, 3, fp, seed + 2u);
    s.base_color = color * lerp(Vec3(0.86f, 0.91f, 1.0f), Vec3(1.0f), saturate(0.6f + 0.8f * drift.v));
    s.roughness = saturate(0.6f + 0.15f * crust.v);
    float kg = tex::keep(0.006f, fp);
    if (kg > 0) {
      noise::Cell w = noise::worley(c.po / 0.003f, seed + 7u);
      if ((w.id & 15u) == 0 && w.f1 < 0.35f) { s.roughness = lerp(s.roughness, 0.12f, kg); s.specular = lerp(s.specular, 1.0f, kg); }
    }
    s.normal = tex::bump(s.normal, drift.d * 0.05f + crust.d * 0.0015f);
  });
}

// Road surface: stones `stone` metres across in dark binder, with worn, shinier patches.
inline Material asphalt(Vec3 color = srgb(0.17f, 0.17f, 0.18f), float stone = 0.008f, uint32_t seed = 1) {
  Material m = Material::diffuse(color, 0.85f);
  m.name = "asphalt";
  return tex::finish(m, 2.0f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint, patch = tex::fbm(c.po, 2.0f, 4, fp, seed).v, ks = tex::keep(2.0f * stone, fp);
    float lum = 1.0f + 0.3f * patch;
    Vec3 g(0);
    if (ks > 0) {
      Vec3 q = c.po / stone;
      noise::Cell w = noise::worley(q, seed + 3u);
      float on = 1.0f - smoothstep(0.25f, 0.45f, w.f1);  // 1 on a stone, 0 in the binder between stones
      lum *= 1.0f + ks * (on * (0.9f * u01(w.id) - 0.15f) - 0.2f * (1.0f - on));
      g = (q - w.point) * (-0.8f * ks * on);             // stones are domed
    }
    s.base_color = color * lum;
    s.roughness = saturate(0.85f - 0.25f * saturate(2.0f * patch - 0.4f));
    s.normal = tex::bump(s.normal, g);
  });
}

// Metallic car paint under clear lacquer: tiny flakes that sparkle up close and merge into a
// soft sheen from further away, with a faint orange-peel ripple in the surface.
inline Material car_paint(Vec3 color = srgb(0.55f, 0.02f, 0.03f), float flake = 0.5f, uint32_t seed = 1) {
  Material m;
  m.name = "car-paint";
  m.base_color = color; m.metallic = 0.7f; m.roughness = 0.38f; m.clearcoat = 1.0f; m.clearcoat_roughness = 0.03f;
  const float size = 0.0004f;
  return tex::finish(m, 0.02f, [=](const ShadeCtx& c, Surface& s) {
    float fp = c.footprint, kf = tex::keep(2.0f * size, fp), lum = 1;
    Vec3 g(0);
    if (kf > 0 && flake > 0) {
      noise::Cell w = noise::worley(c.po / size, seed);
      // Each flake is a small mirror lying at its own angle.
      g = Vec3(u01(w.id) - 0.5f, u01(hash32(w.id)) - 0.5f, u01(hash32(w.id ^ 0x632be5abu)) - 0.5f) * (0.7f * flake * kf);
      lum = 1.0f + 0.5f * flake * kf * (u01(hash32(w.id + 77u)) - 0.5f);
    }
    s.base_color = color * lum;
    s.roughness = 0.38f + 0.1f * flake * (1.0f - kf);
    s.normal = tex::bump(s.normal, g + tex::fbm(c.po, 0.006f, 2, fp, seed + 9u).d * 0.00008f);
  });
}


// ---------------------------------------------------------------------------------------------
// Cut shapes: a box with worn edges, a convex solid cut by a plane, and shards
// ---------------------------------------------------------------------------------------------
// A box whose twelve edges are cut off at 45 degrees, `bevel` metres in from each edge, and whose
// eight corners are cut to match. The six faces keep their own normals and the cuts blend between
// them, so an edge shades as if worn round. 24 vertices, 44 triangles. Texture coordinates run
// 0..1 across each face, as on shape::box.
inline Mesh bevel_box(Vec3 half, float bevel) {
  Mesh m;
  bevel = clampf(bevel, 0.0f, 0.49f * min_comp(half));
  auto vert = [](int corner, int axis) { return (uint32_t)(corner * 3 + axis); };
  for (int corner = 0; corner < 8; ++corner) {
    Vec3 s((corner & 1) ? 1.0f : -1.0f, (corner & 2) ? 1.0f : -1.0f, (corner & 4) ? 1.0f : -1.0f);
    for (int a = 0; a < 3; ++a) {
      Vec3 p = s * (half - Vec3(bevel)), n(0);
      p[a] = s[a] * half[a];
      n[a] = s[a];
      int b = (a + 1) % 3, c = (a + 2) % 3;
      m.p.push_back(p);
      m.n.push_back(n);
      m.uv.push_back(Vec2(0.5f + 0.5f * p[b] / half[b], 0.5f - 0.5f * p[c] / half[c]));
    }
  }
  // Every polygon is wound so that it faces away from the middle of the box.
  auto tri = [&](uint32_t i0, uint32_t i1, uint32_t i2, Vec3 out) {
    if (dot(cross(m.p[i1] - m.p[i0], m.p[i2] - m.p[i0]), out) < 0) std::swap(i1, i2);
    m.idx.insert(m.idx.end(), {i0, i1, i2});
  };
  auto quad = [&](uint32_t i0, uint32_t i1, uint32_t i2, uint32_t i3, Vec3 out) { tri(i0, i1, i2, out); tri(i0, i2, i3, out); };
  for (int a = 0; a < 3; ++a) {
    int b = (a + 1) % 3, c = (a + 2) % 3;
    for (int sa = 0; sa < 2; ++sa) {  // the two faces across axis a
      int base = sa << a;
      Vec3 out(0);
      out[a] = sa ? 1.0f : -1.0f;
      quad(vert(base, a), vert(base | (1 << b), a), vert(base | (1 << b) | (1 << c), a), vert(base | (1 << c), a), out);
    }
    for (int sb = 0; sb < 2; ++sb)    // the four edges that run along axis a
      for (int sc = 0; sc < 2; ++sc) {
        int c0 = (sb << b) | (sc << c), c1 = c0 | (1 << a);
        Vec3 out(0);
        out[b] = sb ? 1.0f : -1.0f; out[c] = sc ? 1.0f : -1.0f;
        if (bevel > 0) quad(vert(c0, b), vert(c1, b), vert(c1, c), vert(c0, c), out);
      }
  }
  if (bevel > 0)
    for (int corner = 0; corner < 8; ++corner)
      tri(vert(corner, 0), vert(corner, 1), vert(corner, 2),
          Vec3((corner & 1) ? 1.0f : -1.0f, (corner & 2) ? 1.0f : -1.0f, (corner & 4) ? 1.0f : -1.0f));
  return m;
}

// The volume a closed mesh encloses, cubic metres. Negative if it is inside out.
inline float mesh_volume(const Mesh& m) {
  double v = 0;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 a = m.p[m.idx[i]], b = m.p[m.idx[i + 1]], c = m.p[m.idx[i + 2]];
    v += (double)dot(a, cross(b, c));
  }
  return (float)(v / 6.0);
}

// Cuts a closed convex mesh with a plane and keeps the side where dot(n, p) <= d, closed with a flat
// cap. Normals and texture coordinates are carried to the new edge. The cap's own vertices take
// the plane's normal and `cap_uv`, so a shader can tell a cut face from the skin (give the skin
// coordinates in 0..1 and the cap something outside, say (2, 0)). Returns an empty mesh when
// nothing is on that side and the mesh itself when everything is. A mesh that is not convex gets
// a cap over the whole of its cut, hollows included: cut its convex parts one by one instead.
inline Mesh cut_convex(const Mesh& m, Vec3 n, float d, Vec2 cap_uv = Vec2(2, 0)) {
  Mesh out;
  n = normalize(n);
  const size_t nv = m.p.size();
  if (nv == 0 || length2(n) == 0) return m;
  const bool has_n = m.n.size() == nv, has_uv = m.uv.size() == nv;
  Aabb box = m.bounds();
  const float eps = 1e-6f * std::max(1e-3f, length(box.size()));
  std::vector<float> s(nv);
  size_t in = 0;
  for (size_t i = 0; i < nv; ++i) {
    s[i] = dot(n, m.p[i]) - d;
    if (std::fabs(s[i]) < eps) s[i] = 0;
    if (s[i] <= 0) ++in;
  }
  if (in == nv) return m;
  if (in == 0) return out;
  std::vector<int> kept(nv, -1);
  auto push = [&](Vec3 p, Vec3 nn, Vec2 uv) {
    out.p.push_back(p);
    if (has_n) out.n.push_back(nn);
    if (has_uv) out.uv.push_back(uv);
    return (uint32_t)out.p.size() - 1;
  };
  auto keep = [&](uint32_t i) {
    if (kept[i] < 0) kept[i] = (int)push(m.p[i], has_n ? m.n[i] : Vec3(0), has_uv ? m.uv[i] : Vec2(0, 0));
    return (uint32_t)kept[i];
  };
  std::vector<Vec3> rim;  // every point where an edge meets the plane
  // The point where edge a-b meets the plane. Worked out from the lower end of the edge whichever
  // way round the triangle names it, so two faces that share the edge get the same point exactly.
  auto cross_at = [&](uint32_t a, uint32_t b) {
    Vec3 pa = m.p[a], pb = m.p[b];
    bool swap = pb.x < pa.x || (pb.x == pa.x && (pb.y < pa.y || (pb.y == pa.y && pb.z < pa.z)));
    if (swap) std::swap(a, b);
    float t = s[a] / (s[a] - s[b]);
    Vec3 p = m.p[a] + (m.p[b] - m.p[a]) * t;
    Vec3 nn = has_n ? normalize(lerp(m.n[a], m.n[b], t)) : Vec3(0);
    Vec2 uv = has_uv ? lerp(m.uv[a], m.uv[b], t) : Vec2(0, 0);
    rim.push_back(p);
    return push(p, nn, uv);
  };
  for (size_t f = 0; f + 2 < m.idx.size(); f += 3) {
    uint32_t poly[4];
    int np = 0;
    for (int k = 0; k < 3; ++k) {
      uint32_t a = m.idx[f + (size_t)k], b = m.idx[f + (size_t)((k + 1) % 3)];
      if (s[a] <= 0) poly[np++] = keep(a);
      if ((s[a] <= 0) != (s[b] <= 0)) poly[np++] = cross_at(a, b);
    }
    for (int k = 1; k + 1 < np; ++k) {
      Vec3 a = out.p[poly[0]], b = out.p[poly[k]], c = out.p[poly[k + 1]];
      if (length2(cross(b - a, c - a)) > 0) out.idx.insert(out.idx.end(), {poly[0], poly[k], poly[k + 1]});
    }
  }
  // The cap: the rim points in order round their middle, joined to it.
  std::vector<Vec3> ring;
  for (Vec3 p : rim) {
    bool seen = false;
    for (Vec3 q : ring) if (length2(p - q) < sqr(4.0f * eps)) { seen = true; break; }
    if (!seen) ring.push_back(p);
  }
  if (ring.size() >= 3) {
    Vec3 mid(0);
    for (Vec3 p : ring) mid += p;
    mid = mid / (float)ring.size();
    Onb frame(n);
    std::vector<std::pair<float, int>> order;
    for (size_t i = 0; i < ring.size(); ++i) {
      Vec3 r = ring[i] - mid;
      order.push_back({std::atan2(dot(r, frame.b), dot(r, frame.t)), (int)i});
    }
    std::sort(order.begin(), order.end());
    uint32_t centre = push(mid, n, cap_uv), first = (uint32_t)out.p.size();
    for (const auto& o : order) push(ring[(size_t)o.second], n, cap_uv);
    uint32_t count = (uint32_t)order.size();
    for (uint32_t i = 0; i < count; ++i) {
      uint32_t a = first + i, b = first + (i + 1) % count;
      if (dot(cross(out.p[a] - mid, out.p[b] - mid), n) < 0) std::swap(a, b);
      out.idx.insert(out.idx.end(), {centre, a, b});
    }
  }
  out.version = m.version + 1;
  return out;
}

// A sharp-edged fragment: a box of the given half sizes with corners and sides struck off by
// `cuts` random planes, each taking away up to `depth` of the way to the middle. Convex, closed,
// flat faces. Chips of brick, stone or concrete, and with a thin box, flakes.
inline Mesh shard(uint32_t seed, Vec3 half, int cuts = 5, float depth = 0.5f) {
  Mesh m = shape::box(half);
  Rng rng = rng_for(seed, 0x73686172u);
  for (int i = 0; i < cuts; ++i) {
    Vec3 n = sample_sphere(rng.v2());
    float reach = std::fabs(n.x) * half.x + std::fabs(n.y) * half.y + std::fabs(n.z) * half.z;
    Mesh c = cut_convex(m, n, reach * (1.0f - depth * rng.range(0.15f, 1.0f)), Vec2(0, 0));
    if (c.tris() >= 4) m = std::move(c);
  }
  return m;
}

}  // namespace proc
}  // namespace lk
