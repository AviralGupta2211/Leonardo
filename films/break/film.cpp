// break - a wrecking ball swings through a brick wall at the end of the day.
// Four shots, ten seconds: the swing (real time), the hit (quarter speed), the fall from above
// (half speed), and the breach with the sun in it while the ball swings back (real time).
//
//   make -C films film NAME=break
//   ./films/build/break --list
//   ./films/build/break --mode guide --check --threads 2
//   ./films/build/break --stills 2 --res 960x402 --threads 2
//   ./films/build/break --mode preview --check --threads 2
//   ./films/build/break --mode final --resume --keep-cache
//   ./films/build/break --mode final --regrade --check     (a new look from the saved frames)
#include "kit/kit.h"

// Film grain of the look; a define so a test build can switch it off to measure shimmer.
#ifndef BREAK_GRAIN
#define BREAK_GRAIN 0.010f
#endif

#include <filesystem>

using namespace lk;
namespace au = lk::audio;

namespace {

// ---------------------------------------------------------------------------------------------
// 1. The shot list: lengths in film seconds, and the story times picture and sound share.
// ---------------------------------------------------------------------------------------------
constexpr double T1 = 2.25, T2 = 3.0, T3 = 2.0, T4 = 2.75;
constexpr double FILM = T1 + T2 + T3 + T4;  // 10 s, 240 frames
constexpr double RATE2 = 0.25, RATE3 = 0.5; // story seconds per film second in the slow shots
constexpr double HIT = T1 + 0.0625;         // story time at which the ball first touches the wall
constexpr double S1 = 0.0;                  // story time on the first frame of each shot
constexpr double S2 = T1;                   // shot 2 carries straight on: the hit is 6 frames in
constexpr double S3 = HIT + 0.40;           // from above, overlapping the end of shot 2
constexpr double S4 = HIT + 1.90;           // the ball is near the top of its far swing
constexpr double STORY_END = S4 + T4;
constexpr double F2 = T1, F3 = T1 + T2, F4 = T1 + T2 + T3;  // film time at which each shot begins
constexpr double HIT_FILM = F2 + (HIT - S2) / RATE2;         // 2.5 s: film frame 60

// The world, metres.
constexpr float BALL_R = 0.62f;    // a steel ball of about 7.8 t
constexpr float CABLE = 10.0f;     // pivot to the ball's centre
constexpr float BALL_Y = 1.55f;    // height of the ball's centre at the bottom of the swing
constexpr float PIVOT_X = -0.35f;
constexpr float THETA0 = 0.838f;   // 48 degrees: the top of the back swing
constexpr float KEEP = 0.86f;      // share of its speed the ball keeps through the wall
constexpr float BRICK_L = 0.42f, BRICK_H = 0.20f, BRICK_T = 0.22f;  // a 35 kg block
constexpr int WALL_BRICKS = 17, WALL_ROWS = 19;                     // 7.2 m by 3.8 m
constexpr float SHOCK = 0.04f;     // rigid::Settings::shock_speed: how firmly the remains stand
const Vec3 PIVOT(PIVOT_X, BALL_Y + CABLE, 0);
const Vec3 BREACH(0, 1.75f, 0);    // where the hole will be; the sun line passes through it

// The sun sits low behind the wall as seen from shots 1 and 4.
const float SUN_EL = radians(4.0f), SUN_AZ = radians(131.3f);
Vec3 to_sun() { return cine::dir_from_angles(SUN_AZ, SUN_EL); }

// ---------------------------------------------------------------------------------------------
// 2. Motion is a function of story time. The swing is a real pendulum, integrated once.
// ---------------------------------------------------------------------------------------------
struct Swing {
  std::vector<float> th;  // angle from the vertical, from the top of the back swing on
  double dt = 1.0 / 960.0;
  double s_hit = 0;       // seconds from the top of the back swing to contact
  Swing() {
    const double g = 9.81, L = CABLE;
    const double contact = std::asin(((double)(-BRICK_T * 0.5f - BALL_R) - (double)PIVOT_X) / L);
    double a = -(double)THETA0, w = 0;
    bool struck = false;
    int n = (int)((STORY_END + 3.0) / dt) + 2;
    th.reserve((size_t)n);
    for (int i = 0; i < n; ++i) {
      th.push_back((float)a);
      w += (-(g / L) * std::sin(a) - 0.015 * w) * dt;
      double a2 = a + w * dt;
      if (!struck && a2 >= contact) {
        struck = true;
        s_hit = ((double)i + (contact - a) / (a2 - a)) * dt;
        w *= (double)KEEP;  // the wall takes its share
      }
      a = a2;
    }
  }
};
const Swing& swing() { static const Swing s; return s; }
double apex_time() { return HIT - swing().s_hit; }
float theta(double t) {
  const Swing& s = swing();
  double x = std::abs(t - apex_time()) / s.dt;  // before the top the ball rises along the same arc
  size_t i = std::min((size_t)x, s.th.size() - 2);
  return lerp(s.th[i], s.th[i + 1], saturate((float)(x - (double)i)));
}
Vec3 ball_at(double t) {
  float a = theta(t);
  return PIVOT + Vec3(std::sin(a), -std::cos(a), 0) * CABLE;
}
Mat4 arm_xf(double t) { return Mat4::translate(PIVOT) * Mat4::rotate_z(theta(t)); }

// The wall and the ball, simulated once and looked up by story time.
struct Sim {
  rigid::Bake bake;
  rigid::Group wall;
  int ball = -1;
  Sim() {
    rigid::World w;
    w.cfg.shock_speed = SHOCK;
    w.cfg.angular_damping = 0.15f;
    w.add_ground(0);
    rigid::WallSpec spec;
    spec.yaw = radians(90.0f);  // the wall runs along Z; the ball travels along +X
    spec.bricks = WALL_BRICKS;
    spec.rows = WALL_ROWS;
    spec.brick = Vec3(BRICK_L, BRICK_H, BRICK_T);
    spec.density = 1900;
    spec.friction = 0.75f;
    wall = rigid::wall(w, spec);
    ball = w.add_kinematic_sphere(BALL_R, [](double t) {
      rigid::Pose p;
      p.p = ball_at(t);
      return p;
    });
    std::filesystem::create_directories("renders/break/cache");
    bake = rigid::bake_cached(w, STORY_END + 0.15, "renders/break/cache/wall.bake");
  }
};
Sim& sim() { static Sim s; return s; }

rigid::Particles g_chips;
rigid::Group g_chip_objects;
int g_ball = -1, g_lug = -1, g_cable = -1;

// ---------------------------------------------------------------------------------------------
// 3. Cameras: one function per shot, so the sound can ask where the listener stands.
// ---------------------------------------------------------------------------------------------
Camera cam_swing(double u, double) {
  Camera c = cine::lens(25, 8.0f);
  c.pos = BREACH - to_sun() * 16.0f;  // in the wall's shadow, on the line from the sun through the breach-to-be
  c.target = Vec3(-3.0f, 2.9f, 0);    // between the top of the swing and the wall
  return cine::push_in(c, 1.1f, (float)u, ease::linear);
}
Camera cam_hit(double u, double story) {
  Camera c = cine::lens(35, 5.6f);
  c.pos = Vec3(5.0f, 0.85f, 5.7f) + Vec3(-0.35f, 0.10f, -0.30f) * (float)u;  // creeps toward the wall
  Vec3 hit(0.15f, 1.60f, 0);
  float lead = std::max(0.0f, ball_at(story).x - hit.x) * ease::smooth(span(story, HIT, HIT + 0.30));
  c.target = hit + Vec3(0.42f * lead, 0.05f * lead, 0);  // follows the ball out, lagging it
  return cine::focus_on(c, Vec3(0.6f, 1.6f, 0.4f));
}
Camera cam_top(double u, double) {
  Camera c = cine::lens(24, 8.0f);
  c.pos = Vec3(3.9f, 9.7f - 1.2f * ease::smooth((float)u), 1.5f);
  c.target = Vec3(3.75f, 0, 0.35f);
  c.up = Vec3(0, 0, -1);  // +X stays screen right, so the ball still travels left to right
  c.roll = radians(lerp(-5.0f, 4.0f, ease::smooth((float)u)));
  return c;
}
Camera cam_breach(double u, double) {
  Camera c = cine::lens(32, 5.6f);
  c.pos = BREACH - to_sun() * 12.5f;
  c.target = BREACH;
  c = cine::push_in(c, 1.6f, (float)u, ease::linear);  // stays on the sun line
  c = cine::pan(c, radians(-5.5f), 1.0f);              // breach on the right third, room for the ball on the left
  return cine::tilt(c, radians(3.5f), 1.0f);
}
struct Seg { double film0, story0, rate, len; };
const Seg SEGS[4] = {{0, S1, 1, T1}, {F2, S2, RATE2, T2}, {F3, S3, RATE3, T3}, {F4, S4, 1, T4}};
Camera camera_at_film(double ft) {
  int k = ft < F2 ? 0 : ft < F3 ? 1 : ft < F4 ? 2 : 3;
  double u = saturate((float)((ft - SEGS[k].film0) / SEGS[k].len));
  double story = SEGS[k].story0 + (ft - SEGS[k].film0) * SEGS[k].rate;
  return k == 0 ? cam_swing(u, story) : k == 1 ? cam_hit(u, story) : k == 2 ? cam_top(u, story) : cam_breach(u, story);
}

// ---------------------------------------------------------------------------------------------
// 4. The world, built once.
// ---------------------------------------------------------------------------------------------
void ground_shader(const ShadeCtx& c, Surface& s) {
  Vec2 q(c.p.x, c.p.z);
  float patch = noise::fbm(q * 0.13f, 4, 11), grit = noise::fbm(q * 3.1f, 3, 12);
  Vec3 col = s.base_color * (1.0f + 0.30f * patch + 0.14f * grit);
  // Poured slabs, 3.2 m square: a dark joint, never thinner than a pixel.
  float w = std::max(0.012f, c.footprint);
  float jx = std::abs(q.x / 3.2f - std::round(q.x / 3.2f)) * 3.2f, jz = std::abs((q.y + 1.1f) / 3.2f - std::round((q.y + 1.1f) / 3.2f)) * 3.2f;
  float joint = std::max(1.0f - smoothstep(0.0f, w, jx), 1.0f - smoothstep(0.0f, w, jz)) * std::min(1.0f, 0.012f / w * 2.5f);
  // A lighter tone per slab, so the yard is not one sheet.
  float slab = noise::value(Vec2(std::floor(q.x / 3.2f + 0.5f), std::floor((q.y + 1.1f) / 3.2f + 0.5f)) * 7.31f, 5);
  col = col * (0.92f + 0.16f * slab);
  s.base_color = lerp(col, col * 0.35f, saturate(joint));
  s.roughness = 0.93f;
}
// Bricks: a mottled face, and light mortar on the beds, the ends and the rim of each face.
Material brick_material(Vec3 tint, uint32_t seed) {
  Material m = Material::diffuse(tint, 0.9f);
  m.shader = [tint, seed](const ShadeCtx& c, Surface& s) {
    float ex = BRICK_L * 0.5f - std::abs(c.po.x), ey = BRICK_H * 0.5f - std::abs(c.po.y);
    Vec3 o((float)(c.object % 97) * 1.7f, (float)(c.object % 31) * 2.3f, (float)(seed % 13));
    float n = noise::fbm(c.po * 11.0f + o, 3, seed), big = noise::fbm(c.po * 2.5f + o, 2, seed + 3);
    Vec3 col = tint * (1.0f + 0.30f * n + 0.22f * big);
    float edge = std::min(ex, ey) + 0.004f * n;
    Vec3 mortar = Vec3(0.46f, 0.43f, 0.39f) * (1.0f + 0.25f * n);
    s.base_color = lerp(mortar, col, smoothstep(0.006f, 0.011f, edge));
  };
  return m;
}

void build(Scene& s) {
  Sim& S = sim();

  Material ground = Material::diffuse(Vec3(0.31f, 0.285f, 0.26f), 0.93f);
  ground.shader = ground_shader;
  int g = s.add("ground", shape::plane(1200, 1200), ground);
  s.objects[(size_t)g].guide_color = Vec3(0.42f, 0.42f, 0.40f);

  // The wall. Every brick takes the name "bricks", so the checks measure the wall as one thing.
  rigid::Dress dress;
  dress.prefix = "brick";
  const Vec3 tints[6] = {Vec3(0.42f, 0.13f, 0.08f), Vec3(0.35f, 0.11f, 0.07f), Vec3(0.47f, 0.17f, 0.10f),
                         Vec3(0.29f, 0.10f, 0.07f), Vec3(0.50f, 0.21f, 0.12f), Vec3(0.39f, 0.15f, 0.10f)};
  for (uint32_t i = 0; i < 6; ++i) dress.materials.push_back(s.add_material(brick_material(tints[i], 20 + i)));
  dress.guide_colors = {Vec3(0.2f, 0.4f, 1.0f)};
  rigid::add_objects(s, S.bake, S.wall, dress);
  for (int b = S.wall.first; b < S.wall.end(); ++b)
    if (S.bake.object[(size_t)b] >= 0) s.objects[(size_t)S.bake.object[(size_t)b]].name = "bricks";

  // The ball: forged steel gone to rust, on a lug and a wire rope that leaves the top of the frame.
  Material iron = Material::metal(Vec3(0.30f, 0.27f, 0.25f), 0.42f);
  iron.shader = [](const ShadeCtx& c, Surface& sf) {
    float n = noise::fbm(c.po * 3.2f, 4, 41), f = noise::fbm(c.po * 19.0f, 3, 42);
    float rust = smoothstep(-0.05f, 0.35f, n + 0.35f * f);
    sf.base_color = lerp(Vec3(0.33f, 0.31f, 0.30f), Vec3(0.30f, 0.15f, 0.08f), rust);
    sf.metallic = lerp(1.0f, 0.25f, rust);
    sf.roughness = lerp(0.36f, 0.85f, rust);
  };
  g_ball = s.add("ball", shape::sphere(BALL_R, 96, 48), iron);
  s.objects[(size_t)g_ball].guide_color = Vec3(1, 0, 0);
  Material steel = Material::metal(Vec3(0.20f, 0.19f, 0.18f), 0.5f);
  g_lug = s.add("rigging", shape::cylinder(0.17f, 0.34f, 32), steel);
  g_cable = s.add("rigging", shape::cylinder(0.032f, CABLE - BALL_R - 0.3f, 12), steel);
  s.objects[(size_t)g_lug].guide_color = s.objects[(size_t)g_cable].guide_color = Vec3(1, 0.8f, 0);

  // Chips thrown by the impacts, and a spray out of the far face on the first strike.
  g_chips.drag = 0.9f;
  g_chips.bounce = 0.25f;
  rigid::EmitStyle st;
  st.speed_min = 1.0f; st.speed_max = 4.0f; st.spread = 1.0f;
  st.life_min = 2.5f; st.life_max = 6.0f; st.size_min = 0.015f; st.size_max = 0.045f; st.jitter = 0.12f;
  rigid::emit_from_events(g_chips, S.bake.events, 0.012f, 4, st, 7, 60.0f);
  rigid::EmitStyle spray = st;
  spray.speed_min = 3.0f; spray.speed_max = 11.0f; spray.spread = 0.75f; spray.jitter = 0.45f; spray.size_max = 0.06f;
  rigid::emit_burst(g_chips, HIT + 0.015, Vec3(0.25f, BALL_Y + 0.1f, 0), Vec3(1, 0.35f, 0), 220, spray, 9);
  int chip_mat = s.add_material(Material::diffuse(Vec3(0.40f, 0.15f, 0.09f), 0.9f));
  g_chip_objects = rigid::add_particle_objects(s, g_chips, chip_mat, "chip", Vec3(0.2f, 0.4f, 1.0f));
  for (int i = g_chip_objects.first; i < g_chip_objects.end(); ++i) s.objects[(size_t)i].name.clear();  // not measured

  // A low skyline in the haze, with a gap where the sun goes down.
  Material far = Material::diffuse(Vec3(0.20f, 0.19f, 0.19f), 0.9f);
  int far_mat = s.add_material(far);
  for (uint32_t i = 0; i < 46; ++i) {
    Rng r = rng_for(77, i, 0, 0);
    float az = radians(360.0f * ((float)i + r.f() * 0.8f) / 46.0f);
    float off = std::abs(std::remainder(az - SUN_AZ, 2.0f * PI));
    if (off < radians(11.0f)) continue;
    float dist = r.range(150.0f, 300.0f), hgt = r.range(5.0f, 11.0f) + (off > radians(45.0f) ? r.range(0.0f, 16.0f) : 0.0f);
    float wid = r.range(10.0f, 30.0f), dep = r.range(8.0f, 18.0f);
    Vec3 p(std::sin(az) * dist, hgt * 0.5f, std::cos(az) * dist);
    int ob = s.add("", s.add_mesh(shape::box(wid * 0.5f, hgt * 0.5f, dep * 0.5f)), far_mat, Mat4::translate(p) * Mat4::rotate_y(az + r.range(-0.4f, 0.4f)));
    s.objects[(size_t)ob].guide_color = Vec3(0.55f, 0.55f, 0.55f);
  }

  // Sun, sky and the dust in the air. The preset's haze is for clear air; a demolition yard is not.
  cine::sun_sky(s, cine::TimeOfDay::GoldenHour, SUN_EL, SUN_AZ);
  s.fog.density = 0.0035f;
  s.fog.height_falloff = 0.05f;
  s.fog.anisotropy = 0.78f;
}

void animate(const FrameCtx& f, Scene& s) {
  Sim& S = sim();
  rigid::apply(s, S.bake, f.story);
  rigid::apply_particle_objects(s, g_chip_objects, g_chips, f.story);
  Mat4 arm = arm_xf(f.story);
  s.objects[(size_t)g_ball].xf = arm * Mat4::translate({0, -CABLE, 0});
  s.objects[(size_t)g_lug].xf = arm * Mat4::translate({0, -CABLE + BALL_R + 0.10f, 0});
  s.objects[(size_t)g_cable].xf = arm * Mat4::translate({0, -(CABLE - BALL_R - 0.3f) * 0.5f, 0});
}

// ---------------------------------------------------------------------------------------------
// 5. Sound, from the same story times and the simulation's own impacts.
// ---------------------------------------------------------------------------------------------
bool score(const std::string& wav) {
  Sim& S = sim();
  au::Mixer mix(FILM);

  // The bed: wind over the yard and a low tone that the hit takes away.
  mix.add("air", au::wind(FILM, 280, 0.30f, 1), 0, -17);
  mix.add("air", au::drone(FILM, 41, 0.22f, 2), 0, -15);

  // Shot 1: the rope takes the load at the top of the swing, then the air the ball pushes aside.
  mix.add("fx", au::impact(1.2, 170, 0.35f, 3, au::Solid::Metal), apex_time(), -15, -0.5f);
  mix.add("fx", au::tick(0.12, 1700, 0.5f, 4), apex_time() + 0.07, -20, -0.45f);
  const double rise = 1.75;
  mix.add("fx", au::riser(rise, 70, 0.45f, 5), HIT_FILM - rise, -9);       // stops dead on the hit
  mix.add("fx", au::whoosh(1.5, 320, 0.35f, 6), T1 - 0.6 * 1.5 - 0.05, -10);  // peaks on the cut

  // The hit, film frame 60, heard in slow motion: low, long, and the tone drops out from under it.
  mix.add("hit", au::boom(3.4, 38, 0.55f, 7), HIT_FILM, -1);
  mix.add("hit", au::sub_drop(2.6, 84, 0.35f, 8), HIT_FILM, -5);
  mix.add("hit", au::impact(0.6, 210, 0.8f, 9, au::Solid::Stone), HIT_FILM, -2, 0.1f);
  mix.add("hit", au::impact(2.6, 96, 0.55f, 10, au::Solid::Metal), HIT_FILM + 0.02, -9, 0.15f);
  mix.add("hit", au::rumble(T2 - 0.2, 44, 0.45f, 11), HIT_FILM - 0.05, -10);
  mix.add("hit", au::rumble(T3 + 0.4, 50, 0.35f, 12), F3 - 0.2, -15);

  // Every recorded impact, placed in each shot that shows it. A slowed shot plays it lower and longer.
  for (int k = 0; k < 4; ++k) {
    const Seg& sg = SEGS[k];
    std::vector<au::Event> stone, steel;
    for (const rigid::ContactEvent& e : S.bake.events) {
      double ts = (double)e.time;
      if (ts < sg.story0 || ts >= sg.story0 + sg.len * sg.rate || e.impulse < 6.0f) continue;
      double ft = sg.film0 + (ts - sg.story0) / sg.rate;
      bool ball = e.a == S.ball || e.b == S.ball;
      float pitch = (float)std::pow(sg.rate, 0.6) * (ball ? 0.8f : 1.0f);
      (ball ? steel : stone).push_back(au::Event(ft, std::min(e.impulse, 900.0f), e.point, pitch));
    }
    au::EventParams ep;
    ep.voice = au::impact_of(au::Solid::Stone);
    ep.hz = 330;
    ep.dur = 0.5 / std::sqrt(sg.rate);
    ep.bright = 0.5f;
    ep.ref_strength = 120.0f;
    ep.ref_distance = 6.0f;
    ep.rolloff = 0.6f;
    ep.max_gain_db = 6;
    ep.delay = false;  // cut to the picture, not to the speed of sound
    auto listener = [](double ft) { return au::Listener(camera_at_film(ft)); };
    if (!stone.empty()) mix.add("bricks", au::place_events(stone, listener, ep, FILM), 0, k == 3 ? -7.0f : -9.0f);
    ep.hz = 150;
    ep.ref_strength = 600.0f;
    ep.dur = 0.8 / std::sqrt(sg.rate);
    if (!steel.empty()) mix.add("bricks", au::place_events(steel, listener, ep, FILM), 0, -12);
  }

  // Shot 4: the ball comes back through its own hole. Find the moment from the swing itself.
  double back = HIT + 0.5;
  while (back < STORY_END && !(theta(back) > 0 && theta(back + 0.01) <= 0)) back += 0.01;
  const double back_film = F4 + (back - S4);
  if (back < STORY_END) {
    mix.add("fx", au::whoosh(1.6, 260, 0.3f, 13), back_film - 0.6 * 1.6, -8);
    mix.add("hit", au::boom(2.0, 46, 0.35f, 14), back_film, -9);
  }
  mix.add("tone", au::bell(4.0, 110, 0.25f, 15), F4 + 0.05, -13, 0.1f);   // the breach: light comes through
  mix.add("tone", au::pad(T4 + 0.3, 82.4f, 0.3f, 16), F4 - 0.3, -15);
  mix.add("tone", au::pad(T4 + 0.3, 123.5f, 0.25f, 17), F4 - 0.3, -19);

  mix.send("fx", -12).send("hit", -13).send("bricks", -11).send("tone", -7);
  mix.reverb.decay = 2.6f;
  mix.reverb.size = 1.3f;
  mix.duck("air", "hit", 9);
  mix.fade(0.25, 0.7);
  bool ok = mix.render(wav);
  std::printf("[score] hit at %.3f s (frame %.0f), ball back at %.3f s; %s\n", HIT_FILM, HIT_FILM * 24.0, back_film,
              mix.summary().c_str());
  return ok;
}

}  // namespace

int main(int argc, char** argv) {
  Film film("break", 1920, 804, 24);
  film.build = build;
  film.animate = animate;

  film.shot("01-swing", T1, [](const FrameCtx& f, Scene&, Camera& cam) { cam = cam_swing(f.u, f.story); })
      .lens(25)
      .story(S1)
      .describe("Wide, low, backlit. The wall stands between us and the sun; the ball tops its back swing on the left and falls toward it. Slow push.");
  film.shot("02-hit", T2, [](const FrameCtx& f, Scene&, Camera& cam) { cam = cam_hit(f.u, f.story); })
      .lens(35)
      .story(S2)
      .rate(RATE2)
      .describe("Quarter speed, far side, low: six frames of a still sunlit wall, then the ball comes through it left to right. The camera creeps in and follows it out.");
  film.shot("03-fall", T3, [](const FrameCtx& f, Scene&, Camera& cam) { cam = cam_top(f.u, f.story); })
      .lens(24)
      .story(S3)
      .rate(RATE3)
      .describe("Half speed, straight down from under the jib. Bricks fan across the slabs and land with their long shadows; the ball rises toward the lens. Slow descent, slow roll.");
  film.shot("04-breach", T4, [](const FrameCtx& f, Scene&, Camera& cam) { cam = cam_breach(f.u, f.story); })
      .lens(32)
      .story(S4)
      .describe("Real time, the first axis again. The sun stands in the breach; the last bricks settle; the ball swings back through its own hole and up over us.");

  // 6. What must be true of the picture, written down before rendering.
  auto& ex = check::expect();
  ex.film().shots(4).duration(FILM);
  ex.all().exposure().no_black_frames().no_clipping(0.03).no_flicker(0.03);
  ex.all().camera().above_ground(0, 0.3).speed_max(3);
  ex.shot(1).object("ball").visible().in_frame().moves_right(0.15);
  ex.shot(1).object("ball").at_end().height(0.10, 0.30);
  ex.shot(1).object("bricks").in_frame(0.02).height(0.30, 0.60).x(0.52, 0.80).still(0.06);
  ex.shot(1).object("ball").left_of("bricks");
  ex.shot(2).object("bricks").width(0.6, 1.0).at_start().height(0.7, 1.0);
  ex.shot(2).object("ball").during(0.35, 1.0).visible(0.01).moves_right(0.15);
  ex.shot(2).object("ball").at(0.7).x(0.35, 0.8);
  ex.shot(3).object("ball").visible(0.01).moves_right(0.03).grows(1.1);
  ex.shot(3).object("ball").right_of("bricks");
  ex.shot(3).camera().height(8.0, 10.0);
  ex.shot(4).object("bricks").height(0.35, 0.95).x(0.5, 0.8);
  ex.shot(4).object("ball").sometime().visible(0.01);
  ex.shot(4).object("ball").moves_left(0.1);
  ex.cut(2, 3).keeps_direction("ball");

  // 7. Quality per mode.
  film.preview_q.spp = 8;
  film.final_q.scale = 2.0f / 3.0f;  // 1280x536 inside, enlarged by the grade: 240 frames fit in about 35 minutes on 4 cores
  film.final_q.spp = 16;
  film.final_q.max_depth = 4;
  film.final_q.clamp_indirect = 6;

  // 8. One look; only exposure and the two end fades change from shot to shot.
  Look look;
  look.tone = post::Tone::AgX;
  look.temperature = 6100;
  look.contrast = 1.10f;
  look.saturation = 1.05f;
  look.bloom = 0.07f;
  look.halation = 0.25f;
  look.streaks = 0.12f;
  look.streak_threshold = 3.0f;
  look.vignette = 0.26f;
  look.grain = BREAK_GRAIN;
  static const float STOPS[4] = {1.3f, 0.6f, 0.8f, 1.0f};
  film.grade = [look](const PostCtx& c, const Frame& f, Image& out) {
    Look l = look;
    l.exposure = STOPS[std::min(c.f.shot, 3)];
    // Up from a dim picture and down to one, never black: this is one section of a reel.
    if (c.f.shot == 0) l.fade = 0.55f * (1.0f - ease::smooth(span(c.f.film_time, 0.0, 0.5)));
    if (c.f.shot == 3) l.fade = 0.60f * ease::smooth(span(c.f.film_time, FILM - 0.6, FILM));
    grade_frame(l, c, f, out);
  };

  film.score = score;
  return lk::run(film, look, argc, argv);
}
