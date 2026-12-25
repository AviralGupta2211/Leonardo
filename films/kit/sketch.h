// sketch.h - a small, slow, plainly written renderer.
//
// One ray per pixel (or a 2 x 2 grid), a tree per mesh rebuilt on every call, one light with a hard
// shadow, and a flat ambient term. It exists for three reasons: a test can compare a faster
// renderer against something simple enough to trust; a module author can look at a scene before
// the real renderer is linked; and guide mode still works without render.h.
//
// It draws meshes and implicit surfaces with their base colour (the material's shader is called,
// so procedural colour shows). It ignores reflection, refraction, soft shadows, fog, volumes,
// depth of field and motion blur.
//
//   lk::Scene s;  ...
//   lk::Camera cam;  cam.pos = {4, 3, 6};  cam.target = {0, 1, 0};
//   lk::write_png("look.png", lk::sketch::view(s, cam, 480, 270));
#pragma once

#include <algorithm>

#include "scene.h"

namespace lk {
namespace sketch {

// The guide look, shared with render.h so both draw guides the same way: the key colour times
// lerp(guide_dark, 1, 0.5 + 0.5 * dot(normal, guide_light)), times guide_shadow where the guide
// light is blocked.
inline Vec3 guide_light() { return normalize(Vec3(0.35f, 1.0f, 0.45f)); }
constexpr float guide_dark = 0.6f;
constexpr float guide_shadow = 0.82f;
// Guide backdrop: sky above the horizon, ground below. Display-referred colours.
inline Vec3 guide_sky_color() { return Vec3(0.78f, 0.84f, 0.90f); }
inline Vec3 guide_ground_color() { return Vec3(0.42f, 0.42f, 0.40f); }

struct Tree {
  struct Node {
    Aabb box;
    int left = -1, right = -1;  // children, or -1 for a leaf
    int first = 0, count = 0;   // a leaf's run in `tris`
  };
  std::vector<Node> nodes;
  std::vector<uint32_t> tris;  // triangle numbers, ordered so that each leaf owns a run
};

// Median split on the widest axis of the triangle centres. Not the fastest tree, but short.
inline Tree build_tree(const Mesh& m) {
  Tree t;
  int n = m.tris();
  if (n == 0) return t;
  t.tris.resize((size_t)n);
  std::vector<Vec3> centre((size_t)n);
  for (int i = 0; i < n; ++i) {
    t.tris[(size_t)i] = (uint32_t)i;
    centre[(size_t)i] =
        (m.p[m.idx[3 * (size_t)i]] + m.p[m.idx[3 * (size_t)i + 1]] + m.p[m.idx[3 * (size_t)i + 2]]) / 3.0f;
  }
  struct Job { int node, first, count; };
  std::vector<Job> stack;
  t.nodes.emplace_back();
  stack.push_back({0, 0, n});
  while (!stack.empty()) {
    Job j = stack.back();
    stack.pop_back();
    Aabb box, cbox;
    for (int i = j.first; i < j.first + j.count; ++i) {
      size_t tri = t.tris[(size_t)i];
      for (int k = 0; k < 3; ++k) box.grow(m.p[m.idx[3 * tri + (size_t)k]]);
      cbox.grow(centre[tri]);
    }
    t.nodes[(size_t)j.node].box = box;
    Vec3 ext = cbox.size();
    int axis = ext.x > ext.y ? (ext.x > ext.z ? 0 : 2) : (ext.y > ext.z ? 1 : 2);
    if (j.count <= 4 || ext[axis] <= 0) {
      t.nodes[(size_t)j.node].first = j.first;
      t.nodes[(size_t)j.node].count = j.count;
      continue;
    }
    int mid = j.first + j.count / 2;
    std::nth_element(t.tris.begin() + j.first, t.tris.begin() + mid, t.tris.begin() + j.first + j.count,
                     [&](uint32_t a, uint32_t b) { return centre[a][axis] < centre[b][axis]; });
    int l = (int)t.nodes.size();
    t.nodes.emplace_back();
    t.nodes.emplace_back();
    t.nodes[(size_t)j.node].left = l;
    t.nodes[(size_t)j.node].right = l + 1;
    stack.push_back({l, j.first, mid - j.first});
    stack.push_back({l + 1, mid, j.first + j.count - mid});
  }
  return t;
}

// Where a ray is inside a box, clipped to [t0, t1]. Returns false if it misses.
inline bool clip_to_box(const Aabb& b, Vec3 o, Vec3 inv_d, float& t0, float& t1) {
  for (int a = 0; a < 3; ++a) {
    float ta = (b.lo[a] - o[a]) * inv_d[a], tb = (b.hi[a] - o[a]) * inv_d[a];
    if (ta > tb) std::swap(ta, tb);
    // The comparisons are written so that a NaN from 0 * inf leaves the interval unchanged.
    t0 = ta > t0 ? ta : t0;
    t1 = tb < t1 ? tb : t1;
    if (t0 > t1) return false;
  }
  return true;
}

// Moller-Trumbore, both faces. On a hit closer than `t`, updates t and the barycentric (u, v).
inline bool hit_triangle(Vec3 o, Vec3 d, Vec3 a, Vec3 b, Vec3 c, float tmin, float& t, float& u, float& v) {
  Vec3 e1 = b - a, e2 = c - a;
  Vec3 pv = cross(d, e2);
  float det = dot(e1, pv);
  if (std::fabs(det) < 1e-20f) return false;
  float inv = 1.0f / det;
  Vec3 tv = o - a;
  float uu = dot(tv, pv) * inv;
  if (uu < 0 || uu > 1) return false;
  Vec3 qv = cross(tv, e1);
  float vv = dot(d, qv) * inv;
  if (vv < 0 || uu + vv > 1) return false;
  float tt = dot(e2, qv) * inv;
  if (tt <= tmin || tt >= t) return false;
  t = tt; u = uu; v = vv;
  return true;
}

struct Hit {
  float t = INF;
  int object = -1;    // index into Scene::objects
  int implicit = -1;  // index into Scene::implicits
  int tri = -1;
  float u = 0, v = 0;
  bool found() const { return object >= 0 || implicit >= 0; }
};

// A scene prepared for tracing: one tree per mesh and one inverse transform per object.
struct Prepared {
  const Scene* scene = nullptr;
  std::vector<Tree> trees;      // by mesh index
  std::vector<Aabb> mesh_box;   // by mesh index, object space
  std::vector<Mat4> to_object;  // by object index
};

inline Prepared prepare(const Scene& s) {
  Prepared p;
  p.scene = &s;
  p.trees.resize(s.meshes.size());
  p.mesh_box.resize(s.meshes.size());
  for (size_t i = 0; i < s.meshes.size(); ++i) {
    p.trees[i] = build_tree(*s.meshes[i]);
    p.mesh_box[i] = s.meshes[i]->bounds();
  }
  p.to_object.resize(s.objects.size());
  for (size_t i = 0; i < s.objects.size(); ++i) p.to_object[i] = inverse(s.objects[i].xf);
  return p;
}

inline bool hit_mesh(const Mesh& m, const Tree& t, Vec3 o, Vec3 d, float tmin, Hit& h, int object) {
  if (t.nodes.empty()) return false;
  Vec3 inv(1.0f / d.x, 1.0f / d.y, 1.0f / d.z);
  bool any = false;
  int stack[64];
  int sp = 0;
  stack[sp++] = 0;
  while (sp > 0) {
    const Tree::Node& n = t.nodes[(size_t)stack[--sp]];
    float t0 = tmin, t1 = h.t;
    if (!clip_to_box(n.box, o, inv, t0, t1)) continue;
    if (n.left < 0) {
      for (int i = n.first; i < n.first + n.count; ++i) {
        size_t tri = t.tris[(size_t)i];
        if (hit_triangle(o, d, m.p[m.idx[3 * tri]], m.p[m.idx[3 * tri + 1]], m.p[m.idx[3 * tri + 2]], tmin, h.t,
                         h.u, h.v)) {
          h.tri = (int)tri;
          h.object = object;
          h.implicit = -1;
          any = true;
        }
      }
    } else if (sp < 62) {
      stack[sp++] = n.left;
      stack[sp++] = n.right;
    }
  }
  return any;
}

// Steps along the ray by the distance the function reports until the surface is within tolerance.
inline bool hit_implicit(const Implicit& im, Vec3 o, Vec3 d, float tmin, float& t_hit) {
  if (!im.sdf) return false;
  Vec3 inv(1.0f / d.x, 1.0f / d.y, 1.0f / d.z);
  float t0 = tmin, t1 = t_hit;
  if (!clip_to_box(im.bounds, o, inv, t0, t1)) return false;
  float t = t0;
  for (int step = 0; step < 512 && t < t1; ++step) {
    float dist = im.sdf(o + d * t);
    float eps = 1e-4f + 5e-4f * t;
    if (dist < eps) { t_hit = t; return true; }
    t += std::max(dist, eps);
  }
  return false;
}

inline Vec3 implicit_normal(const Implicit& im, Vec3 p, float h) {
  // Four samples at the corners of a tetrahedron.
  const Vec3 k0(1, -1, -1), k1(-1, -1, 1), k2(-1, 1, -1), k3(1, 1, 1);
  Vec3 n = k0 * im.sdf(p + k0 * h) + k1 * im.sdf(p + k1 * h) + k2 * im.sdf(p + k2 * h) + k3 * im.sdf(p + k3 * h);
  return length2(n) > 0 ? normalize(n) : Vec3(0, 1, 0);
}

// Nearest hit along the ray. `for_camera` applies Object::camera_visible; `for_shadow` applies
// Object::casts_shadow.
inline Hit trace(const Prepared& p, const Ray& r, bool for_camera = false, bool for_shadow = false) {
  const Scene& s = *p.scene;
  Hit h;
  h.t = r.tmax;
  for (size_t i = 0; i < s.objects.size(); ++i) {
    const Object& ob = s.objects[i];
    if (!ob.visible || ob.mesh < 0 || (size_t)ob.mesh >= s.meshes.size()) continue;
    if (for_camera && !ob.camera_visible) continue;
    if (for_shadow && !ob.casts_shadow) continue;
    // In object space the ray keeps its parameter: a point at t along the world ray is at t along
    // the transformed one, because the direction is transformed without normalising.
    Vec3 o = xf_point(p.to_object[i], r.o), d = xf_dir(p.to_object[i], r.d);
    Vec3 inv(1.0f / d.x, 1.0f / d.y, 1.0f / d.z);
    float t0 = r.tmin, t1 = h.t;
    if (!clip_to_box(p.mesh_box[(size_t)ob.mesh], o, inv, t0, t1)) continue;
    hit_mesh(*s.meshes[(size_t)ob.mesh], p.trees[(size_t)ob.mesh], o, d, r.tmin, h, (int)i);
  }
  for (size_t i = 0; i < s.implicits.size(); ++i) {
    const Implicit& im = s.implicits[i];
    if (!im.visible) continue;
    float t = h.t;
    if (hit_implicit(im, r.o, r.d, r.tmin, t)) {
      h.t = t;
      h.object = -1;
      h.implicit = (int)i;
    }
  }
  return h;
}

inline Vec3 sky_color(const Sky& sky, Vec3 dir) {
  switch (sky.kind) {
    case Sky::Black: return Vec3(0);
    case Sky::Uniform: return sky.zenith * sky.strength;
    case Sky::Custom: return sky.fn ? sky.fn(dir) * sky.strength : Vec3(0);
    case Sky::Map:
      if (sky.map && !sky.map->empty()) {
        float phi = std::atan2(dir.z, dir.x) + sky.map_rotation;
        float u = fract(phi / TAU + 0.5f), v = safe_acos(dir.y) * INV_PI;
        return sky.map->sample(u * (float)sky.map->w, v * (float)sky.map->h) * sky.strength;
      }
      return Vec3(0);
    default: break;
  }
  if (dir.y < 0) return lerp(sky.horizon, sky.ground, smoothstep(0.0f, 0.15f, -dir.y)) * sky.strength;
  return lerp(sky.horizon, sky.zenith, std::pow(saturate(dir.y), 0.5f)) * sky.strength;
}

// What a pixel shows: its colour and the values the other buffers need.
struct Sample {
  Vec3 color, albedo, normal;
  float depth = INF;
  float id = 0;
};

inline Sample shade(const Prepared& p, const Ray& r, Mode mode, double time, float pixel_angle) {
  const Scene& s = *p.scene;
  Sample out;
  Hit h = trace(p, r, true, false);
  bool guide = mode == Mode::Guide;
  if (!h.found()) {
    if (guide) {
      Vec3 key = s.sky.camera_visible ? (r.d.y >= 0 ? guide_sky_color() : guide_ground_color()) : s.sky.backdrop;
      out.color = srgb_decode(key);
    } else {
      out.color = s.sky.camera_visible ? sky_color(s.sky, r.d) : s.sky.backdrop;
    }
    out.albedo = out.color;
    return out;
  }
  Vec3 pos = r.at(h.t);
  Vec3 ng, ns, po = pos;
  Vec2 uv(0, 0);
  int mat = 0;
  Vec3 key(-1, -1, -1);
  if (h.object >= 0) {
    const Object& ob = s.objects[(size_t)h.object];
    const Mesh& m = *s.meshes[(size_t)ob.mesh];
    size_t i0 = m.idx[3 * (size_t)h.tri], i1 = m.idx[3 * (size_t)h.tri + 1], i2 = m.idx[3 * (size_t)h.tri + 2];
    float w = 1 - h.u - h.v;
    const Mat4& inv = p.to_object[(size_t)h.object];
    ng = normalize(xf_normal(inv, cross(m.p[i1] - m.p[i0], m.p[i2] - m.p[i0])));
    ns = m.n.empty() ? ng : normalize(xf_normal(inv, m.n[i0] * w + m.n[i1] * h.u + m.n[i2] * h.v));
    if (!m.uv.empty()) uv = m.uv[i0] * w + m.uv[i1] * h.u + m.uv[i2] * h.v;
    po = xf_point(inv, pos);
    mat = ob.material;
    key = ob.guide_color;
    out.id = (float)(h.object + 1);
  } else {
    const Implicit& im = s.implicits[(size_t)h.implicit];
    ng = ns = implicit_normal(im, pos, 1e-3f + 1e-3f * h.t);
    mat = im.material;
    key = im.guide_color;
    out.id = (float)(s.objects.size() + (size_t)h.implicit + 1);
  }
  if (dot(ng, r.d) > 0) ng = -ng;
  if (dot(ns, ng) < 0) ns = -ns;

  Surface sf;
  if (mat >= 0 && (size_t)mat < s.materials.size()) {
    const Material& m = s.materials[(size_t)mat];
    sf.base_color = m.base_color; sf.metallic = m.metallic; sf.roughness = m.roughness;
    sf.specular = m.specular; sf.transmission = m.transmission; sf.ior = m.ior;
    sf.clearcoat = m.clearcoat; sf.clearcoat_roughness = m.clearcoat_roughness; sf.sheen = m.sheen;
    sf.opacity = m.opacity; sf.emission = m.emission;
    sf.normal = ns;
    if (m.shader && !guide) {
      ShadeCtx c;
      c.p = pos; c.po = po; c.ng = ng; c.uv = uv; c.wo = -r.d; c.time = time;
      c.object = h.object; c.footprint = h.t * pixel_angle;
      m.shader(c, sf);
      if (length2(sf.normal) > 0) ns = normalize(sf.normal);
    }
  }
  out.depth = h.t;
  out.normal = ns;

  if (guide) {
    Vec3 base = key.x >= 0 ? srgb_decode(key) : sf.base_color;
    Vec3 l = guide_light();
    float f = lerp(guide_dark, 1.0f, 0.5f + 0.5f * dot(ns, l));
    Ray sr;
    sr.o = pos + ng * (1e-3f + 1e-4f * h.t);
    sr.d = l;
    if (dot(ng, l) > 0 && trace(p, sr, false, true).found()) f *= guide_shadow;
    out.albedo = base;
    out.color = base * f;
    return out;
  }

  // One light: the first sun that is on, or a default from the upper left.
  Vec3 to_light = normalize(Vec3(0.4f, 1.0f, 0.3f));
  Vec3 light_color(2.5f);
  for (const Light& l : s.lights) {
    if (l.kind == Light::Sun && l.on) {
      to_light = -l.dir;
      light_color = l.color * l.intensity;
      break;
    }
  }
  float cosine = std::max(0.0f, dot(ns, to_light));
  if (cosine > 0) {
    Ray sr;
    sr.o = pos + ng * (1e-3f + 1e-4f * h.t);
    sr.d = to_light;
    if (trace(p, sr, false, true).found()) cosine = 0;
  }
  // Metals have no diffuse colour of their own; show their tint so they do not render black.
  Vec3 albedo = sf.base_color;
  Vec3 ambient = (sky_color(s.sky, ns) * 0.7f + sky_color(s.sky, Vec3(0, 1, 0)) * 0.3f);
  if (s.sky.kind == Sky::Black) ambient = Vec3(0.25f);
  out.albedo = albedo;
  out.color = albedo * (light_color * (cosine * INV_PI) + ambient) + sf.emission;
  return out;
}

// Fills colour, albedo, normal, depth and id. Uses a 2 x 2 grid of rays per pixel when
// job.q.spp >= 4, otherwise one ray through the pixel centre.
inline void render(const RenderJob& job, Frame& out) {
  Timer timer;
  out.alloc(job.width, job.height);
  if (!job.scene) return;
  Prepared p = prepare(*job.scene);
  int grid = job.q.spp >= 4 ? 2 : 1;
  float aspect = (float)job.width / (float)job.height;
  float pixel_angle = job.cam.hfov() / (float)job.width;
  parallel_for(0, job.height, [&](int y, int) {
    for (int x = 0; x < job.width; ++x) {
      Vec3 color(0);
      Sample centre;
      for (int j = 0; j < grid; ++j) {
        for (int i = 0; i < grid; ++i) {
          float sx = ((float)x + ((float)i + 0.5f) / (float)grid) / (float)job.width;
          float sy = ((float)y + ((float)j + 0.5f) / (float)grid) / (float)job.height;
          Sample sm = shade(p, job.cam.ray(sx, sy, aspect), job.mode, job.time, pixel_angle);
          color += sm.color;
          if (i == 0 && j == 0) centre = sm;
        }
      }
      if (grid > 1) centre = shade(p, job.cam.ray(((float)x + 0.5f) / (float)job.width,
                                                  ((float)y + 0.5f) / (float)job.height, aspect),
                                   job.mode, job.time, pixel_angle);
      color = color / (float)(grid * grid);
      out.color.set(x, y, color);
      out.half_a.set(x, y, color);
      out.half_b.set(x, y, color);
      out.albedo.set(x, y, centre.albedo);
      out.normal.set(x, y, centre.normal);
      out.depth.at(x, y) = centre.depth;
      out.id.at(x, y) = centre.id;
    }
  }, 4);
  out.seconds = timer.seconds();
  out.rays = (uint64_t)job.width * (uint64_t)job.height * (uint64_t)(grid * grid);
}

// A quick look at a scene: scene-linear colour, ready for write_png(path, image).
inline Image view(const Scene& s, const Camera& cam, int w = 480, int h = 270, Mode mode = Mode::Preview) {
  RenderJob job;
  job.scene = &s;
  job.cam = cam;
  job.cam.fstop = 0;
  job.cam_end = job.cam;
  job.width = w;
  job.height = h;
  job.mode = mode;
  job.q.spp = 4;
  Frame f;
  render(job, f);
  return f.color;
}

}  // namespace sketch
}  // namespace lk
