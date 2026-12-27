// Leonardo film kit · scene.h
// The shared description of a shot: meshes, materials, objects, lights, sky, fog, camera, and the
// contract between a film and whatever renders it. Every other module reads or writes these types,
// so fields are added here, never renamed.
#pragma once

#include "core.h"

namespace lk {

// ---------------------------------------------------------------------------------------------
// Meshes
// ---------------------------------------------------------------------------------------------
// Indexed triangles. Counter-clockwise triangles face outward. Normals are optional; a mesh without
// them is shaded flat.
struct Mesh {
  std::vector<Vec3> p;         // positions
  std::vector<Vec3> n;         // per-vertex normals, same length as p, or empty
  std::vector<Vec2> uv;        // per-vertex texture coordinates, same length as p, or empty
  std::vector<uint32_t> idx;   // three indices per triangle
  uint64_t version = 0;        // bump after changing vertices so cached acceleration data is rebuilt

  int tris() const { return (int)(idx.size() / 3); }
  Aabb bounds() const {
    Aabb b;
    for (const Vec3& v : p) b.grow(v);
    return b;
  }
  // Bake a transform into the vertices.
  void transform(const Mat4& M) {
    Mat4 inv = inverse(M);
    for (Vec3& v : p) v = xf_point(M, v);
    for (Vec3& v : n) v = normalize(xf_normal(inv, v));
    ++version;
  }
  // Add another mesh, optionally transformed. A mesh with normals and one without cannot be mixed;
  // normals are recomputed for the part that lacks them.
  void append(const Mesh& o, const Mat4& M = Mat4::identity()) {
    if (o.p.empty()) return;
    if (!p.empty() && n.empty() && !o.n.empty()) compute_normals();
    uint32_t base = (uint32_t)p.size();
    Mat4 inv = inverse(M);
    Mesh src = o;
    if (src.n.empty() && (!n.empty() || p.empty())) src.compute_normals();
    for (const Vec3& v : src.p) p.push_back(xf_point(M, v));
    for (const Vec3& v : src.n) n.push_back(normalize(xf_normal(inv, v)));
    bool want_uv = !uv.empty() || (base == 0 && !src.uv.empty());
    if (want_uv) {
      uv.resize(base, Vec2(0, 0));
      for (size_t i = 0; i < src.p.size(); ++i) uv.push_back(i < src.uv.size() ? src.uv[i] : Vec2(0, 0));
    }
    for (uint32_t i : src.idx) idx.push_back(base + i);
    ++version;
  }
  // Smooth normals: each vertex gets the area-weighted average of the faces that share its index.
  void compute_normals() {
    n.assign(p.size(), Vec3(0));
    for (size_t i = 0; i + 2 < idx.size(); i += 3) {
      Vec3 a = p[idx[i]], b = p[idx[i + 1]], c = p[idx[i + 2]];
      Vec3 fn = cross(b - a, c - a);
      n[idx[i]] += fn; n[idx[i + 1]] += fn; n[idx[i + 2]] += fn;
    }
    for (Vec3& v : n) v = length2(v) > 0 ? normalize(v) : Vec3(0, 1, 0);
    ++version;
  }
  // Give every triangle its own three vertices and its face normal, for hard-edged shading.
  void flat() {
    Mesh m;
    m.p.reserve(idx.size());
    for (size_t i = 0; i + 2 < idx.size(); i += 3) {
      Vec3 a = p[idx[i]], b = p[idx[i + 1]], c = p[idx[i + 2]];
      Vec3 fn = normalize(cross(b - a, c - a));
      for (int k = 0; k < 3; ++k) {
        m.p.push_back(p[idx[i + k]]);
        m.n.push_back(fn);
        if (!uv.empty()) m.uv.push_back(uv[idx[i + k]]);
        m.idx.push_back((uint32_t)m.p.size() - 1);
      }
    }
    m.version = version + 1;
    *this = std::move(m);
  }
  // Turn the surface inside out.
  void flip() {
    for (size_t i = 0; i + 2 < idx.size(); i += 3) std::swap(idx[i + 1], idx[i + 2]);
    for (Vec3& v : n) v = -v;
    ++version;
  }
};

// Basic shapes, centred on the origin unless noted, with normals and texture coordinates.
namespace shape {

// A box with the given half sizes. Hard edges.
inline Mesh box(Vec3 half) {
  Mesh m;
  const Vec3 N[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
  const Vec3 U[6] = {{0, 0, -1}, {0, 0, 1}, {1, 0, 0}, {1, 0, 0}, {1, 0, 0}, {-1, 0, 0}};
  const Vec3 V[6] = {{0, 1, 0}, {0, 1, 0}, {0, 0, -1}, {0, 0, 1}, {0, 1, 0}, {0, 1, 0}};
  for (int f = 0; f < 6; ++f) {
    Vec3 c = N[f] * half, u = U[f] * half, v = V[f] * half;
    uint32_t b = (uint32_t)m.p.size();
    m.p.push_back(c - u - v); m.p.push_back(c + u - v); m.p.push_back(c + u + v); m.p.push_back(c - u + v);
    for (int k = 0; k < 4; ++k) m.n.push_back(N[f]);
    m.uv.push_back({0, 1}); m.uv.push_back({1, 1}); m.uv.push_back({1, 0}); m.uv.push_back({0, 0});
    const uint32_t q[6] = {0, 1, 2, 0, 2, 3};
    for (uint32_t k : q) m.idx.push_back(b + k);
  }
  return m;
}
inline Mesh box(float hx, float hy, float hz) { return box(Vec3(hx, hy, hz)); }

// A flat grid in the XZ plane facing +Y, size sx by sz, with nx by nz cells.
inline Mesh plane(float sx, float sz, int nx = 1, int nz = 1) {
  Mesh m;
  nx = std::max(1, nx); nz = std::max(1, nz);
  for (int j = 0; j <= nz; ++j)
    for (int i = 0; i <= nx; ++i) {
      float u = (float)i / nx, v = (float)j / nz;
      m.p.push_back({(u - 0.5f) * sx, 0, (v - 0.5f) * sz});
      m.n.push_back({0, 1, 0});
      m.uv.push_back({u, v});
    }
  for (int j = 0; j < nz; ++j)
    for (int i = 0; i < nx; ++i) {
      uint32_t a = (uint32_t)(j * (nx + 1) + i), b = a + 1, c = a + (uint32_t)(nx + 1), d = c + 1;
      m.idx.insert(m.idx.end(), {a, c, b, b, c, d});
    }
  return m;
}

// A surface y = f(x, z) over a grid of size sx by sz, with smooth normals.
template <class F> inline Mesh heightfield(float sx, float sz, int nx, int nz, F&& f) {
  Mesh m = plane(sx, sz, nx, nz);
  for (Vec3& v : m.p) v.y = f(v.x, v.z);
  m.compute_normals();
  return m;
}

inline Mesh sphere(float r, int seg = 64, int rings = 32) {
  Mesh m;
  for (int i = 0; i <= rings; ++i) {
    float th = PI * (float)i / rings;
    for (int j = 0; j <= seg; ++j) {
      float ph = TAU * (float)j / seg;
      Vec3 d(std::sin(th) * std::cos(ph), std::cos(th), std::sin(th) * std::sin(ph));
      m.p.push_back(d * r);
      m.n.push_back(d);
      m.uv.push_back({(float)j / seg, (float)i / rings});
    }
  }
  for (int i = 0; i < rings; ++i)
    for (int j = 0; j < seg; ++j) {
      uint32_t a = (uint32_t)(i * (seg + 1) + j), d = a + 1, b = a + (uint32_t)(seg + 1), c = b + 1;
      if (i > 0) m.idx.insert(m.idx.end(), {a, d, b});
      if (i < rings - 1) m.idx.insert(m.idx.end(), {d, c, b});
    }
  return m;
}

// A disc in the XZ plane facing +Y.
inline Mesh disk(float r, int seg = 48) {
  Mesh m;
  m.p.push_back({0, 0, 0}); m.n.push_back({0, 1, 0}); m.uv.push_back({0.5f, 0.5f});
  for (int j = 0; j <= seg; ++j) {
    float ph = TAU * (float)j / seg;
    m.p.push_back({r * std::cos(ph), 0, r * std::sin(ph)});
    m.n.push_back({0, 1, 0});
    m.uv.push_back({0.5f + 0.5f * std::cos(ph), 0.5f + 0.5f * std::sin(ph)});
  }
  for (int j = 0; j < seg; ++j) m.idx.insert(m.idx.end(), {0u, (uint32_t)(j + 2), (uint32_t)(j + 1)});
  return m;
}

// A surface of revolution about the Y axis. The profile is a list of (radius, y) points running from
// the bottom to the top. Repeat a point to make a hard edge.
inline Mesh lathe(const std::vector<Vec2>& profile, int seg = 48) {
  Mesh m;
  int n = (int)profile.size();
  if (n < 2) return m;
  std::vector<Vec2> nrm((size_t)n, Vec2(0, 0));
  for (int k = 0; k < n; ++k) {
    Vec2 acc(0, 0);
    if (k > 0) { Vec2 t = profile[k] - profile[k - 1]; if (length(t) > 1e-9f) acc += normalize(Vec2(t.y, -t.x)); }
    if (k < n - 1) { Vec2 t = profile[k + 1] - profile[k]; if (length(t) > 1e-9f) acc += normalize(Vec2(t.y, -t.x)); }
    nrm[(size_t)k] = length(acc) > 0 ? normalize(acc) : Vec2(1, 0);
  }
  // A repeated point keeps the normal of the segment on its own side, which gives the hard edge.
  for (int k = 0; k + 1 < n; ++k)
    if (length(profile[k + 1] - profile[k]) < 1e-9f) {
      if (k > 0) { Vec2 t = profile[k] - profile[k - 1]; if (length(t) > 1e-9f) nrm[(size_t)k] = normalize(Vec2(t.y, -t.x)); }
      if (k + 2 < n) { Vec2 t = profile[k + 2] - profile[k + 1]; if (length(t) > 1e-9f) nrm[(size_t)k + 1] = normalize(Vec2(t.y, -t.x)); }
    }
  for (int k = 0; k < n; ++k)
    for (int j = 0; j <= seg; ++j) {
      float ph = TAU * (float)j / seg, c = std::cos(ph), s = std::sin(ph);
      m.p.push_back({profile[k].x * c, profile[k].y, profile[k].x * s});
      m.n.push_back(normalize(Vec3(nrm[(size_t)k].x * c, nrm[(size_t)k].y, nrm[(size_t)k].x * s)));
      m.uv.push_back({(float)j / seg, 1.0f - (float)k / (n - 1)});
    }
  for (int k = 0; k + 1 < n; ++k) {
    if (length(profile[k + 1] - profile[k]) < 1e-9f) continue;
    for (int j = 0; j < seg; ++j) {
      uint32_t a = (uint32_t)(k * (seg + 1) + j), b = a + (uint32_t)(seg + 1), c = a + 1, d = b + 1;
      if (profile[k].x > 1e-9f) m.idx.insert(m.idx.end(), {a, b, c});
      if (profile[k + 1].x > 1e-9f) m.idx.insert(m.idx.end(), {c, b, d});
    }
  }
  return m;
}

// A cone frustum along Y: radius r0 at the bottom, r1 at the top, height h.
inline Mesh cone(float r0, float r1, float h, int seg = 48, bool caps = true) {
  std::vector<Vec2> prof;
  if (caps && r0 > 0) { prof.push_back({0, -h / 2}); prof.push_back({r0, -h / 2}); }
  prof.push_back({r0, -h / 2});
  prof.push_back({r1, h / 2});
  if (caps && r1 > 0) { prof.push_back({r1, h / 2}); prof.push_back({0, h / 2}); }
  return lathe(prof, seg);
}
inline Mesh cylinder(float r, float h, int seg = 48, bool caps = true) { return cone(r, r, h, seg, caps); }

// A capsule along Y: a cylinder of height h with hemispherical ends of radius r.
inline Mesh capsule(float r, float h, int seg = 32, int rings = 8) {
  std::vector<Vec2> prof;
  for (int i = 0; i <= rings; ++i) {
    float a = -PI / 2 + (PI / 2) * (float)i / rings;
    prof.push_back({r * std::cos(a), -h / 2 + r * std::sin(a)});
  }
  for (int i = 0; i <= rings; ++i) {
    float a = (PI / 2) * (float)i / rings;
    prof.push_back({r * std::cos(a), h / 2 + r * std::sin(a)});
  }
  return lathe(prof, seg);
}

// A torus about the Y axis: ring radius R, tube radius r.
inline Mesh torus(float R, float r, int seg = 64, int ring = 24) {
  Mesh m;
  for (int i = 0; i <= seg; ++i) {
    float ph = TAU * (float)i / seg;
    for (int j = 0; j <= ring; ++j) {
      float ps = TAU * (float)j / ring;
      Vec3 nn(std::cos(ps) * std::cos(ph), std::sin(ps), std::cos(ps) * std::sin(ph));
      m.p.push_back(Vec3(R * std::cos(ph), 0, R * std::sin(ph)) + nn * r);
      m.n.push_back(nn);
      m.uv.push_back({(float)i / seg, (float)j / ring});
    }
  }
  for (int i = 0; i < seg; ++i)
    for (int j = 0; j < ring; ++j) {
      uint32_t a = (uint32_t)(i * (ring + 1) + j), b = a + 1, c = a + (uint32_t)(ring + 1), d = c + 1;
      m.idx.insert(m.idx.end(), {a, b, c, b, d, c});
    }
  return m;
}

// A round tube that follows a path. No end caps.
inline Mesh tube(const std::vector<Vec3>& path, float r, int seg = 16) {
  Mesh m;
  int n = (int)path.size();
  if (n < 2) return m;
  Vec3 t0 = normalize(path[1] - path[0]);
  Vec3 side = normalize(cross(std::fabs(t0.y) < 0.99f ? Vec3(0, 1, 0) : Vec3(1, 0, 0), t0));
  for (int k = 0; k < n; ++k) {
    Vec3 t = normalize((k + 1 < n ? path[k + 1] : path[k]) - (k > 0 ? path[k - 1] : path[k]));
    side = normalize(side - t * dot(side, t));  // carry the frame along without twisting
    Vec3 up = cross(t, side);
    for (int j = 0; j <= seg; ++j) {
      float a = TAU * (float)j / seg;
      Vec3 nn = side * std::cos(a) + up * std::sin(a);
      m.p.push_back(path[k] + nn * r);
      m.n.push_back(nn);
      m.uv.push_back({(float)j / seg, (float)k / (n - 1)});
    }
  }
  for (int k = 0; k + 1 < n; ++k)
    for (int j = 0; j < seg; ++j) {
      uint32_t a = (uint32_t)(k * (seg + 1) + j), b = a + 1, c = a + (uint32_t)(seg + 1), d = c + 1;
      m.idx.insert(m.idx.end(), {a, b, c, b, d, c});
    }
  return m;
}

// A prism: the outline (x, z) is lifted from y = 0 to y = h. The outline may be concave but must not
// cross itself. Hard edges.
inline Mesh extrude(std::vector<Vec2> outline, float h) {
  Mesh m;
  int n = (int)outline.size();
  if (n < 3) return m;
  float area = 0;
  for (int i = 0; i < n; ++i) {
    Vec2 a = outline[i], b = outline[(i + 1) % n];
    area += a.x * b.y - b.x * a.y;
  }
  // Seen from +Y, a positive shoelace sum in (x, z) is clockwise. Work with that winding.
  if (area < 0) std::reverse(outline.begin(), outline.end());
  // Ear clipping of the cap.
  std::vector<int> v((size_t)n);
  for (int i = 0; i < n; ++i) v[(size_t)i] = i;
  std::vector<uint32_t> cap;
  auto crossz = [](Vec2 a, Vec2 b, Vec2 c) { return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x); };
  int guard = 0;
  while (v.size() > 3 && guard++ < 10000) {
    bool clipped = false;
    for (size_t i = 0; i < v.size(); ++i) {
      int ia = v[(i + v.size() - 1) % v.size()], ib = v[i], ic = v[(i + 1) % v.size()];
      Vec2 a = outline[ia], b = outline[ib], c = outline[ic];
      if (crossz(a, b, c) <= 0) continue;
      bool inside = false;
      for (int k : v) {
        if (k == ia || k == ib || k == ic) continue;
        Vec2 q = outline[k];
        if (crossz(a, b, q) >= 0 && crossz(b, c, q) >= 0 && crossz(c, a, q) >= 0) { inside = true; break; }
      }
      if (inside) continue;
      cap.insert(cap.end(), {(uint32_t)ia, (uint32_t)ib, (uint32_t)ic});
      v.erase(v.begin() + (long)i);
      clipped = true;
      break;
    }
    if (!clipped) break;
  }
  if (v.size() == 3) cap.insert(cap.end(), {(uint32_t)v[0], (uint32_t)v[1], (uint32_t)v[2]});
  // Top cap (+Y) and bottom cap (-Y).
  for (int i = 0; i < n; ++i) { m.p.push_back({outline[i].x, h, outline[i].y}); m.n.push_back({0, 1, 0}); }
  for (int i = 0; i < n; ++i) { m.p.push_back({outline[i].x, 0, outline[i].y}); m.n.push_back({0, -1, 0}); }
  for (size_t i = 0; i + 2 < cap.size(); i += 3) {
    m.idx.insert(m.idx.end(), {cap[i], cap[i + 2], cap[i + 1]});
    m.idx.insert(m.idx.end(), {cap[i] + (uint32_t)n, cap[i + 1] + (uint32_t)n, cap[i + 2] + (uint32_t)n});
  }
  // Sides.
  for (int i = 0; i < n; ++i) {
    Vec2 a = outline[i], b = outline[(i + 1) % n];
    Vec3 nn = normalize(Vec3(b.y - a.y, 0, -(b.x - a.x)));
    uint32_t base = (uint32_t)m.p.size();
    m.p.push_back({a.x, 0, a.y}); m.p.push_back({b.x, 0, b.y}); m.p.push_back({b.x, h, b.y}); m.p.push_back({a.x, h, a.y});
    for (int k = 0; k < 4; ++k) m.n.push_back(nn);
    m.idx.insert(m.idx.end(), {base, base + 2, base + 1, base, base + 3, base + 2});
  }
  // Make sure faces point outward whatever the input winding was.
  Vec3 centre = m.bounds().centre();
  int outward = 0, inward = 0;
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 a = m.p[m.idx[i]], b = m.p[m.idx[i + 1]], c = m.p[m.idx[i + 2]];
    (dot(cross(b - a, c - a), (a + b + c) / 3.0f - centre) >= 0 ? outward : inward)++;
  }
  if (inward > outward)
    for (size_t i = 0; i + 2 < m.idx.size(); i += 3) std::swap(m.idx[i + 1], m.idx[i + 2]);
  // Recompute the stored normals from the final winding so they always agree with it.
  for (size_t i = 0; i + 2 < m.idx.size(); i += 3) {
    Vec3 a = m.p[m.idx[i]], b = m.p[m.idx[i + 1]], c = m.p[m.idx[i + 2]];
    Vec3 fn = normalize(cross(b - a, c - a));
    for (int k = 0; k < 3; ++k)
      if (dot(m.n[m.idx[i + k]], fn) < 0) m.n[m.idx[i + k]] = -m.n[m.idx[i + k]];
  }
  return m;
}

}  // namespace shape

// ---------------------------------------------------------------------------------------------
// Materials
// ---------------------------------------------------------------------------------------------
// The surface properties at one point. A material's shader may change any of them.
struct Surface {
  Vec3 base_color{0.8f, 0.8f, 0.8f};
  float metallic = 0;
  float roughness = 0.5f;
  float specular = 0.5f;       // dielectric reflectance at normal incidence is 0.08 * specular
  float transmission = 0;      // 0 opaque, 1 glass
  float ior = 1.5f;
  float clearcoat = 0;
  float clearcoat_roughness = 0.05f;
  float sheen = 0;
  float opacity = 1;           // 0 lets the ray pass straight through
  Vec3 emission{0, 0, 0};      // emitted radiance, scene-linear
  Vec3 normal{0, 1, 0};        // shading normal in world space; a shader may bend it
};

// What a shader is told about the point being shaded.
struct ShadeCtx {
  Vec3 p;           // world position
  Vec3 po;          // position in the object's own space (stays put when the object moves)
  Vec3 ng;          // geometric normal, world space, facing the viewer
  Vec2 uv;          // texture coordinates, (0, 0) if the mesh has none
  Vec3 wo;          // unit vector from the point toward where the ray came from
  double time = 0;  // story time in seconds
  int object = -1;  // index into Scene::objects, or -1 for an implicit surface
  float footprint = 0;  // approximate width of one pixel at this point, in metres, for filtering
};

struct Material {
  std::string name;
  Vec3 base_color{0.8f, 0.8f, 0.8f};
  float metallic = 0;
  float roughness = 0.5f;
  float specular = 0.5f;
  float transmission = 0;
  float ior = 1.5f;
  float clearcoat = 0;
  float clearcoat_roughness = 0.05f;
  float sheen = 0;
  float opacity = 1;
  Vec3 emission{0, 0, 0};
  // Light absorbed inside a transmissive object: the colour that remains after one metre of travel
  // is transmission_color. White means clear.
  Vec3 transmission_color{1, 1, 1};
  bool thin = false;       // a single sheet with no inside, such as a pane or a leaf
  bool two_sided = true;   // shade back faces as if they were front faces
  // Optional. Called at every hit after the fields above have been copied into the surface.
  std::function<void(const ShadeCtx&, Surface&)> shader;

  static Material diffuse(Vec3 color, float roughness = 0.8f) {
    Material m; m.base_color = color; m.roughness = roughness; m.specular = 0.3f; return m;
  }
  static Material plastic(Vec3 color, float roughness = 0.3f) {
    Material m; m.base_color = color; m.roughness = roughness; return m;
  }
  static Material metal(Vec3 color, float roughness = 0.2f) {
    Material m; m.base_color = color; m.metallic = 1; m.roughness = roughness; return m;
  }
  static Material glass(float ior = 1.5f, float roughness = 0.0f, Vec3 tint = Vec3(1)) {
    Material m; m.base_color = Vec3(1); m.transmission = 1; m.ior = ior; m.roughness = roughness;
    m.transmission_color = tint; return m;
  }
  static Material emissive(Vec3 radiance) {
    Material m; m.base_color = Vec3(0); m.emission = radiance; m.specular = 0; return m;
  }
};

// ---------------------------------------------------------------------------------------------
// Objects, lights, sky, fog
// ---------------------------------------------------------------------------------------------
struct Object {
  std::string name;
  int mesh = -1;
  int material = 0;
  Mat4 xf = Mat4::identity();      // object to world at shutter open
  Mat4 xf_end = Mat4::identity();  // object to world at shutter close; the film driver fills this in
  // Flat colour used in guide mode, display-referred 0..1. A negative x means "use the material's base colour".
  Vec3 guide_color{-1, -1, -1};
  bool visible = true;         // false removes the object from the frame entirely
  bool camera_visible = true;  // false hides it from the camera but keeps its shadows and reflections
  bool casts_shadow = true;
  int tag = 0;                 // free for the film to use
};

struct Light {
  enum Kind { Sun, Point, Spot, Quad, Disk };
  Kind kind = Sun;
  std::string name;
  Vec3 color{1, 1, 1};
  // Sun: irradiance on a surface that faces it. Point and Spot: radiant intensity, so a surface at
  // distance d receives intensity / d^2. Quad and Disk: radiance of the emitting face.
  float intensity = 1;
  Vec3 pos{0, 5, 0};
  Vec3 dir{0, -1, 0};        // direction the light travels (Sun, Spot) or the facing of a Quad or Disk
  // Point and Spot: radius of the emitting ball, for soft shadows. Disk: its radius.
  // Sun: angular radius in radians (the real sun is 0.00465).
  float radius = 0;
  Vec3 u{1, 0, 0}, v{0, 0, 1};  // Quad: half edges, so the quad spans pos ± u ± v
  float cone_inner = 0.3f, cone_outer = 0.5f;  // Spot: half angles in radians, full strength inside inner
  bool visible = false;      // whether the camera sees the emitting shape itself
  bool on = true;

  static Light sun(Vec3 travel_dir, Vec3 color, float irradiance, float angular_radius = 0.00465f) {
    Light l; l.kind = Sun; l.dir = normalize(travel_dir); l.color = color; l.intensity = irradiance; l.radius = angular_radius; return l;
  }
  static Light point(Vec3 pos, Vec3 color, float intensity, float radius = 0.05f) {
    Light l; l.kind = Point; l.pos = pos; l.color = color; l.intensity = intensity; l.radius = radius; return l;
  }
  static Light spot(Vec3 pos, Vec3 toward, Vec3 color, float intensity, float inner, float outer, float radius = 0.05f) {
    Light l; l.kind = Spot; l.pos = pos; l.dir = normalize(toward - pos); l.color = color; l.intensity = intensity;
    l.cone_inner = inner; l.cone_outer = outer; l.radius = radius; return l;
  }
  // A rectangular soft box centred at pos, facing `toward`, width by height metres.
  static Light quad(Vec3 pos, Vec3 toward, float width, float height, Vec3 color, float radiance) {
    Light l; l.kind = Quad; l.pos = pos; l.dir = normalize(toward - pos); l.color = color; l.intensity = radiance;
    Vec3 side = cross(std::fabs(l.dir.y) < 0.99f ? Vec3(0, 1, 0) : Vec3(1, 0, 0), l.dir);
    side = normalize(side);
    l.u = side * (width * 0.5f);
    l.v = cross(l.dir, side) * (height * 0.5f);
    return l;
  }
};

struct Sky {
  enum Kind { Black, Uniform, Gradient, Physical, Map, Custom };
  Kind kind = Gradient;
  float strength = 1;
  Vec3 zenith{0.18f, 0.32f, 0.62f};    // Gradient: colour straight up. Uniform uses zenith alone.
  Vec3 horizon{0.72f, 0.80f, 0.90f};   // Gradient: colour at the horizon
  Vec3 ground{0.18f, 0.16f, 0.14f};    // Gradient and Physical: colour below the horizon
  Vec3 sun_dir{0.3f, 0.8f, 0.5f};      // Physical: unit vector toward the sun
  float turbidity = 3;                 // Physical: 2 is very clear air, 10 is haze
  std::shared_ptr<Image> map;          // Map: latitude-longitude panorama, scene-linear, +Y up
  float map_rotation = 0;              // Map: turn about +Y, radians
  std::function<Vec3(Vec3 dir)> fn;    // Custom: radiance arriving from direction dir
  bool camera_visible = true;          // false shows `backdrop` to the camera while the sky still lights the scene
  Vec3 backdrop{0, 0, 0};
};

// Fog that fills the whole scene. Density is the extinction per metre at base_height.
struct Fog {
  float density = 0;
  Vec3 color{1, 1, 1};         // scattering albedo
  float height_falloff = 0;    // density halves roughly every 0.69 / height_falloff metres of height; 0 is uniform
  float base_height = 0;
  float anisotropy = 0;        // Henyey-Greenstein g: 0 even, toward 1 scatters forward
};

// A surface defined by a signed distance function, traced by marching inside its bounds.
struct Implicit {
  std::string name;
  Aabb bounds;
  std::function<float(Vec3 p)> sdf;  // distance to the surface, negative inside; must not overestimate
  int material = 0;
  Vec3 guide_color{-1, -1, -1};
  bool visible = true;
};

// A participating medium inside a box: smoke, cloud, fire.
struct Volume {
  std::string name;
  Aabb bounds;
  std::function<float(Vec3 p)> density;  // extinction per metre before density_scale
  float density_scale = 1;
  float density_max = 1;                 // an upper bound of density() inside the bounds
  Vec3 albedo{1, 1, 1};
  float anisotropy = 0;
  std::function<Vec3(Vec3 p)> emission;  // optional emitted radiance per metre
  bool visible = true;
};

// ---------------------------------------------------------------------------------------------
// Camera
// ---------------------------------------------------------------------------------------------
// A physical camera: where it is, what it looks at, and a lens described the way a film crew would.
struct Camera {
  Vec3 pos{0, 1.6f, 6};
  Vec3 target{0, 1, 0};
  Vec3 up{0, 1, 0};
  float roll = 0;            // radians about the view axis, positive tips the horizon clockwise on screen
  float focal_mm = 35;       // focal length
  float sensor_mm = 36;      // sensor width; 36 is full frame, 24.89 is Super 35
  float fstop = 0;           // 0 is a pinhole with everything sharp
  float focus = 0;           // focus distance in metres; 0 focuses on the target
  float shutter_deg = 180;   // shutter angle; 180 exposes for half of each frame
  float squeeze = 1;         // 2 gives the oval highlights of an anamorphic lens
  int blades = 0;            // aperture blades; 0 is round
  Vec2 shift{0, 0};          // lens shift as a fraction of the frame, for keeping verticals upright

  float hfov() const { return 2.0f * std::atan(sensor_mm / (2.0f * focal_mm)); }
  float vfov(float aspect) const { return 2.0f * std::atan(sensor_mm / (2.0f * focal_mm * aspect)); }
  float focus_distance() const { return focus > 0 ? focus : std::max(1e-3f, distance(pos, target)); }
  float lens_radius() const { return fstop > 0 ? focal_mm * 0.001f / (2.0f * fstop) : 0.0f; }
  void basis(Vec3& right, Vec3& upv, Vec3& fwd) const {
    fwd = normalize(target - pos);
    if (length2(fwd) == 0) fwd = Vec3(0, 0, -1);
    Vec3 r = cross(fwd, up);
    if (length2(r) < 1e-10f) r = cross(fwd, Vec3(0, 0, 1));
    r = normalize(r);
    Vec3 u = cross(r, fwd);
    float c = std::cos(roll), s = std::sin(roll);
    right = r * c + u * s;
    upv = u * c - r * s;
  }
  // The ray through film position (sx, sy), both in [0, 1] with the origin at the top-left.
  // lens is a point in the unit disk (use sample_disk); (0, 0) is the centre of the lens.
  Ray ray(float sx, float sy, float aspect, Vec2 lens = Vec2(0, 0)) const {
    Vec3 r, u, f;
    basis(r, u, f);
    float half_w = sensor_mm / (2.0f * focal_mm), half_h = half_w / aspect;
    float px = (2.0f * (sx + shift.x) - 1.0f) * half_w, py = (1.0f - 2.0f * (sy + shift.y)) * half_h;
    Vec3 dir = normalize(f + r * px + u * py);
    Ray out;
    float lr = lens_radius();
    if (lr > 0) {
      float fd = focus_distance();
      Vec3 focal_point = pos + dir * (fd / dot(dir, f));
      Vec3 o = pos + (r * (lens.x / std::max(1.0f, squeeze)) + u * lens.y) * lr;
      out.o = o;
      out.d = normalize(focal_point - o);
    } else {
      out.o = pos;
      out.d = dir;
    }
    return out;
  }
  // Where a world point lands on the film. Returns false if it is behind the camera.
  bool project(Vec3 world, float aspect, Vec2& film, float* depth = nullptr) const {
    Vec3 r, u, f;
    basis(r, u, f);
    Vec3 d = world - pos;
    float z = dot(d, f);
    if (depth) *depth = z;
    if (z <= 1e-6f) return false;
    float half_w = sensor_mm / (2.0f * focal_mm), half_h = half_w / aspect;
    film.x = (dot(d, r) / z / half_w + 1.0f) * 0.5f - shift.x;
    film.y = (1.0f - dot(d, u) / z / half_h) * 0.5f - shift.y;
    return true;
  }
};
inline Camera lerp(const Camera& a, const Camera& b, float t) {
  Camera c = a;
  c.pos = lerp(a.pos, b.pos, t); c.target = lerp(a.target, b.target, t); c.up = normalize(lerp(a.up, b.up, t));
  c.roll = lerp(a.roll, b.roll, t); c.focal_mm = lerp(a.focal_mm, b.focal_mm, t);
  c.fstop = lerp(a.fstop, b.fstop, t); c.focus = lerp(a.focus_distance(), b.focus_distance(), t);
  c.shift = lerp(a.shift, b.shift, t);
  return c;
}

// ---------------------------------------------------------------------------------------------
// Scene
// ---------------------------------------------------------------------------------------------
struct Scene {
  std::vector<std::shared_ptr<Mesh>> meshes;
  std::vector<Material> materials;
  std::vector<Object> objects;
  std::vector<Light> lights;
  std::vector<Implicit> implicits;
  std::vector<Volume> volumes;
  Sky sky;
  Fog fog;

  int add_mesh(Mesh m) { meshes.push_back(std::make_shared<Mesh>(std::move(m))); return (int)meshes.size() - 1; }
  int add_material(Material m) { materials.push_back(std::move(m)); return (int)materials.size() - 1; }
  int add_material(const std::string& name, Material m) { m.name = name; return add_material(std::move(m)); }
  // Adds an object and returns its index. Keep the index, or look the object up by name later.
  int add(const std::string& name, int mesh, int material, const Mat4& xf = Mat4::identity()) {
    Object o;
    o.name = name; o.mesh = mesh; o.material = material; o.xf = xf; o.xf_end = xf;
    objects.push_back(std::move(o));
    return (int)objects.size() - 1;
  }
  int add(const std::string& name, Mesh mesh, const Material& material, const Mat4& xf = Mat4::identity()) {
    return add(name, add_mesh(std::move(mesh)), add_material(material), xf);
  }
  int find(const std::string& name) const {
    for (size_t i = 0; i < objects.size(); ++i)
      if (objects[i].name == name) return (int)i;
    return -1;
  }
  Object& operator[](const std::string& name) {
    int i = find(name);
    if (i < 0) { std::fprintf(stderr, "lk: no object named '%s'\n", name.c_str()); std::abort(); }
    return objects[(size_t)i];
  }
  int find_material(const std::string& name) const {
    for (size_t i = 0; i < materials.size(); ++i)
      if (materials[i].name == name) return (int)i;
    return -1;
  }
  int add_light(const Light& l) { lights.push_back(l); return (int)lights.size() - 1; }
};

// ---------------------------------------------------------------------------------------------
// The render contract
// ---------------------------------------------------------------------------------------------
// Guide: clean flat colours for a motion guide. Preview: small and quick, to judge light and timing.
// Final: the finished frame.
enum class Mode { Guide, Preview, Final };
inline const char* mode_name(Mode m) { return m == Mode::Guide ? "guide" : m == Mode::Preview ? "preview" : "final"; }

struct Quality {
  float scale = 1;            // multiplies the film's width and height
  int spp = 16;               // samples per pixel
  int max_depth = 6;          // longest light path in bounces
  bool motion_blur = true;
  bool depth_of_field = true;
  bool denoise = true;
  float clamp_indirect = 12;  // caps the brightness of bounced light per sample to stop fireflies; 0 disables
  bool adaptive = false;      // spend samples where the picture is still noisy
  float noise_target = 0.02f; // adaptive: stop a pixel when its estimated relative error falls below this
  int min_spp = 4;            // adaptive: samples every pixel gets
  float streak = 1;           // multiplies the samples of the pixels that blur mixed from two surfaces and of
                              // objects in flight (temporal::mark_trails); the film driver sets it when frames
                              // share samples. Needs motion_blur
  float streak_px = 2;        // the shortest streak, in pixels, that gets them
};

struct RenderJob {
  const Scene* scene = nullptr;
  Camera cam;                 // at shutter open
  Camera cam_end;             // at shutter close; equal to cam when the camera is still
  int width = 1920, height = 1080;
  Mode mode = Mode::Preview;
  Quality q;
  uint32_t seed = 1;
  int frame = 0;              // frame number in the film
  double time = 0;            // story time at shutter open, seconds
  double shutter_seconds = 0; // how long the shutter stays open; 0 means no motion blur
};

// What a renderer hands back. Everything is scene-linear and unfiltered.
struct Frame {
  int w = 0, h = 0;
  Image color;     // RGB radiance, the average of all samples
  Image half_a;    // RGB average of the even samples (with half_b, lets a denoiser estimate noise)
  Image half_b;    // RGB average of the odd samples
  Image albedo;    // RGB base colour at the first hit, sky colour for sky pixels
  Image normal;    // world-space shading normal at the first hit, zero for sky
  Image depth;     // 1 channel, distance from the camera along the ray, INF for sky
  Image id;        // 1 channel, object index + 1 at the pixel centre, 0 for sky, implicit surfaces count after objects
  Image motion;    // 2 channels, where this pixel's surface was at shutter open minus where it is at close, in pixels
  double seconds = 0;
  uint64_t rays = 0;
  void alloc(int w_, int h_) {
    w = w_; h = h_;
    color.resize(w, h, 3); half_a.resize(w, h, 3); half_b.resize(w, h, 3);
    albedo.resize(w, h, 3); normal.resize(w, h, 3);
    depth.resize(w, h, 1, INF); id.resize(w, h, 1); motion.resize(w, h, 2);
  }
};

using RenderFn = std::function<void(const RenderJob&, Frame&)>;

}  // namespace lk
