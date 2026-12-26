// Scratch: one still of each idea with the path tracer, to choose between them. Not the film.
#include "kit/kit.h"
using namespace lk;

static float mid(float x) { return 16.0f * std::sin(x / 42.0f) + 5.0f * std::sin(x / 17.0f + 1.3f); }
static float ground(float x, float z) {
  float d = std::fabs(z - mid(x));
  float floor_y = 0.045f * (60.0f - x);
  float bedw = 7.0f + 2.0f * std::sin(x / 23.0f) + 26.0f * smoothstep(-62.0f, -100.0f, x);
  float w = smoothstep(bedw, bedw + 10.0f, d), w2 = smoothstep(bedw + 14.0f, bedw + 36.0f, d);
  float wall = 16.0f * w + 22.0f * w2;
  wall += 1.1f * std::sin(wall * 1.25f) * w;
  float n = noise::fbm(Vec2(x, z) * 0.05f, 5, 11);
  float fine = noise::fbm(Vec2(x, z) * 0.45f, 3, 5);
  return floor_y + std::min(0.02f * d * d, 2.5f) + wall + (0.8f + 4.0f * w) * n + 0.25f * fine;
}

struct Flow {
  int nx = 0, nz = 0; Vec2 lo; float dx = 1, dz = 1;
  fluid::WaterFields f;
  double t = -1;
  // bilinear: returns (u, v, foam, depth), and the surface height in *h
  void at(float x, float z, float& u, float& v, float& foam, float& depth, float& h) const {
    float fx = clampf((x - lo.x) / dx - 0.5f, 0.0f, (float)(nx - 1)), fz = clampf((z - lo.y) / dz - 0.5f, 0.0f, (float)(nz - 1));
    int i = std::min((int)fx, nx - 2), j = std::min((int)fz, nz - 2);
    float tx = fx - (float)i, tz = fz - (float)j;
    size_t c = (size_t)j * nx + i;
    auto bl = [&](const std::vector<float>& a) { return lerp(lerp(a[c], a[c + 1], tx), lerp(a[c + nx], a[c + nx + 1], tx), tz); };
    u = bl(f.u); v = bl(f.v); foam = bl(f.foam); depth = bl(f.depth); h = bl(f.bed) + depth;
  }
};
static Flow flow;
static fluid::WaterBake* g_bake = nullptr;
static void set_flow(double t, Mesh& mesh) {
  flow.nx = g_bake->nx; flow.nz = g_bake->nz; flow.lo = g_bake->lo; flow.dx = g_bake->dx; flow.dz = g_bake->dz;
  flow.f = g_bake->fields(t); flow.t = t;
  fluid::water_mesh(*g_bake, t, mesh);
  // turbulence: the faster the water, the rougher its surface
  float ph0 = fract((float)t * 0.6f), ph1 = fract((float)t * 0.6f + 0.5f), w1 = std::fabs(1 - 2 * ph0);
  for (size_t k = 0; k < mesh.p.size(); ++k) {
    Vec3& p = mesh.p[k];
    float u, v, fo, d, h;
    flow.at(p.x, p.z, u, v, fo, d, h);
    float sp = std::sqrt(u * u + v * v);
    float amp = std::min(0.22f * d, 0.035f * sp) * smoothstep(0.05f, 0.5f, d);
    Vec2 q0 = Vec2(p.x, p.z) - Vec2(u, v) * ((ph0 - 0.5f) * 1.6f), q1 = Vec2(p.x, p.z) - Vec2(u, v) * ((ph1 - 0.5f) * 1.6f);
    float n = lerp(noise::fbm(q0 * 0.55f, 3, 21), noise::fbm(q1 * 0.55f + Vec2(31, 7), 3, 22), 1 - w1);
    p.y += amp * 2.0f * n;
  }
  std::vector<Vec2> uv = mesh.uv;
  mesh.compute_normals();
  mesh.uv = uv;
}

int main(int argc, char** argv) {
  Film film("flood-ideas", 1920, 804, 24);
  static fluid::WaterBake bake;
  static fluid::Ocean sea;
  static int water_mesh_id = -1, sea_mesh_id = -1;
  film.build = [](Scene& s) {
    // --- canyon ---
    fluid::WaterParams wp;
    wp.nx = 480; wp.nz = 195;
    wp.lo = Vec2(-170, -65); wp.hi = Vec2(150, 65);
    wp.terrain = ground;
    wp.surface = [](float x, float) { return x < -60.0f ? 19.0f : -100.0f; };
    fluid::Wall dam;
    dam.a = Vec2(-60, -66); dam.b = Vec2(-60, 66); dam.thickness = 2.0f; dam.top = 22; dam.remove_at = 0.5; dam.lower_seconds = 0.5;
    wp.walls.push_back(dam);
    wp.open[1] = true;
    wp.duration = 9;
    bake = fluid::bake_water(wp);
    std::fprintf(stderr, "bake %.1f s, %lld steps, %.1f MB\n", bake.bake_seconds, bake.solver_steps, bake.bytes() / 1048576.0);
    Material rock = Material::diffuse(srgb(0.62f, 0.40f, 0.26f), 0.9f);
    rock.shader = [](const ShadeCtx& c, Surface& sf) {
      float band = noise::fbm(Vec2(c.p.y * 0.9f + 0.6f * noise::perlin(Vec2(c.p.x, c.p.z) * 0.06f), 0.3f), 3, 3);
      sf.base_color = lerp(srgb(0.70f, 0.42f, 0.25f), srgb(0.46f, 0.26f, 0.17f), saturate(0.5f + 1.4f * band));
    };
    s.add("ground", shape::heightfield(320, 130, 640, 260, [](float x, float z) { return ground(x - 10.0f, z); }), rock, Mat4::translate(Vec3(-10, 0, 0)));
    water_mesh_id = s.add_mesh(Mesh());
    g_bake = &bake;
    Material wm = fluid::water_material(Vec3(0.42f, 0.50f, 0.40f));
    wm.shader = [](const ShadeCtx& c, Surface& sf) {
      float u, v, fo, d, h;
      flow.at(c.p.x, c.p.z, u, v, fo, d, h);
      float t = (float)flow.t, ph0 = fract(t * 0.8f), ph1 = fract(t * 0.8f + 0.5f), w1 = std::fabs(1 - 2 * ph0);
      Vec2 p(c.p.x, c.p.z), vel(u, v);
      Vec2 q0 = p - vel * ((ph0 - 0.5f) * 1.2f), q1 = p - vel * ((ph1 - 0.5f) * 1.2f);
      noise::N2 a = noise::fbm_d(q0 * 1.7f, 4, 41), b = noise::fbm_d(q1 * 1.7f + Vec2(13, 5), 4, 42);
      float nv = lerp(a.v, b.v, 1 - w1);
      Vec2 g = lerp(a.d, b.d, 1 - w1);
      float sp = length(vel);
      float rough = saturate(0.15f + sp * 0.06f);
      sf.normal = normalize(sf.normal + Vec3(-g.x, 0, -g.y) * (0.35f * rough));
      float foam = smoothstep(0.25f, 0.8f, fo * 1.3f + 0.55f * nv + 0.03f * sp - 0.25f * smoothstep(0.0f, 0.4f, d) + 0.25f);
      sf.base_color = lerp(sf.base_color, Vec3(0.86f, 0.84f, 0.78f), foam);
      sf.transmission *= 1.0f - foam;
      sf.roughness = lerp(0.05f, 0.75f, foam);
    };
    s.add("water", water_mesh_id, s.add_material(wm));
    Volume mist;
    mist.name = "mist";
    mist.bounds.grow(Vec3(-170, 0, -65)); mist.bounds.grow(Vec3(150, 40, 65));
    mist.density = [](Vec3 p) {
      float u, v, fo, d, h;
      flow.at(p.x, p.z, u, v, fo, d, h);
      if (d < 0.02f || p.y < h - 0.5f) return 0.0f;
      float sp = std::sqrt(u * u + v * v);
      float src = saturate(fo * 1.5f) * saturate(sp / 12.0f);
      float nz = 0.6f + 0.8f * noise::fbm(Vec3(p.x, p.y * 1.5f, p.z) * 0.35f, 3, 9);
      return 0.5f * src * std::exp(-(p.y - h) / 2.2f) * std::max(0.0f, nz);
    };
    mist.density_max = 1.0f; mist.albedo = Vec3(0.95f, 0.93f, 0.9f);
    s.volumes.push_back(mist);
    // --- ocean ---
    fluid::OceanParams op;
    op.significant_height = 3.6f; op.peak_wavelength = 95; op.spread = 16; op.wind_dir = 2.6f; op.seed = 4; op.min_wavelength = 0.35f; op.waves = 128; op.choppiness = 1.0f; op.foam = 0.6f;
    sea = fluid::Ocean::make(op);
    sea_mesh_id = s.add_mesh(Mesh());
    s.add("sea", sea_mesh_id, s.add_material(fluid::ocean_material(&sea, 0, Vec3(0.30f, 0.55f, 0.62f))));
    s.add("seabed", shape::plane(40000, 40000), Material::diffuse(Vec3(0.05f, 0.16f, 0.17f), 1.0f), Mat4::translate(Vec3(0, -30, 0)));
    Mesh tower = shape::lathe({{0, 0}, {4.2f, 0}, {4.2f, 0}, {3.0f, 24}, {3.0f, 24}, {4.0f, 24.4f}, {4.0f, 25.4f}, {4.0f, 25.4f}, {2.4f, 25.4f}, {2.4f, 29}, {2.4f, 29}, {2.9f, 29.3f}, {0, 31.5f}}, 48);
    s.add("tower", tower, Material::diffuse(Vec3(0.85f, 0.84f, 0.80f), 0.6f), Mat4::translate(Vec3(520, 6, 40)));
    s.add("rock", proc::rock(3, 16.0f, 40, 0.35f), Material::diffuse(Vec3(0.10f, 0.09f, 0.09f), 0.9f), Mat4::translate(Vec3(520, -2, 40)) * Mat4::scale(Vec3(1.6f, 0.6f, 1.3f)));
  };
  film.shot("dam", 1.0, [](const FrameCtx& f, Scene& s, Camera& cam) {
    s["sea"].visible = s["tower"].visible = s["rock"].visible = s["seabed"].visible = false;
    s["ground"].visible = s["water"].visible = true;
    s.sky.kind = Sky::Physical; s.sky.turbidity = 3.0f;
    s.sky.sun_dir = normalize(Vec3(0.75f, 0.2f, -0.45f));
    s.fog.density = 0.0015f; s.fog.color = Vec3(1.0f, 0.9f, 0.8f); s.fog.height_falloff = 0.03f; s.fog.base_height = 0;
    set_flow(4.6 + f.t, *s.meshes[(size_t)water_mesh_id]);
    s.volumes[0].visible = true;
    float cx = 40.0f;
    cam.pos = Vec3(cx, ground(cx, mid(cx) + 10.0f) + 1.5f, mid(cx) + 10.0f);
    cam.target = Vec3(cx - 40.0f, ground(cx - 40, mid(cx - 40)) + 3.0f, mid(cx - 40.0f));
  }).lens(24);
  film.shot("dam-wide", 1.0, [](const FrameCtx& f, Scene& s, Camera& cam) {
    s["sea"].visible = s["tower"].visible = s["rock"].visible = s["seabed"].visible = false;
    s["ground"].visible = s["water"].visible = true;
    s.sky.kind = Sky::Physical; s.sky.turbidity = 3.0f;
    s.sky.sun_dir = normalize(Vec3(0.75f, 0.2f, -0.45f));
    s.fog.density = 0.0015f; s.fog.color = Vec3(1.0f, 0.9f, 0.8f); s.fog.height_falloff = 0.03f; s.fog.base_height = 0;
    set_flow(3.2 + f.t, *s.meshes[(size_t)water_mesh_id]);
    s.volumes[0].visible = true;
    cam.pos = Vec3(8, 30, 34);
    cam.target = Vec3(-45, 12, 0);
  }).lens(28);
  film.shot("ocean", 1.0, [](const FrameCtx& f, Scene& s, Camera& cam) {
    s["sea"].visible = s["tower"].visible = s["rock"].visible = s["seabed"].visible = true;
    s.volumes[0].visible = false;
    s["ground"].visible = s["water"].visible = false;
    s.sky.kind = Sky::Physical; s.sky.turbidity = 4.0f;
    s.sky.sun_dir = normalize(Vec3(1.0f, 0.085f, 0.28f));
    s.fog.density = 0.0022f; s.fog.color = Vec3(1.0f, 0.93f, 0.86f); s.fog.height_falloff = 0.02f; s.fog.base_height = 0;
    double t = 4.0 + f.t;
    float x = 12.0f * (float)t;
    cam.pos = Vec3(x, sea.height(x, 0, t) + 2.2f, 0);
    cam.target = Vec3(520, 14, 40);
    fluid::ocean_mesh(sea, cam, t, 2.39f, *s.meshes[(size_t)sea_mesh_id]);
  }).lens(27);
  film.preview_q.spp = 24; film.preview_q.max_depth = 6;
  Look look;
  look.exposure = 1.6f;
  look.letterbox = 0;
  return run(film, look, argc, argv);
}
