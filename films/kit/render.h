// Leonardo film kit · render.h
// The renderer: every final frame goes through lk::render_frame.
//
//   * Triangle meshes with instancing. One tree per mesh (binned surface-area heuristic), cached
//     by mesh pointer and Mesh::version; one tree over the objects, rebuilt every frame.
//   * Path tracing with light sampling and BSDF sampling joined by multiple importance sampling.
//   * Fog, smoke volumes and implicit surfaces; every light and sky kind of scene.h.
//   * Rare bright samples of twice-bounced light are shared among neighbouring pixels, so frames
//     at 16 to 48 samples have no bright specks and lose no light (Settings::firefly).
//   * Guide mode draws key colours exactly as sketch.h defines them.
//   Reference: docs/render.md. Tests: tests/render_test.cpp.
//
//   lk::RenderJob job;  job.scene = &scene;  job.cam = job.cam_end = cam;
//   job.width = 480;  job.height = 270;  job.mode = lk::Mode::Final;
//   lk::Frame f;  lk::render_frame(job, f);  lk::write_png("look.png", f.color);
#pragma once

#include <mutex>
#include <unordered_map>

#include "scene.h"
#include "sketch.h"
#include "temporal.h"

namespace lk {
namespace rt {

enum class GuideStyle { Shaded, Flat };

struct Settings {
  GuideStyle guide_style = GuideStyle::Shaded;
  // Flat guides use one ray through each pixel centre, so every pixel is exactly a key colour.
  // Set this to blend edges with the same 2 x 2 grid the Shaded style uses.
  bool flat_aa = false;
  // false: shadow rays pass through solid glass, dimmed by its Fresnel loss and tint, and the
  // matching refracted light paths are dropped. Clean at few samples, but light is not focused.
  // true: glass blocks shadow rays and caustics are found by the paths themselves (noisy).
  bool caustics = false;
  float filter_width = 1.5f;      // width of the Blackman-Harris pixel filter, in pixels
  float filter_glossy = 0.25f;    // least roughness of surfaces met after a diffuse bounce; 0 disables
  // Light that has bounced off a rough surface and then bounced again (a lamp mirrored in a metal
  // ball onto a wall, say) arrives as rare, very bright samples. One such sample may raise its
  // pixel by at most this fraction of the pixel's own level; what is left over is shared among
  // the nearby pixels of the same object, so no light is lost and no pixel is left as a bright
  // speck. The share shrinks as the sample count grows and is nothing in the limit. 0 turns it off.
  float firefly = 0.1f;
  size_t cache_triangles = 30000000;  // mesh trees kept between frames, counted in triangles
};
inline Settings& settings() { static Settings s; return s; }

// ---------------------------------------------------------------------------------------------
// Samples
// ---------------------------------------------------------------------------------------------
inline uint32_t reverse_bits(uint32_t x) {
  x = ((x >> 1) & 0x55555555u) | ((x & 0x55555555u) << 1);
  x = ((x >> 2) & 0x33333333u) | ((x & 0x33333333u) << 2);
  x = ((x >> 4) & 0x0f0f0f0fu) | ((x & 0x0f0f0f0fu) << 4);
  x = ((x >> 8) & 0x00ff00ffu) | ((x & 0x00ff00ffu) << 8);
  return (x >> 16) | (x << 16);
}
// Owen scrambling by hashing (Burley 2020, with the Laine-Karras permutation).
inline uint32_t owen(uint32_t x, uint32_t seed) {
  x = reverse_bits(x);
  x += seed;
  x ^= x * 0x6c50b47cu; x ^= x * 0xb82f1e52u; x ^= x * 0xc7afe638u; x ^= x * 0x8d22f6e6u;
  return reverse_bits(x);
}
inline uint32_t sobol_dim1(uint32_t i) {
  uint32_t r = 0;
  for (uint32_t v = 0x80000000u; i; i >>= 1, v ^= v >> 1)
    if (i & 1) r ^= v;
  return r;
}
struct SobolTable {
  uint32_t t[2][256];  // the second Sobol dimension for the low and the high byte of a 16-bit index
  SobolTable() {
    for (uint32_t b = 0; b < 2; ++b)
      for (uint32_t i = 0; i < 256; ++i) t[b][i] = sobol_dim1(i << (8 * b));
  }
};
inline const SobolTable& sobol_table() { static const SobolTable s; return s; }
// Point `index` of a shuffled, shifted Sobol (0,2) sequence. Each `seed` is its own pattern, and
// every power-of-two prefix of a pattern is stratified in both dimensions. The index is shuffled
// with an Owen scramble, which keeps prefixes together, and cut to 16 bits; the point then gets a
// random digital shift.
inline Vec2 ld2(uint32_t index, uint32_t seed) {
  uint32_t i = owen(index, seed) & 0xffffu;
  const SobolTable& T = sobol_table();
  uint32_t h = hash32(seed ^ 0x51a3c7e9u);
  return {u01(reverse_bits(i) ^ h), u01((T.t[0][i & 255u] ^ T.t[1][i >> 8]) ^ (h * 0x9e3779b1u))};
}

// Hands out the numbers for one path: stratified patterns for the first dimensions, then PCG.
struct Sampler {
  uint32_t seed = 0, index = 0, dim = 0;
  Rng rng;
  Vec2 next2() {
    if (dim < 14) return ld2(index, hash_combine(seed, dim++));
    return rng.v2();
  }
  float next1() { return rng.f(); }
};

// ---------------------------------------------------------------------------------------------
// GGX and the tables that keep it from losing energy
// ---------------------------------------------------------------------------------------------
inline float ggx_lambda(float mu, float a2) {
  float m2 = mu * mu;
  return 0.5f * (std::sqrt(1.0f + a2 * (1.0f - m2) / std::max(m2, 1e-12f)) - 1.0f);
}
inline float ggx_d(float nh, float a2) {
  float d = nh * nh * (a2 - 1.0f) + 1.0f;
  return a2 / (PI * d * d);
}
// A microfacet normal visible from wo (local frame, +Z is the surface normal). Dupuy and Benyoub 2023.
inline Vec3 ggx_sample(Vec3 wo, float a, Vec2 u) {
  Vec3 vh = normalize(Vec3(a * wo.x, a * wo.y, wo.z));
  float phi = TAU * u.x;
  float z = (1.0f - u.y) * (1.0f + vh.z) - vh.z;
  float s = safe_sqrt(1.0f - z * z);
  Vec3 nh = Vec3(s * std::cos(phi), s * std::sin(phi), z) + vh;
  return normalize(Vec3(a * nh.x, a * nh.y, std::max(1e-6f, nh.z)));
}
inline float schlick_weight(float c) {
  float m = saturate(1.0f - c);
  float m2 = m * m;
  return m2 * m2 * m;
}
// Unpolarised reflectance of a smooth dielectric. eta is the index on the far side over the near side.
inline float fresnel_dielectric(float cosi, float eta) {
  cosi = saturate(cosi);
  float s2 = (1.0f - cosi * cosi) / (eta * eta);
  if (s2 >= 1.0f) return 1.0f;
  float cost = std::sqrt(1.0f - s2);
  float rs = (cosi - eta * cost) / (cosi + eta * cost), rp = (eta * cosi - cost) / (eta * cosi + cost);
  return 0.5f * (rs * rs + rp * rp);
}

struct Tables {
  enum { N = 32 };
  float E[N][N];   // [roughness][cosine]: what a white GGX mirror reflects after one scattering
  float B[N][N];   // the part of E weighted by Schlick's (1 - cos)^5
  float sheen[N];  // [cosine]: reflectance of the sheen lobe at full strength
  float bh[65];    // inverse distribution of the Blackman-Harris window over [0, 1]
  Tables() {
    for (int j = 0; j < N; ++j) {
      float r = (float)j / (N - 1), a = std::max(r * r, 1e-3f), a2 = a * a;
      for (int i = 0; i < N; ++i) {
        float mu = std::max((float)i / (N - 1), 2e-3f);
        Vec3 wo(safe_sqrt(1 - mu * mu), 0, mu);
        float lo = ggx_lambda(mu, a2);
        double e = 0, b = 0;
        for (int s = 0; s < 256; ++s) {
          Vec2 u(((float)(s & 15) + 0.5f) / 16.0f, ((float)(s >> 4) + 0.5f) / 16.0f);
          Vec3 m = ggx_sample(wo, a, u);
          float vh = dot(wo, m);
          Vec3 wi = m * (2.0f * vh) - wo;
          if (wi.z <= 0) continue;
          float w = (1.0f + lo) / (1.0f + lo + ggx_lambda(wi.z, a2));
          e += w;
          b += w * schlick_weight(vh);
        }
        E[j][i] = (float)(e / 256.0);
        B[j][i] = (float)(b / 256.0);
      }
    }
    for (int i = 0; i < N; ++i) {
      float mu = std::max((float)i / (N - 1), 2e-3f);
      Vec3 wo(safe_sqrt(1 - mu * mu), 0, mu);
      double e = 0;
      for (int s = 0; s < 256; ++s) {
        Vec3 wi = sample_cosine_hemisphere(Vec2(((float)(s & 15) + 0.5f) / 16.0f, ((float)(s >> 4) + 0.5f) / 16.0f));
        e += PI * schlick_weight(dot(wi, normalize(wi + wo)));
      }
      sheen[i] = (float)(e / 256.0);
    }
    const int M = 2048;
    std::vector<double> cdf((size_t)M + 1, 0.0);
    for (int i = 0; i < M; ++i) {
      double x = TAU * ((double)i + 0.5) / M;
      cdf[(size_t)i + 1] = cdf[(size_t)i] + 0.35875 - 0.48829 * std::cos(x) + 0.14128 * std::cos(2 * x) - 0.01168 * std::cos(3 * x);
    }
    int k = 0;
    for (int i = 0; i <= 64; ++i) {
      double target = cdf[(size_t)M] * i / 64.0;
      while (k < M - 1 && cdf[(size_t)k + 1] < target) ++k;
      double span = cdf[(size_t)k + 1] - cdf[(size_t)k];
      bh[i] = (float)(((double)k + (span > 0 ? (target - cdf[(size_t)k]) / span : 0.0)) / M);
    }
  }
  void lookup(float mu, float rough, float& e, float& b) const {
    float x = saturate(mu) * (N - 1), y = saturate(rough) * (N - 1);
    int x0 = std::min((int)x, N - 2), y0 = std::min((int)y, N - 2);
    float tx = x - (float)x0, ty = y - (float)y0;
    e = lerp(lerp(E[y0][x0], E[y0][x0 + 1], tx), lerp(E[y0 + 1][x0], E[y0 + 1][x0 + 1], tx), ty);
    b = lerp(lerp(B[y0][x0], B[y0][x0 + 1], tx), lerp(B[y0 + 1][x0], B[y0 + 1][x0 + 1], tx), ty);
  }
  float sheen_at(float mu) const {
    float x = saturate(mu) * (N - 1);
    int x0 = std::min((int)x, N - 2);
    return lerp(sheen[x0], sheen[x0 + 1], x - (float)x0);
  }
  // A pixel offset in [-0.5, 0.5] drawn from the Blackman-Harris window.
  float filter(float u) const {
    float x = saturate(u) * 64.0f;
    int i = std::min((int)x, 63);
    return lerp(bh[i], bh[i + 1], x - (float)i) - 0.5f;
  }
};
inline const Tables& tables() { static const Tables t; return t; }

// ---------------------------------------------------------------------------------------------
// Trees
// ---------------------------------------------------------------------------------------------
// 32 bytes. A leaf has n > 0 and owns n items starting at a. An inner node has n == 0 and its two
// children sit side by side at a and a + 1, so one cache line holds both.
struct Node {
  float lo[3]; uint32_t a;
  float hi[3]; uint32_t n;
};
struct Ref { Vec3 lo, hi; uint32_t id; };

struct Builder {
  std::vector<Ref>& refs;
  int max_leaf;
  struct Task { uint32_t node, first, count; int depth; };

  // Chooses where to cut refs [first, first + count). Returns the first index of the right half,
  // or 0 to make a leaf.
  uint32_t split(uint32_t first, uint32_t count, int depth, Aabb& box) {
    Aabb cb;
    for (uint32_t i = first; i < first + count; ++i) {
      const Ref& r = refs[i];
      box.lo = vmin(box.lo, r.lo); box.hi = vmax(box.hi, r.hi);
      cb.grow((r.lo + r.hi) * 0.5f);
    }
    if (count <= 1) return 0;
    const int K = 16;
    Vec3 ext = cb.size(), k(0);
    int best_axis = -1, best_bin = 0;
    float best = INF;
    if (depth < 64) {
      Aabb bb[3][K];
      uint32_t cnt[3][K];
      std::memset(cnt, 0, sizeof(cnt));
      for (int a = 0; a < 3; ++a) k[a] = ext[a] > 0 ? (float)K * 0.9999f / ext[a] : 0.0f;
      for (uint32_t i = first; i < first + count; ++i) {
        const Ref& r = refs[i];
        for (int a = 0; a < 3; ++a) {
          int b = (int)(((r.lo[a] + r.hi[a]) * 0.5f - cb.lo[a]) * k[a]);
          b = b < 0 ? 0 : (b > K - 1 ? K - 1 : b);
          bb[a][b].lo = vmin(bb[a][b].lo, r.lo); bb[a][b].hi = vmax(bb[a][b].hi, r.hi);
          cnt[a][b]++;
        }
      }
      for (int a = 0; a < 3; ++a) {
        if (!(ext[a] > 0)) continue;
        float right[K];
        Aabb acc;
        uint32_t n = 0;
        for (int i = K - 1; i > 0; --i) {
          acc.grow(bb[a][i]); n += cnt[a][i];
          right[i] = acc.area() * (float)n;
        }
        Aabb accl;
        uint32_t nl = 0;
        for (int i = 0; i < K - 1; ++i) {
          accl.grow(bb[a][i]); nl += cnt[a][i];
          if (nl == 0 || nl == count) continue;
          float cost = accl.area() * (float)nl + right[i + 1];
          if (cost < best) { best = cost; best_axis = a; best_bin = i; }
        }
      }
    }
    float area = box.area();
    if (best_axis >= 0 && ((int)count > max_leaf || best + area < (float)count * area)) {
      int a = best_axis;
      float lo = cb.lo[a], ka = k[a];
      auto mid = std::partition(refs.begin() + first, refs.begin() + first + count, [&](const Ref& r) {
        int b = (int)(((r.lo[a] + r.hi[a]) * 0.5f - lo) * ka);
        b = b < 0 ? 0 : (b > K - 1 ? K - 1 : b);
        return b <= best_bin;
      });
      uint32_t m = (uint32_t)(mid - refs.begin());
      if (m > first && m < first + count) return m;
    }
    if ((int)count <= max_leaf) return 0;
    // No useful plane: cut the list in half along the widest side.
    Vec3 e = box.size();
    int a = e.x > e.y ? (e.x > e.z ? 0 : 2) : (e.y > e.z ? 1 : 2);
    uint32_t m = first + count / 2;
    std::nth_element(refs.begin() + first, refs.begin() + m, refs.begin() + first + count,
                     [a](const Ref& x, const Ref& y) { return x.lo[a] + x.hi[a] < y.lo[a] + y.hi[a]; });
    return m;
  }

  void build(std::vector<Node>& out, uint32_t self, uint32_t first, uint32_t count, int depth, std::vector<Task>* defer,
             uint32_t defer_below) {
    if (defer && count <= defer_below) { defer->push_back({self, first, count, depth}); return; }
    Aabb box;
    uint32_t mid = split(first, count, depth, box);
    for (int a = 0; a < 3; ++a) { out[self].lo[a] = box.lo[a]; out[self].hi[a] = box.hi[a]; }
    if (!mid) { out[self].a = first; out[self].n = count; return; }
    uint32_t c = (uint32_t)out.size();
    out.emplace_back(); out.emplace_back();
    out[self].a = c; out[self].n = 0;
    build(out, c, first, mid - first, depth + 1, defer, defer_below);
    build(out, c + 1, mid, first + count - mid, depth + 1, defer, defer_below);
  }
};

// Builds a tree and leaves `refs` in leaf order. Large inputs build their subtrees in parallel;
// the result is the same on any number of threads.
inline std::vector<Node> build_tree(std::vector<Ref>& refs, int max_leaf) {
  std::vector<Node> nodes;
  uint32_t n = (uint32_t)refs.size();
  if (n == 0) return nodes;
  nodes.reserve(n + 16);
  nodes.emplace_back();
  Builder b{refs, max_leaf};
  std::vector<Builder::Task> tasks;
  b.build(nodes, 0, 0, n, 0, n >= 20000 ? &tasks : nullptr, n / 48 + 1);
  if (tasks.empty()) return nodes;
  std::vector<std::vector<Node>> sub(tasks.size());
  parallel_for(0, (int)tasks.size(), [&](int t, int) {
    const Builder::Task& task = tasks[(size_t)t];
    sub[(size_t)t].reserve(task.count + 16);
    sub[(size_t)t].emplace_back();
    Builder local{refs, max_leaf};
    local.build(sub[(size_t)t], 0, task.first, task.count, task.depth, nullptr, 0);
  });
  for (size_t t = 0; t < tasks.size(); ++t) {
    uint32_t shift = (uint32_t)nodes.size() - 1;
    const std::vector<Node>& s = sub[t];
    for (size_t j = 1; j < s.size(); ++j) {
      Node nd = s[j];
      if (!nd.n) nd.a += shift;
      nodes.push_back(nd);
    }
    Node root = s[0];
    if (!root.n) root.a += shift;
    nodes[tasks[t].node] = root;
  }
  return nodes;
}

// Entry distance of a ray into a node's box, or INF when it misses or the box lies beyond tmax.
inline float box_entry(const Node& n, const Vec3& o, const Vec3& inv, float tmin, float tmax) {
  float a = (n.lo[0] - o.x) * inv.x, b = (n.hi[0] - o.x) * inv.x;
  float t0 = std::min(a, b), t1 = std::max(a, b);
  a = (n.lo[1] - o.y) * inv.y; b = (n.hi[1] - o.y) * inv.y;
  t0 = std::max(t0, std::min(a, b)); t1 = std::min(t1, std::max(a, b));
  a = (n.lo[2] - o.z) * inv.z; b = (n.hi[2] - o.z) * inv.z;
  t0 = std::max(t0, std::min(a, b)); t1 = std::min(t1, std::max(a, b));
  t0 = std::max(t0, tmin);
  t1 = std::min(t1 * 1.0000004f, tmax);
  return t0 <= t1 ? t0 : INF;
}
// 1 / d, with zero components nudged so that no product can become NaN.
inline Vec3 safe_inverse(Vec3 d) {
  auto f = [](float x) { return 1.0f / (std::fabs(x) > 1e-20f ? x : (x < 0 ? -1e-20f : 1e-20f)); };
  return {f(d.x), f(d.y), f(d.z)};
}

// Walks a tree front to back. leaf(first, count) may shorten tmax; returning true stops the walk.
template <class Leaf>
inline bool traverse(const Node* nodes, const Vec3& o, const Vec3& inv, float tmin, float& tmax, Leaf&& leaf) {
  if (box_entry(nodes[0], o, inv, tmin, tmax) == INF) return false;
  uint32_t stack[128];
  float entry[128];
  int sp = 0;
  uint32_t ni = 0;
  for (;;) {
    const Node& n = nodes[ni];
    if (n.n) {
      if (leaf(n.a, n.n)) return true;
    } else {
      uint32_t c = n.a;
      float ta = box_entry(nodes[c], o, inv, tmin, tmax), tb = box_entry(nodes[c + 1], o, inv, tmin, tmax);
      if (ta <= tb) {
        if (ta != INF) {
          if (tb != INF && sp < 127) { stack[sp] = c + 1; entry[sp++] = tb; }
          ni = c;
          continue;
        }
      } else {
        if (ta != INF && sp < 127) { stack[sp] = c; entry[sp++] = ta; }
        ni = c + 1;
        continue;
      }
    }
    for (;;) {
      if (sp == 0) return false;
      --sp;
      if (entry[sp] < tmax) { ni = stack[sp]; break; }
    }
  }
}

// A triangle ready to intersect: one corner, two edges, and its number in the mesh.
struct Tri { Vec3 p0, e1, e2; uint32_t id; };

// Moller-Trumbore with a little slack on the edges so neighbours overlap instead of leaving
// cracks. det > 0 means the ray meets the front face.
inline bool hit_tri(const Tri& tr, const Vec3& o, const Vec3& d, float tmin, float tmax, float& t, float& u, float& v, float& det) {
  Vec3 pv = cross(d, tr.e2);
  det = dot(tr.e1, pv);
  float inv = 1.0f / det;
  Vec3 tv = o - tr.p0;
  u = dot(tv, pv) * inv;
  if (!(u >= -2e-6f && u <= 1.000002f)) return false;
  Vec3 qv = cross(tv, tr.e1);
  v = dot(d, qv) * inv;
  if (!(v >= -2e-6f && u + v <= 1.000002f)) return false;
  t = dot(tr.e2, qv) * inv;
  return t > tmin && t < tmax;
}

struct MeshAccel {
  std::vector<Node> nodes;
  std::vector<Tri> tris;         // in leaf order
  Aabb box;
  uint64_t version = 0;
  size_t np = 0, ni = 0;
  std::weak_ptr<Mesh> owner;
  uint64_t stamp = 0;
  std::vector<float> area_cdf;   // running sum of triangle areas by triangle number, for mesh lights
  float area_total = 0;
};

inline std::shared_ptr<MeshAccel> build_mesh_accel(const Mesh& m) {
  auto acc = std::make_shared<MeshAccel>();
  size_t nt = m.idx.size() / 3, nv = m.p.size();
  std::vector<Ref> refs;
  refs.reserve(nt);
  for (size_t i = 0; i < nt; ++i) {
    uint32_t a = m.idx[3 * i], b = m.idx[3 * i + 1], c = m.idx[3 * i + 2];
    if (a >= nv || b >= nv || c >= nv) continue;
    Ref r;
    r.lo = vmin(m.p[a], vmin(m.p[b], m.p[c]));
    r.hi = vmax(m.p[a], vmax(m.p[b], m.p[c]));
    if (!is_finite(r.lo) || !is_finite(r.hi)) continue;
    r.id = (uint32_t)i;
    refs.push_back(r);
    acc->box.grow(r.lo); acc->box.grow(r.hi);
  }
  acc->nodes = build_tree(refs, 4);
  acc->tris.resize(refs.size());
  for (size_t i = 0; i < refs.size(); ++i) {
    size_t t = refs[i].id;
    Vec3 p0 = m.p[m.idx[3 * t]];
    acc->tris[i] = {p0, m.p[m.idx[3 * t + 1]] - p0, m.p[m.idx[3 * t + 2]] - p0, refs[i].id};
  }
  acc->version = m.version; acc->np = m.p.size(); acc->ni = m.idx.size();
  return acc;
}

struct AccelCache {
  std::mutex mu;
  std::unordered_map<const Mesh*, std::shared_ptr<MeshAccel>> map;
  uint64_t clock = 0;
};
inline AccelCache& accel_cache() { static AccelCache c; return c; }
// Forget every cached mesh tree.
inline void clear_cache() {
  AccelCache& c = accel_cache();
  std::lock_guard<std::mutex> lock(c.mu);
  c.map.clear();
}
// How many mesh trees are cached right now.
inline size_t cache_size() {
  AccelCache& c = accel_cache();
  std::lock_guard<std::mutex> lock(c.mu);
  return c.map.size();
}

// The tree for a mesh, from the cache when the same mesh object still has the same version.
// The entry holds a weak pointer to the mesh, so a new mesh at a recycled address is never
// mistaken for the old one, and a mesh that changes replaces its own entry.
inline std::shared_ptr<MeshAccel> mesh_accel(const std::shared_ptr<Mesh>& m, bool* built = nullptr) {
  AccelCache& c = accel_cache();
  {
    std::lock_guard<std::mutex> lock(c.mu);
    auto it = c.map.find(m.get());
    if (it != c.map.end()) {
      MeshAccel& a = *it->second;
      if (a.owner.lock() == m && a.version == m->version && a.np == m->p.size() && a.ni == m->idx.size()) {
        a.stamp = c.clock;
        if (built) *built = false;
        return it->second;
      }
    }
  }
  std::shared_ptr<MeshAccel> acc = build_mesh_accel(*m);
  acc->owner = m;
  std::lock_guard<std::mutex> lock(c.mu);
  acc->stamp = c.clock;
  c.map[m.get()] = acc;
  if (built) *built = true;
  return acc;
}
// Drops trees whose mesh is gone, then the least recently used ones beyond the budget.
inline void trim_cache() {
  AccelCache& c = accel_cache();
  std::lock_guard<std::mutex> lock(c.mu);
  size_t total = 0;
  for (auto it = c.map.begin(); it != c.map.end();) {
    if (it->second->owner.expired()) it = c.map.erase(it);
    else { total += it->second->tris.size(); ++it; }
  }
  while (total > settings().cache_triangles) {
    auto oldest = c.map.end();
    for (auto it = c.map.begin(); it != c.map.end(); ++it)
      if (it->second->stamp < c.clock && (oldest == c.map.end() || it->second->stamp < oldest->second->stamp)) oldest = it;
    if (oldest == c.map.end()) break;
    total -= oldest->second->tris.size();
    c.map.erase(oldest);
  }
  ++c.clock;
}

// Nearest triangle of one mesh along an object-space ray. Shortens tmax on a hit.
inline bool mesh_closest(const MeshAccel& acc, const Vec3& o, const Vec3& d, float tmin, float& tmax, bool cull, uint32_t& tri,
                         float& bu, float& bv) {
  if (acc.nodes.empty()) return false;
  const Tri* tris = acc.tris.data();
  bool found = false;
  traverse(acc.nodes.data(), o, safe_inverse(d), tmin, tmax, [&](uint32_t first, uint32_t count) {
    for (uint32_t i = first; i < first + count; ++i) {
      float t, u, v, det;
      if (!hit_tri(tris[i], o, d, tmin, tmax, t, u, v, det)) continue;
      if (cull && det <= 0) continue;
      tmax = t; tri = tris[i].id; bu = u; bv = v;
      found = true;
    }
    return false;
  });
  return found;
}

// Inverse of a matrix whose last row is 0 0 0 1.
inline Mat4 affine_inverse(const Mat4& M) {
  const float (*m)[4] = M.m;
  float c00 = m[1][1] * m[2][2] - m[1][2] * m[2][1], c01 = m[1][2] * m[2][0] - m[1][0] * m[2][2], c02 = m[1][0] * m[2][1] - m[1][1] * m[2][0];
  float det = m[0][0] * c00 + m[0][1] * c01 + m[0][2] * c02;
  Mat4 r = Mat4::identity();
  if (det == 0.0f || !std::isfinite(det)) return r;
  float s = 1.0f / det;
  r.m[0][0] = c00 * s; r.m[0][1] = (m[0][2] * m[2][1] - m[0][1] * m[2][2]) * s; r.m[0][2] = (m[0][1] * m[1][2] - m[0][2] * m[1][1]) * s;
  r.m[1][0] = c01 * s; r.m[1][1] = (m[0][0] * m[2][2] - m[0][2] * m[2][0]) * s; r.m[1][2] = (m[0][2] * m[1][0] - m[0][0] * m[1][2]) * s;
  r.m[2][0] = c02 * s; r.m[2][1] = (m[0][1] * m[2][0] - m[0][0] * m[2][1]) * s; r.m[2][2] = (m[0][0] * m[1][1] - m[0][1] * m[1][0]) * s;
  for (int i = 0; i < 3; ++i) r.m[i][3] = -(r.m[i][0] * m[0][3] + r.m[i][1] * m[1][3] + r.m[i][2] * m[2][3]);
  return r;
}

// ---------------------------------------------------------------------------------------------
// Sky
// ---------------------------------------------------------------------------------------------
// Sky::Physical: the analytic daylight model of Preetham, Shirley and Smits (1999). The sun is a
// separate disc whose colour follows Rayleigh and aerosol extinction along the air mass.
struct Daylight {
  Vec3 sun{0, 1, 0};
  float A[3], B[3], C[3], D[3], E[3], zen[3], norm[3];
  float scale = 0;
  Vec3 ground{0, 0, 0}, sun_irradiance{0, 0, 0};
  static float perez(float cos_t, float gamma, float cos_g, float a, float b, float c, float d, float e) {
    return (1.0f + a * std::exp(b / std::max(cos_t, 0.01f))) * (1.0f + c * std::exp(d * gamma) + e * cos_g * cos_g);
  }
  Vec3 dome(Vec3 dir) const {
    float ct = std::max(dir.y, 0.0f), cg = clampf(dot(dir, sun), -1.0f, 1.0f), g = std::acos(cg);
    float v[3];
    for (int k = 0; k < 3; ++k) v[k] = zen[k] * perez(ct, g, cg, A[k], B[k], C[k], D[k], E[k]) / norm[k];
    float Y = v[0], x = v[1], y = std::max(v[2], 1e-4f);
    float X = x / y * Y, Z = (1.0f - x - y) / y * Y;
    Vec3 rgb(3.2406f * X - 1.5372f * Y - 0.4986f * Z, -0.9689f * X + 1.8758f * Y + 0.0415f * Z, 0.0557f * X - 0.2040f * Y + 1.0570f * Z);
    return vmax(rgb, Vec3(0)) * scale;
  }
  Vec3 eval(Vec3 dir) const {
    if (dir.y >= 0) return dome(dir);
    Vec3 flat(dir.x, 0, dir.z);
    Vec3 hz = dome(length2(flat) > 0 ? normalize(flat) : Vec3(1, 0, 0));
    return lerp(hz, ground, smoothstep(0.0f, 0.06f, -dir.y));
  }
  void init(const Sky& s) {
    sun = length2(s.sun_dir) > 0 ? normalize(s.sun_dir) : Vec3(0, 1, 0);
    float T = clampf(s.turbidity, 1.7f, 10.0f);
    float th = std::min(safe_acos(clampf(sun.y, 0.0f, 1.0f)), PI / 2 - 0.01f);
    const float cy[5][2] = {{0.1787f, -1.4630f}, {-0.3554f, 0.4275f}, {-0.0227f, 5.3251f}, {0.1206f, -2.5771f}, {-0.0670f, 0.3703f}};
    const float cx[5][2] = {{-0.0193f, -0.2592f}, {-0.0665f, 0.0008f}, {-0.0004f, 0.2125f}, {-0.0641f, -0.8989f}, {-0.0033f, 0.0452f}};
    const float cz[5][2] = {{-0.0167f, -0.2608f}, {-0.0950f, 0.0092f}, {-0.0079f, 0.2102f}, {-0.0441f, -1.6537f}, {-0.0109f, 0.0529f}};
    float* dst[5] = {A, B, C, D, E};
    for (int k = 0; k < 5; ++k) {
      dst[k][0] = cy[k][0] * T + cy[k][1];
      dst[k][1] = cx[k][0] * T + cx[k][1];
      dst[k][2] = cz[k][0] * T + cz[k][1];
    }
    float chi = (4.0f / 9.0f - T / 120.0f) * (PI - 2.0f * th);
    zen[0] = std::max(0.05f, (4.0453f * T - 4.9710f) * std::tan(chi) - 0.2155f * T + 2.4192f);
    float t2 = th * th, t3 = t2 * th;
    zen[1] = (0.00166f * t3 - 0.00375f * t2 + 0.00209f * th) * T * T + (-0.02903f * t3 + 0.06377f * t2 - 0.03202f * th + 0.00394f) * T +
             (0.11693f * t3 - 0.21196f * t2 + 0.06052f * th + 0.25886f);
    zen[2] = (0.00275f * t3 - 0.00610f * t2 + 0.00317f * th) * T * T + (-0.04214f * t3 + 0.08970f * t2 - 0.04153f * th + 0.00516f) * T +
             (0.15346f * t3 - 0.26756f * t2 + 0.06670f * th + 0.26688f);
    for (int k = 0; k < 3; ++k) norm[k] = perez(1.0f, th, std::cos(th), A[k], B[k], C[k], D[k], E[k]);
    // Luminance comes out in kcd/m^2. One scene unit of radiance is taken as 50 kcd/m^2, which
    // puts a clear noon sky near a fifth of the sun's contribution, as outdoors.
    scale = 0.02f * s.strength * std::max(0.02f, smoothstep(-0.25f, 0.02f, sun.y));
    float air = 1.0f / (std::cos(th) + 0.15f * std::pow(93.885f - degrees(th), -1.253f));
    float beta = 0.04608f * T - 0.04586f;
    Vec3 tau = Vec3(0.0421f, 0.1001f, 0.2490f) + Vec3(1.651f, 2.176f, 2.908f) * beta;
    sun_irradiance = vexp(tau * -air) * (4.0f * s.strength * smoothstep(-0.02f, 0.02f, sun.y));
    Vec3 e_sky(0);
    for (int j = 0; j < 8; ++j)
      for (int i = 0; i < 16; ++i) {
        float ct = ((float)j + 0.5f) / 8.0f, ph = TAU * ((float)i + 0.5f) / 16.0f, st = safe_sqrt(1 - ct * ct);
        e_sky += dome(Vec3(st * std::cos(ph), ct, st * std::sin(ph))) * (ct * TAU / 128.0f);
      }
    ground = s.ground * ((sun_irradiance * std::max(sun.y, 0.0f) + e_sky) * INV_PI);
  }
};

inline Vec3 sky_direction(const Sky& sky, float u, float v) {
  float phi = (u - 0.5f) * TAU - sky.map_rotation, th = v * PI, st = std::sin(th);
  return {st * std::cos(phi), std::cos(th), st * std::sin(phi)};
}
inline void sky_uv(const Sky& sky, Vec3 d, float& u, float& v) {
  u = fract((std::atan2(d.z, d.x) + sky.map_rotation) / TAU + 0.5f);
  v = safe_acos(d.y) * INV_PI;
}

// A table over the whole sky for choosing directions in proportion to brightness.
struct SkyDist {
  int w = 0, h = 0;
  std::vector<float> f, row, col;
  float total = 0;
  void build() {
    row.assign((size_t)h + 1, 0.0f);
    col.assign((size_t)h * ((size_t)w + 1), 0.0f);
    for (int y = 0; y < h; ++y) {
      float* cr = &col[(size_t)y * ((size_t)w + 1)];
      for (int x = 0; x < w; ++x) cr[x + 1] = cr[x] + f[(size_t)y * w + x];
      row[(size_t)y + 1] = row[(size_t)y] + cr[w];
    }
    total = row[(size_t)h];
  }
  // Returns the density over the unit (u, v) square.
  float sample(Vec2 u, float& su, float& sv) const {
    float ty = u.y * total;
    int y = (int)(std::upper_bound(row.begin(), row.end(), ty) - row.begin()) - 1;
    y = clampi(y, 0, h - 1);
    float ry = row[(size_t)y + 1] - row[(size_t)y];
    const float* cr = &col[(size_t)y * ((size_t)w + 1)];
    float tx = u.x * cr[w];
    int x = (int)(std::upper_bound(cr, cr + w + 1, tx) - cr) - 1;
    x = clampi(x, 0, w - 1);
    float fx = cr[x + 1] - cr[x];
    su = ((float)x + (fx > 0 ? saturate((tx - cr[x]) / fx) : 0.5f)) / (float)w;
    sv = ((float)y + (ry > 0 ? saturate((ty - row[(size_t)y]) / ry) : 0.5f)) / (float)h;
    return fx * (float)w * (float)h / total;
  }
  float pdf(float su, float sv) const {
    int x = clampi((int)(su * (float)w), 0, w - 1), y = clampi((int)(sv * (float)h), 0, h - 1);
    return f[(size_t)y * w + x] * (float)w * (float)h / total;
  }
};

// ---------------------------------------------------------------------------------------------
// The frame's working data
// ---------------------------------------------------------------------------------------------
struct Inst {
  const MeshAccel* acc = nullptr;
  const Mesh* mesh = nullptr;
  const Material* mat = nullptr;
  Mat4 w2o, o2w, o2w1;
  int object = -1;
  bool moving = false, cam_vis = true, shadow = true;
  bool cull = false;    // one-sided: rays pass through back faces
  bool filter = false;  // shadow rays are dimmed by this object instead of stopped
};

enum { KSky = 5, KMesh = 6 };
struct LightRec {
  int kind = 0;
  Vec3 pos, n, u, v, axis;
  Vec3 color;            // radiance, or intensity for a point, or irradiance for a sun without size
  float radius = 0, area = 0, omc = 0, cos_in = 1, cos_out = 0, lum = 0;
  bool delta = false, visible = false, spot = false, two_sided = false;
  int inst = -1;
};

struct Ctx {
  const RenderJob* job = nullptr;
  const Scene* sc = nullptr;
  std::vector<Inst> insts;
  std::vector<Node> tlas;
  std::vector<uint32_t> tlas_ids;
  std::vector<std::shared_ptr<MeshAccel>> keep;
  std::vector<LightRec> lights;
  std::vector<int> shapes, suns, inst_light, vols;
  std::vector<int> local;   // lights with a place in the scene, at most 16, for sampling lit fog
  float local_lum = 0;
  int sky_light = -1;
  SkyDist skyd;
  Daylight day;
  Camera cam0, cam1;
  bool cam_moves = false, blur = false, guide = false, fog = false, caustics = false;
  float pixel_angle = 0, far = 1e4f, aspect = 1;
};

inline const Material& default_material() { static const Material m; return m; }

inline Vec3 sky_radiance(const Ctx& c, Vec3 d) {
  const Sky& s = c.sc->sky;
  Vec3 v = s.kind == Sky::Physical ? c.day.eval(d) : sketch::sky_color(s, d);
  return is_finite(v) ? vmax(v, Vec3(0)) : Vec3(0);
}
inline float sky_pdf(const Ctx& c, Vec3 d) {
  if (c.sky_light < 0) return 0;
  float u, v;
  sky_uv(c.sc->sky, d, u, v);
  return c.skyd.pdf(u, v) / (2.0f * PI * PI * std::max(1e-4f, safe_sqrt(1 - d.y * d.y)));
}

// ---------------------------------------------------------------------------------------------
// Rays against the scene
// ---------------------------------------------------------------------------------------------
struct Hit {
  float t = INF, u = 0, v = 0;
  int inst = -1, implicit = -1;
  uint32_t tri = 0;
  bool found() const { return inst >= 0 || implicit >= 0; }
};

// Sphere tracing with the same step rule as sketch.h. A ray that starts inside the solid walks
// to the way out, which is what a ray refracted into an implicit glass needs.
inline bool march_implicit(const Implicit& im, const Ray& r, float tmax, float& t_hit) {
  if (!im.sdf) return false;
  float t0 = r.tmin, t1 = tmax;
  if (!sketch::clip_to_box(im.bounds, r.o, safe_inverse(r.d), t0, t1)) return false;
  float sign = (t0 <= r.tmin && im.sdf(r.o + r.d * t0) < 0) ? -1.0f : 1.0f;
  float t = t0;
  for (int step = 0; step < 512 && t < t1; ++step) {
    float dist = sign * im.sdf(r.o + r.d * t);
    float eps = 1e-4f + 5e-4f * t;
    if (dist < eps) { t_hit = t; return true; }
    t += std::max(dist, eps);
  }
  return false;
}

inline void to_object(const Inst& in, const Ray& r, Vec3& o, Vec3& d) {
  if (in.moving) {
    Mat4 w = affine_inverse(lerp(in.o2w, in.o2w1, r.time));
    o = xf_point(w, r.o); d = xf_dir(w, r.d);
  } else {
    o = xf_point(in.w2o, r.o); d = xf_dir(in.w2o, r.d);
  }
}

// Nearest surface along the ray. `camera` leaves out objects hidden from the camera.
inline void closest(const Ctx& c, const Ray& r, Hit& h, bool camera) {
  h = Hit();
  float tmax = r.tmax;
  if (!c.tlas.empty()) {
    const Inst* insts = c.insts.data();
    const uint32_t* ids = c.tlas_ids.data();
    traverse(c.tlas.data(), r.o, safe_inverse(r.d), r.tmin, tmax, [&](uint32_t first, uint32_t count) {
      for (uint32_t i = first; i < first + count; ++i) {
        const Inst& in = insts[ids[i]];
        if (camera && !in.cam_vis) continue;
        Vec3 o, d;
        to_object(in, r, o, d);
        if (mesh_closest(*in.acc, o, d, r.tmin, tmax, in.cull, h.tri, h.u, h.v)) { h.t = tmax; h.inst = (int)ids[i]; }
      }
      return false;
    });
  }
  const std::vector<Implicit>& ims = c.sc->implicits;
  for (size_t i = 0; i < ims.size(); ++i) {
    if (!ims[i].visible) continue;
    float t;
    if (march_implicit(ims[i], r, tmax, t)) { tmax = t; h.t = t; h.inst = -1; h.implicit = (int)i; }
  }
}

// Everything known about the point a ray reached.
struct SurfPt {
  Vec3 p, ng, ns, po;
  Vec2 uv;
  Surface sf;
  const Material* mat = nullptr;
  int object = -1;
  bool back = false, implicit = false;
  float t = 0;
};

inline void surface_at(const Ctx& c, const Ray& r, const Hit& h, float footprint, bool call_shader, SurfPt& s) {
  s.p = r.at(h.t);
  s.t = h.t;
  s.uv = Vec2(0, 0);
  Vec3 ng, ns;
  if (h.inst >= 0) {
    const Inst& in = c.insts[(size_t)h.inst];
    const Mesh& m = *in.mesh;
    size_t i0 = m.idx[3 * (size_t)h.tri], i1 = m.idx[3 * (size_t)h.tri + 1], i2 = m.idx[3 * (size_t)h.tri + 2];
    Vec3 a = m.p[i0], e1 = m.p[i1] - a, e2 = m.p[i2] - a;
    float w = 1.0f - h.u - h.v;
    Mat4 tmp;
    const Mat4* w2o = &in.w2o;
    if (in.moving) { tmp = affine_inverse(lerp(in.o2w, in.o2w1, r.time)); w2o = &tmp; }
    s.po = a + e1 * h.u + e2 * h.v;
    ng = normalize(xf_normal(*w2o, cross(e1, e2)));
    ns = m.n.size() == m.p.size() ? normalize(xf_normal(*w2o, m.n[i0] * w + m.n[i1] * h.u + m.n[i2] * h.v)) : ng;
    if (m.uv.size() == m.p.size()) s.uv = m.uv[i0] * w + m.uv[i1] * h.u + m.uv[i2] * h.v;
    s.mat = in.mat;
    s.object = in.object;
    s.implicit = false;
  } else {
    const Implicit& im = c.sc->implicits[(size_t)h.implicit];
    ng = ns = sketch::implicit_normal(im, s.p, 1e-3f + 1e-3f * h.t);
    s.po = s.p;
    s.mat = im.material >= 0 && (size_t)im.material < c.sc->materials.size() ? &c.sc->materials[(size_t)im.material] : &default_material();
    s.object = -1;
    s.implicit = true;
  }
  if (length2(ng) == 0) ng = -r.d;
  if (length2(ns) == 0) ns = ng;
  s.back = dot(ng, r.d) > 0;
  if (s.back) ng = -ng;
  if (dot(ns, ng) < 0) ns = -ns;
  const Material& mt = *s.mat;
  Surface& sf = s.sf;
  sf.base_color = mt.base_color; sf.metallic = mt.metallic; sf.roughness = mt.roughness; sf.specular = mt.specular;
  sf.transmission = mt.transmission; sf.ior = mt.ior; sf.clearcoat = mt.clearcoat;
  sf.clearcoat_roughness = mt.clearcoat_roughness; sf.sheen = mt.sheen; sf.opacity = mt.opacity; sf.emission = mt.emission;
  sf.normal = ns;
  if (call_shader && mt.shader) {
    ShadeCtx sc;
    sc.p = s.p; sc.po = s.po; sc.ng = ng; sc.uv = s.uv; sc.wo = -r.d;
    sc.time = c.job->time + (double)r.time * c.job->shutter_seconds;
    sc.object = s.object; sc.footprint = footprint;
    mt.shader(sc, sf);
    if (length2(sf.normal) > 0 && is_finite(sf.normal)) ns = normalize(sf.normal);
    if (dot(ns, ng) < 0) ns = ns - ng * (2.0f * dot(ns, ng));
    sf.base_color = is_finite(sf.base_color) ? vclamp(sf.base_color, 0.0f, 1.0f) : Vec3(0);
    sf.emission = is_finite(sf.emission) ? vmax(sf.emission, Vec3(0)) : Vec3(0);
  }
  sf.metallic = saturate(sf.metallic); sf.roughness = saturate(sf.roughness); sf.specular = saturate(sf.specular);
  sf.transmission = saturate(sf.transmission); sf.clearcoat = saturate(sf.clearcoat);
  sf.clearcoat_roughness = saturate(sf.clearcoat_roughness); sf.sheen = saturate(sf.sheen); sf.opacity = saturate(sf.opacity);
  sf.ior = clampf(sf.ior, 1.0001f, 4.0f);
  s.ng = ng;
  s.ns = ns;
}

// A ray leaving a surface point toward d, started a hair off the surface on d's side.
inline Ray spawn(const SurfPt& s, Vec3 d, float time) {
  float m = std::max(std::fabs(s.p.x), std::max(std::fabs(s.p.y), std::fabs(s.p.z)));
  float off = s.implicit ? 1e-3f + 1e-4f * s.t : 1e-5f * (1.0f + m + s.t);
  Ray r;
  r.o = s.p + s.ng * (dot(d, s.ng) >= 0 ? off : -off);
  r.d = d;
  r.tmin = 0;
  r.time = time;
  return r;
}

// ---------------------------------------------------------------------------------------------
// The surface model
// ---------------------------------------------------------------------------------------------
// Layers, top down: clearcoat; then a mix by `metallic` of a metal and a dielectric; the
// dielectric is a mix by `transmission` of glass and a specular coat over diffuse with sheen.
// Each layer passes down what the one above did not reflect, measured with the tables, so a
// white surface returns all the light it receives and no surface returns more.
struct Bsdf {
  Onb f;
  Vec3 ng, wo;             // wo in the local frame
  Vec3 kd{0, 0, 0};        // diffuse colour after the layers above
  float ks = 0;            // sheen strength after the layers above
  Vec3 fa{0, 0, 0}, fb{0, 0, 0};  // specular reflectance is fa + fb * (1 - cos)^5
  float a = 1, a2 = 1;     // GGX alpha of the specular lobe
  float cc = 0, ca = 1, ca2 = 1;
  float glass = 0, ga = 0, ior = 1.5f;
  Vec3 tint{1, 1, 1};
  bool thin = false, entering = true;
  float p_diff = 0, p_spec = 0, p_cc = 0, p_glass = 0;
};

inline void make_bsdf(const SurfPt& s, Vec3 wo, float rough_floor, Bsdf& b) {
  const Surface& sf = s.sf;
  const Tables& T = tables();
  Vec3 n = s.ns;
  float mu = dot(n, wo);
  if (mu < 0.02f) { n = normalize(n + wo * (0.02f - mu)); }
  b.f = Onb(n);
  b.ng = s.ng;
  b.wo = b.f.to_local(wo);
  b.wo.z = std::max(b.wo.z, 1e-3f);
  mu = b.wo.z;
  float rough = std::max(sf.roughness, rough_floor);
  b.a = std::max(rough * rough, 1e-3f);
  b.a2 = b.a * b.a;
  float E, B;
  T.lookup(mu, std::sqrt(b.a), E, B);
  E = std::max(E, 1e-3f);
  float under = 1, e_cc = 0;
  b.cc = sf.clearcoat;
  if (b.cc > 0) {
    b.ca = std::max(sqr(sf.clearcoat_roughness), 1e-3f);
    b.ca2 = b.ca * b.ca;
    float Ec, Bc;
    T.lookup(mu, std::sqrt(b.ca), Ec, Bc);
    e_cc = b.cc * (0.04f * Ec + 0.96f * Bc);
    under = 1 - e_cc;
  }
  float metal = sf.metallic, tr = sf.transmission;
  // Dielectric reflectance runs from f0 head-on to f90 at grazing. f90 fades out with `specular`
  // so that specular = 0 leaves a pure Lambert surface.
  float f0 = 0.08f * sf.specular, f90 = saturate(50.0f * f0);
  float kd_ms = 1 + f0 * (1 - E) / E;
  Vec3 km = Vec3(1) + sf.base_color * ((1 - E) / E);
  float wd = under * (1 - metal) * (1 - tr);
  b.fa = sf.base_color * km * (under * metal) + Vec3(wd * f0 * kd_ms);
  b.fb = (Vec3(1) - sf.base_color) * km * (under * metal) + Vec3(wd * (f90 - f0) * kd_ms);
  float e_d = kd_ms * (f0 * E + (f90 - f0) * B);
  float e_sheen = sf.sheen * T.sheen_at(mu);
  b.kd = sf.base_color * (wd * (1 - e_d) * (1 - e_sheen));
  b.ks = wd * (1 - e_d) * sf.sheen;
  b.glass = under * (1 - metal) * tr;
  if (b.glass > 0) {
    b.ga = sf.roughness * sf.roughness;
    b.ior = sf.ior;
    b.thin = s.mat->thin;
    b.entering = !s.back;
    b.tint = b.thin ? sf.base_color : Vec3(std::sqrt(sf.base_color.x), std::sqrt(sf.base_color.y), std::sqrt(sf.base_color.z));
  }
  float w_d = luminance(b.kd) + b.ks * T.sheen_at(mu), w_s = luminance(b.fa * E + b.fb * B), w_c = e_cc, w_g = b.glass;
  float sum = w_d + w_s + w_c + w_g;
  if (sum > 0) { b.p_diff = w_d / sum; b.p_spec = w_s / sum; b.p_cc = w_c / sum; b.p_glass = w_g / sum; }
  else { b.p_diff = b.p_spec = b.p_cc = b.p_glass = 0; }
}

// The opaque lobes toward wi, times the cosine. pdf is the chance bsdf_sample picks wi.
inline Vec3 bsdf_eval(const Bsdf& b, Vec3 wi_world, float& pdf) {
  pdf = 0;
  Vec3 wi = b.f.to_local(wi_world);
  if (wi.z <= 1e-5f || dot(wi_world, b.ng) <= 0) return Vec3(0);
  Vec3 h = normalize(wi + b.wo);
  float fc = schlick_weight(dot(b.wo, h));
  Vec3 f(0);
  if (b.p_diff > 0) {
    f += (b.kd * INV_PI + Vec3(b.ks * fc)) * wi.z;
    pdf += b.p_diff * wi.z * INV_PI;
  }
  if (b.p_spec > 0) {
    float lo = ggx_lambda(b.wo.z, b.a2), li = ggx_lambda(wi.z, b.a2), d = ggx_d(h.z, b.a2);
    f += (b.fa + b.fb * fc) * (d / ((1 + lo + li) * 4 * b.wo.z));
    pdf += b.p_spec * d / ((1 + lo) * 4 * b.wo.z);
  }
  if (b.p_cc > 0) {
    float lo = ggx_lambda(b.wo.z, b.ca2), li = ggx_lambda(wi.z, b.ca2), d = ggx_d(h.z, b.ca2);
    f += Vec3(b.cc * (0.04f + 0.96f * fc) * d / ((1 + lo + li) * 4 * b.wo.z));
    pdf += b.p_cc * d / ((1 + lo) * 4 * b.wo.z);
  }
  return f;
}

struct BsdfSample {
  Vec3 wi, weight;
  float pdf = 0;
  bool specular = false;  // chosen from the glass lobes, which light sampling cannot reach
  bool transmit = false;  // refracted to the other side
  bool pass = false;      // went straight through a thin sheet
  bool diffuse = false;
};

inline bool bsdf_sample(const Bsdf& b, Vec3 wo_world, float ul, Vec2 u, BsdfSample& out) {
  out = BsdfSample();
  if (ul < b.p_glass) {
    // A facet visible from wo decides the direction, and the sample keeps its whole weight: rough
    // glass then hands on exactly the light it receives. (Weighting by the shadowing of the
    // outgoing side and dividing by a table of the mirror's loss, as before, gave light away on
    // reflection and made 7% too much on the way through.)
    Vec3 m(0, 0, 1);
    if (b.ga > 1.5e-3f) m = ggx_sample(b.wo, b.ga, u);
    float eta = (b.entering || b.thin) ? b.ior : 1.0f / b.ior;
    float c = dot(b.wo, m);
    float F = fresnel_dielectric(c, eta);
    if (b.thin) F = 2 * F / (1 + F);
    float x = ul / b.p_glass, wgt = b.glass / b.p_glass;
    Vec3 wi;
    out.specular = true;
    if (x >= F) {
      if (b.thin) {
        out.pass = true;
        out.wi = -wo_world;
        out.weight = b.tint * wgt;
        return true;
      }
      Vec3 wt;
      bool ok = refract(-b.wo, m, 1.0f / eta, wt) && wt.z < 0;
      if (!ok) ok = refract(-b.wo, Vec3(0, 0, 1), 1.0f / eta, wt) && wt.z < 0;
      if (ok) {
        out.transmit = true;
        out.wi = b.f.to_world(wt);
        out.weight = b.tint * wgt;
        return true;
      }
    }
    wi = m * (2 * c) - b.wo;
    if (wi.z <= 0) wi = Vec3(-b.wo.x, -b.wo.y, b.wo.z);
    out.wi = b.f.to_world(wi);
    out.weight = Vec3(wgt);
    return true;
  }
  float x = ul - b.p_glass;
  Vec3 wi;
  if (x < b.p_diff) {
    wi = sample_cosine_hemisphere(u);
    out.diffuse = true;
  } else {
    float a = x < b.p_diff + b.p_spec ? b.a : b.ca;
    Vec3 m = ggx_sample(b.wo, a, u);
    wi = m * (2 * dot(b.wo, m)) - b.wo;
  }
  if (wi.z <= 1e-5f) return false;
  out.wi = b.f.to_world(wi);
  Vec3 f = bsdf_eval(b, out.wi, out.pdf);
  if (!(out.pdf > 0)) return false;
  out.weight = f / out.pdf;
  return true;
}

// ---------------------------------------------------------------------------------------------
// Lights
// ---------------------------------------------------------------------------------------------
struct LightSample {
  Vec3 wi, Le;
  float dist = INF, pdf = 1;
  bool delta = false;
};

inline float spot_falloff(const LightRec& l, Vec3 from_light) {
  if (!l.spot) return 1.0f;
  float c = dot(l.axis, from_light);
  if (l.cos_in - l.cos_out < 1e-6f) return c >= l.cos_out ? 1.0f : 0.0f;
  return smoothstep(l.cos_out, l.cos_in, c);
}
// A direction within a cone about +Z whose solid angle is 2 pi omc, where omc = 1 - cos(half angle).
inline Vec3 cone_dir(Vec2 u, float omc) {
  float e = u.x * omc, r = safe_sqrt(e * (2.0f - e)), phi = TAU * u.y;
  return {r * std::cos(phi), r * std::sin(phi), 1.0f - e};
}

// A rough guess of what a light sends to p, used to choose which light to sample there.
inline float light_importance(const LightRec& l, Vec3 p) {
  switch (l.kind) {
    case Light::Point:
    case Light::Spot: {
      Vec3 d = p - l.pos;
      float d2 = std::max(length2(d), l.radius * l.radius + 1e-6f);
      return l.lum / d2 * spot_falloff(l, d / std::sqrt(d2));
    }
    case Light::Quad:
    case Light::Disk: {
      Vec3 d = p - l.pos;
      float h = dot(d, l.n), d2 = length2(d);
      if (h <= 0) return 0.0f;
      return l.lum * (0.25f + 0.75f * h / std::sqrt(d2)) / (d2 + l.area);
    }
    case KMesh: return l.lum / (length2(p - l.pos) + l.area);
    default: return l.lum;
  }
}
inline int pick_light(const Ctx& c, Vec3 p, float u, float& prob) {
  int n = (int)c.lights.size();
  if (n == 0) return -1;
  if (n > 64) { prob = 1.0f / (float)n; return std::min(n - 1, (int)(u * (float)n)); }
  float w[64], sum = 0;
  for (int k = 0; k < n; ++k) { w[k] = light_importance(c.lights[(size_t)k], p); sum += w[k]; }
  if (!(sum > 0)) return -1;
  float x = u * sum;
  int last = -1;
  for (int k = 0; k < n; ++k) {
    if (w[k] <= 0) continue;
    last = k;
    if (x < w[k]) break;
    x -= w[k];
  }
  prob = w[last] / sum;
  return last;
}
inline float pick_prob(const Ctx& c, Vec3 p, int k) {
  int n = (int)c.lights.size();
  if (n > 64) return 1.0f / (float)n;
  float sum = 0, wk = 0;
  for (int i = 0; i < n; ++i) {
    float w = light_importance(c.lights[(size_t)i], p);
    sum += w;
    if (i == k) wk = w;
  }
  return sum > 0 ? wk / sum : 0.0f;
}

inline bool sample_shape_light(const LightRec& l, Vec3 p, Vec2 u, LightSample& s) {
  Vec3 q;
  switch (l.kind) {
    case Light::Sun:
      s.Le = l.color;
      s.dist = INF;
      if (l.delta) { s.wi = l.n; s.delta = true; s.pdf = 1; return true; }
      s.wi = Onb(l.n).to_world(cone_dir(u, l.omc));
      s.pdf = 1.0f / (TAU * l.omc);
      return true;
    case Light::Point:
    case Light::Spot: {
      Vec3 d = l.pos - p;
      float d2 = length2(d), r2 = l.radius * l.radius;
      if (!(d2 > 0)) return false;
      float dist = std::sqrt(d2);
      Vec3 dir = d / dist;
      float fall = spot_falloff(l, -dir);
      if (fall <= 0) return false;
      if (l.delta || d2 <= r2 * 1.0001f) {
        s.wi = dir; s.dist = dist; s.Le = l.color * (fall / d2); s.delta = true; s.pdf = 1;
        return true;
      }
      float x = r2 / d2, omc = x / (1.0f + std::sqrt(1.0f - x));
      s.wi = Onb(dir).to_world(cone_dir(u, omc));
      s.pdf = 1.0f / (TAU * omc);
      float b = dot(d, s.wi), disc = b * b - (d2 - r2);
      s.dist = disc > 0 ? b - std::sqrt(disc) : b;
      s.Le = l.color * (fall / (PI * r2));
      return true;
    }
    case Light::Quad: q = l.pos + l.u * (2 * u.x - 1) + l.v * (2 * u.y - 1); break;
    default: {
      Vec2 dk = sample_disk(u) * l.radius;
      q = l.pos + l.u * dk.x + l.v * dk.y;
    }
  }
  Vec3 d = q - p;
  float d2 = length2(d);
  if (!(d2 > 0)) return false;
  s.dist = std::sqrt(d2);
  s.wi = d / s.dist;
  float cl = -dot(s.wi, l.n);
  if (cl <= 1e-6f) return false;
  s.pdf = d2 / (l.area * cl);
  s.Le = l.color;
  return true;
}

// Where a ray meets the emitting shape of a light, or INF. Le is what the shape sends back along
// the ray, pdf the chance sample_shape_light from `from` picks this direction.
inline float hit_light_shape(const LightRec& l, const Ray& r, float tmax, Vec3 from, Vec3& Le, float& pdf) {
  pdf = 0;
  if (l.kind == Light::Quad || l.kind == Light::Disk) {
    float dn = dot(r.d, l.n);
    if (dn >= -1e-7f) return INF;
    float t = dot(l.pos - r.o, l.n) / dn;
    if (!(t > 1e-4f && t < tmax)) return INF;
    Vec3 x = r.at(t), q = x - l.pos;
    if (l.kind == Light::Quad) {
      if (std::fabs(dot(q, l.u)) > length2(l.u) || std::fabs(dot(q, l.v)) > length2(l.v)) return INF;
    } else if (length2(q) > l.radius * l.radius) return INF;
    Vec3 d = x - from;
    float d2 = length2(d), cl = -dot(d, l.n) / std::sqrt(std::max(d2, 1e-20f));
    if (cl > 1e-6f) pdf = d2 / (l.area * cl);
    Le = l.color;
    return t;
  }
  Vec3 oc = r.o - l.pos;
  float r2 = l.radius * l.radius, b = dot(oc, r.d), disc = b * b - (length2(oc) - r2);
  if (disc <= 0) return INF;
  float t = -b - std::sqrt(disc);
  if (!(t > 1e-4f && t < tmax)) return INF;
  Vec3 fd = from - l.pos;
  float d2 = length2(fd);
  if (d2 > r2 * 1.0001f) {
    float x = r2 / d2;
    pdf = 1.0f / (TAU * x / (1.0f + std::sqrt(1.0f - x)));
  }
  Le = l.color * (spot_falloff(l, d2 > 0 ? fd / std::sqrt(d2) : l.axis) / (PI * r2));
  return t;
}

inline bool sample_sky(const Ctx& c, Vec2 u, LightSample& s) {
  float su, sv;
  float puv = c.skyd.sample(u, su, sv);
  s.wi = sky_direction(c.sc->sky, su, sv);
  s.pdf = puv / (2.0f * PI * PI * std::max(1e-4f, safe_sqrt(1 - s.wi.y * s.wi.y)));
  s.Le = sky_radiance(c, s.wi);
  s.dist = INF;
  return puv > 0;
}

inline void mesh_light_triangle(const Inst& in, uint32_t tri, float time, Vec3& p0, Vec3& p1, Vec3& p2) {
  const Mesh& m = *in.mesh;
  Mat4 lerped;
  const Mat4* M = &in.o2w;
  if (in.moving) { lerped = lerp(in.o2w, in.o2w1, time); M = &lerped; }
  p0 = xf_point(*M, m.p[m.idx[3 * (size_t)tri]]);
  p1 = xf_point(*M, m.p[m.idx[3 * (size_t)tri + 1]]);
  p2 = xf_point(*M, m.p[m.idx[3 * (size_t)tri + 2]]);
}

// A point on an emitting mesh, chosen by triangle area.
inline bool sample_mesh_light(const Ctx& c, const LightRec& l, Vec3 p, Vec2 u, float ut, float time, LightSample& s) {
  const Inst& in = c.insts[(size_t)l.inst];
  const MeshAccel& acc = *in.acc;
  const std::vector<float>& cdf = acc.area_cdf;
  if (cdf.empty() || !(acc.area_total > 0)) return false;
  size_t tri = (size_t)(std::upper_bound(cdf.begin(), cdf.end(), ut * acc.area_total) - cdf.begin());
  tri = std::min(tri, cdf.size() - 1);
  float a_obj = cdf[tri] - (tri ? cdf[tri - 1] : 0.0f);
  if (!(a_obj > 0)) return false;
  Vec3 p0, p1, p2;
  mesh_light_triangle(in, (uint32_t)tri, time, p0, p1, p2);
  float su = std::sqrt(u.x), b1 = u.y * su, b2 = 1 - su;
  Vec3 q = p0 + (p1 - p0) * b1 + (p2 - p0) * b2;
  Vec3 nw = cross(p1 - p0, p2 - p0);
  float a_world = 0.5f * length(nw);
  if (!(a_world > 0)) return false;
  nw = nw / (2 * a_world);
  Vec3 d = q - p;
  float d2 = length2(d);
  if (!(d2 > 0)) return false;
  s.dist = std::sqrt(d2);
  s.wi = d / s.dist;
  float cl = -dot(s.wi, nw);
  if (cl <= 0 && !l.two_sided) return false;
  cl = std::fabs(cl);
  if (cl < 1e-6f) return false;
  s.pdf = a_obj / acc.area_total / a_world * d2 / cl;
  s.Le = in.mat->emission;
  if (in.mat->shader) {
    Ray r;
    r.o = p; r.d = s.wi; r.time = time;
    Hit h;
    h.t = s.dist; h.u = b1; h.v = b2; h.inst = l.inst; h.tri = (uint32_t)tri;
    SurfPt sp;
    surface_at(c, r, h, 0.0f, true, sp);
    s.Le = sp.sf.emission;
  }
  return true;
}
// The chance sample_mesh_light from `from` picks the point a ray has just hit.
inline float mesh_light_pdf(const Ctx& c, const LightRec& l, const Hit& h, float time, Vec3 from, const SurfPt& s) {
  const Inst& in = c.insts[(size_t)l.inst];
  const MeshAccel& acc = *in.acc;
  if (h.tri >= acc.area_cdf.size() || !(acc.area_total > 0)) return 0.0f;
  float a_obj = acc.area_cdf[h.tri] - (h.tri ? acc.area_cdf[h.tri - 1] : 0.0f);
  Vec3 p0, p1, p2;
  mesh_light_triangle(in, h.tri, time, p0, p1, p2);
  float a_world = 0.5f * length(cross(p1 - p0, p2 - p0));
  Vec3 d = s.p - from;
  float d2 = length2(d), cl = std::fabs(dot(d, s.ng)) / std::sqrt(std::max(d2, 1e-20f));
  if (!(a_world > 0) || cl < 1e-6f) return 0.0f;
  return a_obj / acc.area_total / a_world * d2 / cl;
}

// ---------------------------------------------------------------------------------------------
// Fog, volumes and shadow rays
// ---------------------------------------------------------------------------------------------
// Optical depth of the fog along the first t metres of a ray.
inline float fog_tau(const Fog& f, const Ray& r, float t) {
  if (!(t > 0)) return 0.0f;
  float k = f.height_falloff;
  float d0 = f.density * std::exp(clampf(-k * (r.o.y - f.base_height), -60.0f, 60.0f));
  float a = k * r.d.y;
  if (std::fabs(a * t) < 1e-4f) return d0 * t;
  return d0 * (1.0f - std::exp(std::min(-a * t, 60.0f))) / a;
}
// The distance at which the optical depth reaches tau.
inline float fog_distance(const Fog& f, const Ray& r, float tau) {
  float k = f.height_falloff;
  float d0 = f.density * std::exp(clampf(-k * (r.o.y - f.base_height), -60.0f, 60.0f));
  float a = k * r.d.y;
  if (!(d0 > 0)) return INF;
  if (std::fabs(a) < 1e-6f) return tau / d0;
  float x = 1.0f - tau * a / d0;
  return x > 0 ? -std::log(x) / a : INF;
}
// Extinction of the fog at distance t along a ray.
inline float fog_sigma(const Fog& f, const Ray& r, float t) {
  return f.density * std::exp(clampf(-f.height_falloff * (r.o.y + r.d.y * t - f.base_height), -60.0f, 60.0f));
}
inline float hg(float cos_t, float g) {
  float d = std::max(1e-6f, 1 + g * g - 2 * g * cos_t);
  return (1 - g * g) / (4 * PI * d * std::sqrt(d));
}
inline Vec3 sample_hg(Vec3 fwd, float g, Vec2 u) {
  float ct = std::fabs(g) < 1e-3f ? 1 - 2 * u.x : (1 + g * g - sqr((1 - g * g) / (1 - g + 2 * g * u.x))) / (2 * g);
  float st = safe_sqrt(1 - ct * ct), phi = TAU * u.y;
  return Onb(fwd).to_world(Vec3(st * std::cos(phi), st * std::sin(phi), ct));
}
inline Vec3 absorption(const Material& m) {
  Vec3 c = vclamp(m.transmission_color, 1e-6f, 1.0f);
  return {-std::log(c.x), -std::log(c.y), -std::log(c.z)};
}

// Delta tracking through every volume along the ray up to t_end. Returns true when the ray is
// scattered, with the volume and the distance. Light the volumes emit on the way goes to `emit`.
inline bool track_volumes(const Ctx& c, const Ray& r, float t_end, Rng& rng, Vec3& emit, int& which, float& t_hit) {
  bool any = false;
  float best = t_end;
  for (int vi : c.vols) {
    const Volume& v = c.sc->volumes[(size_t)vi];
    float t0 = r.tmin, t1 = best;
    if (!sketch::clip_to_box(v.bounds, r.o, safe_inverse(r.d), t0, t1)) continue;
    float smax = v.density_max * v.density_scale, t = t0;
    for (int step = 0; step < 100000; ++step) {
      t -= std::log(1.0f - rng.f()) / smax;
      if (t >= t1) break;
      Vec3 p = r.at(t);
      if (v.emission) emit += vmax(v.emission(p), Vec3(0)) / smax;
      if (rng.f() * smax < v.density(p) * v.density_scale) { best = t; which = vi; any = true; break; }
    }
  }
  t_hit = best;
  return any;
}

// How much a surface that only dims shadow rays lets through: opacity, thin sheets, and solid
// glass when caustics are off.
inline Vec3 shadow_filter(const Ctx& c, const Ray& r, const Hit& h, Vec3& tau, bool& bent) {
  SurfPt s;
  surface_at(c, r, h, 0.0f, true, s);
  const Surface& sf = s.sf;
  float tr = sf.transmission * (1 - sf.metallic);
  Vec3 k(0);
  if (tr > 0 && (s.mat->thin || !c.caustics)) {
    float F = fresnel_dielectric(std::fabs(dot(r.d, s.ng)), sf.ior);
    if (s.mat->thin) {
      k = sf.base_color * (tr * (1 - 2 * F / (1 + F)));
    } else {
      k = Vec3(std::sqrt(sf.base_color.x), std::sqrt(sf.base_color.y), std::sqrt(sf.base_color.z)) * (tr * (1 - F));
      tau += absorption(*s.mat) * (s.back ? h.t : -h.t);
      bent = true;
    }
  }
  return Vec3(1 - sf.opacity) + k * sf.opacity;
}

// The fraction of light that travels along the ray as far as r.tmax. Stops at the first opaque
// surface. `bent` reports that the ray crossed solid glass, whose real light path is refracted.
inline Vec3 transmittance(const Ctx& c, const Ray& r, Rng& rng, bool& bent) {
  Vec3 T(1), tau(0);
  bent = false;
  float tmax = r.tmax;
  if (!c.tlas.empty()) {
    const Inst* insts = c.insts.data();
    const uint32_t* ids = c.tlas_ids.data();
    bool blocked = traverse(c.tlas.data(), r.o, safe_inverse(r.d), r.tmin, tmax, [&](uint32_t first, uint32_t count) {
      for (uint32_t i = first; i < first + count; ++i) {
        const Inst& in = insts[ids[i]];
        if (!in.shadow || in.acc->nodes.empty()) continue;
        Vec3 o, d;
        to_object(in, r, o, d);
        const Tri* tris = in.acc->tris.data();
        float tm = tmax;
        bool stop = traverse(in.acc->nodes.data(), o, safe_inverse(d), r.tmin, tm, [&](uint32_t f2, uint32_t n2) {
          for (uint32_t j = f2; j < f2 + n2; ++j) {
            float t, u, v, det;
            if (!hit_tri(tris[j], o, d, r.tmin, tm, t, u, v, det)) continue;
            if (in.cull && det <= 0) continue;
            if (!in.filter) return true;
            Hit h;
            h.t = t; h.u = u; h.v = v; h.inst = (int)ids[i]; h.tri = tris[j].id;
            T *= shadow_filter(c, r, h, tau, bent);
            if (max_comp(T) <= 0) return true;
          }
          return false;
        });
        if (stop) return true;
      }
      return false;
    });
    if (blocked) return Vec3(0);
  }
  const Scene& sc = *c.sc;
  for (const Implicit& im : sc.implicits) {
    if (!im.visible) continue;
    float t;
    if (!march_implicit(im, r, tmax, t)) continue;
    const Material& m = im.material >= 0 && (size_t)im.material < sc.materials.size() ? sc.materials[(size_t)im.material] : default_material();
    float k = c.guide ? 0.0f : (1 - m.opacity) + m.opacity * (c.caustics ? 0.0f : 0.85f * m.transmission * (1 - m.metallic));
    if (k <= 0) return Vec3(0);
    T *= k;
  }
  T *= vexp(vmax(tau, Vec3(0)) * -1.0f);
  for (int vi : c.vols) {
    const Volume& v = sc.volumes[(size_t)vi];
    float t0 = r.tmin, t1 = tmax;
    if (!sketch::clip_to_box(v.bounds, r.o, safe_inverse(r.d), t0, t1)) continue;
    float smax = v.density_max * v.density_scale, t = t0, tv = 1;
    for (int step = 0; step < 100000; ++step) {
      t -= std::log(1.0f - rng.f()) / smax;
      if (t >= t1) break;
      tv *= 1.0f - std::min(1.0f, v.density(r.at(t)) * v.density_scale / smax);
      if (tv < 1e-4f) { tv = 0; break; }
    }
    T *= tv;
  }
  if (c.fog) T *= std::exp(-fog_tau(sc.fog, r, std::min(tmax, c.far)));
  return T;
}

// One light sample at p. eval(wi, pdf) gives the scattering toward wi times the cosine, and the
// chance the scattering sampler would itself have picked wi (0 when nothing samples it).
template <class Eval>
inline Vec3 direct_light(const Ctx& c, Vec3 p, const SurfPt* sp, float time, Sampler& sm, uint64_t& rays, Eval&& eval) {
  Vec2 u = sm.next2(), u2 = sm.next2();
  float pk = 0;
  int k = pick_light(c, p, u2.x, pk);
  if (k < 0 || !(pk > 0)) return Vec3(0);
  const LightRec& l = c.lights[(size_t)k];
  LightSample ls;
  bool ok = l.kind == KSky ? sample_sky(c, u, ls) : l.kind == KMesh ? sample_mesh_light(c, l, p, u, u2.y, time, ls) : sample_shape_light(l, p, u, ls);
  if (!ok || !(ls.pdf > 0) || max_comp(ls.Le) <= 0) return Vec3(0);
  float pb = 0;
  Vec3 f = eval(ls.wi, pb);
  if (!(max_comp(f) > 0)) return Vec3(0);
  Ray sr;
  if (sp) sr = spawn(*sp, ls.wi, time);
  else { sr.o = p; sr.d = ls.wi; sr.tmin = 0; sr.time = time; }
  sr.tmax = ls.dist < INF ? ls.dist * (1 - 5e-4f) : INF;
  bool bent = false;
  Vec3 T = transmittance(c, sr, sm.rng, bent);
  ++rays;
  if (!(max_comp(T) > 0)) return Vec3(0);
  float pl = pk * ls.pdf;
  float w = (ls.delta || bent || !(pb > 0)) ? 1.0f : pl * pl / (pl * pl + pb * pb);
  return f * ls.Le * T * (w / pl);
}

// ---------------------------------------------------------------------------------------------
// The path tracer
// ---------------------------------------------------------------------------------------------
// Radiance arriving along one camera ray. Also reports the base colour and normal of the first
// surface for the denoiser.
// Light that reached the path two or more bounces after a diffuse one is returned apart, in
// `soft`, because the caller may share its rare bright samples among neighbouring pixels.
inline Vec3 trace_path(const Ctx& c, Ray ray, Sampler& sm, uint64_t& rays, Vec3& aov_albedo, Vec3& aov_normal, Vec3& soft) {
  const Quality& q = c.job->q;
  const Scene& sc = *c.sc;
  Vec3 direct(0), indirect(0), thr(1), sigma(0), prev_p = ray.o;
  soft = Vec3(0);
  bool camera = true, specular = true, blocked = false, had_diffuse = false, inside = false, aov = false;
  float prev_pdf = 0, rough_floor = 0, path_len = 0;
  int bounce = 0, passes = 0;
  // Scattering events counted from the first diffuse one. Light found two or more such events
  // after a diffuse bounce is only ever seen blurred by that bounce, so its rare bright samples
  // can be shared among neighbouring pixels without smearing anything sharp.
  int rough_events = 0;
  // `order` is the number of scattering events on the finished light path. Light that has
  // bounced more than once is "indirect" and is the part Quality::clamp_indirect limits.
  // `sampled` marks light found by a light sample, which adds one event to the path.
  auto add = [&](Vec3 v, int order, bool sampled = false) {
    if (!is_finite(v)) return;
    if (order <= 1) direct += v;
    else if (rough_events >= (sampled ? 1 : 2)) soft += v;
    else indirect += v;
  };
  auto mis = [&](float pl) {
    if (specular || !(prev_pdf > 0)) return 1.0f;
    float a = prev_pdf * prev_pdf;
    return a / (a + pl * pl);
  };
  auto roulette = [&]() {
    if (bounce < 3) return true;
    float p = std::min(0.95f, max_comp(thr));
    if (!(p > 0) || sm.rng.f() >= p) return false;
    thr = thr / p;
    return true;
  };
  for (;;) {
    Hit h;
    closest(c, ray, h, camera);
    ++rays;
    float t_seg = h.t;
    int vol = -1;
    if (!c.vols.empty()) {
      Vec3 emit(0);
      float tv = t_seg;
      if (track_volumes(c, ray, t_seg, sm.rng, emit, vol, tv)) t_seg = tv; else vol = -1;
      add(thr * emit, bounce);
    }
    if (inside && t_seg < INF) thr *= vexp(sigma * -t_seg);
    for (int k : c.shapes) {
      const LightRec& l = c.lights[(size_t)k];
      if (camera ? !l.visible : blocked) continue;
      Vec3 Le;
      float pdf;
      float tl = hit_light_shape(l, ray, t_seg, camera ? ray.o : prev_p, Le, pdf);
      if (tl == INF) continue;
      if (c.fog) Le *= std::exp(-fog_tau(sc.fog, ray, tl));
      add(thr * Le * (camera ? 1.0f : mis(pick_prob(c, prev_p, k) * pdf)), bounce);
    }
    if (c.fog) {
      float tf = std::min(t_seg, c.far), tau = fog_tau(sc.fog, ray, tf), T = std::exp(-tau);
      if (bounce < q.max_depth && tau > 1e-6f && !c.lights.empty()) {
        // Where along the ray the fog is lit. Half the samples fall in proportion to what the fog
        // lets through, which suits the sun and the sky. The other half fall evenly in angle as
        // seen from a lamp (Kulla and Fajardo 2012), which finds the bright fog close to it and
        // the inside of a beam. Each sample is weighted by the mixture of both densities.
        bool lamps = !c.local.empty();
        float u = sm.rng.f(), ts;
        auto span = [&](const LightRec& l, float& delta, float& D, float& a0, float& a1) {
          delta = dot(l.pos - ray.o, ray.d);
          D = std::max(1e-3f, length(l.pos - ray.at(delta)));
          a0 = std::atan2(-delta, D); a1 = std::atan2(tf - delta, D);
        };
        if (lamps && sm.rng.f() < 0.5f) {
          float x = sm.rng.f() * c.local_lum;
          size_t k = 0;
          while (k + 1 < c.local.size() && x >= c.lights[(size_t)c.local[k]].lum) { x -= c.lights[(size_t)c.local[k]].lum; ++k; }
          float delta, D, a0, a1;
          span(c.lights[(size_t)c.local[k]], delta, D, a0, a1);
          ts = delta + D * std::tan(lerp(a0, a1, u));
        } else {
          ts = fog_distance(sc.fog, ray, -std::log(1.0f - u * (1.0f - T)));
        }
        if (ts > 0 && ts < tf) {
          float lit = fog_sigma(sc.fog, ray, ts) * std::exp(-fog_tau(sc.fog, ray, ts));
          float p = lit / (1.0f - T);
          if (lamps) {
            float pe = 0;
            for (int li : c.local) {
              const LightRec& l = c.lights[(size_t)li];
              float delta, D, a0, a1;
              span(l, delta, D, a0, a1);
              pe += l.lum * D / (std::max(1e-6f, a1 - a0) * (D * D + sqr(ts - delta)));
            }
            p = 0.5f * p + 0.5f * pe / c.local_lum;
          }
          Vec3 dir = ray.d;
          float g = clampf(sc.fog.anisotropy, -0.99f, 0.99f);
          Vec3 Ls = direct_light(c, ray.at(ts), nullptr, ray.time, sm, rays, [&](Vec3 wi, float& pdf) { pdf = 0; return Vec3(hg(dot(wi, dir), g)); });
          if (p > 0) add(thr * sc.fog.color * Ls * (lit / p), bounce + 1, true);
        }
      }
      thr *= T;
    }
    if (vol >= 0) {
      const Volume& v = sc.volumes[(size_t)vol];
      if (!aov) { aov = true; aov_albedo = v.albedo; }
      thr *= v.albedo;
      if (bounce >= q.max_depth || !(max_comp(thr) > 0)) break;
      Vec3 p = ray.at(t_seg), dir = ray.d;
      float g = clampf(v.anisotropy, -0.99f, 0.99f);
      if (!c.lights.empty())
        add(thr * direct_light(c, p, nullptr, ray.time, sm, rays, [&](Vec3 wi, float& pdf) { pdf = hg(dot(wi, dir), g); return Vec3(pdf); }), bounce + 1, true);
      Vec3 wi = sample_hg(dir, g, sm.next2());
      prev_pdf = hg(dot(wi, dir), g); prev_p = p;
      specular = false; camera = false; had_diffuse = true; blocked = false;
      ++rough_events;
      path_len += t_seg;
      ray.o = p; ray.d = wi; ray.tmin = 0; ray.tmax = INF;
      ++bounce;
      if (!roulette()) break;
      continue;
    }
    if (!h.found()) {
      Vec3 d = ray.d;
      if (camera && !sc.sky.camera_visible) {
        add(thr * sc.sky.backdrop, bounce);
        if (!aov) aov_albedo = sc.sky.backdrop;
      } else if (!blocked && sc.sky.kind != Sky::Black) {
        Vec3 Le = sky_radiance(c, d);
        float w = c.sky_light < 0 ? 1.0f : mis(pick_prob(c, prev_p, c.sky_light) * sky_pdf(c, d));
        add(thr * Le * w, bounce);
        if (!aov) aov_albedo = Le;
      }
      for (int k : c.suns) {
        const LightRec& l = c.lights[(size_t)k];
        if (camera ? !l.visible : blocked) continue;
        if (dot(d, l.n) < 1.0f - l.omc) continue;
        add(thr * l.color * mis(pick_prob(c, prev_p, k) / (TAU * l.omc)), bounce);
      }
      break;
    }
    SurfPt s;
    surface_at(c, ray, h, (path_len + h.t) * c.pixel_angle, true, s);
    path_len += h.t;
    const Surface& sf = s.sf;
    if (sf.opacity < 1 && sm.rng.f() >= sf.opacity) {
      if (++passes > 64) break;
      ray.o = spawn(s, ray.d, ray.time).o;
      ray.tmin = 0;
      continue;
    }
    if (!aov) { aov = true; aov_albedo = sf.base_color; aov_normal = s.ns; }
    if (max_comp(sf.emission) > 0 && (!s.back || s.mat->two_sided)) {
      int li = h.inst >= 0 ? c.inst_light[(size_t)h.inst] : -1;
      if (li < 0) add(thr * sf.emission, bounce);
      else if (camera || !blocked) add(thr * sf.emission * mis(pick_prob(c, prev_p, li) * mesh_light_pdf(c, c.lights[(size_t)li], h, ray.time, prev_p, s)), bounce);
    }
    if (bounce >= q.max_depth) break;
    Bsdf b;
    Vec3 wo = -ray.d;
    make_bsdf(s, wo, rough_floor, b);
    if (b.p_glass < 1 && !c.lights.empty())
      add(thr * direct_light(c, s.p, &s, ray.time, sm, rays, [&](Vec3 wi, float& pdf) { return bsdf_eval(b, wi, pdf); }), bounce + 1, true);
    Vec2 ub = sm.next2();
    BsdfSample bs;
    if (!bsdf_sample(b, wo, sm.next2().x, ub, bs)) break;
    thr *= bs.weight;
    if (bs.pass) {
      if (++passes > 64) break;
      ray.o = spawn(s, ray.d, ray.time).o;
      ray.tmin = 0;
      continue;
    }
    float side = dot(bs.wi, s.ng);
    if (bs.transmit ? side >= 0 : side <= 0) break;
    if (bs.transmit) {
      inside = b.entering;
      sigma = inside ? absorption(*s.mat) : Vec3(0);
    }
    if (bs.specular) {
      specular = true;
      // With caustics off, light that reaches a diffuse surface by way of glass is the shadow
      // ray's business alone, so a path that finds a lamp this way must not count it again.
      if (had_diffuse && !c.caustics) blocked = true;
    } else {
      specular = false; prev_pdf = bs.pdf; prev_p = s.p; had_diffuse = true; blocked = false;
      if (bs.diffuse) rough_floor = settings().filter_glossy;
    }
    if (rough_events > 0 || bs.diffuse) ++rough_events;
    camera = false;
    ++bounce;
    ray = spawn(s, bs.wi, ray.time);
    if (!roulette()) break;
  }
  float m = max_comp(indirect + soft);
  if (q.clamp_indirect > 0 && m > q.clamp_indirect) { indirect *= q.clamp_indirect / m; soft *= q.clamp_indirect / m; }
  return direct + indirect;
}

// ---------------------------------------------------------------------------------------------
// Setting up a frame
// ---------------------------------------------------------------------------------------------
inline bool same_camera(const Camera& a, const Camera& b) {
  return a.pos == b.pos && a.target == b.target && a.up == b.up && a.roll == b.roll && a.focal_mm == b.focal_mm &&
         a.fstop == b.fstop && a.focus == b.focus && a.shift.x == b.shift.x && a.shift.y == b.shift.y;
}

inline void prepare(Ctx& c, const RenderJob& job) {
  const Scene& sc = *job.scene;
  c.job = &job;
  c.sc = &sc;
  c.guide = job.mode == Mode::Guide;
  c.caustics = settings().caustics;
  c.blur = !c.guide && job.q.motion_blur && job.shutter_seconds > 0;
  c.aspect = (float)job.width / (float)job.height;
  c.cam0 = job.cam;
  c.cam1 = job.cam_end;
  if (!job.q.depth_of_field || c.guide) c.cam0.fstop = c.cam1.fstop = 0;
  c.cam_moves = c.blur && !same_camera(c.cam0, c.cam1);
  c.pixel_angle = job.cam.hfov() / (float)job.width;

  std::vector<std::shared_ptr<MeshAccel>> acc(sc.meshes.size());
  std::vector<Ref> refs;
  Aabb world;
  for (size_t i = 0; i < sc.objects.size(); ++i) {
    const Object& o = sc.objects[i];
    if (!o.visible || o.mesh < 0 || (size_t)o.mesh >= sc.meshes.size() || !sc.meshes[(size_t)o.mesh]) continue;
    if (!acc[(size_t)o.mesh]) acc[(size_t)o.mesh] = mesh_accel(sc.meshes[(size_t)o.mesh]);
    const MeshAccel& a = *acc[(size_t)o.mesh];
    if (a.tris.empty()) continue;
    Inst in;
    in.acc = &a;
    in.mesh = sc.meshes[(size_t)o.mesh].get();
    in.mat = o.material >= 0 && (size_t)o.material < sc.materials.size() ? &sc.materials[(size_t)o.material] : &default_material();
    in.o2w = o.xf; in.o2w1 = o.xf_end; in.w2o = inverse(o.xf);
    in.object = (int)i;
    in.moving = c.blur && o.xf != o.xf_end;
    in.cam_vis = o.camera_visible;
    in.shadow = o.casts_shadow;
    if (!c.guide) {
      const Material& m = *in.mat;
      in.cull = !m.two_sided && m.transmission <= 0;
      in.filter = m.opacity < 1 || (m.transmission > 0 && m.metallic < 1 && (m.thin || !c.caustics));
    }
    Aabb b = xf_aabb(o.xf, a.box);
    if (in.moving) b.grow(xf_aabb(o.xf_end, a.box));
    if (!is_finite(b.lo) || !is_finite(b.hi)) continue;
    refs.push_back({b.lo, b.hi, (uint32_t)c.insts.size()});
    world.grow(b);
    c.insts.push_back(in);
  }
  c.tlas = build_tree(refs, 1);
  c.tlas_ids.resize(refs.size());
  for (size_t i = 0; i < refs.size(); ++i) c.tlas_ids[i] = refs[i].id;
  c.keep = std::move(acc);
  trim_cache();
  c.inst_light.assign(c.insts.size(), -1);
  if (c.guide) return;

  for (const Implicit& im : sc.implicits) if (!im.bounds.empty()) world.grow(im.bounds);
  for (const Volume& v : sc.volumes) if (!v.bounds.empty()) world.grow(v.bounds);
  world.grow(job.cam.pos);
  c.far = std::max(10.0f, 2.0f * length(world.size()));

  for (const Light& L : sc.lights) {
    if (!L.on || !(L.intensity > 0)) continue;
    LightRec r;
    r.kind = (int)L.kind;
    r.visible = L.visible;
    r.pos = L.pos;
    Vec3 col = vmax(L.color, Vec3(0)) * L.intensity;
    r.color = col;
    r.lum = luminance(col);
    if (L.kind == Light::Sun) {
      r.n = -normalize(L.dir);
      if (length2(r.n) == 0) continue;
      float a = clampf(L.radius, 0.0f, 1.5f);
      r.delta = a < 1e-5f;
      r.omc = 2 * sqr(std::sin(a * 0.5f));
      if (!r.delta) r.color = col / (PI * sqr(std::sin(a)));
    } else if (L.kind == Light::Point || L.kind == Light::Spot) {
      r.radius = std::max(L.radius, 0.0f);
      r.delta = r.radius < 1e-6f;
      r.spot = L.kind == Light::Spot;
      r.axis = normalize(L.dir);
      float outer = clampf(L.cone_outer, 1e-3f, PI), inner = clampf(L.cone_inner, 0.0f, outer);
      r.cos_in = std::cos(inner); r.cos_out = std::cos(outer);
    } else if (L.kind == Light::Quad) {
      Vec3 nn = cross(L.u, L.v);
      float len = length(nn);
      if (!(len > 0)) continue;
      r.n = dot(nn, L.dir) < 0 ? nn / -len : nn / len;
      r.u = L.u; r.v = L.v;
      r.area = 4 * len;
      r.lum *= r.area;
    } else {
      r.n = normalize(L.dir);
      if (length2(r.n) == 0 || !(L.radius > 0)) continue;
      Onb f(r.n);
      r.u = f.t; r.v = f.b;
      r.radius = L.radius;
      r.area = PI * L.radius * L.radius;
      r.lum *= r.area;
    }
    if (!(r.lum > 0)) continue;
    int k = (int)c.lights.size();
    c.lights.push_back(r);
    if (L.kind == Light::Sun) { if (!r.delta) c.suns.push_back(k); }
    else if (!r.delta) c.shapes.push_back(k);
  }

  const Sky& sky = sc.sky;
  if (sky.kind != Sky::Black && sky.strength > 0) {
    if (sky.kind == Sky::Physical) {
      c.day.init(sky);
      if (max_comp(c.day.sun_irradiance) > 0) {
        LightRec r;
        r.kind = (int)Light::Sun;
        r.n = c.day.sun;
        const float a = 0.00465f;
        r.omc = 2 * sqr(std::sin(a * 0.5f));
        r.color = c.day.sun_irradiance / (PI * sqr(std::sin(a)));
        r.lum = luminance(c.day.sun_irradiance);
        r.visible = sky.camera_visible;
        c.suns.push_back((int)c.lights.size());
        c.lights.push_back(r);
      }
    }
    SkyDist& d = c.skyd;
    bool map = sky.kind == Sky::Map && sky.map && !sky.map->empty() && sky.map->c >= 3;
    d.w = map ? std::min(sky.map->w, 2048) : 64;
    d.h = map ? std::min(sky.map->h, 1024) : 32;
    d.f.assign((size_t)d.w * d.h, 0.0f);
    if (map) {
      // Each cell takes its brightest texel, then half of the brightest cell beside it: the map is
      // read with bilinear blending, so a bright texel (a sun) spills into its neighbours, and a
      // cell that held only their average would be chosen far too seldom for the light it sends.
      const Image& im = *sky.map;
      std::vector<float> top((size_t)d.w * d.h, 0.0f);
      for (int y = 0; y < im.h; ++y) {
        float* row = &top[(size_t)((int64_t)y * d.h / im.h) * d.w];
        for (int x = 0; x < im.w; ++x) {
          float l = luminance(im.rgb(x, y)) * sky.strength;
          float& cell = row[(size_t)((int64_t)x * d.w / im.w)];
          if (std::isfinite(l) && l > cell) cell = l;
        }
      }
      for (int y = 0; y < d.h; ++y)
        for (int x = 0; x < d.w; ++x) {
          float near = 0;
          for (int dy = -1; dy <= 1; ++dy)
            for (int dx = -1; dx <= 1; ++dx)
              near = std::max(near, top[(size_t)clampi(y + dy, 0, d.h - 1) * d.w + (size_t)((x + dx + d.w) % d.w)]);
          d.f[(size_t)y * d.w + x] = std::max(top[(size_t)y * d.w + x], 0.5f * near);
        }
    } else {
      for (int y = 0; y < d.h; ++y)
        for (int x = 0; x < d.w; ++x)
          d.f[(size_t)y * d.w + x] = luminance(sky_radiance(c, sky_direction(sky, ((float)x + 0.5f) / (float)d.w, ((float)y + 0.5f) / (float)d.h)));
    }
    double sum = 0, wsum = 0;
    for (int y = 0; y < d.h; ++y) {
      double st = std::sin(PI * ((double)y + 0.5) / d.h);
      for (int x = 0; x < d.w; ++x) { sum += d.f[(size_t)y * d.w + x] * st; wsum += st; }
    }
    float mean = (float)(sum / wsum);
    if (mean > 0) {
      for (int y = 0; y < d.h; ++y) {
        float st = std::sin(PI * ((float)y + 0.5f) / (float)d.h);
        for (int x = 0; x < d.w; ++x) d.f[(size_t)y * d.w + x] = (d.f[(size_t)y * d.w + x] + 0.05f * mean) * st;
      }
      d.build();
      LightRec r;
      r.kind = KSky;
      r.lum = PI * mean;
      c.sky_light = (int)c.lights.size();
      c.lights.push_back(r);
    }
  }

  // Objects whose material emits become lights that can be sampled.
  for (size_t i = 0; i < c.insts.size(); ++i) {
    const Inst& in = c.insts[i];
    const Material& m = *in.mat;
    if (!(max_comp(m.emission) > 0)) continue;
    MeshAccel& a = const_cast<MeshAccel&>(*in.acc);  // owned by c.keep; the table is added under the cache lock
    {
      std::lock_guard<std::mutex> lock(accel_cache().mu);
      if (a.area_cdf.empty()) {
        const Mesh& mesh = *in.mesh;
        size_t nt = mesh.idx.size() / 3, nv = mesh.p.size();
        a.area_cdf.resize(nt);
        double run = 0;
        for (size_t t = 0; t < nt; ++t) {
          uint32_t i0 = mesh.idx[3 * t], i1 = mesh.idx[3 * t + 1], i2 = mesh.idx[3 * t + 2];
          if (i0 < nv && i1 < nv && i2 < nv) {
            float ar = 0.5f * length(cross(mesh.p[i1] - mesh.p[i0], mesh.p[i2] - mesh.p[i0]));
            if (std::isfinite(ar)) run += ar;
          }
          a.area_cdf[t] = (float)run;
        }
        a.area_total = (float)run;
      }
    }
    if (!(a.area_total > 0)) continue;
    LightRec r;
    r.kind = KMesh;
    r.inst = (int)i;
    r.two_sided = m.two_sided;
    r.pos = xf_aabb(in.o2w, a.box).centre();
    const float (*M)[4] = in.o2w.m;
    float det = M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0]) +
                M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]);
    r.area = a.area_total * std::pow(std::fabs(det), 2.0f / 3.0f);
    r.lum = luminance(m.emission) * r.area;
    if (!(r.lum > 0)) continue;
    c.inst_light[i] = (int)c.lights.size();
    c.lights.push_back(r);
  }
  for (size_t i = 0; i < sc.volumes.size(); ++i) {
    const Volume& v = sc.volumes[i];
    if (v.visible && v.density && v.density_max * v.density_scale > 0 && !v.bounds.empty()) c.vols.push_back((int)i);
  }
  c.fog = sc.fog.density > 0;
  if (c.fog) {
    for (size_t k = 0; k < c.lights.size(); ++k) {
      int kind = c.lights[k].kind;
      if (kind == (int)Light::Sun || kind == KSky) continue;
      c.local.push_back((int)k);
      c.local_lum += c.lights[k].lum;
    }
    if (c.local.size() > 16 || !(c.local_lum > 0)) { c.local.clear(); c.local_lum = 0; }
  }
}

// ---------------------------------------------------------------------------------------------
// Filling the frame
// ---------------------------------------------------------------------------------------------
// The ray through a pixel's centre at shutter open gives depth, id and motion.
inline void centre_ray(const Ctx& c, int x, int y, Frame& out, Hit& h, Ray& r) {
  float fw = (float)out.w, fh = (float)out.h;
  float fx = ((float)x + 0.5f) / fw, fy = ((float)y + 0.5f) / fh;
  r = c.cam0.ray(fx, fy, c.aspect);
  r.time = 0;
  closest(c, r, h, true);
  bool still = same_camera(c.job->cam, c.job->cam_end);
  Vec3 p1;
  if (h.inst >= 0) {
    const Inst& in = c.insts[(size_t)h.inst];
    const Mesh& m = *in.mesh;
    Vec3 a = m.p[m.idx[3 * (size_t)h.tri]], b = m.p[m.idx[3 * (size_t)h.tri + 1]], cc = m.p[m.idx[3 * (size_t)h.tri + 2]];
    const Vec3 local = a + (b - a) * h.u + (cc - a) * h.v;
    p1 = xf_point(in.o2w1, local);
    // The weights of a hit within a triangle are badly conditioned on a sliver (the fan that caps a
    // rounded strip is a thousand times longer than wide), and a point rebuilt from them can lie
    // millimetres from where the ray met the surface. On a floor that stands still that read as up
    // to 27 pixels of motion. The distance along the ray has no such trouble, so where the two
    // disagree the point is taken from the ray. Where they agree nothing changes.
    {
      const Vec3 on_ray = r.at(h.t);
      const bool rigid = in.o2w == in.o2w1;
      const Vec3 from_weights = rigid ? p1 : xf_point(in.o2w, local);
      if (length2(from_weights - on_ray) > 1e-10f * h.t * h.t)
        p1 = rigid ? on_ray : xf_point(in.o2w1, xf_point(affine_inverse(in.o2w), on_ray));
    }
    still = still && in.o2w == in.o2w1;
    out.id.at(x, y) = (float)(in.object + 1);
    out.depth.at(x, y) = h.t;
  } else if (h.implicit >= 0) {
    p1 = r.at(h.t);
    out.id.at(x, y) = (float)(c.sc->objects.size() + (size_t)h.implicit + 1);
    out.depth.at(x, y) = h.t;
  } else {
    p1 = c.job->cam_end.pos + r.d * 1e6f;
  }
  Vec2 f1;
  float* mv = out.motion.px(x, y);
  mv[0] = mv[1] = 0;
  if (!still && c.job->cam_end.project(p1, c.aspect, f1)) { mv[0] = (fx - f1.x) * fw; mv[1] = (fy - f1.y) * fh; }
}

// One guide sample, as sketch.h defines it: the key colour, shaded by the fixed guide light and
// its shadow unless the style is Flat.
inline Vec3 guide_color(const Ctx& c, const Ray& r, const Hit& h, bool flat, Vec3& albedo, Vec3& normal, uint64_t& rays, Rng& rng) {
  const Sky& sky = c.sc->sky;
  if (!h.found()) {
    Vec3 key = sky.camera_visible ? (r.d.y >= 0 ? sketch::guide_sky_color() : sketch::guide_ground_color()) : sky.backdrop;
    albedo = srgb_decode(key);
    normal = Vec3(0);
    return albedo;
  }
  SurfPt s;
  surface_at(c, r, h, 0.0f, false, s);
  Vec3 key = h.inst >= 0 ? c.sc->objects[(size_t)s.object].guide_color : c.sc->implicits[(size_t)h.implicit].guide_color;
  Vec3 base = key.x >= 0 ? srgb_decode(key) : s.mat->base_color;
  albedo = base;
  normal = s.ns;
  if (flat) return base;
  Vec3 l = sketch::guide_light();
  float f = lerp(sketch::guide_dark, 1.0f, 0.5f + 0.5f * dot(s.ns, l));
  if (dot(s.ng, l) > 0) {
    Ray sr;
    sr.o = s.p + s.ng * (1e-3f + 1e-4f * h.t);
    sr.d = l;
    bool bent;
    ++rays;
    if (!(max_comp(transmittance(c, sr, rng, bent)) > 0)) f *= sketch::guide_shadow;
  }
  return base * f;
}

inline void render_guide(const Ctx& c, Frame& out) {
  const RenderJob& job = *c.job;
  bool flat = settings().guide_style == GuideStyle::Flat;
  int grid = (flat && !settings().flat_aa) ? 1 : (job.q.spp >= 4 ? 2 : 1);
  std::atomic<uint64_t> total{0};
  parallel_for(0, job.height, [&](int y, int) {
    uint64_t rays = 0;
    Rng rng(1);
    for (int x = 0; x < job.width; ++x) {
      Hit h;
      Ray r;
      centre_ray(c, x, y, out, h, r);
      ++rays;
      Vec3 albedo, normal;
      Vec3 color = guide_color(c, r, h, flat, albedo, normal, rays, rng);
      if (grid > 1) {
        Vec3 q[4], a2, n2;
        for (int k = 0; k < 4; ++k) {
          float sx = ((float)x + ((float)(k & 1) + 0.5f) / 2.0f) / (float)job.width;
          float sy = ((float)y + ((float)(k >> 1) + 0.5f) / 2.0f) / (float)job.height;
          Ray rs = c.cam0.ray(sx, sy, c.aspect);
          Hit hs;
          closest(c, rs, hs, true);
          ++rays;
          q[k] = guide_color(c, rs, hs, flat, a2, n2, rays, rng);
        }
        color = ((q[0] + q[1]) + (q[2] + q[3])) * 0.25f;
      }
      out.color.set(x, y, color); out.half_a.set(x, y, color); out.half_b.set(x, y, color);
      out.albedo.set(x, y, albedo); out.normal.set(x, y, normal);
    }
    total += rays;
  }, 4);
  out.rays = total;
}

// A point on the lens: a disc, or a polygon with the given number of blades. Uniform by area.
inline Vec2 sample_aperture(Vec2 u, int blades) {
  if (blades < 3) return sample_disk(u);
  float k = u.x * (float)blades;
  int i = std::min(blades - 1, (int)k);
  float a = k - (float)i, a0 = TAU * (float)i / (float)blades + 0.3f, a1 = TAU * (float)(i + 1) / (float)blades + 0.3f;
  float s = std::sqrt(u.y);
  return (Vec2(std::cos(a0), std::sin(a0)) * (1 - a) + Vec2(std::cos(a1), std::sin(a1)) * a) * s;
}

// Hands each pixel's set-aside light to the pixels around it that show the same object, with a
// tent-shaped weight. The sum over the picture does not change. Pixels with no object (sky, and
// smoke in front of it) keep theirs, because sky and smoke cannot be told apart here and a
// cloud's light must not leak onto the sky. Runs on one thread, in pixel order, so the result
// does not depend on the thread count.
inline void share_excess(Frame& out, const Image& over_a, const Image& over_b, const std::vector<int>& count) {
  int w = out.w, h = out.h;
  int R = clampi((w + 60) / 120, 4, 12);
  std::vector<float> tent((size_t)(2 * R + 1));
  for (int i = -R; i <= R; ++i) tent[(size_t)(i + R)] = (float)(R + 1 - std::abs(i));
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) {
      Vec3 ea = over_a.rgb(x, y), eb = over_b.rgb(x, y);
      if (!(max_comp(ea + eb) > 0)) continue;
      int n = std::max(1, count[(size_t)y * w + x]), na = (n + 1) / 2, nb = n / 2;
      Vec3 ec = (ea + eb) / (float)n;
      ea = ea / (float)na;
      eb = nb > 0 ? eb / (float)nb : ea;
      float id = out.id.at(x, y);
      if (id == 0.0f) {
        out.color.add(x, y, ec); out.half_a.add(x, y, ea); out.half_b.add(x, y, eb);
        continue;
      }
      int x0 = std::max(0, x - R), x1 = std::min(w - 1, x + R), y0 = std::max(0, y - R), y1 = std::min(h - 1, y + R);
      float sum = 0;
      for (int yy = y0; yy <= y1; ++yy)
        for (int xx = x0; xx <= x1; ++xx)
          if (out.id.at(xx, yy) == id) sum += tent[(size_t)(xx - x + R)] * tent[(size_t)(yy - y + R)];
      float inv = 1.0f / sum;  // the pixel itself always counts, so sum > 0
      for (int yy = y0; yy <= y1; ++yy)
        for (int xx = x0; xx <= x1; ++xx) {
          if (out.id.at(xx, yy) != id) continue;
          float k = tent[(size_t)(xx - x + R)] * tent[(size_t)(yy - y + R)] * inv;
          out.color.add(xx, yy, ec * k); out.half_a.add(xx, yy, ea * k); out.half_b.add(xx, yy, eb * k);
        }
    }
}

inline void render_paths(const Ctx& c, Frame& out) {
  const RenderJob& job = *c.job;
  const Quality& q = job.q;
  const Tables& T = tables();
  int w = job.width, h = job.height, spp = std::max(1, q.spp);
  float fw = std::max(0.01f, settings().filter_width);
  size_t np = (size_t)w * h;
  std::vector<uint8_t> active(np, 1);
  std::vector<int> count(np, 0);
  std::atomic<uint64_t> total{0};
  // Rare bright samples of twice-bounced light: the part a pixel may not keep collects here, by
  // half, and is shared among neighbouring pixels once every sample is in.
  float share = std::max(0.0f, settings().firefly);
  Image over_a, over_b;
  if (share > 0) { over_a.resize(w, h, 3); over_b.resize(w, h, 3); }
  // Even samples collect in half_a and odd ones in half_b; they are divided at the end.
  // One pass gives every active pixel its samples number `from` up to `to`.
  auto pass = [&](int from, int to) {
    parallel_for(0, h, [&](int y, int) {
      uint64_t rays = 0;
      int batch = to - from;
      std::vector<Vec3> plain((size_t)batch), soft((size_t)batch);
      for (int x = 0; x < w; ++x) {
        size_t pi = (size_t)y * w + x;
        if (from == 0) {
          Hit hc;
          Ray rc;
          centre_ray(c, x, y, out, hc, rc);
          ++rays;
        }
        if (!active[pi]) continue;
        Vec3 sa(0), sb(0), alb(0), nrm(0), oa(0), ob(0);
        uint32_t pseed = hash4(job.seed, (uint32_t)job.frame, (uint32_t)pi, 0x7f4a7c15u);
        for (int s = from; s < to; ++s) {
          Sampler sm;
          sm.seed = pseed;
          sm.index = (uint32_t)s;
          sm.rng = rng_for(job.seed, (uint32_t)job.frame, (uint32_t)pi, (uint32_t)s + 1u);
          Vec2 uf = sm.next2(), ul = sm.next2(), ut = sm.next2();
          float fx = ((float)x + 0.5f + T.filter(uf.x) * fw) / (float)w, fy = ((float)y + 0.5f + T.filter(uf.y) * fw) / (float)h;
          float time = c.blur ? ut.x : 0.0f;
          Camera moved;
          const Camera* cam = &c.cam0;
          if (c.cam_moves) { moved = lerp(c.cam0, c.cam1, time); cam = &moved; }
          Vec2 lens(0, 0);
          if (cam->fstop > 0) lens = sample_aperture(ul, cam->blades);
          Ray r = cam->ray(fx, fy, c.aspect, lens);
          r.time = time;
          Vec3 a(0), n(0), sf(0);
          Vec3 L = trace_path(c, r, sm, rays, a, n, sf);
          plain[(size_t)(s - from)] = is_finite(L) ? vmax(L, Vec3(0)) : Vec3(0);
          soft[(size_t)(s - from)] = is_finite(sf) ? vmax(sf, Vec3(0)) : Vec3(0);
          alb += a; nrm += n;
        }
        // The most one sample of soft light may add: `share` of the pixel's level, measured with
        // the bright samples already held to the cap, so a few rounds settle it.
        float cap = INF;
        if (share > 0)
          for (int round = 0; round < 5; ++round) {
            float level = 0;
            for (int k = 0; k < batch; ++k) {
              float ms = max_comp(soft[(size_t)k]);
              level += luminance(plain[(size_t)k]) + luminance(soft[(size_t)k]) * (ms > cap ? cap / ms : 1.0f);
            }
            cap = share * (float)(count[pi] + batch) * (level / (float)batch + 0.004f);
          }
        for (int k = 0; k < batch; ++k) {
          Vec3 kept = soft[(size_t)k], over(0);
          float ms = max_comp(kept);
          if (ms > cap) { over = kept * (1.0f - cap / ms); kept = kept * (cap / ms); }
          Vec3 L = plain[(size_t)k] + kept;
          if ((from + k) & 1) { sb += L; ob += over; } else { sa += L; oa += over; }
        }
        if (max_comp(oa + ob) > 0) { over_a.add(x, y, oa); over_b.add(x, y, ob); }
        out.half_a.add(x, y, sa); out.half_b.add(x, y, sb);
        out.albedo.add(x, y, alb); out.normal.add(x, y, nrm);
        count[pi] += batch;
      }
      total += rays;
    }, 1);
  };
  int from = 0, to = q.adaptive ? std::min(spp, std::max(2, q.min_spp + (q.min_spp & 1))) : spp;
  while (from < spp) {
    pass(from, to);
    from = to;
    if (from >= spp) break;
    // Adaptive sampling: the two half images disagree where the pixel is still noisy. Half their
    // difference estimates the error of the pixel; one pixel's estimate is itself noisy, so a
    // pixel goes on while the average over it and its eight neighbours is above the target, or
    // while its own estimate is far above it (one stray bright sample among clean neighbours).
    std::vector<float> err(np, 0.0f);
    for (size_t i = 0; i < np; ++i) {
      int n = count[i], na = (n + 1) / 2, nb = n / 2;
      const float* pa = &out.half_a.d[i * 3];
      const float* pb = &out.half_b.d[i * 3];
      Vec3 A = Vec3(pa[0], pa[1], pa[2]) / (float)na, B = Vec3(pb[0], pb[1], pb[2]) / (float)std::max(1, nb);
      Vec3 dv = vabs(A - B);
      err[i] = 0.5f * (dv.x + dv.y + dv.z) / 3.0f / (luminance((A + B) * 0.5f) + 0.05f);
    }
    bool any = false;
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) {
        float sum = 0;
        int n = 0;
        for (int dy = -1; dy <= 1; ++dy)
          for (int dx = -1; dx <= 1; ++dx) {
            int xx = x + dx, yy = y + dy;
            if (xx >= 0 && yy >= 0 && xx < w && yy < h) { sum += err[(size_t)yy * w + xx]; ++n; }
          }
        uint8_t on = sum > q.noise_target * (float)n || err[(size_t)y * w + x] > 2.5f * q.noise_target;
        active[(size_t)y * w + x] = on;
        any = any || on;
      }
    if (!any) break;
    to = std::min(spp, from * 2);
  }
  // Streaks. Where motion blur or a lens out of focus mixed two surfaces in a pixel, and on an
  // object in flight, no neighbouring frame can lend its samples (temporal.h), and the mix is the
  // noisiest thing in the picture: a pixel that the ball covered for a third of the exposure is
  // black in a third of its samples. Those pixels go on to `streak` times the samples. Their
  // numbers follow on from spp, so no sample is drawn twice and every other pixel keeps its bytes.
  int streak_spp = c.blur && q.streak > 1 ? (int)std::lround((double)spp * (double)q.streak) : spp;
  if (streak_spp > spp) {
    Image trail;
    std::vector<char> moving(c.sc->objects.size(), 0);
    for (const Inst& in : c.insts)
      if (in.object >= 0 && (size_t)in.object < moving.size() && !(in.o2w == in.o2w1)) moving[(size_t)in.object] = 1;
    temporal::mark_trails(out, q.streak_px, trail, &c.cam0, &moving);
    bool any = false;
    for (size_t i = 0; i < np; ++i) {
      active[i] = trail.d[i] > 0 ? 1 : 0;
      any = any || active[i];
    }
    if (any) pass(spp, streak_spp);
  }
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      size_t pi = (size_t)y * w + x;
      int n = std::max(1, count[pi]), na = (n + 1) / 2, nb = n / 2;
      Vec3 sa = out.half_a.rgb(x, y), sb = out.half_b.rgb(x, y);
      out.color.set(x, y, (sa + sb) / (float)n);
      out.half_a.set(x, y, sa / (float)na);
      out.half_b.set(x, y, nb > 0 ? sb / (float)nb : sa / (float)na);
      out.albedo.set(x, y, out.albedo.rgb(x, y) / (float)n);
      out.normal.set(x, y, out.normal.rgb(x, y) / (float)n);
    }
  }, 16);
  if (share > 0) share_excess(out, over_a, over_b, count);
  out.rays = total;
}

}  // namespace rt

// Renders one frame. Fills every buffer of `out`; the same job gives the same bytes on any
// number of threads.
inline void render_frame(const RenderJob& job, Frame& out) {
  Timer timer;
  out.alloc(std::max(0, job.width), std::max(0, job.height));
  out.rays = 0;
  out.seconds = 0;
  if (!job.scene || job.width <= 0 || job.height <= 0) return;
  rt::Ctx c;
  rt::prepare(c, job);
  if (c.guide) rt::render_guide(c, out);
  else rt::render_paths(c, out);
  out.seconds = timer.seconds();
}

}  // namespace lk
