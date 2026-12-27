// Leonardo film kit · render_test.cpp
// Checks render.h against values that can be worked out by hand: analytic light levels, a white
// furnace, brute-force ray casts, the sketch renderer, and byte equality across thread counts.
// Prints one line per check and returns non-zero if any fails.
#include <cstdio>
#include <cstring>
#include <string>

#include "kit/render.h"

using namespace lk;

static int g_fail = 0;

static void check(bool ok, const char* name, const std::string& detail = "") {
  std::printf("%s %s%s%s\n", ok ? "ok  " : "FAIL", name, detail.empty() ? "" : "  ", detail.c_str());
  if (!ok) ++g_fail;
}
// Relative comparison.
static void near(const char* name, double got, double want, double rel) {
  double err = std::fabs(got - want) / std::max(1e-9, std::fabs(want));
  check(err <= rel, name, strf("got %.5f want %.5f (off %.2f%%, limit %.1f%%)", got, want, 100 * err, 100 * rel));
}

static RenderJob make_job(const Scene& s, const Camera& cam, int w, int h, int spp) {
  RenderJob j;
  j.scene = &s; j.cam = cam; j.cam_end = cam; j.width = w; j.height = h; j.mode = Mode::Final; j.q.spp = spp;
  return j;
}
// A camera straight above the origin with a long lens, so every pixel sees the ground near (0, 0, 0).
static Camera top_down(float height = 4, float focal = 1500) {
  Camera c;
  c.pos = {0, height, 0}; c.target = {0, 0, 0}; c.up = {0, 0, -1}; c.focal_mm = focal;
  return c;
}
static Material lambert(Vec3 albedo) {
  Material m = Material::diffuse(albedo);
  m.specular = 0;
  return m;
}
// A large Lambert ground plane under a black sky.
static Scene ground_scene(Vec3 albedo) {
  Scene s;
  s.sky.kind = Sky::Black;
  s.add("ground", shape::plane(40, 40), lambert(albedo));
  return s;
}
static Vec3 mean_rgb(const Image& im) {
  double r = 0, g = 0, b = 0;
  for (int y = 0; y < im.h; ++y)
    for (int x = 0; x < im.w; ++x) { Vec3 c = im.rgb(x, y); r += c.x; g += c.y; b += c.z; }
  double n = (double)im.w * im.h;
  return Vec3((float)(r / n), (float)(g / n), (float)(b / n));
}
static double ground_level(const Scene& s, int spp, int depth = 1, int size = 9) {
  RenderJob j = make_job(s, top_down(), size, size, spp);
  j.q.max_depth = depth;
  Frame f;
  render_frame(j, f);
  return mean_rgb(f.color).y;
}
static bool same_bytes(const Image& a, const Image& b) {
  return a.d.size() == b.d.size() && std::memcmp(a.d.data(), b.d.data(), a.d.size() * sizeof(float)) == 0;
}
static bool same_frame(const Frame& a, const Frame& b) {
  return same_bytes(a.color, b.color) && same_bytes(a.half_a, b.half_a) && same_bytes(a.half_b, b.half_b) &&
         same_bytes(a.albedo, b.albedo) && same_bytes(a.normal, b.normal) && same_bytes(a.depth, b.depth) &&
         same_bytes(a.id, b.id) && same_bytes(a.motion, b.motion) && a.rays == b.rays;
}

// ---------------------------------------------------------------------------------------------
static void test_samples() {
  // Every power-of-two prefix of a pattern has one point per strip in x and in y, and the first 16
  // points put one in each cell of a 4 x 4 grid.
  int bad = 0;
  for (uint32_t seed = 1; seed <= 20; ++seed)
    for (int n = 4; n <= 64; n *= 4) {
      std::vector<int> cx((size_t)n, 0), cy((size_t)n, 0), cell((size_t)n, 0);
      int g = n == 4 ? 2 : n == 16 ? 4 : 8;
      for (int i = 0; i < n; ++i) {
        Vec2 p = rt::ld2((uint32_t)i, seed * 7919u);
        if (!(p.x >= 0 && p.x < 1 && p.y >= 0 && p.y < 1)) { ++bad; continue; }
        cx[(size_t)(p.x * n)]++; cy[(size_t)(p.y * n)]++; cell[(size_t)((int)(p.y * g) * g + (int)(p.x * g))]++;
      }
      for (int i = 0; i < n; ++i) bad += (cx[(size_t)i] != 1) + (cy[(size_t)i] != 1) + (cell[(size_t)i] != 1);
    }
  check(bad == 0, "samples: every prefix of 4, 16 and 64 points is stratified in x, in y and on the grid", strf("%d violations", bad));
  const rt::Tables& T = rt::tables();
  double m = 0, lo = 1, hi = -1;
  for (int i = 0; i < 1000; ++i) { float v = T.filter(((float)i + 0.5f) / 1000.0f); m += v; lo = std::min(lo, (double)v); hi = std::max(hi, (double)v); }
  check(std::fabs(m / 1000) < 1e-3 && lo >= -0.5 && hi <= 0.5 && T.filter(0.5f) == 0.0f, "pixel filter: offsets are centred and stay inside the window",
        strf("mean %.5f range %.3f..%.3f", m / 1000, lo, hi));
}

// ---------------------------------------------------------------------------------------------
static void test_trees() {
  // Triangle soup against a loop over every triangle.
  Rng rng(7);
  Mesh m;
  for (uint32_t i = 0; i < 3000; ++i) {
    Vec3 c = (rng.v3() - Vec3(0.5f)) * 4.0f;
    for (int k = 0; k < 3; ++k) m.p.push_back(c + (rng.v3() - Vec3(0.5f)) * 0.5f);
    m.idx.insert(m.idx.end(), {3 * i, 3 * i + 1, 3 * i + 2});
  }
  auto acc = rt::build_mesh_accel(m);
  std::vector<int> seen((size_t)m.tris(), 0);
  for (const rt::Tri& t : acc->tris) seen[t.id]++;
  int once = 0;
  for (int v : seen) once += v == 1;
  int bad = 0, hits = 0;
  for (int r = 0; r < 3000; ++r) {
    Vec3 o = (rng.v3() - Vec3(0.5f)) * 8.0f, d = sample_sphere(rng.v2());
    if (r % 10 == 0) { d = Vec3(0); d[(r / 10) % 3] = (r / 30) % 2 ? 1.0f : -1.0f; }  // along an axis
    float tb = INF, u = 0, v = 0;
    int tri_b = -1;
    for (int t = 0; t < m.tris(); ++t)
      if (sketch::hit_triangle(o, d, m.p[3 * (size_t)t], m.p[3 * (size_t)t + 1], m.p[3 * (size_t)t + 2], 1e-4f, tb, u, v)) tri_b = t;
    float tm = INF, bu = 0, bv = 0;
    uint32_t tri = 0;
    bool hit = rt::mesh_closest(*acc, o, d, 1e-4f, tm, false, tri, bu, bv);
    if (hit != (tri_b >= 0) || (hit && (std::fabs(tm - tb) > 1e-4f * (1 + tb) || (int)tri != tri_b))) ++bad;
    hits += hit;
  }
  check(bad == 0 && once == m.tris() && hits > 500, "tree: 3000 random and axis-aligned rays agree with brute force",
        strf("%d wrong, %d hits, %d of %d triangles stored once", bad, hits, once, m.tris()));

  // A whole scene with instances, rotation and uneven scale against sketch.h.
  Scene s;
  int torus = s.add_mesh(shape::torus(1.0f, 0.35f, 48, 16)), ball = s.add_mesh(shape::sphere(0.7f, 32, 16));
  int mat = s.add_material(lambert(Vec3(0.5f)));
  s.add("a", torus, mat, Mat4::translate({-1.5f, 0.2f, 0}) * Mat4::rotate_x(0.7f));
  s.add("b", torus, mat, Mat4::translate({1.6f, 0, 0.3f}) * Mat4::rotate_z(1.1f) * Mat4::scale({1.3f, 0.5f, 0.8f}));
  s.add("c", ball, mat, Mat4::translate({0, 1.2f, -0.5f}) * Mat4::scale({1, 1.7f, 0.6f}));
  s.add("d", ball, mat, Mat4::translate({0.2f, -1.1f, 0.4f}));
  s.add("floor", shape::plane(8, 8, 4, 4), lambert(Vec3(0.5f)), Mat4::translate({0, -2, 0}));
  Camera cam;
  RenderJob job = make_job(s, cam, 16, 16, 1);
  rt::Ctx c;
  rt::prepare(c, job);
  sketch::Prepared sp = sketch::prepare(s);
  int wrong = 0, found = 0;
  for (int r = 0; r < 4000; ++r) {
    Ray ray;
    ray.o = (rng.v3() - Vec3(0.5f)) * 9.0f;
    ray.d = normalize((rng.v3() - Vec3(0.5f)) * 3.0f - ray.o);
    rt::Hit h;
    rt::closest(c, ray, h, false);
    sketch::Hit hs = sketch::trace(sp, ray);
    int obj = h.inst >= 0 ? c.insts[(size_t)h.inst].object : -1;
    if (obj != hs.object || (obj >= 0 && std::fabs(h.t - hs.t) > 2e-4f * (1 + hs.t))) ++wrong;
    found += obj >= 0;
  }
  check(wrong <= 2 && found > 1500, "tree: 4000 rays through an instanced, scaled scene agree with lk::sketch", strf("%d differ, %d hits", wrong, found));

  // A large mesh takes the parallel build. The tree must not depend on the thread count.
  Mesh big = shape::sphere(1.0f, 160, 80);
  int threads = num_threads();
  set_threads(1);
  auto a1 = rt::build_mesh_accel(big);
  set_threads(4);
  auto a4 = rt::build_mesh_accel(big);
  set_threads(threads);
  bool same = a1->nodes.size() == a4->nodes.size() && std::memcmp(a1->nodes.data(), a4->nodes.data(), a1->nodes.size() * sizeof(rt::Node)) == 0 &&
              a1->tris.size() == a4->tris.size() && std::memcmp(a1->tris.data(), a4->tris.data(), a1->tris.size() * sizeof(rt::Tri)) == 0;
  int miss = 0;
  for (int r = 0; r < 500; ++r) {
    Vec3 o = sample_sphere(rng.v2()) * 3.0f, d = normalize(sample_sphere(rng.v2()) * 0.9f - o);
    float tm = INF, bu, bv;
    uint32_t tri;
    // Every ray aimed inside the unit ball must hit it at distance |o| - 1 or a little more.
    if (!rt::mesh_closest(*a4, o, d, 1e-4f, tm, false, tri, bu, bv) || tm < 1.99f || tm > 3.5f) ++miss;
  }
  check(same && miss == 0, "tree: a 25,000-triangle build is the same on 1 and 4 threads and no ray leaks through", strf("%d leaks", miss));

  // The cache: same mesh and version is reused, a bumped version is rebuilt.
  rt::clear_cache();
  auto mesh = std::make_shared<Mesh>(shape::box(1, 1, 1));
  bool b1 = false, b2 = true, b3 = false;
  rt::mesh_accel(mesh, &b1);
  rt::mesh_accel(mesh, &b2);
  mesh->p[0] = Vec3(-3, 0, 0); mesh->version++;
  auto acc3 = rt::mesh_accel(mesh, &b3);
  check(b1 && !b2 && b3 && rt::cache_size() == 1 && acc3->box.lo.x == -3.0f, "tree cache: reused while Mesh::version stands, rebuilt after a bump");
}

// ---------------------------------------------------------------------------------------------
// Inside a uniform white sky a surface that neither absorbs nor invents light looks exactly white.
static void furnace(const char* name, const Material& mat, double tol_mean, double tol_pixel) {
  Scene s;
  s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(1); s.sky.strength = 1;
  s.add("ball", shape::sphere(1.0f, 64, 32), mat);
  Camera cam;
  cam.pos = {0, 0.5f, 4}; cam.target = {0, 0, 0}; cam.focal_mm = 62;
  RenderJob j = make_job(s, cam, 20, 20, 48);
  j.q.max_depth = 64; j.q.clamp_indirect = 0;
  Frame f;
  render_frame(j, f);
  double sum = 0, worst = 0;
  int n = 0;
  for (int y = 0; y < f.h; ++y)
    for (int x = 0; x < f.w; ++x) {
      if (f.id.at(x, y) != 1.0f) continue;
      double v = luminance(f.color.rgb(x, y));
      sum += v; ++n;
      worst = std::max(worst, std::fabs(v - 1.0));
    }
  double mean = n ? sum / n : 0;
  check(n > 150 && std::fabs(mean - 1) <= tol_mean && worst <= tol_pixel, name,
        strf("mean %.4f over %d pixels (limit %.3f), worst pixel off by %.3f (limit %.2f)", mean, n, tol_mean, worst, tol_pixel));
}
static void test_furnace() {
  furnace("furnace: diffuse", Material::diffuse(Vec3(1)), 0.015, 0.2);
  furnace("furnace: pure Lambert", lambert(Vec3(1)), 0.015, 0.2);
  furnace("furnace: plastic, roughness 0.3", Material::plastic(Vec3(1), 0.3f), 0.015, 0.2);
  furnace("furnace: plastic, roughness 0.8", Material::plastic(Vec3(1), 0.8f), 0.015, 0.2);
  furnace("furnace: metal, roughness 0.2", Material::metal(Vec3(1), 0.2f), 0.015, 0.2);
  furnace("furnace: metal, roughness 0.7", Material::metal(Vec3(1), 0.7f), 0.02, 0.2);
  furnace("furnace: smooth glass", Material::glass(1.5f), 0.015, 0.2);
  furnace("furnace: rough glass, roughness 0.4", Material::glass(1.5f, 0.4f), 0.03, 0.25);
  Material thin = Material::glass(1.5f);
  thin.thin = true;
  furnace("furnace: thin glass", thin, 0.015, 0.2);
  Material coat = Material::diffuse(Vec3(1));
  coat.clearcoat = 1;
  furnace("furnace: clearcoat over diffuse", coat, 0.015, 0.2);
  Material sheen = Material::diffuse(Vec3(1));
  sheen.sheen = 1;
  furnace("furnace: sheen", sheen, 0.02, 0.2);
  Material half = Material::diffuse(Vec3(1));
  half.opacity = 0.4f;
  furnace("furnace: opacity 0.4", half, 0.015, 0.2);
  // Nothing may return more than it receives: grey and coloured surfaces stay below white.
  Scene s;
  s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(1);
  s.add("ball", shape::sphere(1.0f, 48, 24), Material::plastic(Vec3(0.5f, 0.25f, 0.75f), 0.4f));
  Camera cam;
  cam.pos = {0, 0.5f, 4}; cam.target = {0, 0, 0}; cam.focal_mm = 62;
  RenderJob j = make_job(s, cam, 16, 16, 32);
  j.q.max_depth = 16;
  Frame f;
  render_frame(j, f);
  Vec3 c = f.color.rgb(8, 8);
  check(c.x > 0.45f && c.x < 0.62f && c.y > 0.22f && c.y < 0.40f && c.z > 0.68f && c.z < 0.84f, "furnace: coloured plastic returns its colour plus a small gloss, never more than 1",
        strf("%.3f %.3f %.3f", c.x, c.y, c.z));
}

// ---------------------------------------------------------------------------------------------
static void test_lights() {
  const float albedo = 0.6f;
  // Sun: irradiance E on a surface that faces it, so a ground tilted by 60 degrees gets E / 2.
  for (int soft = 0; soft < 2; ++soft) {
    Scene s = ground_scene(Vec3(albedo));
    s.add_light(Light::sun(Vec3(-std::sin(radians(60.0f)), -std::cos(radians(60.0f)), 0), Vec3(1), 3.0f, soft ? 0.05f : 0.0f));
    near(soft ? "sun with a disc: Lambert ground = albedo * E * cos / pi" : "sun, sharp: Lambert ground = albedo * E * cos / pi",
         ground_level(s, soft ? 32 : 4), albedo * 3.0 * 0.5 / PI, soft ? 0.01 : 0.002);
  }
  // Point: intensity / d^2.
  double at1 = 0, at2 = 0;
  for (int k = 0; k < 2; ++k) {
    Scene s = ground_scene(Vec3(albedo));
    s.add_light(Light::point({0, k ? 2.0f : 1.0f, 0}, Vec3(1), 5.0f, 0.0f));
    (k ? at2 : at1) = ground_level(s, 4);
  }
  near("point light at 1 m: albedo * I / (pi d^2)", at1, albedo * 5.0 / PI, 0.005);
  near("point light: four times dimmer at twice the distance", at1 / at2, 4.0, 0.005);
  {
    Scene s = ground_scene(Vec3(albedo));
    s.add_light(Light::point({0, 1.5f, 0}, Vec3(1), 5.0f, 0.2f));
    near("point light with a 0.2 m ball: same level as the bare point", ground_level(s, 64), albedo * 5.0 / (PI * 2.25), 0.015);
  }
  {
    Scene s = ground_scene(Vec3(albedo));
    s.add_light(Light::spot({0, 2, 0}, {0, 0, 0}, Vec3(1), 5.0f, 0.3f, 0.5f, 0.0f));
    near("spot light: full strength inside the inner cone", ground_level(s, 4), albedo * 5.0 / (PI * 4), 0.003);
    Scene t = ground_scene(Vec3(albedo));
    t.add_light(Light::spot({0, 2, 0}, {3, 0, 0}, Vec3(1), 5.0f, 0.3f, 0.5f, 0.0f));
    check(ground_level(t, 4) == 0.0, "spot light: dark outside the outer cone");
  }
  // Quad of radiance L, 1 m square, 1 m above the point and parallel to the ground.
  {
    const double L = 4.0, a = 0.5, b = 0.5, h = 1.0;
    double ra = std::sqrt(a * a + h * h), rb = std::sqrt(b * b + h * h);
    double E = 2 * L * (a / ra * std::atan(b / ra) + b / rb * std::atan(a / rb));
    Scene s = ground_scene(Vec3(albedo));
    s.add_light(Light::quad({0, 1, 0}, {0, 0, 0}, 1.0f, 1.0f, Vec3(1), (float)L));
    near("quad light: level under its centre matches the closed form", ground_level(s, 96), albedo * E / PI, 0.015);
    // The same quad as an emitting mesh.
    Scene m = ground_scene(Vec3(albedo));
    Material glow = Material::emissive(Vec3((float)L));
    glow.two_sided = false;
    m.add("panel", shape::plane(1, 1), glow, Mat4::translate({0, 1, 0}) * Mat4::rotate_x(PI));
    m.objects.back().camera_visible = false;
    near("emitting mesh: the same panel as triangles gives the same level", ground_level(m, 96), albedo * E / PI, 0.015);
    // Off and hidden.
    s.lights[0].on = false;
    check(ground_level(s, 4) == 0.0, "Light::on = false: no light");
    s.lights[0].on = true; s.lights[0].visible = true;
    RenderJob j = make_job(s, top_down(4, 100), 9, 9, 8);
    Frame f;
    render_frame(j, f);
    Camera up;
    up.pos = {0, 0.2f, 0}; up.target = {0, 1, 0}; up.up = {0, 0, -1}; up.focal_mm = 200;
    RenderJob k = make_job(s, up, 9, 9, 4);
    Frame g;
    render_frame(k, g);
    near("Light::visible: the camera sees the quad's face at its radiance", g.color.rgb(4, 4).y, L, 0.001);
    check(f.color.rgb(4, 4).y < 1.0f, "quad light: its back is dark and does not hide the ground behind it");
  }
  {
    const double L = 4.0, R = 0.5, h = 1.0;
    Scene s = ground_scene(Vec3(albedo));
    Light d;
    d.kind = Light::Disk; d.pos = {0, 1, 0}; d.dir = {0, -1, 0}; d.radius = (float)R; d.intensity = (float)L;
    s.add_light(d);
    near("disk light: level under its centre = albedo * L * R^2 / (h^2 + R^2)", ground_level(s, 96), albedo * L * R * R / (h * h + R * R), 0.015);
  }
}

// ---------------------------------------------------------------------------------------------
static void test_sky() {
  const float albedo = 0.5f;
  {
    Scene s = ground_scene(Vec3(albedo));
    s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(0.8f); s.sky.strength = 1.5f;
    near("uniform sky: Lambert ground = albedo * sky", ground_level(s, 64), albedo * 0.8 * 1.5, 0.01);
    s.sky.kind = Sky::Custom;
    s.sky.fn = [](Vec3) { return Vec3(0.8f); };
    near("custom sky returning a constant: same level", ground_level(s, 64), albedo * 0.8 * 1.5, 0.01);
    s.sky.kind = Sky::Map;
    s.sky.map = std::make_shared<Image>(16, 8, 3, 0.8f);
    near("map sky of one colour: same level", ground_level(s, 64), albedo * 0.8 * 1.5, 0.01);
  }
  {
    // Gradient: radiance is lerp(horizon, zenith, sqrt(cos)), whose cosine-weighted mean is 0.2 h + 0.8 z.
    Scene s = ground_scene(Vec3(albedo));
    s.sky.kind = Sky::Gradient; s.sky.zenith = Vec3(0.2f); s.sky.horizon = Vec3(1.0f); s.sky.strength = 1;
    near("gradient sky: ground = albedo * (0.2 horizon + 0.8 zenith)", ground_level(s, 96), albedo * (0.2 * 1.0 + 0.8 * 0.2), 0.01);
  }
  {
    // A map that is black except for one bright patch high in the sky: only light sampling finds it.
    Scene s = ground_scene(Vec3(albedo));
    s.sky.kind = Sky::Map;
    auto map = std::make_shared<Image>(64, 32, 3, 0.0f);
    for (int y = 4; y < 6; ++y) for (int x = 20; x < 22; ++x) map->set(x, y, Vec3(200.0f));
    s.sky.map = map;
    // Sum the map as the renderer reads it (bilinear, clamped) for the reference irradiance.
    double E = 0;
    const int N = 512;
    for (int j = 0; j < N / 2; ++j)
      for (int i = 0; i < 2 * N; ++i) {
        float u = ((float)i + 0.5f) / (2 * N), v = ((float)j + 0.5f) / N;
        double th = PI * v;
        E += map->sample(u * 64, v * 32).y * std::cos(th) * std::sin(th) * (PI / N) * (TAU / (2 * N));
      }
    near("map sky with one bright patch: importance sampling finds its light", ground_level(s, 64), albedo * E / PI, 0.02);
  }
  {
    Scene s = ground_scene(Vec3(albedo));
    s.sky.kind = Sky::Physical; s.sky.sun_dir = normalize(Vec3(0.3f, 0.8f, 0.5f));
    double v = ground_level(s, 64);
    check(v > 0.25 && v < 1.2, "physical sky at midday: a grey ground lands in a usable exposure range", strf("%.3f", v));
    s.sky.sun_dir = normalize(Vec3(0.3f, -0.4f, 0.5f));
    double night = ground_level(s, 16);
    check(night < 0.05 * v, "physical sky: almost dark with the sun below the horizon", strf("%.4f", night));
  }
  {
    // Hidden sky: the camera sees the backdrop, the scene is still lit.
    Scene s;
    s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(1); s.sky.camera_visible = false; s.sky.backdrop = Vec3(0.1f, 0.2f, 0.3f);
    s.add("ball", shape::sphere(0.5f, 32, 16), lambert(Vec3(0.5f)));
    Camera cam;
    cam.pos = {0, 0, 4}; cam.target = {0, 0, 0};
    RenderJob j = make_job(s, cam, 16, 9, 16);
    Frame f;
    render_frame(j, f);
    Vec3 bg = f.color.rgb(0, 0), ball = f.color.rgb(8, 4);
    check(std::fabs(bg.x - 0.1f) < 1e-5f && std::fabs(bg.z - 0.3f) < 1e-5f && std::fabs(ball.y - 0.5f) < 0.1f, "Sky::camera_visible = false: backdrop behind, sky light on the ball",
          strf("backdrop %.3f %.3f %.3f, ball %.3f", bg.x, bg.y, bg.z, ball.y));
  }
}

// ---------------------------------------------------------------------------------------------
static Scene busy_scene() {
  Scene s;
  s.sky.kind = Sky::Gradient;
  s.add("ground", shape::plane(20, 20, 2, 2), Material::diffuse(Vec3(0.5f)));
  s.add("glass", shape::sphere(0.6f, 24, 12), Material::glass(1.5f), Mat4::translate({-1, 0.6f, 0}));
  int metal = s.add("metal", shape::sphere(0.6f, 24, 12), Material::metal(Vec3(0.9f, 0.7f, 0.4f), 0.2f), Mat4::translate({1, 0.6f, 0}));
  s.objects[(size_t)metal].xf_end = Mat4::translate({1.4f, 0.6f, 0});
  Material coat = Material::plastic(Vec3(0.7f, 0.1f, 0.1f), 0.5f);
  coat.clearcoat = 1; coat.sheen = 0.5f; coat.opacity = 0.7f;
  s.add("box", shape::box(0.3f, 0.3f, 0.3f), coat, Mat4::translate({0, 0.3f, 1}));
  s.add("lamp", shape::plane(0.5f, 0.5f), Material::emissive(Vec3(8)), Mat4::translate({0, 2.5f, 0}) * Mat4::rotate_x(PI));
  s.add_light(Light::sun(Vec3(-0.4f, -1, -0.3f), Vec3(1, 0.95f, 0.9f), 2.5f));
  s.add_light(Light::spot({2, 3, 2}, {0, 0, 0}, Vec3(0.6f, 0.7f, 1), 30, 0.2f, 0.4f, 0.1f));
  s.add_light(Light::quad({-2, 2, 1}, {0, 0.5f, 0}, 0.8f, 0.8f, Vec3(1), 5));
  s.fog.density = 0.03f; s.fog.height_falloff = 0.3f; s.fog.anisotropy = 0.4f;
  Implicit im;
  im.bounds.lo = Vec3(-0.5f, 0, -2.5f); im.bounds.hi = Vec3(0.5f, 1, -1.5f);
  im.sdf = [](Vec3 p) { return length(p - Vec3(0, 0.5f, -2)) - 0.45f; };
  im.material = 0;
  s.implicits.push_back(im);
  Volume v;
  v.bounds.lo = Vec3(1.5f, 0, -2.5f); v.bounds.hi = Vec3(2.5f, 1, -1.5f);
  v.density = [](Vec3 p) { return 2.0f + 2.0f * std::sin(p.y * 6.0f); };
  v.density_max = 4;
  v.emission = [](Vec3) { return Vec3(0.2f, 0.1f, 0.0f); };
  s.volumes.push_back(v);
  return s;
}
static void test_determinism() {
  Scene s = busy_scene();
  Camera cam;
  cam.pos = {0, 1.5f, 6}; cam.target = {0, 0.6f, 0}; cam.fstop = 2; cam.blades = 6; cam.squeeze = 2;
  RenderJob j = make_job(s, cam, 40, 24, 8);
  j.cam_end.pos = {0.3f, 1.5f, 6};
  j.shutter_seconds = 1.0 / 48; j.frame = 12; j.seed = 5;
  j.q.adaptive = true; j.q.min_spp = 4; j.q.noise_target = 0.05f;
  int threads = num_threads();
  Frame f1, f4, f1b;
  set_threads(1);
  render_frame(j, f1);
  set_threads(4);
  render_frame(j, f4);
  set_threads(1);
  render_frame(j, f1b);
  set_threads(threads);
  check(same_frame(f1, f4), "determinism: 1 and 4 threads give the same bytes in every buffer (all features on)");
  check(same_frame(f1, f1b), "determinism: rendering the frame again gives the same bytes");
  j.frame = 13;
  Frame g;
  render_frame(j, g);
  check(!same_bytes(f1.color, g.color), "determinism: another frame number gives another noise pattern");
  bool finite = true;
  for (float v : f1.color.d) finite = finite && std::isfinite(v) && v >= 0;
  check(finite && f1.rays > 0 && f1.seconds > 0, "frame: colour is finite and non-negative, rays and seconds are filled");
}

// ---------------------------------------------------------------------------------------------
static void test_guide() {
  Scene s;
  s.add("ground", shape::plane(12, 12, 3, 3), Material::diffuse(Vec3(0.4f)));
  s.add("ball", shape::sphere(0.7f, 32, 16), Material::glass(1.5f), Mat4::translate({-1, 0.7f, 0}));
  s.add("box", shape::box(0.5f, 0.5f, 0.5f), Material::metal(Vec3(0.9f)), Mat4::translate({1, 0.5f, 0.2f}) * Mat4::rotate_y(0.6f));
  s.add("post", shape::cylinder(0.15f, 2.0f, 16), Material::diffuse(Vec3(0.3f, 0.6f, 0.2f)), Mat4::translate({0, 1, -1}));
  s.objects[0].guide_color = Vec3(0.30f, 0.50f, 0.20f);
  s.objects[1].guide_color = Vec3(0.90f, 0.10f, 0.10f);
  s.objects[2].guide_color = Vec3(0.10f, 0.20f, 0.95f);
  Implicit im;
  im.bounds.lo = Vec3(-0.4f, 1.6f, -0.4f); im.bounds.hi = Vec3(0.4f, 2.4f, 0.4f);
  im.sdf = [](Vec3 p) { return length(p - Vec3(0, 2, 0)) - 0.35f; };
  im.guide_color = Vec3(1.0f, 0.8f, 0.0f);
  s.implicits.push_back(im);
  s.add_light(Light::sun(Vec3(-1, -1, 0), Vec3(1), 3));
  Camera cam;
  cam.pos = {0, 1.8f, 6}; cam.target = {0, 0.9f, 0}; cam.fstop = 1.4f;
  RenderJob j = make_job(s, cam, 64, 36, 4);
  j.mode = Mode::Guide;

  rt::settings().guide_style = rt::GuideStyle::Flat;
  Frame flat;
  render_frame(j, flat);
  std::vector<uint8_t> px = to_rgb8(flat.color);
  auto key8 = [](Vec3 k) { return std::vector<int>{(int)std::lround(k.x * 255), (int)std::lround(k.y * 255), (int)std::lround(k.z * 255)}; };
  int wrong = 0, kinds[8] = {0, 0, 0, 0, 0, 0, 0, 0};
  for (int y = 0; y < flat.h; ++y)
    for (int x = 0; x < flat.w; ++x) {
      int id = (int)flat.id.at(x, y);
      Vec3 want;
      if (id == 0) want = flat.depth.at(x, y) == INF && cam.ray(((float)x + 0.5f) / 64, ((float)y + 0.5f) / 36, 64.0f / 36).d.y >= 0 ? sketch::guide_sky_color() : sketch::guide_ground_color();
      else if (id == 4) want = srgb_encode(s.materials[(size_t)s.objects[3].material].base_color);  // no key: the base colour
      else if (id == 5) want = im.guide_color;
      else want = s.objects[(size_t)id - 1].guide_color;
      std::vector<int> k = key8(want);
      const uint8_t* p = &px[((size_t)y * flat.w + x) * 3];
      if (p[0] != k[0] || p[1] != k[1] || p[2] != k[2]) ++wrong;
      kinds[std::min(id, 7)]++;
    }
  check(wrong == 0 && kinds[0] > 0 && kinds[1] > 0 && kinds[2] > 0 && kinds[3] > 0 && kinds[4] > 0 && kinds[5] > 0,
        "guide, Flat: every pixel is exactly the key colour of the object Frame::id names", strf("%d of %d pixels wrong", wrong, flat.w * flat.h));

  rt::settings().guide_style = rt::GuideStyle::Shaded;
  Frame shaded, ref;
  render_frame(j, shaded);
  RenderJob js = j;
  js.cam.fstop = 0; js.cam_end.fstop = 0;
  sketch::render(js, ref);
  int differ = 0, idd = 0;
  double worst = 0, wd = 0;
  for (int y = 0; y < ref.h; ++y)
    for (int x = 0; x < ref.w; ++x) {
      Vec3 d = vabs(shaded.color.rgb(x, y) - ref.color.rgb(x, y));
      double e = max_comp(d);
      if (e > 2e-3) ++differ;
      worst = std::max(worst, e);
      idd += shaded.id.at(x, y) != ref.id.at(x, y);
      float da = shaded.depth.at(x, y), db = ref.depth.at(x, y);
      if (da != db) wd = std::max(wd, (double)std::fabs(da - db));
    }
  check(differ <= 4 && idd == 0 && wd < 2e-3, "guide, Shaded: colour, id and depth agree with lk::sketch",
        strf("%d of %d pixels differ by more than 0.002 (worst %.4f), %d ids differ, depth off by %.5f", differ, ref.w * ref.h, worst, idd, wd));
  Vec3 lit = shaded.color.rgb(2, 34);
  check(max_comp(vabs(shaded.half_a.rgb(2, 34) - lit)) == 0 && shaded.rays > 0, "guide: half buffers equal the colour and rays are counted");
}

// ---------------------------------------------------------------------------------------------
static void test_buffers() {
  // A wall 5 m in front of the camera that slides 0.5 m to the right during the exposure, a ball
  // in front of it, an implicit ball beside it, and sky above the wall.
  Scene s;
  s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(0.3f, 0.4f, 0.5f);
  int wall = s.add("wall", shape::plane(6, 2), lambert(Vec3(0.2f, 0.4f, 0.6f)), Mat4::translate({0, -0.5f, -5}) * Mat4::rotate_x(PI / 2));
  s.objects[(size_t)wall].xf_end = Mat4::translate({0.5f, 0, 0}) * s.objects[(size_t)wall].xf;
  s.add("ball", shape::sphere(0.5f, 48, 24), lambert(Vec3(0.9f, 0.1f, 0.1f)), Mat4::translate({0, 0, -3}));
  Implicit im;
  im.bounds.lo = Vec3(0.4f, -0.5f, -3.5f); im.bounds.hi = Vec3(1.4f, 0.5f, -2.5f);
  im.sdf = [](Vec3 p) { return length(p - Vec3(0.9f, 0, -3)) - 0.4f; };
  im.material = 0;
  s.implicits.push_back(im);
  Camera cam;
  cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 36; cam.sensor_mm = 36;  // half width 0.5 at 1 m
  const int W = 64, H = 32;
  RenderJob j = make_job(s, cam, W, H, 4);
  j.shutter_seconds = 1.0 / 48;
  Frame f;
  render_frame(j, f);
  // Pixel (32, 16) has its centre 0.5 px right of and below the axis.
  float px = 0.5f / W, py = -0.5f / W;  // film offsets at 1 m
  float cosr = 1.0f / std::sqrt(1 + px * px + py * py);
  check(f.id.at(32, 16) == 2.0f && f.id.at(4, 20) == 1.0f && f.id.at(32, 2) == 0.0f && f.id.at(51, 16) == 3.0f,
        "id: object index + 1, 0 for sky, implicit surfaces after the objects",
        strf("ball %.0f wall %.0f sky %.0f implicit %.0f", f.id.at(32, 16), f.id.at(4, 20), f.id.at(32, 2), f.id.at(51, 16)));
  near("depth: distance along the ray to the ball", f.depth.at(32, 16), 2.5 / cosr, 2e-3);
  {
    float wx = (4 + 0.5f - W / 2) / W, wy = -(20 + 0.5f - H / 2) / W;
    near("depth: distance along the ray to the wall off axis", f.depth.at(4, 20), 5.0 * std::sqrt(1 + wx * wx + wy * wy), 1e-4);
  }
  check(f.depth.at(32, 2) == INF, "depth: INF for sky");
  // 0.5 m at 5 m is 0.1 of the frame width: the wall was 6.4 px to the left of where it ends up.
  check(std::fabs(f.motion.at(4, 20, 0) + 6.4f) < 0.01f && std::fabs(f.motion.at(4, 20, 1)) < 0.01f && f.motion.at(32, 16, 0) == 0.0f && f.motion.at(32, 2, 0) == 0.0f,
        "motion: a wall sliding right reads -6.4 px, still things read 0", strf("wall %.3f %.3f, ball %.3f", f.motion.at(4, 20, 0), f.motion.at(4, 20, 1), f.motion.at(32, 16, 0)));
  Vec3 n = f.normal.rgb(4, 20), nb = f.normal.rgb(32, 16), a = f.albedo.rgb(4, 20), sky = f.albedo.rgb(32, 2);
  check(std::fabs(n.z - 1) < 1e-3f && nb.z > 0.95f && length(f.normal.rgb(32, 2)) == 0.0f, "normal: world-space shading normal, zero for sky");
  // The wall's albedo is blurred a little where the moving wall edge passes; (4, 20) is well inside.
  check(std::fabs(a.x - 0.2f) < 1e-3f && std::fabs(a.z - 0.6f) < 1e-3f && std::fabs(sky.z - 0.5f) < 1e-3f, "albedo: base colour at the first hit, sky colour for sky");
  Vec3 ha = f.half_a.rgb(4, 20), hb = f.half_b.rgb(4, 20), c = f.color.rgb(4, 20);
  check(max_comp(vabs((ha + hb) * 0.5f - c)) < 1e-5f, "half buffers: their mean is the colour");
  // A camera that pans right sees the sky slide left: positive x motion.
  RenderJob p = make_job(s, cam, W, H, 2);
  p.cam_end.target = {0.1f, 0, -1};
  Frame g;
  render_frame(p, g);
  check(std::fabs(g.motion.at(32, 2, 0) - 6.4f) < 0.05f, "motion: a pan of 0.1 rad reads +6.4 px on the sky", strf("%.3f", g.motion.at(32, 2, 0)));

  // Slivers. The cap of a rounded strip is a fan of triangles half a metre long and a fortieth of a
  // millimetre wide. The weights of a hit within such a triangle are badly conditioned, and a point
  // rebuilt from them can lie millimetres from where the ray met the surface, which reads as many
  // pixels of motion on a floor that does not move. The same floor as one triangle is the truth:
  // under a camera that slides sideways, the two must report the same motion everywhere.
  {
    auto floor_of = [](int strips) {
      Mesh m;
      m.p.push_back(Vec3(0, 0, -0.25f));
      for (int i = 0; i <= strips; ++i) m.p.push_back(Vec3(-0.25f + 0.5f * (float)i / (float)strips, 0, 0.25f));
      for (int i = 0; i < strips; ++i) { m.idx.push_back(0); m.idx.push_back((uint32_t)i + 1); m.idx.push_back((uint32_t)i + 2); }
      m.n.assign(m.p.size(), Vec3(0, 1, 0));
      return m;
    };
    Camera low;
    low.pos = {0.02f, 0.12f, 0.75f}; low.target = {0, 0, 0}; low.focal_mm = 65; low.sensor_mm = 36;
    // Once with the camera sliding over a floor that lies still, once with the floor sliding
    // under a camera that holds still: the second takes the point through the object's own move.
    for (int pass = 0; pass < 2; ++pass) {
      Frame fr[2];
      for (int k = 0; k < 2; ++k) {
        Scene fs;
        fs.sky.kind = Sky::Uniform; fs.sky.zenith = Vec3(0.5f);
        int floor = fs.add("floor", floor_of(k == 0 ? 1 : 20000), lambert(Vec3(0.5f)));
        RenderJob fj = make_job(fs, low, 480, 200, 1);
        if (pass == 0) { fj.cam_end.pos.x += 0.004f; fj.cam_end.target.x += 0.004f; }
        else fs.objects[(size_t)floor].xf_end = Mat4::translate({-0.004f, 0, 0}) * fs.objects[(size_t)floor].xf;
        render_frame(fj, fr[k]);
      }
      int seen = 0, off = 0;
      float worst = 0, least = 1e9f, most = 0;
      for (int y = 0; y < 200; ++y)
        for (int x = 0; x < 480; ++x) {
          if (fr[0].id.at(x, y) != 1.0f || fr[1].id.at(x, y) != 1.0f) continue;
          ++seen;
          float d = std::max(std::fabs(fr[0].motion.at(x, y, 0) - fr[1].motion.at(x, y, 0)), std::fabs(fr[0].motion.at(x, y, 1) - fr[1].motion.at(x, y, 1)));
          if (d > 0.05f) ++off;
          worst = std::max(worst, d);
          float len = std::fabs(fr[0].motion.at(x, y, 0));
          least = std::min(least, len); most = std::max(most, len);
        }
      check(seen > 20000 && least > 2.0f && off == 0,
            pass == 0 ? "motion: a floor cut into 20,000 slivers reports the motion of the same floor as one triangle, under a sliding camera"
                      : "motion: the same when the floor slides and the camera holds still",
            strf("%d pixels of floor moving %.1f to %.1f px, %d of them off by more than 0.05 px, worst %.2f px", seen, least, most, off, worst));
    }
  }
}

// ---------------------------------------------------------------------------------------------
static void test_media() {
  // A glowing wall seen through fog that only absorbs: exp(-density * distance).
  for (int k = 0; k < 2; ++k) {
    float dist = k ? 8.0f : 3.0f;
    Scene s;
    s.sky.kind = Sky::Black;
    s.add("glow", shape::plane(40, 40), Material::emissive(Vec3(2)), Mat4::translate({0, 0, -dist}) * Mat4::rotate_x(PI / 2));
    s.fog.density = 0.25f; s.fog.color = Vec3(0);
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 1500;
    RenderJob j = make_job(s, cam, 5, 5, 4);
    Frame f;
    render_frame(j, f);
    near(k ? "fog: transmittance over 8 m = exp(-density * distance)" : "fog: transmittance over 3 m = exp(-density * distance)",
         f.color.rgb(2, 2).y, 2.0 * std::exp(-0.25 * dist), 0.002);
  }
  {
    // Fog on the way from a lamp to the ground and from the ground to the camera.
    // The lamp hangs 1 m to the side of the view ray, 2 m up: sqrt(5) m from the point seen.
    Scene s = ground_scene(Vec3(0.6f));
    s.add_light(Light::point({1, 2, 0}, Vec3(1), 5.0f, 0.0f));
    s.fog.density = 0.2f; s.fog.color = Vec3(0);
    const double r0 = std::sqrt(5.0), surface = 0.6 * 5.0 * (2 / r0) / (PI * 5);
    near("fog: shadow rays are dimmed the same way", ground_level(s, 4), surface * std::exp(-0.2 * r0) * std::exp(-0.2 * 4), 0.003);
    // White fog also scatters lamp light into the view ray: the sum over the ray of
    // density * exp(-density * (way to the camera + way to the lamp)) * I / (4 pi r^2).
    s.fog.color = Vec3(1);
    double glow = 0;
    for (int i = 0; i < 4000; ++i) {
      double t = 4.0 * (i + 0.5) / 4000, y = 4 - t, r2 = 1 + (y - 2) * (y - 2);
      glow += 0.2 * std::exp(-0.2 * (t + std::sqrt(r2))) * 5.0 / (4 * PI * r2) * (4.0 / 4000);
    }
    near("fog: single scattering from a lamp matches the integral along the view ray", ground_level(s, 256, 1), surface * std::exp(-0.2 * (r0 + 4)) + glow, 0.02);
    s.fog.anisotropy = 0.6f;
    double fwd = 0;
    for (int i = 0; i < 4000; ++i) {
      double t = 4.0 * (i + 0.5) / 4000, y = 4 - t, r2 = 1 + (y - 2) * (y - 2), g = 0.6;
      double c = -(2 - y) / std::sqrt(r2);  // cosine between the view ray (down) and the way to the lamp
      double phase = (1 - g * g) / (4 * PI * std::pow(1 + g * g - 2 * g * c, 1.5));
      fwd += 0.2 * std::exp(-0.2 * (t + std::sqrt(r2))) * 5.0 * phase / r2 * (4.0 / 4000);
    }
    near("fog: anisotropy follows the Henyey-Greenstein phase function", ground_level(s, 256, 1), surface * std::exp(-0.2 * (r0 + 4)) + fwd, 0.02);
    // Height falloff: looking down through fog that thins with height.
    Scene h = ground_scene(Vec3(0.6f));
    h.add_light(Light::point({0, 2, 0}, Vec3(1), 5.0f, 0.0f));
    h.fog.density = 0.2f; h.fog.color = Vec3(0); h.fog.height_falloff = 0.5f;
    double tau = 0.2 * (1 - std::exp(-0.5 * 4)) / 0.5 + 0.2 * (1 - std::exp(-0.5 * 2)) / 0.5;
    near("fog: height falloff integrates in closed form", ground_level(h, 4), 0.6 * 5.0 / (PI * 4) * std::exp(-tau), 0.003);
  }
  {
    // A box of even smoke that only absorbs, 2 m thick, in front of a glowing wall.
    Scene s;
    s.sky.kind = Sky::Black;
    s.add("glow", shape::plane(40, 40), Material::emissive(Vec3(2)), Mat4::translate({0, 0, -6}) * Mat4::rotate_x(PI / 2));
    Volume v;
    v.bounds.lo = Vec3(-5, -5, -4); v.bounds.hi = Vec3(5, 5, -2);
    v.density = [](Vec3) { return 0.5f; };
    v.density_max = 2; v.density_scale = 1.5f; v.albedo = Vec3(0);
    s.volumes.push_back(v);
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 1500;
    RenderJob j = make_job(s, cam, 24, 24, 128);
    Frame f;
    render_frame(j, f);
    near("volume: delta tracking gives exp(-density * scale * thickness)", mean_rgb(f.color).y, 2.0 * std::exp(-0.5 * 1.5 * 2), 0.02);
    // White smoke lit from all sides loses nothing.
    Scene w;
    w.sky.kind = Sky::Uniform; w.sky.zenith = Vec3(1);
    Volume c = v;
    c.albedo = Vec3(1); c.bounds.lo = Vec3(-1, -1, -4); c.bounds.hi = Vec3(1, 1, -2);
    w.volumes.push_back(c);
    cam.focal_mm = 200;
    RenderJob k = make_job(w, cam, 8, 8, 128);
    k.q.max_depth = 64; k.q.clamp_indirect = 0;
    Frame g;
    render_frame(k, g);
    near("volume: white smoke inside a white sky stays white", mean_rgb(g.color).y, 1.0, 0.02);
  }
}

// ---------------------------------------------------------------------------------------------
static void test_implicit() {
  Frame fm, fi;
  for (int k = 0; k < 2; ++k) {
    Scene s;
    s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(0.3f);
    s.add("ground", shape::plane(20, 20), lambert(Vec3(0.5f)), Mat4::translate({0, -1, 0}));
    int mat = s.add_material(lambert(Vec3(0.7f, 0.5f, 0.3f)));
    if (k == 0) s.add("ball", s.add_mesh(shape::sphere(1.0f, 256, 128)), mat);
    else {
      Implicit im;
      im.bounds.lo = Vec3(-1.1f); im.bounds.hi = Vec3(1.1f);
      im.sdf = [](Vec3 p) { return length(p) - 1.0f; };
      im.material = mat;
      s.implicits.push_back(im);
    }
    s.add_light(Light::sun(Vec3(-0.5f, -1, -0.3f), Vec3(1), 3.0f, 0.0f));
    Camera cam;
    cam.pos = {0, 1, 5}; cam.target = {0, 0, 0}; cam.focal_mm = 40;
    RenderJob j = make_job(s, cam, 48, 32, 32);
    j.q.max_depth = 3;
    render_frame(j, k ? fi : fm);
  }
  double dd = 0, dn = 0;
  int cover = 0, idd = 0;
  for (int y = 0; y < fm.h; ++y)
    for (int x = 0; x < fm.w; ++x) {
      bool a = fm.id.at(x, y) == 2.0f, b = fi.id.at(x, y) == 2.0f;
      idd += a != b;
      if (!a || !b) continue;
      ++cover;
    }
  // Away from the rim, where a hair's width sideways is a long way in depth.
  for (int y = 10; y < 22; ++y)
    for (int x = 18; x < 30; ++x) {
      dn = std::max(dn, (double)length(fm.normal.rgb(x, y) - fi.normal.rgb(x, y)));
      dd = std::max(dd, (double)std::fabs(fm.depth.at(x, y) - fi.depth.at(x, y)));
    }
  Vec3 a = mean_rgb(fm.color), b = mean_rgb(fi.color);
  check(cover > 200 && idd <= 6 && dd < 4e-3 && dn < 0.02, "implicit sphere: same silhouette, depth and normals as a mesh sphere",
        strf("%d pixels, %d outline pixels differ, depth off by %.5f, normal by %.4f", cover, idd, dd, dn));
  near("implicit sphere: same picture as the mesh sphere (mean level, shadow included)", b.y, a.y, 0.015);
}

// ---------------------------------------------------------------------------------------------
static void test_materials() {
  // Opacity: a half-open black sheet in front of a glow lets half through.
  {
    Scene s;
    s.sky.kind = Sky::Black;
    s.add("glow", shape::plane(40, 40), Material::emissive(Vec3(2)), Mat4::translate({0, 0, -6}) * Mat4::rotate_x(PI / 2));
    Material m = lambert(Vec3(0));
    m.opacity = 0.25f;
    s.add("sheet", shape::plane(40, 40), m, Mat4::translate({0, 0, -3}) * Mat4::rotate_x(PI / 2));
    s.objects.back().casts_shadow = false;
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 1500;
    RenderJob j = make_job(s, cam, 12, 12, 64);
    j.q.max_depth = 1;
    Frame f;
    render_frame(j, f);
    near("opacity 0.25: three quarters of what is behind shows through", mean_rgb(f.color).y, 1.5, 0.03);
  }
  // Clear glass pane, thin: 1 - 2F/(1+F) straight through, F = 0.04.
  {
    Scene s;
    s.sky.kind = Sky::Black;
    s.add("glow", shape::plane(40, 40), Material::emissive(Vec3(2)), Mat4::translate({0, 0, -6}) * Mat4::rotate_x(PI / 2));
    Material m = Material::glass(1.5f);
    m.thin = true;
    s.add("pane", shape::plane(40, 40), m, Mat4::translate({0, 0, -3}) * Mat4::rotate_x(PI / 2));
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 1500;
    RenderJob j = make_job(s, cam, 12, 12, 64);
    j.q.max_depth = 8;
    Frame f;
    render_frame(j, f);
    near("thin glass: a pane passes 1 - 2F / (1 + F) of what is behind it", mean_rgb(f.color).y, 2.0 * (1 - 2 * 0.04 / 1.04), 0.03);
    // Tinted solid glass, 1 m thick: two faces and one metre of absorption.
    Scene t;
    t.sky.kind = Sky::Black;
    t.add("glow", shape::plane(40, 40), Material::emissive(Vec3(2)), Mat4::translate({0, 0, -6}) * Mat4::rotate_x(PI / 2));
    t.add("slab", shape::box(20, 20, 0.5f), Material::glass(1.5f, 0.0f, Vec3(0.5f, 0.8f, 1.0f)), Mat4::translate({0, 0, -3}));
    RenderJob k = make_job(t, cam, 12, 12, 96);
    k.q.max_depth = 12; k.q.clamp_indirect = 0;
    Frame g;
    render_frame(k, g);
    // Straight through, with every order of reflection between the two faces: T = (1-F)^2 a / (1 - F^2 a^2).
    auto through = [](double a) { return 0.96 * 0.96 * a / (1 - 0.04 * 0.04 * a * a); };
    Vec3 c = mean_rgb(g.color);
    near("solid glass: absorption follows transmission_color over one metre (red)", c.x, 2.0 * through(0.5), 0.03);
    near("solid glass: clear channel passes (1 - F)^2 and its echoes (blue)", c.z, 2.0 * through(1.0), 0.03);
  }
  // One-sided surfaces vanish from behind; a shader can repaint and light a surface.
  {
    Scene s;
    s.sky.kind = Sky::Uniform; s.sky.zenith = Vec3(1);
    Material m = lambert(Vec3(0.5f));
    m.two_sided = false;
    s.add("sheet", shape::plane(40, 40), m, Mat4::translate({0, 0, -3}) * Mat4::rotate_x(-PI / 2));  // faces away from the camera
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 1500;
    RenderJob j = make_job(s, cam, 5, 5, 8);
    Frame f;
    render_frame(j, f);
    near("two_sided = false: the back of a sheet is not there", f.color.rgb(2, 2).y, 1.0, 1e-4);
    s.materials[0].two_sided = true;
    s.materials[0].shader = [](const ShadeCtx& c, Surface& sf) { sf.base_color = Vec3(0); sf.emission = Vec3(c.uv.x >= 0 ? 0.37f : 0.0f); };
    render_frame(j, f);
    near("Material::shader: runs at every hit and its emission is seen", f.color.rgb(2, 2).y, 0.37, 1e-3);
  }
  // Depth limit and the indirect clamp.
  {
    Scene s = ground_scene(Vec3(0.8f));
    s.add("wall", shape::plane(40, 40), lambert(Vec3(0.8f)), Mat4::translate({1, 0, 0}) * Mat4::rotate_z(PI / 2));
    s.add_light(Light::sun(Vec3(1, -1, 0), Vec3(1), 3.0f, 0.0f));
    double d0 = ground_level(s, 4, 0), d1 = ground_level(s, 16, 1, 9), d4 = ground_level(s, 64, 4, 9);
    check(d0 == 0 && d1 > 0.5 && d4 > d1 * 1.05, "Quality::max_depth: 0 shows only emitters, 1 direct light, more adds bounce light", strf("%.3f %.3f %.3f", d0, d1, d4));
    RenderJob j = make_job(s, top_down(), 9, 9, 64);
    j.q.max_depth = 4; j.q.clamp_indirect = 0.02f;
    Frame f;
    render_frame(j, f);
    double clamped = mean_rgb(f.color).y;
    check(clamped >= d1 * 0.99 && clamped <= d1 + 0.02 * 1.01, "Quality::clamp_indirect: bounced light per sample stays under the cap, direct light is untouched", strf("%.4f vs direct %.4f", clamped, d1));
  }
}

// ---------------------------------------------------------------------------------------------
static void test_camera() {
  // Motion blur: a glowing square crosses half a pixel column's view during the exposure.
  {
    Scene s;
    s.sky.kind = Sky::Black;
    int sq = s.add("glow", shape::plane(1, 1), Material::emissive(Vec3(1)), Mat4::translate({-2, 0, -5}) * Mat4::rotate_x(PI / 2));
    s.objects[(size_t)sq].xf_end = Mat4::translate({2, 0, -5}) * Mat4::rotate_x(PI / 2);
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 18;  // sees 10 m across at 5 m
    RenderJob j = make_job(s, cam, 40, 8, 64);
    j.shutter_seconds = 1.0 / 48;
    Frame f;
    render_frame(j, f);
    // The square sweeps 4 m and is 1 m wide: a point in the middle of the sweep is covered a quarter of the time.
    double mid = 0;
    for (int x = 18; x < 22; ++x) mid += f.color.rgb(x, 4).y / 4;
    near("motion blur: a moving square covers a point for a quarter of the exposure", mid, 0.25, 0.08);
    j.q.motion_blur = false;
    render_frame(j, f);
    check(f.color.rgb(20, 4).y == 0.0f && f.color.rgb(12, 4).y > 0.99f, "Quality::motion_blur = false: the frame shows the shutter-open position");
    // The camera moving instead blurs the same way.
    Scene t;
    t.sky.kind = Sky::Black;
    t.add("glow", shape::plane(1, 1), Material::emissive(Vec3(1)), Mat4::translate({0, 0, -5}) * Mat4::rotate_x(PI / 2));
    RenderJob k = make_job(t, cam, 40, 8, 64);
    k.cam.pos = {2, 0, 0}; k.cam.target = {2, 0, -1}; k.cam_end.pos = {-2, 0, 0}; k.cam_end.target = {-2, 0, -1};
    k.shutter_seconds = 1.0 / 48;
    render_frame(k, f);
    mid = 0;
    for (int x = 18; x < 22; ++x) mid += f.color.rgb(x, 4).y / 4;
    near("motion blur: the same sweep made by the camera", mid, 0.25, 0.08);
  }
  // Depth of field: light is spread, not lost, and what is in focus stays sharp.
  {
    Scene s;
    s.sky.kind = Sky::Black;
    s.add("near", shape::plane(0.04f, 0.04f), Material::emissive(Vec3(1)), Mat4::translate({0, 0, -2}) * Mat4::rotate_x(PI / 2));
    Camera cam;
    cam.pos = {0, 0, 0}; cam.target = {0, 0, -1}; cam.focal_mm = 100; cam.focus = 2;  // 2 cm per pixel at 2 m
    RenderJob j = make_job(s, cam, 36, 36, 32);
    Frame sharp, focused, soft, oval;
    render_frame(j, sharp);
    j.cam.fstop = 1.0f; j.cam_end = j.cam;  // a lens 10 cm across
    render_frame(j, focused);
    j.cam.focus = 0.8f; j.cam.blades = 5; j.cam_end = j.cam;  // blur disc 15 cm across at 2 m
    render_frame(j, soft);
    j.cam.blades = 0; j.cam.squeeze = 2; j.cam_end = j.cam;
    render_frame(j, oval);
    double e0 = mean_rgb(sharp.color).y, e1 = mean_rgb(focused.color).y, e2 = mean_rgb(soft.color).y;
    auto spread = [](const Frame& f, bool along_x) {
      double m = 0, v = 0;
      for (int y = 0; y < f.h; ++y)
        for (int x = 0; x < f.w; ++x) { double l = f.color.rgb(x, y).y, d = (along_x ? x : y) + 0.5 - 18; m += l; v += l * d * d; }
      return std::sqrt(v / std::max(1e-9, m));
    };
    check(std::fabs(e1 / e0 - 1) < 0.03 && std::fabs(e2 / e0 - 1) < 0.05, "depth of field: the lens spreads light without losing any", strf("in focus %.3f, out of focus %.3f of the pinhole level", e1 / e0, e2 / e0));
    check(spread(focused, true) < spread(sharp, true) * 1.1 && spread(soft, true) > spread(sharp, true) * 2, "depth of field: sharp at the focus distance, wide away from it",
          strf("width %.2f px pinhole, %.2f focused, %.2f defocused", spread(sharp, true), spread(focused, true), spread(soft, true)));
    check(spread(oval, false) > spread(oval, true) * 1.6, "depth of field: squeeze 2 makes the blur taller than wide", strf("%.2f px wide, %.2f px tall", spread(oval, true), spread(oval, false)));
    j.q.depth_of_field = false;
    Frame off;
    render_frame(j, off);
    check(same_bytes(off.color, sharp.color), "Quality::depth_of_field = false: same bytes as a pinhole");
  }
  // Blades: every lens point lies inside the polygon and the polygon is filled evenly.
  {
    Rng rng(3);
    int outside = 0;
    double r2 = 0;
    const int N = 4000, B = 6;
    for (int i = 0; i < N; ++i) {
      Vec2 p = rt::sample_aperture(rng.v2(), B);
      float ang = std::atan2(p.y, p.x) - 0.3f, sector = TAU / B;
      float a = ang - sector * std::floor(ang / sector) - sector / 2;
      if (length(p) * std::cos(a) > std::cos(sector / 2) + 1e-4f) ++outside;
      r2 += dot(p, p);
    }
    // Mean r^2 of a regular hexagon with circumradius 1 is 5/12.
    check(outside == 0 && std::fabs(r2 / N - 5.0 / 12) < 0.01, "aperture: six blades give an evenly filled hexagon", strf("%d outside, mean r^2 %.4f (5/12 = 0.4167)", outside, r2 / N));
  }
}

// ---------------------------------------------------------------------------------------------
static void test_sampling() {
  // Adaptive sampling: same level, fewer rays, on a scene that is mostly easy.
  // A sharp sun on open ground has no noise; the ball and the ground near it do.
  Scene s = ground_scene(Vec3(0.5f));
  s.add("ball", shape::sphere(0.5f, 24, 12), Material::metal(Vec3(0.9f), 0.3f), Mat4::translate({0, 0.5f, 0}));
  s.add_light(Light::sun(Vec3(-0.3f, -1, -0.2f), Vec3(1), 3.0f, 0.0f));
  Camera cam;
  cam.pos = {0, 2, 5}; cam.target = {0, 0.4f, 0};
  RenderJob j = make_job(s, cam, 40, 24, 64);
  Frame fixed, adaptive;
  render_frame(j, fixed);
  j.q.adaptive = true; j.q.min_spp = 8; j.q.noise_target = 0.05f;
  render_frame(j, adaptive);
  double a = mean_rgb(fixed.color).y, b = mean_rgb(adaptive.color).y;
  check(adaptive.rays < fixed.rays * 0.6 && std::fabs(a - b) < 0.02 * a, "adaptive sampling: stops early where the picture is clean and keeps the level",
        strf("%.0f%% of the rays, level %.4f vs %.4f", 100.0 * adaptive.rays / fixed.rays, b, a));
  // Sharing bright bounce samples among neighbours moves light, it does not make or lose any.
  Scene r = ground_scene(Vec3(0.7f));
  r.add("wall", shape::plane(40, 40), lambert(Vec3(0.7f)), Mat4::translate({-1.5f, 0, 0}) * Mat4::rotate_z(-PI / 2));
  r.add("mirror", shape::sphere(0.5f, 32, 16), Material::metal(Vec3(0.95f), 0.1f), Mat4::translate({0, 0.5f, 0}));
  r.add_light(Light::quad({1, 2.5f, 0}, {0, 0.5f, 0}, 0.6f, 0.6f, Vec3(1), 30));
  cam.pos = {0, 3, 6};
  RenderJob k = make_job(r, cam, 48, 27, 16);
  k.q.clamp_indirect = 0;
  float keep = rt::settings().firefly;
  Frame shared, plain;
  render_frame(k, shared);
  rt::settings().firefly = 0;
  render_frame(k, plain);
  rt::settings().firefly = keep;
  auto peak = [](const Frame& f, const Frame& ref) {
    // Largest jump of a ground or wall pixel above the median of its neighbourhood.
    double worst = 0;
    for (int y = 1; y < f.h - 1; ++y)
      for (int x = 1; x < f.w - 1; ++x) {
        if (ref.id.at(x, y) == 3.0f || ref.id.at(x, y) == 0.0f) continue;
        float v[9];
        int n = 0;
        for (int dy = -1; dy <= 1; ++dy) for (int dx = -1; dx <= 1; ++dx) v[n++] = f.color.rgb(x + dx, y + dy).y;
        float c = v[4];
        std::sort(v, v + 9);
        worst = std::max(worst, (double)(c - v[4]));
      }
    return worst;
  };
  double ms = mean_rgb(shared.color).y, mp = mean_rgb(plain.color).y, ps = peak(shared, shared), pp = peak(plain, shared);
  check(std::fabs(ms / mp - 1) < 2e-4 && ps < 0.5 * pp, "bright bounce samples are shared among neighbours: same total light, no specks",
        strf("total %.5f vs %.5f, worst speck %.3f vs %.3f", ms, mp, ps, pp));
}

int main() {
  set_threads(2);
  Timer t;
  test_samples();
  test_trees();
  test_furnace();
  test_lights();
  test_sky();
  test_determinism();
  test_guide();
  test_buffers();
  test_media();
  test_implicit();
  test_materials();
  test_camera();
  test_sampling();
  std::printf("%s: %d failed, %.1f s\n", g_fail ? "FAILED" : "all passed", g_fail, t.seconds());
  return g_fail ? 1 : 0;
}
