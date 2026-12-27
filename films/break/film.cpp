// break - a wrecking ball goes through a mortared brick wall at the end of the day.
// Four shots, ten seconds: the swing seen into the light (real time), the hit from the sunlit side
// (one eighth speed), what stood over the hole coming down (half speed), and the breach with the
// sun in it while the ball swings back through its own hole (real time).
//
//   make -C films film NAME=break
//   ./films/build/break --list
//   ./films/build/break --mode guide --check --threads 2
//   ./films/build/break --mode preview --check --threads 2
//   ./films/build/break --mode final --frame 80 --png still.png --temporal 0     (look development)
//   ./films/build/break --stills 2                                                (what the final will be)
//   ./films/build/break --mode final --resume --keep-cache
//
// Development only, read from the environment and never needed for the film itself:
//   BREAK_CROP=x,y,w,h   with --res WxH: render that window of the 1920x804 frame at the frame's own
//                        pixel size, for a native-size crop at a fraction of the cost
//   BREAK_DUST=0|1|2     no dust, dust as volumes (the film), dust as soft cards (cost comparison)
//   BREAK_CHIPS=0, BREAK_DRESS=0   leave out the chips, or everything that is not wall, ball and ground
//   BREAK_GUIDES=0       the denoiser gets the frame as rendered (section 7b); BREAK_FAR=0 leaves only the
//                        far background as rendered; BREAK_DN=0 switches the denoiser off, for a
//                        reference at --spp 160 --temporal 0
//   BREAK_KEEP=px        DenoiseParams::keep_motion; BREAK_TTOL, BREAK_TFLOOR: temporal tolerance and floor
#include "kit/kit.h"

#include <filesystem>
#include <mutex>

using namespace lk;
namespace au = lk::audio;

namespace {

float envf(const char* name, float fallback) {
  const char* e = std::getenv(name);
  return e ? (float)std::atof(e) : fallback;
}

// ---------------------------------------------------------------------------------------------
// 1. The shot list: lengths in film seconds, and the story times picture and sound share.
// ---------------------------------------------------------------------------------------------
constexpr double T1 = 2.25, T2 = 3.25, T3 = 2.0, T4 = 2.5;
constexpr double FILM = T1 + T2 + T3 + T4;      // 10 s, 240 frames
constexpr double RATE2 = 0.125, RATE3 = 0.5;    // story seconds per film second in the slow shots
constexpr double HIT = T1 - 1.0 / 24.0;         // story time of first contact: the last frame of shot 1
constexpr double S1 = 0.0;                      // story time on the first frame of each shot
constexpr double S2 = HIT - 0.055;              // the hit again, from the far side, eleven frames in
constexpr double S3 = HIT + 0.30;               // the ball is through; what was above the hole lets go
constexpr double S4 = HIT + 2.25;               // the ball is past the top of its far swing
constexpr double STORY_END = S4 + T4;
constexpr double F2 = T1, F3 = T1 + T2, F4 = T1 + T2 + T3;  // film time at which each shot begins
constexpr double HIT_FILM = F2 + (HIT - S2) / RATE2;         // the hit in shot 2

// The world, metres. The wall runs along Z; the ball swings in the plane z = 0 and travels +X.
// The side the ball comes from (x < 0) is in the wall's shadow; the far side is in the sun.
constexpr float BALL_R = 0.62f;     // a steel ball of about 7.8 t
constexpr float CABLE = 10.0f;      // pivot to the ball's centre
constexpr float BALL_Y = 1.75f;     // height of the ball's centre at the bottom of the swing
constexpr float PIVOT_X = -0.35f;
constexpr float THETA0 = 0.838f;    // 48 degrees: the top of the back swing
constexpr float KEEP = 0.86f;       // share of its speed the ball keeps through the wall
// A British standard brick and a 10 mm joint, laid in English bond: a course of stretchers in two
// leaves, then a course of headers through the wall, with a brick-on-edge coping.
constexpr float BL = 0.215f, BH = 0.065f, BW = 0.1025f, JOINT = 0.010f;
constexpr float MODULE = BL + JOINT, COURSE = BH + JOINT, HPITCH = BW + JOINT;
constexpr float RECESS = 0.005f;    // how far the face of the mortar sits behind the face of the brick
constexpr float BEVEL = 0.0028f;    // the worn arris of a brick
constexpr int COURSES = 44, STRETCHERS = 72;
constexpr float Z0 = -7.2f;                      // the broken end of the wall
constexpr float Z1 = Z0 + STRETCHERS * MODULE;   // 9.0: it runs on out of every frame
constexpr float WALL_T = BL;                     // 0.215 m
constexpr float WALL_H = COURSES * COURSE;       // 3.3 m to the underside of the coping
constexpr float ACTIVE = 2.3f;      // bricks nearer than this to the hit along the wall can come loose
constexpr float CORE = 0.62f;       // bricks nearer than this to the hit are laid singly and nearly all can break
const Vec3 PIVOT(PIVOT_X, BALL_Y + CABLE, 0);
const Vec3 SUNPT(0, 2.25f, 0);      // the point in the breach-to-be that the first and last camera keep on the sun

// The sun is low on the far side of the wall, half way between its face and its length.
const float SUN_EL = radians(7.0f), SUN_AZ = radians(135.0f);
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
    const double contact = std::asin(((double)(-WALL_T * 0.5f - BALL_R) - (double)PIVOT_X) / L);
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

// ---------------------------------------------------------------------------------------------
// 3. The wall: every brick, the pieces some of them break into, and one simulation of the lot.
// ---------------------------------------------------------------------------------------------
// A brick in its own space is 215 x 65 x 102.5 mm about the origin, long along x. Its mortar
// travels with it: a bed under it, a joint on one end or side, and for a stretcher the half of the
// joint between the two leaves. `cell` is brick plus mortar.
struct Slab { Vec3 lo, hi; };
struct PieceDef {
  std::vector<std::pair<Vec3, float>> planes;  // the piece is the part of the brick where dot(n, p) <= d for each
  Vec3 lo, hi;                                 // its body, brick space
  std::vector<int> meshes;                     // one for each way a brick is worn
};
struct Kind {
  Vec3 cell_lo, cell_hi;             // brick and mortar, brick space
  Vec3 clear{0, 0, 0};               // taken off the body on each side so neighbours do not rub
  std::vector<Slab> mortar;
  std::vector<std::vector<PieceDef>> patterns;  // ways it can break
  std::vector<int> meshes;                      // one for each way a brick is worn
  Vec3 body_lo() const { return cell_lo + clear; }
  Vec3 body_hi() const { return cell_hi - clear; }
};
enum { STRETCHER = 0, HEADER = 1, COPING = 2, LOOSE = 3, KINDS = 4 };
const int WEAR = 6;  // ways a brick's corners, arrises and mortar are knocked about
const Vec3 BRICK_HALF(BL * 0.5f, BH * 0.5f, BW * 0.5f);

// Ways a brick snaps: across its length once or twice, and some halves split again along it.
// Planes pass through the brick's centre line, tilted, so the two sides of a cut still meet.
std::vector<std::vector<PieceDef>> make_patterns(const Kind& k, uint32_t seed, int count) {
  std::vector<std::vector<PieceDef>> out;
  const Vec3 lo = k.body_lo(), hi = k.body_hi();
  for (int i = 0; i < count; ++i) {
    Rng r = rng_for(seed, (uint32_t)i, 0x62726b);
    auto cross_cut = [&](float x) {
      Vec3 n = normalize(Vec3(1, r.range(-0.32f, 0.32f), r.range(-0.3f, 0.3f)));
      return std::make_pair(n, n.x * x);
    };
    auto long_cut = [&](float x, float z) {
      Vec3 n = normalize(Vec3(r.range(-0.2f, 0.2f), r.range(-0.3f, 0.3f), 1));
      return std::make_pair(n, n.x * x + n.z * z);
    };
    auto flip = [](std::pair<Vec3, float> p) { return std::make_pair(-p.first, -p.second); };
    std::vector<PieceDef> ps;
    int type = i % 4;
    if (type == 0) {  // two halves
      float c = r.range(-0.045f, 0.045f);
      auto a = cross_cut(c);
      ps.push_back({{a}, lo, Vec3(c, hi.y, hi.z)});
      ps.push_back({{flip(a)}, Vec3(c, lo.y, lo.z), hi});
    } else if (type == 1) {  // three across
      float c1 = r.range(-0.065f, -0.02f), c2 = r.range(0.02f, 0.065f);
      auto a = cross_cut(c1), b = cross_cut(c2);
      ps.push_back({{a}, lo, Vec3(c1, hi.y, hi.z)});
      ps.push_back({{flip(a), b}, Vec3(c1, lo.y, lo.z), Vec3(c2, hi.y, hi.z)});
      ps.push_back({{flip(b)}, Vec3(c2, lo.y, lo.z), hi});
    } else {  // across, then one half (type 2) or both (type 3) along
      float c = r.range(-0.03f, 0.03f), z1 = r.range(-0.018f, 0.018f), z2 = r.range(-0.018f, 0.018f);
      auto a = cross_cut(c), b = long_cut(0.5f * (c + hi.x), z1), d = long_cut(0.5f * (c + lo.x), z2);
      if (type == 3) {
        ps.push_back({{a, d}, lo, Vec3(c, hi.y, z2)});
        ps.push_back({{a, flip(d)}, Vec3(lo.x, lo.y, z2), Vec3(c, hi.y, hi.z)});
      } else {
        ps.push_back({{a}, lo, Vec3(c, hi.y, hi.z)});
      }
      ps.push_back({{flip(a), b}, Vec3(c, lo.y, lo.z), Vec3(hi.x, hi.y, z1)});
      ps.push_back({{flip(a), flip(b)}, Vec3(c, lo.y, z1), hi});
    }
    out.push_back(ps);
  }
  return out;
}

std::vector<Kind>& kinds() {
  static std::vector<Kind> ks = [] {
    std::vector<Kind> k(KINDS);
    const Vec3 h = BRICK_HALF;
    const float J = JOINT, R = RECESS, half_collar = 0.005f, c = 0.0015f;
    // Stretcher: +z is the face of the wall, the next brick of the course follows at +x.
    k[STRETCHER].cell_lo = Vec3(-h.x, -h.y - J, -h.z - half_collar);
    k[STRETCHER].cell_hi = Vec3(h.x + J, h.y, h.z);
    k[STRETCHER].clear = Vec3(c, 0, c);
    k[STRETCHER].mortar = {{Vec3(-h.x, -h.y - J, -h.z - half_collar), Vec3(h.x + J, -h.y, h.z - R)},    // bed
                           {Vec3(h.x, -h.y, -h.z - half_collar), Vec3(h.x + J, h.y, h.z - R)},           // end joint
                           {Vec3(-h.x, -h.y, -h.z - half_collar), Vec3(h.x, h.y, -h.z)}};                // between the leaves
    // Header: its ends are the two faces of the wall, the next header follows at +z.
    k[HEADER].cell_lo = Vec3(-h.x, -h.y - J, -h.z);
    k[HEADER].cell_hi = Vec3(h.x, h.y, h.z + J);
    k[HEADER].clear = Vec3(c, 0, c);
    k[HEADER].mortar = {{Vec3(-h.x + R, -h.y - J, -h.z), Vec3(h.x - R, -h.y, h.z + J)},
                        {Vec3(-h.x + R, -h.y, h.z), Vec3(h.x - R, h.y, h.z + J)}};
    // Coping, a brick on edge across the wall: +z is down, the next follows at +y.
    k[COPING].cell_lo = Vec3(-h.x, -h.y, -h.z);
    k[COPING].cell_hi = Vec3(h.x, h.y + J, h.z + J);
    k[COPING].clear = Vec3(c, c, 0);
    k[COPING].mortar = {{Vec3(-h.x + R, -h.y, h.z), Vec3(h.x - R, h.y + J, h.z + J)},
                        {Vec3(-h.x + R, h.y, -h.z), Vec3(h.x - R, h.y + J, h.z)}};
    // A brick lying about the site: no mortar left on it.
    k[LOOSE].cell_lo = -h;
    k[LOOSE].cell_hi = h;
    k[STRETCHER].patterns = make_patterns(k[STRETCHER], 301, 12);
    k[HEADER].patterns = make_patterns(k[HEADER], 302, 12);
    return k;
  }();
  return ks;
}

struct CrackRec { Vec3 lo, hi; float time; };  // a length of joint, brick space, and when it opens

struct Brick {
  int kind = STRETCHER;
  Vec3 centre;          // of the brick itself, in the standing wall
  Quat rot;
  uint32_t seed = 0;
  int row = 0;
  bool active = false;  // can come loose
  int unit = -1;        // its masonry unit, or -1 for a brick that never moves
  int piece = -1;       // which piece of that unit it is, when the unit is several bricks
  int pattern = -1;     // which way it breaks when it is a unit of its own, or -1
  std::vector<CrackRec> cracks;
  Mat4 rest() const { return Mat4::translate(centre) * Mat4::rotate(rot); }
  // A box given in the brick's space, as it lies in the standing wall.
  Aabb in_wall(Vec3 lo, Vec3 hi) const {
    Aabb a;
    for (int i = 0; i < 8; ++i) a.grow(centre + rotate(rot, Vec3(i & 1 ? hi.x : lo.x, i & 2 ? hi.y : lo.y, i & 4 ? hi.z : lo.z)));
    return a;
  }
};

// Bricks and half bricks left lying from the work so far, dropped and left to settle once.
struct Rubble {
  struct Item { Vec3 half; int shape; rigid::Pose pose; uint32_t seed; };  // shape 0 a whole brick, 1..3 a bat
  std::vector<Item> items;
  static float bat_cut(int shape) { return shape == 1 ? -0.012f : shape == 2 ? 0.022f : -0.040f; }  // where a bat was snapped, brick x
};

struct Sim {
  rigid::World w;
  rigid::Masonry m;
  rigid::Bake bake;
  std::vector<Brick> bricks;
  Rubble rubble;
  std::vector<float> rag;  // per course: how far the broken end stands back from Z0
  int ball = -1, ground = -1;

  void lay_bricks() {
    const Quat turn_near = Quat::axis_angle(Vec3(0, 1, 0), radians(-90.0f));  // brick x to +Z, brick z to -X
    const Quat turn_far = Quat::axis_angle(Vec3(0, 1, 0), radians(90.0f));    // brick x to -Z, brick z to +X
    const Quat on_edge = Quat::axis_angle(Vec3(1, 0, 0), radians(90.0f));     // brick y to +Z, brick z to -Y
    // The wall was being taken down from one end: there the courses step back, some by half a brick.
    rag.assign((size_t)COURSES + 1, 0.0f);
    for (int r = 1; r <= COURSES; ++r) {
      float p = hash01(91u, (uint32_t)r);
      rag[(size_t)r] = rag[(size_t)r - 1] + (r < 5 ? 0.0f : p < 0.56f ? 0.0f : p < 0.86f ? 0.5f * MODULE : MODULE);
    }
    auto add = [&](int kind, Vec3 centre, Quat rot, int row, float z_lo, float z_hi) {
      if (z_lo < Z0 + rag[(size_t)row] - 0.001f) return;
      Brick b;
      b.kind = kind; b.centre = centre; b.rot = rot; b.row = row;
      b.seed = hash4(77u, (uint32_t)bricks.size(), 5u);
      b.active = z_lo >= -ACTIVE && z_hi <= ACTIVE;
      bricks.push_back(b);
    };
    for (int r = 0; r < COURSES; ++r) {
      float y = r * COURSE + JOINT + BH * 0.5f;
      if (r % 2 == 0) {
        for (int i = 0; i < STRETCHERS; ++i) {
          float z0 = Z0 + i * MODULE;
          add(STRETCHER, Vec3(-0.5f * WALL_T + BW * 0.5f, y, z0 + BL * 0.5f), turn_near, r, z0, z0 + MODULE);
          add(STRETCHER, Vec3(0.5f * WALL_T - BW * 0.5f, y, z0 + MODULE - BL * 0.5f), turn_far, r, z0, z0 + MODULE);
        }
      } else {
        for (int k = 0; k + 1 < 2 * STRETCHERS; ++k) {
          float z0 = Z0 + 0.5f * HPITCH + k * HPITCH;
          add(HEADER, Vec3(0, y, z0 + BW * 0.5f), Quat(), r, z0, z0 + HPITCH);
        }
      }
    }
    for (int i = 0; i < (int)((Z1 - Z0) / COURSE + 0.5f); ++i) {
      float z0 = Z0 + i * COURSE;
      if (z0 < Z0 + rag[(size_t)COURSES - 1] + 0.3f) continue;  // no coping left over the broken end
      add(COPING, Vec3(0, WALL_H + JOINT + BW * 0.5f, z0 + BH * 0.5f), on_edge, COURSES, z0, z0 + COURSE);
    }
  }

  // The wall as fixed boxes, one per course, between two places along it.
  template <class F> void fixed_courses(rigid::World& world, float z_from, float z_to, F&& each) const {
    for (int row = 0; row <= COURSES; ++row) {
      float y0 = row * COURSE, y1 = row < COURSES ? y0 + COURSE : y0 + BW + JOINT;
      float z0 = std::max(z_from, Z0 + rag[(size_t)std::min(row, COURSES - 1)] + (row == COURSES ? 0.3f : 0.0f)), z1 = z_to;
      if (z1 - z0 < 0.01f) continue;
      each(world, Vec3(0.5f * WALL_T, 0.5f * (y1 - y0), 0.5f * (z1 - z0)), Vec3(0, 0.5f * (y0 + y1), 0.5f * (z0 + z1)), row);
    }
  }

  // Drop the rubble and let it come to rest; the film only ever sees where it ended up.
  void settle_rubble() {
    rigid::World rw;
    rw.cfg.angular_damping = 0.4f;
    rw.cfg.linear_damping = 0.03f;
    rw.add_ground(0);
    fixed_courses(rw, Z0, Z1, [](rigid::World& world, Vec3 half, Vec3 pos, int) {
      int b = world.add_box(half, pos);
      world[b].motion = rigid::Motion::Static;
    });
    std::vector<int> body;
    auto drop = [&](Vec3 p, uint32_t seed) {
      Rng r = rng_for(seed, 0x727562);
      Rubble::Item it;
      it.seed = seed;
      it.shape = r.f() < 0.55f ? 0 : 1 + r.below(3);
      it.half = BRICK_HALF;
      if (it.shape > 0) it.half.x = 0.5f * (BRICK_HALF.x + Rubble::bat_cut(it.shape));
      Quat q = Quat::axis_angle(Vec3(0, 1, 0), r.range(0.0f, TAU)) * Quat::axis_angle(normalize(Vec3(r.range(-1.0f, 1.0f), 0.2f, r.range(-1.0f, 1.0f))), r.range(-0.5f, 0.5f));
      int b = rw.add_box(it.half, p, q, 1900);
      rw[b].friction = 0.8f; rw[b].restitution = 0.03f;
      body.push_back(b);
      rubble.items.push_back(it);
    };
    // Where the cameras stand, and where the ball comes down: keep those clear.
    auto clear_of = [](Vec3 p) {
      const Vec3 stand[] = {Vec3(-9.1f, 0, 9.1f), Vec3(-8.0f, 0, 8.0f), Vec3(2.6f, 0, 3.6f), Vec3(6.7f, 0, 2.3f)};
      for (const Vec3& s : stand)
        if (length(Vec2(p.x - s.x, p.z - s.z)) < 1.5f) return false;
      return true;
    };
    uint32_t n = 0;
    // The heap at the broken end.
    for (int layer = 0; layer < 5; ++layer)
      for (int ix = -4; ix <= 4; ++ix)
        for (int iz = -5; iz <= 2; ++iz) {
          Rng r = rng_for(4401u, n++);
          Vec3 p(ix * 0.30f + r.range(-0.07f, 0.07f), 0.20f + layer * 0.24f, Z0 - 0.45f + iz * 0.31f + r.range(-0.07f, 0.07f));
          float away = length(Vec2(p.x * 0.9f, (p.z - (Z0 - 0.5f)) * 0.8f));
          if (r.f() > 1.25f - 0.75f * away - 0.16f * layer) continue;
          if (std::fabs(p.x) < 0.33f && p.z > Z0 - 0.17f) continue;  // the wall stands there
          drop(p, n);
        }
    // Strays along the foot of the wall and across the yard.
    for (int i = 0; i < 150; ++i) {
      Rng r = rng_for(4402u, (uint32_t)i);
      Vec3 p;
      if (i < 60) p = Vec3((r.f() < 0.5f ? -1.0f : 1.0f) * r.range(0.32f, 1.6f), r.range(0.10f, 0.22f), r.range(Z0 - 0.5f, Z1 - 0.5f));
      else p = Vec3(r.range(-11.0f, 9.5f), r.range(0.10f, 0.22f), r.range(-11.0f, 9.5f));
      if (std::fabs(p.x) < 0.3f || !clear_of(p)) continue;
      drop(p, 9000u + (uint32_t)i);
    }
    std::filesystem::create_directories("renders/break/cache");
    rigid::Bake rb = rigid::bake_cached(rw, 3.0, "renders/break/cache/rubble.bake");
    for (size_t i = 0; i < body.size(); ++i) rubble.items[i].pose = rb.at_step(body[i], rb.steps);
  }

  Sim() {
    Timer timer;
    lay_bricks();
    settle_rubble();
    const std::vector<Kind>& ks = kinds();
    const float density = 1900, friction = 0.75f, bounce = 0.05f;

    w.cfg.angular_damping = 0.35f;
    w.cfg.linear_damping = 0.02f;
    ground = w.add_ground(0);
    for (const Rubble::Item& it : rubble.items) {
      int b = w.add_box(it.half, it.pose.p, it.pose.q, density);
      w[b].motion = rigid::Motion::Static; w[b].friction = friction;
    }

    m.spec.seed = 5;
    m.spec.park = Vec3(0, 0, 3000.0f);
    m.spec.park_step = Vec3(0, 0, 1.0f);
    m.spec.shock_radius = envf("BREAK_SHOCK", 1.25f);
    m.spec.shock_speed = 8.0f;
    m.spec.bulge = envf("BREAK_BULGE", 0.34f);
    m.spec.punch_depth = 0.30f;
    m.spec.support_lo = envf("BREAK_SUP_LO", 0.55f);  // a wall this old corbels badly: over the hole it comes down
    m.spec.support_hi = envf("BREAK_SUP_HI", 0.95f);
    m.spec.hang_seconds = envf("BREAK_HANG", 0.20f);
    m.spec.topple = envf("BREAK_TOPPLE", 1.3f);    // what is cut loose follows the ball out of the wall
    m.spec.loosen = envf("BREAK_LOOSEN", 0.003f);
    m.spec.clump = envf("BREAK_CLUMP", 0.55f);     // and comes away several courses at a time
    m.spec.break_lo = 2.4f;
    m.spec.break_hi = 8.0f;
    m.spec.strike_break = 0.85f;
    m.spec.scatter = 0.6f;

    // Units. Near the hit every brick is a unit of its own and nearly all of them can break; farther
    // out some bricks are still mortared to a neighbour or three and come away as one lump.
    auto body_of = [&](const Brick& b) { const Kind& k = ks[(size_t)b.kind]; return b.in_wall(k.body_lo(), k.body_hi()); };
    auto single = [&](int bi, bool can_break) {
      Brick& b = bricks[(size_t)bi];
      const Kind& k = ks[(size_t)b.kind];
      Aabb box = body_of(b);
      b.unit = m.add_unit(w, box.size() * 0.5f, box.centre(), Quat(), density, friction, bounce);
      if (!can_break || k.patterns.empty()) return;
      b.pattern = (int)(hash4(b.seed, 4u) % (uint32_t)k.patterns.size());
      for (const PieceDef& p : k.patterns[(size_t)b.pattern]) {
        Aabb pb = b.in_wall(p.lo, p.hi);
        m.add_piece(w, b.unit, pb.size() * 0.5f, pb.centre() - box.centre());
      }
    };
    std::vector<int> lumps;
    auto lump = [&](const std::vector<int>& members) {
      Aabb box;
      for (int bi : members) box.grow(body_of(bricks[(size_t)bi]));
      int u = m.add_unit(w, box.size() * 0.5f, box.centre(), Quat(), density, friction, bounce);
      int k = 0;
      for (int bi : members) {
        Brick& b = bricks[(size_t)bi];
        Aabb pb = body_of(b);
        m.add_piece(w, u, pb.size() * 0.5f, pb.centre() - box.centre());
        b.unit = u; b.piece = k++;
      }
      lumps.push_back(u);
    };
    // The active bricks of each course, in order along the wall. In a stretcher course two bricks
    // share each place: one in each leaf.
    std::vector<std::vector<int>> rows((size_t)COURSES + 1);
    for (size_t i = 0; i < bricks.size(); ++i)
      if (bricks[i].active) rows[(size_t)bricks[i].row].push_back((int)i);
    auto reach = [&](const Brick& b) { return length(Vec2(b.centre.z, b.centre.y - BALL_Y)); };
    auto breaks = [&](const Brick& b) { return hash01(b.seed, 3u) < 0.45f; };
    for (int r = 0; r <= COURSES; ++r) {
      const std::vector<int>& row = rows[(size_t)r];
      if (r == COURSES) { for (int bi : row) single(bi, false); continue; }
      const int per = r % 2 == 0 ? 2 : 1;  // bricks per place
      const int places = (int)row.size() / per;
      for (int i = 0; i < places;) {
        std::vector<int> here(row.begin() + i * per, row.begin() + (i + 1) * per);
        float d = reach(bricks[(size_t)here[0]]);
        float h = hash01(57u, (uint32_t)r, (uint32_t)i);
        int want = 1;  // places in this unit
        if (d >= CORE) {
          if (per == 2) want = h < 0.15f ? 2 : 1;
          else want = h < 0.12f ? 4 : h < 0.26f ? 3 : h < 0.52f ? 2 : 1;
        }
        want = std::min(want, places - i);
        for (int k = 1; k < want; ++k)
          if (reach(bricks[(size_t)row[(size_t)((i + k) * per)]]) < CORE) { want = k; break; }
        bool joined = want > 1 || (per == 2 && d >= CORE && h < 0.52f);
        if (!joined) {
          for (int bi : here) single(bi, d < 1.0f || breaks(bricks[(size_t)bi]));
        } else {
          std::vector<int> members(row.begin() + i * per, row.begin() + (i + want) * per);
          lump(members);
        }
        i += want;
      }
    }
    // What stands either side of the active stretch is one fixed block per course.
    std::vector<float> lo((size_t)COURSES + 1, 1e9f), hi((size_t)COURSES + 1, -1e9f);
    for (const Brick& b : bricks) {
      if (!b.active) continue;
      const Kind& k = ks[(size_t)b.kind];
      Aabb c = b.in_wall(k.cell_lo, k.cell_hi);
      lo[(size_t)b.row] = std::min(lo[(size_t)b.row], c.lo.z);
      hi[(size_t)b.row] = std::max(hi[(size_t)b.row], c.hi.z);
    }
    for (int side = 0; side < 2; ++side)
      fixed_courses(w, side ? ACTIVE - 0.3f : Z0, side ? Z1 : -ACTIVE + 0.3f, [&](rigid::World& world, Vec3, Vec3, int row) {
        float y0 = row * COURSE, y1 = row < COURSES ? y0 + COURSE : y0 + BW + JOINT;
        float z0 = side ? hi[(size_t)row] : Z0 + rag[(size_t)std::min(row, COURSES - 1)], z1 = side ? Z1 : lo[(size_t)row];
        if (z1 - z0 < 0.01f) return;
        int u = m.add_unit(world, Vec3(0.5f * WALL_T, 0.5f * (y1 - y0), 0.5f * (z1 - z0)), Vec3(0, 0.5f * (y0 + y1), 0.5f * (z0 + z1)));
        m.units[(size_t)u].anchor = true;
      });
    ball = w.add_kinematic_sphere(BALL_R, [](double t) {
      rigid::Pose p;
      p.p = ball_at(t);
      return p;
    });
    w[ball].restitution = envf("BREAK_BALL_E", 0.3f);  // steel on brick: what it hits leaves faster than the ball follows
    m.bond(w);
    for (int u : lumps) m.units[(size_t)u].tough = 2.2f + 0.55f * (m.units[(size_t)u].tough - m.spec.break_lo);  // a lump parts sooner than a brick breaks
    crack();
    bake = m.bake_cached(w, STORY_END + 0.2, "renders/break/cache/masonry.bake");
    int moved = 0, broke = 0, cracked = 0;
    for (size_t i = 0; i < m.units.size(); ++i) { moved += m.move_step[i] >= 0; broke += m.break_step[i] >= 0; }
    for (const Brick& b : bricks) cracked += !b.cracks.empty();
    // What the picture must not show: anything moving before the ball arrives, and anything still creeping at the end.
    int early = 0, creeping = 0, flying = 0, restless = 0;
    for (size_t i = 0; i < m.units.size(); ++i) early += m.move_step[i] >= 0 && (double)m.move_step[i] * bake.dt < HIT - 1.5 * bake.dt;
    for (int i = 0; i < bake.bodies(); ++i) {
      rigid::Pose a = bake.at_step(i, bake.steps - 24), b = bake.at_step(i, bake.steps);
      if (i == ball || b.p.z > 1000.0f) continue;
      float v = length(b.p - a.p) / (24.0f * bake.dt);
      creeping += v > 0.004f && v <= 0.25f;
      flying += v > 0.25f;
      // Restless: over the last second it travels much farther than it gets (it shivers where it lies).
      float path = 0;
      rigid::Pose q0 = bake.at_step(i, bake.steps - 240);
      for (int k = 1; k <= 24; ++k) {
        rigid::Pose q1 = bake.at_step(i, bake.steps - 240 + 10 * k);
        path += length(q1.p - q0.p);
        q0 = q1;
      }
      float net = length(b.p - bake.at_step(i, bake.steps - 240).p);
      restless += path > 0.004f && path > 3.0f * net + 0.002f;
    }
    std::printf("[wall] %d bricks, %d rubble, %d units (%d lumps), %d pieces, %d joints, %d bodies; %d units moved, %d broke, "
                "%d bricks cracked, %d impacts (%.1f s)\n",
                (int)bricks.size(), (int)rubble.items.size(), (int)m.units.size(), (int)lumps.size(), (int)m.pieces.size(),
                (int)m.bonds.size(), w.size(), moved, broke, cracked, (int)bake.events.size(), timer.seconds());
    if (envf("BREAK_DEBUG", 0) > 0) {
      // When units came loose, by cause (1 struck, 2 shaken, 3 cut, 4 hung), in quarter seconds after the hit.
      int hist[5][24] = {};
      for (const rigid::Masonry::Unit& u : m.units)
        if (u.release_time >= 0) ++hist[u.cause][std::max(0, std::min(23, (int)((u.release_time - HIT + 0.01) * 4.0)))];
      for (int c = 1; c <= 4; ++c) {
        std::printf("  cause %d:", c);
        for (int k = 0; k < 24; ++k) std::printf(" %3d", hist[c][k]);
        std::printf("\n");
      }
      int shown = 100;
      for (size_t i = 0; i < m.units.size() && shown < 40; ++i) {
        const rigid::Masonry::Unit& u = m.units[i];
        if (m.move_step[i] < 0 || (double)m.move_step[i] * bake.dt >= HIT - 0.004) continue;
        std::printf("  early unit %d: t %.3f cause %d need %.2f pieces %d box y %.3f..%.3f z %.3f..%.3f x %.3f..%.3f\n", (int)i, m.move_step[i] * bake.dt,
                    (int)u.cause, u.need, u.pieces, u.lo.y, u.hi.y, u.lo.z, u.hi.z, u.lo.x, u.hi.x);
        ++shown;
      }
    }
    std::printf("[wall] moved before the hit: %d units; at the end of the film %d bodies still creep (under 0.25 m/s), %d still fly "
                "and %d shiver where they lie\n", early, creeping, flying, restless);
    if (early > 0) {
      // The first camera pans, so `still()` cannot say this of shot 1 on the screen; it is said here of the world.
      std::fprintf(stderr, "[wall] FAILED: %d units of the wall move before the ball touches it\n", early);
      std::exit(3);
    }
  }

  // Cracks run out from the blow along the joints, stepping up or down a course at a time. The
  // joints on them are nearly spent before the ball arrives, so the wall fails along them first,
  // and where both sides stay standing the open joint is drawn (see brick_shader).
  void crack() {
    struct El { bool bed; int row; float za, zb, dist; };
    std::vector<El> els;
    auto perpend = [](int course, float z, int dir, int skip) {
      float pitch = course % 2 == 0 ? MODULE : HPITCH, base = course % 2 == 0 ? Z0 : Z0 + 0.5f * HPITCH;
      float n = (z - base) / pitch;
      int k = dir > 0 ? (int)std::floor(n + 0.15f) + 1 + skip : (int)std::ceil(n - 0.15f) - 1 - skip;
      return base + k * pitch;
    };
    struct Walk { float angle; int dr, dz, steps; float shallow; bool zigzag; };
    const Walk walks[] = {
        {58, 1, 1, 13, 0.15f, false},  {118, 1, -1, 14, 0.2f, false}, {24, 1, 1, 9, 0.75f, false},  {162, 1, -1, 8, 0.8f, false},
        {-50, -1, 1, 9, 0.2f, false},  {-140, -1, -1, 8, 0.6f, false}, {92, 1, 1, 18, 0.0f, true},   {200, -1, -1, 5, 0.95f, false},
        {-12, -1, 1, 5, 0.95f, false},
    };
    int wi = 0;
    for (const Walk& wk : walks) {
      Rng r = rng_for(5150u, (uint32_t)wi++);
      const float rho = 0.50f;
      float z = rho * std::cos(radians(wk.angle)), y = BALL_Y + rho * std::sin(radians(wk.angle)), dist = rho;
      int row = (int)std::floor(y / COURSE + 0.5f), dz = wk.dz;
      for (int s = 0; s < wk.steps; ++s) {
        int course = wk.dr > 0 ? row : row - 1;
        if (course < 1 || course >= COURSES) break;
        int skip = r.f() < wk.shallow ? 1 + r.below(3) : (r.f() < 0.25f ? 1 : 0);
        float zp = perpend(course, z, dz, skip);
        if (std::fabs(zp) > ACTIVE - 0.12f) break;
        els.push_back({true, row, std::min(z, zp), std::max(z, zp), dist});
        dist += std::fabs(zp - z);
        els.push_back({false, course, zp, zp, dist});
        dist += COURSE;
        row += wk.dr; z = zp;
        if (wk.zigzag) dz = -dz;
      }
    }
    for (const El& e : els) {
      // The joints on this length, weakened.
      Aabb rec;
      if (e.bed) rec.lo = Vec3(-0.12f, e.row * COURSE - 0.001f, e.za - 0.006f), rec.hi = Vec3(0.12f, e.row * COURSE + JOINT + 0.001f, e.zb + 0.006f);
      else rec.lo = Vec3(-0.12f, e.row * COURSE, e.za - 0.012f), rec.hi = Vec3(0.12f, (e.row + 1) * COURSE, e.za + 0.012f);
      for (rigid::Masonry::Bond& b : m.bonds) {
        const rigid::Masonry::Unit& A = m.units[(size_t)b.a];
        const rigid::Masonry::Unit& B = m.units[(size_t)b.b];
        if (e.bed) {
          if (b.axis != 1 || std::fabs(b.at.y - e.row * COURSE) > 0.004f) continue;
          if (std::min(std::min(A.hi.z, B.hi.z), e.zb) - std::max(std::max(A.lo.z, B.lo.z), e.za) < 0.01f) continue;
        } else {
          if (b.axis != 2 || std::fabs(b.at.z - e.za) > 0.015f || b.at.y < e.row * COURSE || b.at.y > (e.row + 1) * COURSE) continue;
        }
        b.strength = std::min(b.strength, 0.12f);
      }
      // And the bricks whose mortar it runs through.
      float when = (float)HIT + 0.0015f + e.dist / 160.0f;
      for (Brick& b : bricks) {
        if (!b.active || b.kind == COPING) continue;
        const Kind& k = kinds()[(size_t)b.kind];
        Aabb cell = b.in_wall(k.cell_lo, k.cell_hi);
        if (cell.hi.y < rec.lo.y || cell.lo.y > rec.hi.y || cell.hi.z < rec.lo.z || cell.lo.z > rec.hi.z) continue;
        // Into the brick's own space: a quarter turn at most, so a box stays a box.
        Aabb local;
        Quat inv = conjugate(b.rot);
        for (int i = 0; i < 8; ++i)
          local.grow(rotate(inv, Vec3(i & 1 ? rec.hi.x : rec.lo.x, i & 2 ? rec.hi.y : rec.lo.y, i & 4 ? rec.hi.z : rec.lo.z) - b.centre));
        b.cracks.push_back({local.lo, local.hi, when});
      }
    }
  }
};
Sim& sim() { static Sim s; return s; }

// ---------------------------------------------------------------------------------------------
// 4. Dust and chips, worked out from what the simulation did.
// ---------------------------------------------------------------------------------------------
// Dust is a few thousand puffs. Each is thrown, slows in the air, swells and thins. Their sum is
// laid into a grid once a frame and the renderer reads the grid as fog with a shape.
struct Puff {
  float t0;
  Vec3 p, v;
  float r0, r1, grow;  // radius at birth, radius it swells to, and the seconds that takes
  float mass;          // optical: extinction per metre is mass / r^3 at the middle
  float drag, rise;
  uint32_t seed;
};
const Vec3 WIND(-0.22f, 0, 0.10f);

struct Dust {
  static constexpr float CELL = 0.08f;
  static constexpr int BLOCK = 20;       // nodes per side of one volume
  static constexpr int SLOTS = 128;
  static constexpr float DMAX = 0.9f;    // thickest the dust is allowed to get, per metre
  std::vector<Puff> puffs;
  Vec3 lo{-4.6f, 0.0f, -5.2f};
  int nx = 166, ny = 66, nz = 131;
  std::vector<float> d;
  double time = -1e30;
  struct Block { Aabb box; float peak; };
  std::vector<Block> blocks;

  size_t at(int i, int j, int k) const { return ((size_t)k * (size_t)ny + (size_t)j) * (size_t)nx + (size_t)i; }

  void lay(double t) {
    if (t == time) return;
    time = t;
    d.assign((size_t)nx * (size_t)ny * (size_t)nz, 0.0f);
    blocks.clear();
    bool any = false;
    for (const Puff& pf : puffs) {
      float age = (float)(t - (double)pf.t0);
      if (age <= 0) continue;
      float r = pf.r0 + (pf.r1 - pf.r0) * (1.0f - std::exp(-age / pf.grow)) + 0.05f * age;
      Vec3 c = pf.p + pf.v * ((1.0f - std::exp(-pf.drag * age)) / pf.drag) + WIND * age + Vec3(0, pf.rise * age, 0);
      c.y = std::max(c.y, 0.35f * r);
      float amount = pf.mass / (r * r * r) * saturate(age / 0.012f);
      int i0 = std::max(0, (int)std::ceil((c.x - r - lo.x) / CELL)), i1 = std::min(nx - 1, (int)std::floor((c.x + r - lo.x) / CELL));
      int j0 = std::max(0, (int)std::ceil((c.y - r - lo.y) / CELL)), j1 = std::min(ny - 1, (int)std::floor((c.y + r - lo.y) / CELL));
      int k0 = std::max(0, (int)std::ceil((c.z - r - lo.z) / CELL)), k1 = std::min(nz - 1, (int)std::floor((c.z + r - lo.z) / CELL));
      Vec3 off(u01(hash32(pf.seed)) * 91.0f, u01(hash32(pf.seed + 1)) * 91.0f, u01(hash32(pf.seed + 2)) * 91.0f);
      float inv = 1.0f / r;
      for (int k = k0; k <= k1; ++k)
        for (int j = j0; j <= j1; ++j)
          for (int i = i0; i <= i1; ++i) {
            Vec3 q = (lo + Vec3((float)i, (float)j, (float)k) * CELL - c) * inv;
            float q2 = length2(q);
            if (q2 >= 1) continue;
            float w = sqr(1.0f - q2);
            // Wisps that travel with the puff.
            float n = noise::value(q * 2.3f + off, 77) * 2.0f - 1.0f;
            d[at(i, j, k)] += amount * w * std::max(0.0f, 1.0f + 0.9f * n);
            any = true;
          }
    }
    if (!any) return;
    for (float& v : d) v = std::min(v, DMAX);
    // One volume per block of the grid that holds dust, shrunk to the dust in it, with its own ceiling.
    for (int bk = 0; bk * BLOCK < nz - 1; ++bk)
      for (int bj = 0; bj * BLOCK < ny - 1; ++bj)
        for (int bi = 0; bi * BLOCK < nx - 1; ++bi) {
          int a[3] = {bi * BLOCK, bj * BLOCK, bk * BLOCK};
          int b[3] = {std::min(nx - 1, a[0] + BLOCK), std::min(ny - 1, a[1] + BLOCK), std::min(nz - 1, a[2] + BLOCK)};
          int mn[3] = {1 << 30, 1 << 30, 1 << 30}, mx[3] = {-1, -1, -1};
          float peak = 0;
          for (int k = a[2]; k <= b[2]; ++k)
            for (int j = a[1]; j <= b[1]; ++j)
              for (int i = a[0]; i <= b[0]; ++i) {
                float v = d[at(i, j, k)];
                if (v < 0.006f) continue;
                peak = std::max(peak, v);
                mn[0] = std::min(mn[0], i); mx[0] = std::max(mx[0], i);
                mn[1] = std::min(mn[1], j); mx[1] = std::max(mx[1], j);
                mn[2] = std::min(mn[2], k); mx[2] = std::max(mx[2], k);
              }
          if (peak <= 0) continue;
          Block bl;
          bl.peak = peak;
          for (int ax = 0; ax < 3; ++ax) {
            bl.box.lo[ax] = lo[ax] + CELL * (float)std::max(a[ax], mn[ax] - 1);
            bl.box.hi[ax] = lo[ax] + CELL * (float)std::min(b[ax], mx[ax] + 1);
          }
          blocks.push_back(bl);
        }
    std::sort(blocks.begin(), blocks.end(), [](const Block& x, const Block& y) { return x.peak > y.peak; });
    if ((int)blocks.size() > SLOTS) blocks.resize(SLOTS);
  }

  float density(Vec3 p) const {
    Vec3 g = (p - lo) / CELL;
    int i = (int)g.x, j = (int)g.y, k = (int)g.z;
    if (g.x < 0 || g.y < 0 || g.z < 0 || i >= nx - 1 || j >= ny - 1 || k >= nz - 1) return 0;
    float fx = g.x - (float)i, fy = g.y - (float)j, fz = g.z - (float)k;
    const float* c = &d[at(i, j, k)];
    const size_t sy = (size_t)nx, sz = (size_t)nx * (size_t)ny;
    float x00 = lerp(c[0], c[1], fx), x10 = lerp(c[sy], c[sy + 1], fx);
    float x01 = lerp(c[sz], c[sz + 1], fx), x11 = lerp(c[sz + sy], c[sz + sy + 1], fx);
    return lerp(lerp(x00, x10, fy), lerp(x01, x11, fy), fz);
  }
};

struct Fx {
  Dust dust;
  rigid::Particles chips;
  std::vector<float> chip_size;

  Fx() {
    Sim& S = sim();
    const float dt = S.bake.dt;
    std::vector<Puff>& puffs = dust.puffs;
    auto puff = [&](double t, Vec3 p, Vec3 v, float r0, float r1, float grow, float mass, float drag, float rise) {
      puffs.push_back({(float)t, p, v, r0, r1, grow, mass, drag, rise, hash4(606u, (uint32_t)puffs.size())});
    };
    chips.drag = 0.7f;
    chips.bounce = 0.28f;
    chips.grip = 0.5f;
    chips.max_bounces = 2;
    auto chip = [&](double t, Vec3 p, Vec3 v, float size) {
      if (p.y < 0.5f * size + 0.002f) p.y = 0.5f * size + 0.002f;
      chips.add(t, p, v, 1000.0f, size, hash4(707u, (uint32_t)chips.size()));
      chip_size.push_back(size);
    };
    // Sizes: very many small, a few large.
    auto chip_size_of = [](Rng& r) { return std::min(0.055f, 0.0065f * std::pow(r.range(0.02f, 1.0f), -0.55f)); };

    // The blow. On the far face the wall bursts outward around the ball: mortar dust leaves faster
    // than brick and goes ahead of it, thin, where the sun finds it...
    for (int i = 0; i < 220; ++i) {
      Rng r = rng_for(701u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), rad = 1.0f * std::sqrt(r.f()), core = 1.0f - rad / 1.0f;
      Vec3 out(0, std::sin(ang), std::cos(ang));
      Vec3 p = Vec3(0.12f, BALL_Y, 0) + out * rad;
      bool ahead = i % 2 == 0;
      Vec3 v = Vec3((ahead ? 7.0f + 6.0f * core : 1.8f + 5.5f * core) * r.range(0.6f, 1.2f), 0.5f, 0) + out * ((0.25f + rad) * r.range(1.0f, 3.2f));
      puff(HIT + 0.004 + 0.02 * (rad / 1.0) + 0.01 * r.f(), p, v, r.range(0.05f, 0.10f), r.range(0.40f, 0.85f), r.range(0.25f, 0.5f),
           r.range(0.006f, 0.020f), ahead ? r.range(2.2f, 3.4f) : r.range(3.5f, 6.5f), r.range(0.0f, 0.15f));
    }
    // ...with thin fast jets out of the joints as they open...
    for (int i = 0; i < 110; ++i) {
      Rng r = rng_for(702u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), rad = 0.95f * std::sqrt(r.f()), core = 1.0f - rad / 0.95f;
      Vec3 out(0, std::sin(ang), std::cos(ang));
      Vec3 v = Vec3(r.range(9.0f, 17.0f) * (0.55f + 0.45f * core), r.range(-1.2f, 1.6f), r.range(-1.5f, 1.5f)) + out * (rad * 2.5f);
      puff(HIT + 0.002 + 0.012 * rad + 0.006 * r.f(), Vec3(0.11f, BALL_Y, 0) + out * rad, v, r.range(0.02f, 0.04f), r.range(0.16f, 0.34f), 0.15f,
           r.range(0.002f, 0.005f), r.range(7.0f, 11.0f), 0.05f);
    }
    // ...and on the near face it splashes back round the ball.
    for (int i = 0; i < 70; ++i) {
      Rng r = rng_for(703u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), rad = r.range(0.5f, 0.95f);
      Vec3 out(0, std::sin(ang), std::cos(ang));
      Vec3 v = Vec3(-r.range(0.8f, 3.5f), 0.5f, 0) + out * r.range(1.5f, 4.0f);
      puff(HIT + 0.006 + 0.02 * r.f(), Vec3(-0.13f - 0.15f * r.f(), BALL_Y, 0) + out * rad, v, r.range(0.05f, 0.10f), r.range(0.35f, 0.7f),
           r.range(0.25f, 0.5f), r.range(0.006f, 0.016f), r.range(3.5f, 6.0f), r.range(0.0f, 0.12f));
    }
    for (int i = 0; i < 520; ++i) {
      Rng r = rng_for(711u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), rad = 0.8f * std::sqrt(r.f());
      Vec3 p(0.13f, BALL_Y + rad * std::sin(ang), rad * std::cos(ang));
      Vec3 v = normalize(Vec3(1, 0.9f * (r.f() - 0.35f), 0.9f * (r.f() - 0.5f))) * r.range(2.0f, 13.0f) * (1.0f - 0.5f * rad);
      chip(HIT + 0.004 + 0.03 * r.f(), p, v, chip_size_of(r));
    }
    for (int i = 0; i < 140; ++i) {
      Rng r = rng_for(712u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), rad = r.range(0.55f, 0.9f);
      Vec3 out(0, std::sin(ang), std::cos(ang));
      chip(HIT + 0.006 + 0.03 * r.f(), Vec3(-0.13f, BALL_Y, 0) + out * rad, (Vec3(-1, 0.3f, 0) + out * r.range(0.3f, 1.4f)) * r.range(1.0f, 6.0f), chip_size_of(r));
    }

    // Every unit that came away takes its mortar with it as dust, and every brick that broke adds its own.
    auto after = [&](int body, int step, Vec3& p, Vec3& v) {
      int a = std::min(step + 1, S.bake.steps), b = std::min(step + 5, S.bake.steps);
      rigid::Pose pa = S.bake.at_step(body, a), pb = S.bake.at_step(body, b);
      p = pa.p;
      v = b > a ? (pb.p - pa.p) / ((float)(b - a) * dt) : Vec3(0);
    };
    for (size_t u = 0; u < S.m.units.size(); ++u) {
      const rigid::Masonry::Unit& un = S.m.units[u];
      int ms = S.m.move_step[u], bs = S.m.break_step[u];
      if (ms < 0 && bs < 0) continue;
      Rng r = rng_for(721u, (uint32_t)u);
      Vec3 p, v;
      int first = ms >= 0 && (bs < 0 || ms < bs) ? ms : bs;
      if (first == bs && un.pieces > 0) after(S.m.pieces[(size_t)un.first_piece].body, bs, p, v);
      else after(un.body, ms, p, v);
      float size = std::cbrt((un.hi.x - un.lo.x) * (un.hi.y - un.lo.y) * (un.hi.z - un.lo.z) / (BL * BH * BW));
      puff((double)first * dt, un.rest.p, v * 0.6f, r.range(0.06f, 0.10f), r.range(0.25f, 0.45f) * size, 0.3f, r.range(0.0025f, 0.0055f) * size * size,
           4.0f, 0.05f);
      // It sheds dust along its way for a moment.
      for (int k = 1; k <= 2; ++k) {
        int at = first + (int)((0.03 + 0.05 * k * r.range(0.7f, 1.3f)) / dt);
        if (at >= S.bake.steps - 6) break;
        Vec3 pk, vk;
        after(first == bs && un.pieces > 0 ? S.m.pieces[(size_t)un.first_piece].body : un.body, at, pk, vk);
        if (pk.z > 1000.0f) break;  // it broke in between: its pieces carry on
        puff((double)at * dt, pk, vk * 0.75f, r.range(0.05f, 0.08f), r.range(0.22f, 0.40f) * size, 0.3f, r.range(0.0012f, 0.003f) * size * size, 3.0f, 0.04f);
      }
      if (r.f() < 0.5f) chip((double)first * dt + 0.01, un.rest.p + (r.v3() - Vec3(0.5f)) * 0.1f, v + (r.v3() - Vec3(0.5f)) * 1.5f, chip_size_of(r));
      if (bs >= 0 && un.pieces > 0) {
        after(S.m.pieces[(size_t)un.first_piece].body, bs, p, v);
        puff((double)bs * dt, p, v * 0.5f, r.range(0.04f, 0.07f), r.range(0.2f, 0.35f), 0.25f, r.range(0.003f, 0.007f), 4.5f, 0.05f);
        for (int k = 0; k < 3; ++k) chip((double)bs * dt + 0.004 * k, p + (r.v3() - Vec3(0.5f)) * 0.08f, v + (r.v3() - Vec3(0.5f)) * 4.0f, chip_size_of(r));
      }
    }
    // Where mass lands the ground gives up its own dust, low and sideways.
    std::vector<const rigid::ContactEvent*> land;
    for (const rigid::ContactEvent& e : S.bake.events)
      if ((e.a == S.ground || e.b == S.ground) && e.impulse > 6.0f) land.push_back(&e);
    std::sort(land.begin(), land.end(), [](const rigid::ContactEvent* a, const rigid::ContactEvent* b) {
      return a->impulse > b->impulse || (a->impulse == b->impulse && a->time < b->time);
    });
    if (land.size() > 520) land.resize(520);
    for (size_t i = 0; i < land.size(); ++i) {
      const rigid::ContactEvent& e = *land[i];
      Rng r = rng_for(731u, (uint32_t)i);
      float ang = r.range(0.0f, TAU), k = clampf(e.impulse / 30.0f, 0.25f, 2.0f);
      Vec3 out(std::cos(ang), 0, std::sin(ang));
      puff(e.time, e.point + Vec3(0, 0.05f, 0), out * r.range(0.4f, 1.6f) + Vec3(0, r.range(0.2f, 0.6f), 0), 0.08f, r.range(0.45f, 0.9f), 0.5f, 0.008f * k,
           3.0f, 0.10f);
      for (int c = 0; c < 2; ++c)
        chip(e.time + 0.002, e.point + Vec3(0, 0.02f, 0), Vec3(r.range(-1.0f, 1.0f), r.range(0.6f, 2.6f), r.range(-1.0f, 1.0f)) * std::sqrt(k), std::min(0.02f, chip_size_of(r)));
    }
    std::printf("[fx] %d puffs of dust, %d chips, %d landings\n", (int)puffs.size(), chips.size(), (int)land.size());
  }
};
Fx& fx() { static Fx f; return f; }

// ---------------------------------------------------------------------------------------------
// 5. Cameras: one function per shot, so the sound can ask where the listener stands.
// ---------------------------------------------------------------------------------------------
// Development: BREAK_CROP=x,y,w,h narrows the lens to a window of the 1920x804 frame.
Camera crop_dev(Camera c) {
  static const std::array<float, 4> win = [] {
    std::array<float, 4> w = {0, 0, 0, 0};
    if (const char* e = std::getenv("BREAK_CROP")) std::sscanf(e, "%f,%f,%f,%f", &w[0], &w[1], &w[2], &w[3]);
    return w;
  }();
  // Development: BREAK_WIDE=1|2|3 watches the whole breach from the near side, the far side, or along the far face.
  static const int wide = (int)envf("BREAK_WIDE", 0);
  if (wide > 0) {
    Camera w = cine::lens(24, 8.0f);
    w.pos = wide == 1 ? Vec3(-7.0f, 1.8f, 0.0f) : wide == 2 ? Vec3(7.0f, 1.8f, 0.0f) : Vec3(4.5f, 2.6f, 6.5f);
    w.target = Vec3(0.0f, 1.7f, 0.0f);
    w.focus = length(w.target - w.pos);
    c = w;
  }
  if (win[2] <= 0 || win[3] <= 0) return c;
  float x0 = win[0] / 1920.0f, x1 = (win[0] + win[2]) / 1920.0f, y0 = win[1] / 804.0f, y1 = (win[1] + win[3]) / 804.0f;
  c.shift.x += ((2 * x0 - 1) / (x1 - x0) + 1) * 0.5f;
  c.shift.y += (1 - (1 - 2 * y0) / (y1 - y0)) * 0.5f;
  c.sensor_mm *= x1 - x0;
  return c;
}
// A camera at `pos` looking along a compass bearing (0 is +Z, 90 is +X) and an elevation, degrees.
Camera aimed(Camera c, Vec3 pos, float bearing, float elevation) {
  c.pos = pos;
  c.target = pos + cine::dir_from_angles(radians(bearing), radians(elevation)) * 10.0f;
  return c;
}
// The ground shakes: a kick at t0 that rings and dies away.
Camera jolt(Camera c, double t, double t0, float amount, float ring_s) {
  if (t <= t0 || amount <= 0) return c;
  float a = (float)(t - t0), k = amount * std::exp(-a / ring_s) * (1.0f - std::exp(-a / 0.006f));
  c = cine::pan(c, radians(0.30f * k * std::sin(TAU * 11.0f * a + 0.6f)), 1.0f, ease::linear);
  c = cine::tilt(c, radians(0.45f * k * std::sin(TAU * 13.5f * a + 2.1f)), 1.0f, ease::linear);
  c.roll += radians(0.22f * k * std::sin(TAU * 9.0f * a + 4.0f));
  return c;
}

Camera cam_swing(double u, double story) {
  Camera c = cine::lens(32, 4.0f);
  Vec3 pos = SUNPT - to_sun() * 13.0f;  // in the wall's shadow, on the line from the sun through the breach-to-be
  // The operator follows the ball down: the aim keeps pace with the ball's bearing from here.
  Vec3 to_ball = ball_at(story) - pos, to_top = ball_at(apex_time()) - pos, to_wall = ball_at(HIT) - pos;
  auto bearing = [](Vec3 d) { return std::atan2(d.x, d.z); };
  float s = ease::smooth(saturate((bearing(to_ball) - bearing(to_top)) / (bearing(to_wall) - bearing(to_top))));
  c = aimed(c, pos, lerp(156.0f, 143.5f, s), lerp(16.0f, 5.8f, s));
  c = cine::push_in(c, 0.5f, (float)u, ease::linear);
  c = cine::handheld(c, story, cine::Hold::Shoulder, 11, 0.22f);
  return cine::focus_on(c, Vec3(0, 1.5f, 1.0f));
}
Camera cam_hit(double u, double story) {
  Camera c = cine::lens(50, 2.8f);
  c.pos = Vec3(4.7f, 1.30f, -1.1f) + Vec3(-0.26f, 0.02f, 0.06f) * (float)u;  // creeps in along its own line
  float out = ease::smooth(span(story, HIT + 0.03, HIT + 0.30));
  c.target = Vec3(0.15f, 1.75f, 0.0f) + Vec3(0.22f, -0.03f, 0.0f) * out;       // drifts after the ball, lagging it
  c = jolt(c, story, HIT + 0.004, 1.0f, 0.085f);
  // Focus starts on the face of the wall and comes forward with what is thrown out of it.
  c = cine::rack_focus(c, Vec3(0.11f, BALL_Y, 0.25f), Vec3(1.0f, BALL_Y - 0.1f, 0.7f), out, ease::linear);
  return c;
}
Camera cam_fall(double u, double story) {
  Camera c = cine::lens(40, 2.8f);
  c.pos = Vec3(6.6f, 0.40f, -2.4f) + Vec3(-0.30f, 0.0f, 0.05f) * ease::smooth((float)u);
  float down = ease::smooth(span(u, 0.10, 0.95));
  c.target = lerp(Vec3(0.2f, 2.2f, 0.0f), Vec3(0.6f, 1.15f, 0.0f), down);  // tilts down with the fall
  c = jolt(c, story, HIT + 0.004, 0.8f, 0.30f);
  c = cine::handheld(c, story, cine::Hold::Shoulder, 23, 0.25f);
  return cine::focus_on(c, Vec3(0.4f, 1.4f, -0.2f));
}
Camera cam_breach(double u, double story) {
  Camera c = cine::lens(40, 4.0f);
  Vec3 pos = SUNPT - to_sun() * (11.5f - 1.0f * (float)u);  // stays on the sun line, moving in
  c = aimed(c, pos, 139.0f, 8.0f);
  c = cine::handheld(c, story, cine::Hold::Shoulder, 31, 0.20f);
  return cine::focus_on(c, SUNPT);
}
struct Seg { double film0, story0, rate, len; };
const Seg SEGS[4] = {{0, S1, 1, T1}, {F2, S2, RATE2, T2}, {F3, S3, RATE3, T3}, {F4, S4, 1, T4}};
Camera camera_at_film(double ft) {
  int k = ft < F2 ? 0 : ft < F3 ? 1 : ft < F4 ? 2 : 3;
  double u = saturate((float)((ft - SEGS[k].film0) / SEGS[k].len));
  double story = SEGS[k].story0 + (ft - SEGS[k].film0) * SEGS[k].rate;
  return k == 0 ? cam_swing(u, story) : k == 1 ? cam_hit(u, story) : k == 2 ? cam_fall(u, story) : cam_breach(u, story);
}

// ---------------------------------------------------------------------------------------------
// 6. Surfaces.
// ---------------------------------------------------------------------------------------------
// What the scene needs to know about each brick object: which brick, and where it stood.
struct BrickInfo {
  uint32_t seed = 0;
  int kind = -1;
  bool lying = false;   // rubble from before: weathered all over, old breaks
  Mat4 rest;
  int crack0 = 0, cracks = 0;
};
struct Part { int object, unit, piece; Mat4 rest; };
std::vector<BrickInfo> g_info;   // by scene object
std::vector<CrackRec> g_cracks;
std::vector<Part> g_moving;      // the parts that ever move
const Scene* g_scene = nullptr;
int g_ball = -1, g_rig = -1, g_rope = -1;
int g_crane = -1;
struct ChipObjects { int first = 0, count = 0; } g_chips;
int g_first_volume = 0;
// What a metre of dust at density one gives off by itself. It stands in for the light that reaches
// dust after more bounces than the render follows, and from the sky: without it dust in the shadow
// of the debris is a dark veil, like smoke, where real dust is paler than the brick behind it.
Vec3 g_dust_glow(0);
const Vec3 DUST_ALBEDO(0.90f, 0.84f, 0.74f);
// How much thicker than its grid the dust is drawn in each shot. Against the light it is all in the
// wall's shadow: thinner.
float dust_thickness(int shot) { return envf("BREAK_DUSTK", shot == 3 ? 1.0f : shot == 2 ? 5.0f : 2.5f); }

const Vec3 MORTAR(0.46f, 0.43f, 0.37f);

// One material for every brick and its mortar. Texture coordinates say what a point is: u = 0 the
// skin of a brick, 1 mortar, 2 the inside of a broken brick, 3 the inside of broken mortar.
void brick_shader(const ShadeCtx& c, Surface& s) {
  if (c.object < 0 || c.object >= (int)g_info.size() || g_info[(size_t)c.object].kind < 0) return;
  const BrickInfo& bi = g_info[(size_t)c.object];
  const int what = (int)(c.uv.x + 0.5f);
  const float fp = c.footprint;
  const float fd = 0.4f * fp;  // grain and pits are kept down to three pixels: the frame is supersampled
  const Vec3 po = c.po;
  const Vec3 pw = xf_point(bi.rest, po);  // where this point stood in the wall
  const uint32_t seed = bi.seed;
  const Vec3 off(u01(hash32(seed)) * 37.0f, u01(hash32(seed + 1)) * 37.0f, u01(hash32(seed + 2)) * 37.0f);
  noise::N3 mott = proc::tex::fbm(po + off, 0.035f, 3, fp, 11);
  noise::N3 fine = proc::tex::fbm(po + off, 0.0045f, 2, fd, 12);
  // Weather on the scale of the wall: sooty streaks under the coping, damp at the foot, pale bloom.
  float big = 0, streak = 0, damp = 0, bloom = 0;
  if (!bi.lying) {
    big = noise::fbm(Vec2(pw.z, pw.y) * 1.1f, 3, 21);
    streak = saturate(noise::fbm(Vec2(pw.z * 7.0f, pw.y * 0.8f), 3, 22) * 1.6f + 0.1f) * smoothstep(1.6f, 3.3f, pw.y);
    damp = 1.0f - smoothstep(0.05f, 0.75f, pw.y + 0.25f * noise::fbm(Vec2(pw.z * 1.7f, 3.1f), 2, 23));
    bloom = smoothstep(0.28f, 0.6f, noise::fbm(Vec2(pw.z * 0.9f + 5.0f, pw.y * 1.4f), 3, 24));
  }
  // The clay: most bricks red, some dark, some buff, a few burnt purple or sooted brown.
  float pick = u01(hash32(seed + 7)), shade = 0.84f + 0.32f * u01(hash32(seed + 8));
  Vec3 clay = pick < 0.42f ? Vec3(0.360f, 0.150f, 0.098f)
            : pick < 0.64f ? Vec3(0.250f, 0.118f, 0.084f)
            : pick < 0.82f ? Vec3(0.430f, 0.230f, 0.130f)
            : pick < 0.92f ? Vec3(0.165f, 0.112f, 0.104f)
                           : Vec3(0.230f, 0.165f, 0.130f);
  clay = clay * shade;
  Vec3 col, grad(0);
  float rough = 0.9f;
  // Mortar that was inside the wall: when the brick comes out, some of it has stayed behind, and the
  // brick shows through in patches with a film of lime on it.
  bool inside = false;
  if (what == 1 && !bi.lying) {
    const Vec3 h = BRICK_HALF;
    bool on_face = bi.kind == STRETCHER ? po.z > h.z - RECESS - 0.0006f : std::fabs(po.x) > h.x - RECESS - 0.0006f;
    inside = !on_face;
  }
  if (what == 1 || what == 3) {
    float sand = proc::tex::fbm(po + off, 0.0022f, 2, fd, 13).v;
    col = MORTAR * (1.0f + 0.22f * mott.v + 0.30f * sand) * (what == 3 ? 1.25f : 1.0f);
    grad = fine.d * 0.00030f + mott.d * 0.0009f;
    rough = 0.95f;
    if (inside) {
      noise::N3 lump = proc::tex::fbm(po + off * 1.7f, 0.05f, 3, fp, 17);
      float gone = smoothstep(-0.12f, 0.10f, lump.v + 0.5f * (u01(hash32(seed + 17)) - 0.5f));
      Vec3 bare = lerp(clay * (0.9f + 0.2f * mott.v), MORTAR, 0.22f + 0.2f * saturate(0.5f + fine.v));
      col = lerp(col * 1.06f, bare, gone);
      grad = grad + lump.d * (0.0025f * gone * (1.0f - gone));
    }
    if (what == 1 && !bi.lying) {
      // Not one colour along the wall: dirtier and darker where it has weathered back.
      float grime = saturate(0.5f + 0.9f * noise::fbm(Vec2(pw.z * 2.3f + 11.0f, pw.y * 3.1f), 3, 25));
      col = col * lerp(1.0f, 0.55f, grime * (0.4f + 0.6f * u01(hash32(seed + 27))));
    }
    if (what == 1) {
      col = col * (1.0f + 0.10f * big);
      col = lerp(col, Vec3(0.05f, 0.045f, 0.04f), 0.5f * streak);
      col = lerp(col, col * Vec3(0.45f, 0.52f, 0.45f), 0.8f * damp);
      // An open joint: a dark ragged line along the middle of the mortar, from the moment it cracked.
      for (int k = bi.crack0; k < bi.crack0 + bi.cracks; ++k) {
        const CrackRec& cr = g_cracks[(size_t)k];
        if ((float)c.time < cr.time || po.x < cr.lo.x || po.y < cr.lo.y || po.z < cr.lo.z || po.x > cr.hi.x || po.y > cr.hi.y || po.z > cr.hi.z) continue;
        const Vec3 h = BRICK_HALF;
        float across, along;
        if (po.y < -h.y + 0.0005f) across = po.y + h.y + 0.5f * JOINT, along = bi.kind == STRETCHER ? po.x : po.z;
        else if (bi.kind == STRETCHER) across = po.x - h.x - 0.5f * JOINT, along = po.y;
        else across = po.z - h.z - 0.5f * JOINT, along = po.y;
        float wob = 0.0026f * noise::perlin(Vec2(along * 55.0f, (float)(seed & 255u)), 31);
        float open = saturate(((float)c.time - cr.time) / 0.02f);
        float wide = (0.0007f + 0.0011f * open) * (0.7f + 0.6f * noise::value(Vec2(along * 20.0f, 3.0f), 32));
        float cover = saturate((wide - std::fabs(across - wob)) / std::max(fp, 1e-5f) + 0.5f);
        col = lerp(col, Vec3(0.012f, 0.011f, 0.010f), cover);
      }
    }
  } else {
    if (what == 2 && !bi.lying) {
      // Broken open: the body of the brick, never weathered, brighter and rough.
      col = lerp(clay, Vec3(0.47f, 0.215f, 0.125f), 0.55f) * (1.10f + 0.50f * fine.v + 0.30f * mott.v);
      float kq = proc::tex::keep(0.006f, fd);
      if (kq > 0) {
        noise::Cell w = noise::worley((po + off) / 0.0055f, 19);
        float in = kq * (1.0f - smoothstep(0.10f, 0.40f, w.f1));
        if ((w.id & 7u) < 2u) col = col * (1.0f - 0.7f * in);                              // voids
        else if ((w.id & 7u) == 5u) col = lerp(col, Vec3(0.50f, 0.44f, 0.36f), 0.6f * in);  // grit
      }
      grad = fine.d * 0.00060f + mott.d * 0.0022f;
      rough = 0.97f;
    } else {
      // Kiln flashing in broad blotches, a sandy face, creases.
      noise::N3 flash = proc::tex::fbm(Vec3(po.x, po.y * 1.8f, po.z) + off * 1.3f, 0.085f, 2, fp, 15);
      noise::N3 speck = proc::tex::fbm(po + off, 0.0030f, 2, fd, 16);
      col = clay * (1.0f + 0.36f * mott.v + 0.42f * fine.v + 0.34f * speck.v) * (1.0f + 0.26f * flash.v);
      // Iron spots and pits.
      float kp = proc::tex::keep(0.006f, fd);
      if (kp > 0) {
        noise::Cell w = noise::worley((po + off) / 0.0065f, 14);
        if ((w.id & 15u) < 4u) col = col * (1.0f - 0.75f * kp * (1.0f - smoothstep(0.06f + 0.08f * u01(hash32(w.id)), 0.42f, w.f1)));
        else if ((w.id & 31u) == 7u) col = lerp(col, Vec3(0.55f, 0.50f, 0.44f), 0.7f * kp * (1.0f - smoothstep(0.10f, 0.30f, w.f1)));  // lime blows
      }
      // Arrises: knocked pale where the skin has gone, and here and there mortar dragged over them.
      Vec3 e = BRICK_HALF - vabs(po);
      float e1 = std::min(e.x, std::min(e.y, e.z)), e3 = std::max(e.x, std::max(e.y, e.z)), e2 = e.x + e.y + e.z - e1 - e3;
      noise::N3 edge = proc::tex::fbm(po + off * 2.1f, 0.024f, 2, fp, 18);
      float knock = (1.0f - smoothstep(0.0f, 0.0075f, e2 + 0.003f * fine.v)) * smoothstep(-0.05f, 0.25f, edge.v);
      col = lerp(col, clay * Vec3(1.45f, 1.32f, 1.22f), 0.6f * knock);
      float smear = (1.0f - smoothstep(0.001f, 0.012f, e2 + 0.006f * mott.v)) * smoothstep(0.0f, 0.3f, -edge.v) * (0.3f + 0.6f * u01(hash32(seed + 9)));
      col = lerp(col, MORTAR * 1.05f, saturate(smear) * 0.8f);
      // The faces that lay in the wall: a brick does not come out of mortar clean. A film of lime and
      // patches of mortar stay on its beds, its ends and the side that faced the other leaf, more on
      // some bricks than on others. The fair face has only what the arrises show.
      float bedded = 0;
      if (!bi.lying) {
        const int axis = e.y <= e.x && e.y <= e.z ? 1 : e.x <= e.z ? 0 : 2;
        const bool hidden = axis == 1 || (bi.kind == STRETCHER ? axis == 0 || po.z < 0 : bi.kind == HEADER ? axis == 2 : axis == 2 && po.z > 0);
        if (hidden) {
          noise::N3 lime = proc::tex::fbm(po * Vec3(1.0f, 1.6f, 1.0f) + off * 0.7f, 0.045f, 3, fp, 26);
          float much = 0.25f + 0.75f * u01(hash32(seed + 28));
          bedded = smoothstep(0.30f - 0.55f * much, 0.42f - 0.45f * much, lime.v + 0.25f * mott.v);
          float filmed = 0.35f + 0.30f * much;  // the thin grey film between the patches
          col = lerp(col, MORTAR * (0.80f + 0.25f * fine.v), filmed * (0.6f + 0.4f * saturate(0.5f + speck.v)));
          col = lerp(col, MORTAR * (1.02f + 0.20f * mott.v + 0.22f * fine.v), bedded);
          grad = lime.d * (0.0030f * bedded * (1.0f - bedded));
        }
      }
      // Weather.
      col = col * (1.0f + 0.16f * big);
      col = lerp(col, Vec3(0.045f, 0.040f, 0.038f), 0.55f * streak);
      col = lerp(col, col * Vec3(0.50f, 0.56f, 0.50f), 0.8f * damp);
      col = lerp(col, Vec3(0.50f, 0.47f, 0.42f), 0.38f * bloom * (0.5f + 0.5f * mott.v));
      if (bi.lying) col = lerp(col, Vec3(0.30f, 0.27f, 0.23f), 0.35f + 0.25f * mott.v);  // long in the dirt
      grad = grad + fine.d * 0.00050f + mott.d * 0.0017f + speck.d * 0.00014f;
      rough = lerp(0.86f + 0.10f * mott.v, 0.95f, bedded);
    }
  }
  s.base_color = col;
  s.roughness = rough;
  s.specular = 0.3f;
  if (g_scene) s.normal = proc::tex::bump(s.normal, xf_dir(g_scene->objects[(size_t)c.object].xf, grad));
}

// Standing water, in the hollows on the shadow side.
float puddle(Vec2 q) {
  const Vec3 pools[] = {Vec3(-6.1f, 6.4f, 1.7f), Vec3(-3.3f, 2.6f, 1.0f), Vec3(-4.6f, -1.5f, 1.3f), Vec3(-8.3f, 3.2f, 0.9f), Vec3(6.5f, -4.0f, 1.2f)};
  float best = -1;
  for (const Vec3& p : pools) {
    Vec2 d = q - Vec2(p.x, p.y);
    d = Vec2(d.x * 0.80f + d.y * 0.25f, d.y * 1.25f - d.x * 0.2f);  // longer one way than the other
    best = std::max(best, 1.0f - length(d) / p.z);
  }
  return best + 0.22f * noise::fbm(q * 1.3f, 3, 51);
}

void ground_shader(const ShadeCtx& c, Surface& s) {
  Vec2 q(c.p.x, c.p.z);
  float fp = c.footprint;
  float patch = noise::fbm(q * 0.13f, 4, 11);
  noise::N3 grit = proc::tex::fbm(c.p, 0.05f, 4, fp, 12);
  noise::N3 fine = proc::tex::fbm(c.p, 0.006f, 2, fp, 13);
  Vec3 col = s.base_color * (1.0f + 0.30f * patch + 0.20f * grit.v + 0.12f * fine.v);
  // Stones in the dirt.
  float ks = proc::tex::keep(0.03f, fp);
  Vec3 grad = grit.d * 0.004f + fine.d * 0.0004f;
  if (ks > 0) {
    noise::Cell w = noise::worley(q / 0.035f, 15);
    float stone = (1.0f - smoothstep(0.18f, 0.42f, w.f1)) * ((w.id & 3u) == 0u ? 1.0f : 0.0f) * ks;
    Vec3 tone = lerp(Vec3(0.34f, 0.32f, 0.30f), Vec3(0.36f, 0.17f, 0.11f), (w.id >> 4 & 3u) == 0u ? 1.0f : 0.0f) * (0.7f + 0.6f * u01(hash32(w.id)));
    col = lerp(col, tone, stone);
  }
  // Brick dust and mortar dust trodden in near the wall.
  float near_wall = 1.0f - smoothstep(0.3f, 4.5f, std::fabs(q.x) + 0.8f * noise::fbm(q * 0.6f, 3, 14));
  col = lerp(col, Vec3(0.30f, 0.15f, 0.10f), 0.35f * near_wall * saturate(0.5f + grit.v));
  // Wheel ruts across the yard.
  float rut = std::fabs(std::fabs(q.x + 5.2f + 0.6f * std::sin(q.y * 0.21f) + 0.12f * noise::perlin(q * 0.7f, 16)) - 0.95f);
  float in_rut = (1.0f - smoothstep(0.16f, 0.26f, rut)) * (q.x < -1.5f ? 1.0f : 0.0f);
  col = col * (1.0f - 0.35f * in_rut);
  // Water.
  float pd = puddle(q);
  float wet = smoothstep(-0.25f, 0.02f, pd), water = smoothstep(0.03f, 0.09f, pd);
  col = lerp(col, col * 0.45f, wet);
  s.base_color = lerp(col, Vec3(0.020f, 0.019f, 0.017f), water);
  s.roughness = lerp(lerp(0.93f, 0.45f, wet), 0.035f, water);
  s.specular = lerp(0.3f, 0.5f, water);
  s.normal = proc::tex::bump(s.normal, grad * (1.0f - water) * (1.0f - 0.5f * in_rut));
}

// Forged steel gone to rust, scarred where it meets masonry and floured with brick dust.
void ball_shader(const ShadeCtx& c, Surface& s) {
  Vec3 d = normalize(c.po);
  noise::N3 dent = noise::fbm_d(c.po * 3.4f, 3, 41);
  noise::N3 pit = proc::tex::fbm(c.po, 0.02f, 3, c.footprint, 42);
  float rust = smoothstep(-0.10f, 0.30f, dent.v + 0.35f * pit.v);
  float lead = smoothstep(0.2f, 0.95f, d.x) * (0.6f + 0.4f * noise::fbm(c.po * 9.0f, 2, 43));  // the face that meets the wall
  Vec3 steel = Vec3(0.33f, 0.31f, 0.30f), brown = lerp(Vec3(0.20f, 0.085f, 0.045f), Vec3(0.34f, 0.17f, 0.085f), saturate(0.5f + pit.v));
  rust *= 1.0f - 0.65f * lead;  // masonry scours the face that meets it
  Vec3 col = lerp(steel, brown, rust);
  float metal = lerp(1.0f, 0.15f, rust), rough = lerp(0.34f, 0.85f, rust);
  // Scars: bright scratches through the rust on the leading face.
  float scratch = smoothstep(0.56f, 0.72f, noise::ridged(Vec3(c.po.x * 3.0f, c.po.y * 34.0f, c.po.z * 34.0f), 2, 44)) * lead;
  col = lerp(col, steel * 1.45f, 0.8f * scratch);
  metal = lerp(metal, 1.0f, scratch); rough = lerp(rough, 0.28f, scratch);
  // Mortar and brick dust: paler than the steel and greyer than the brick, so the ball reads against the wall it comes through.
  float dust = saturate(lead * 0.45f + 0.25f * smoothstep(0.1f, 0.5f, pit.v)) * (1.0f - 0.6f * scratch);
  col = lerp(col, Vec3(0.50f, 0.43f, 0.36f), 0.45f * dust);
  metal *= 1.0f - 0.6f * dust; rough = lerp(rough, 0.92f, 0.6f * dust);
  s.base_color = col; s.metallic = metal; s.roughness = rough;
  if (g_scene) s.normal = proc::tex::bump(s.normal, xf_dir(g_scene->objects[(size_t)c.object].xf, dent.d * 0.012f + pit.d * 0.0012f));
}

// ---------------------------------------------------------------------------------------------
// 7. The world, built once.
// ---------------------------------------------------------------------------------------------
Mesh flagged(Mesh m, float flag) {
  m.uv.assign(m.p.size(), Vec2(flag, 0));
  return m;
}
// Wear: planes that take a corner or a length of arris off the brick itself. No two bricks in a
// wall this old have kept all their edges.
std::vector<std::pair<Vec3, float>> wear_planes(int kind, int wear) {
  std::vector<std::pair<Vec3, float>> out;
  if (wear < 0) return out;
  Rng r = rng_for(880u, (uint32_t)kind, (uint32_t)wear);
  const Vec3 h = BRICK_HALF;
  auto sign = [&] { return r.f() < 0.5f ? -1.0f : 1.0f; };
  const int corners = 2 + (int)(r.f() * 3.0f), arrises = 2 + (int)(r.f() * 3.0f);
  for (int i = 0; i < corners; ++i) {
    Vec3 sg(sign(), sign(), sign());
    Vec3 n = normalize(Vec3(sg.x * r.range(0.6f, 1.4f), sg.y * r.range(0.6f, 1.4f), sg.z * r.range(0.6f, 1.4f)));
    out.push_back({n, dot(n, sg * h) - r.range(0.004f, 0.014f)});
  }
  for (int i = 0; i < arrises; ++i) {
    const int axis = std::min(2, (int)(r.f() * 3.0f));  // the arris runs this way
    Vec3 sg(sign(), sign(), sign());
    Vec3 n(sg.x * r.range(0.6f, 1.4f), sg.y * r.range(0.6f, 1.4f), sg.z * r.range(0.6f, 1.4f));
    n[axis] = r.range(-0.08f, 0.08f);  // deeper toward one end
    n = normalize(n);
    Vec3 on = sg * h;
    on[axis] *= r.range(-1.0f, 1.0f);
    out.push_back({n, dot(n, on) - r.range(0.0015f, 0.0055f)});
  }
  return out;
}
// A brick with its mortar, or the part of it inside `planes`, in brick space. `wear` picks one of
// the WEAR ways it is knocked about (-1: as made). The mortar that was inside the wall is never
// whole: a stretcher's bed and end joint stop short of the back, ragged, and the joint between the
// two leaves is a patch or nothing. Seen from the face of the standing wall every joint is full.
Mesh brick_mesh(const Kind& k, const std::vector<std::pair<Vec3, float>>& planes, int kind = -1, int wear = -1) {
  Mesh out;
  auto cut_all = [](Mesh part, const std::vector<std::pair<Vec3, float>>& ps, float flag) {
    for (const auto& pl : ps) {
      if (part.idx.empty()) break;
      part = proc::cut_convex(part, pl.first, pl.second, Vec2(flag, 0));
    }
    return part;
  };
  Mesh body = cut_all(cut_all(flagged(proc::bevel_box(BRICK_HALF, BEVEL), 0), wear_planes(kind, wear), 0), planes, 2);
  if (!body.idx.empty()) out.append(body);
  Rng r = rng_for(881u, (uint32_t)std::max(kind, 0), (uint32_t)std::max(wear, 0));
  for (size_t i = 0; i < k.mortar.size(); ++i) {
    const Slab& sl = k.mortar[i];
    Mesh slab = flagged(shape::box((sl.hi - sl.lo) * 0.5f), 1);
    slab.transform(Mat4::translate((sl.lo + sl.hi) * 0.5f));
    if (kind == STRETCHER && wear >= 0) {
      std::vector<std::pair<Vec3, float>> rag;
      const float a = r.range(-0.35f, 0.35f), b = r.range(-0.5f, 0.5f), back = lerp(-BRICK_HALF.z - 0.004f, 0.015f, sqr(r.f()));
      const float turn = r.range(-1.0f, 1.0f), lean = r.range(-0.6f, 0.6f), where = r.range(-0.03f, 0.05f), keep = r.f();
      if (i < 2) {
        Vec3 n = normalize(Vec3(a, i == 1 ? b : 0.0f, -1.0f));
        rag.push_back({n, dot(n, Vec3(0, 0, back))});  // keeps what is forward of `back`
      } else {
        if (keep < 0.45f) continue;
        Vec3 n = normalize(Vec3(turn, lean, 0.0f));
        rag.push_back({n, where});
      }
      slab = cut_all(slab, rag, 3);
    }
    slab = cut_all(slab, planes, 3);
    if (!slab.idx.empty()) out.append(slab);
  }
  return out;
}
// A square bar from a to b.
Mesh strut(Vec3 a, Vec3 b, float thick) {
  Vec3 d = b - a;
  float len = length(d);
  Mesh m = shape::box(Vec3(0.5f * thick, 0.5f * len, 0.5f * thick));
  Onb f(d / std::max(len, 1e-6f));  // local Z along the bar
  m.transform(Mat4::frame(f.to_world(Vec3(1, 0, 0)), f.to_world(Vec3(0, 0, 1)), f.to_world(Vec3(0, 1, 0)), (a + b) * 0.5f));
  return m;
}
// A wall with window openings: x along it from 0, y up, z through it. Some of the top is gone.
Mesh pierced_wall(float bay, int bays, float storey, int storeys, float thick, uint32_t seed) {
  Mesh m;
  const float win_w = 0.52f * bay, win_h = 0.62f * storey, sill = 0.2f * storey;
  auto block = [&](float x0, float x1, float y0, float y1) {
    if (x1 - x0 < 0.01f || y1 - y0 < 0.01f) return;
    Mesh b = shape::box(Vec3(0.5f * (x1 - x0), 0.5f * (y1 - y0), 0.5f * thick));
    b.transform(Mat4::translate(Vec3(0.5f * (x0 + x1), 0.5f * (y0 + y1), 0)));
    m.append(b);
  };
  for (int b = 0; b < bays; ++b) {
    // How many storeys of this bay still stand.
    int top = storeys - (hash01(seed, (uint32_t)b, 1u) < 0.22f ? 1 : 0) - (hash01(seed, (uint32_t)(b / 3), 2u) < 0.18f ? 1 : 0);
    top = std::max(top, 1);
    float x0 = b * bay, x1 = x0 + bay, w0 = x0 + 0.5f * (bay - win_w), w1 = w0 + win_w;
    for (int f = 0; f < top; ++f) {
      float y0 = f * storey, y1 = y0 + storey;
      block(x0, x1, y0, y0 + sill);                 // under the window
      block(x0, x1, y0 + sill + win_h, y1);         // over it
      block(x0, w0, y0 + sill, y0 + sill + win_h);  // the piers either side
      block(w1, x1, y0 + sill, y0 + sill + win_h);
    }
    if (top == storeys) block(x0, x1, storeys * storey, storeys * storey + 0.7f);  // parapet
  }
  return m;
}
// A gutted building: four pierced walls and nothing inside, so the sky shows through it.
Mesh shell(float bay, int bays_long, int bays_deep, float storey, int storeys, uint32_t seed) {
  Mesh m;
  float len = bay * bays_long, dep = bay * bays_deep;
  m.append(pierced_wall(bay, bays_long, storey, storeys, 0.5f, seed));
  m.append(pierced_wall(bay, bays_long, storey, storeys, 0.5f, seed + 1), Mat4::translate(Vec3(0, 0, dep)));
  m.append(pierced_wall(bay, bays_deep, storey, storeys, 0.5f, seed + 2), Mat4::rotate_y(radians(-90.0f)));
  m.append(pierced_wall(bay, bays_deep, storey, storeys, 0.5f, seed + 3), Mat4::translate(Vec3(len, 0, 0)) * Mat4::rotate_y(radians(-90.0f)));
  return m;
}
// Tube scaffolding against a face: x along it, y up, z out from the wall.
Mesh scaffold(float bay, int bays, float lift, int lifts, float depth) {
  Mesh m;
  const float t = 0.05f;
  for (int b = 0; b <= bays; ++b)
    for (int row = 0; row < 2; ++row) m.append(strut(Vec3(b * bay, 0, row * depth), Vec3(b * bay, lifts * lift + 1.1f, row * depth), t));
  for (int l = 1; l <= lifts; ++l) {
    float y = l * lift;
    for (int row = 0; row < 2; ++row) m.append(strut(Vec3(0, y, row * depth), Vec3(bays * bay, y, row * depth), t));
    m.append(strut(Vec3(0, y + 1.0f, depth), Vec3(bays * bay, y + 1.0f, depth), t));  // guard rail
    for (int b = 0; b <= bays; ++b) m.append(strut(Vec3(b * bay, y, 0), Vec3(b * bay, y, depth), t));
    for (int b = 0; b < bays; ++b) {
      if (hash01(88u, (uint32_t)l, (uint32_t)b) < 0.15f) continue;  // a bay without boards
      Mesh board = shape::box(Vec3(0.5f * bay - 0.03f, 0.02f, 0.5f * depth - 0.05f));
      board.transform(Mat4::translate(Vec3((b + 0.5f) * bay, y + 0.05f, 0.5f * depth)));
      m.append(board);
    }
  }
  for (int b = 0; b < bays; b += 2)
    for (int l = 0; l < lifts; ++l) m.append(strut(Vec3(b * bay, l * lift, depth), Vec3((b + 1) * bay, (l + 1) * lift, depth), t));
  return m;
}
// A tower crane far off: mast along y from the origin, jib along +x.
Mesh tower_crane(float height, float jib, float tail) {
  Mesh m;
  const float w = 0.9f, t = 0.14f, bay = 2.4f;
  for (int i = 0; i < 4; ++i) {
    Vec3 c((i & 1 ? w : -w), 0, (i & 2 ? w : -w));
    m.append(strut(c, c + Vec3(0, height, 0), 0.2f));
  }
  for (float y = 0; y < height - 0.1f; y += bay)
    for (int f = 0; f < 4; ++f) {
      Vec3 a = f == 0 ? Vec3(-w, y, -w) : f == 1 ? Vec3(w, y, -w) : f == 2 ? Vec3(w, y, w) : Vec3(-w, y, w);
      Vec3 b = f == 0 ? Vec3(w, y, -w) : f == 1 ? Vec3(w, y, w) : f == 2 ? Vec3(-w, y, w) : Vec3(-w, y, -w);
      m.append(strut(a, b, t));
      m.append(strut(a, b + Vec3(0, bay, 0), t));
    }
  // Jib and counter jib: a triangle in section, apex up.
  auto boom = [&](float x0, float x1) {
    float y = height + 0.4f, h = 1.3f, hw = 0.6f;
    m.append(strut(Vec3(x0, y, -hw), Vec3(x1, y, -hw), 0.16f));
    m.append(strut(Vec3(x0, y, hw), Vec3(x1, y, hw), 0.16f));
    m.append(strut(Vec3(x0, y + h, 0), Vec3(x1, y + h, 0), 0.16f));
    float step = x1 > x0 ? 2.0f : -2.0f;
    for (float x = x0; (x1 - x) * step > 0.5f; x += step) {
      m.append(strut(Vec3(x, y, -hw), Vec3(x + 0.5f * step, y + h, 0), t));
      m.append(strut(Vec3(x, y, hw), Vec3(x + 0.5f * step, y + h, 0), t));
      m.append(strut(Vec3(x + 0.5f * step, y + h, 0), Vec3(x + step, y, -hw), t));
      m.append(strut(Vec3(x + 0.5f * step, y + h, 0), Vec3(x + step, y, hw), t));
      m.append(strut(Vec3(x, y, -hw), Vec3(x, y, hw), t));
    }
  };
  boom(0, jib);
  boom(0, -tail);
  Mesh cab = shape::box(Vec3(1.0f, 1.0f, 0.9f));
  cab.transform(Mat4::translate(Vec3(0.2f, height - 1.2f, 1.6f)));
  m.append(cab);
  Mesh weight = shape::box(Vec3(1.6f, 1.1f, 0.7f));
  weight.transform(Mat4::translate(Vec3(-tail + 1.8f, height - 0.4f, 0)));
  m.append(weight);
  m.append(strut(Vec3(0, height + 7.0f, 0), Vec3(0.55f * jib, height + 1.7f, 0), 0.07f));  // ties from the tower head
  m.append(strut(Vec3(0, height + 7.0f, 0), Vec3(-tail + 1.5f, height + 1.7f, 0), 0.07f));
  m.append(strut(Vec3(0, height, 0), Vec3(0, height + 7.0f, 0), 0.5f));
  return m;
}

void build(Scene& s) {
  Sim& S = sim();
  Fx& F = fx();
  g_scene = &s;
  const bool dress = envf("BREAK_DRESS", 1) > 0;
  const int dust_mode = (int)envf("BREAK_DUST", 1);

  Material ground = Material::diffuse(Vec3(0.20f, 0.175f, 0.15f), 0.93f);
  ground.shader = ground_shader;
  int g = s.add("ground", shape::plane(1600, 1600), ground);
  s.objects[(size_t)g].guide_color = Vec3(0.42f, 0.42f, 0.40f);

  // The wall: one object per brick, or per piece of a brick that can break.
  Material brick = Material::diffuse(Vec3(0.30f, 0.10f, 0.06f), 0.9f);
  brick.shader = brick_shader;
  int brick_mat = s.add_material("brick", brick);
  std::vector<Kind>& ks = kinds();
  for (int ki = 0; ki < KINDS; ++ki) {
    Kind& k = ks[(size_t)ki];
    k.meshes.clear();
    for (int w = 0; w < WEAR; ++w) k.meshes.push_back(s.add_mesh(brick_mesh(k, {}, ki, w)));
    for (auto& pattern : k.patterns)
      for (PieceDef& p : pattern) {
        p.meshes.clear();
        for (int w = 0; w < WEAR; ++w) p.meshes.push_back(s.add_mesh(brick_mesh(k, p.planes, ki, w)));
      }
  }
  auto note = [&](int ob, uint32_t seed, int kind, const Mat4& rest, bool lying) -> BrickInfo& {
    if (g_info.size() <= (size_t)ob) g_info.resize((size_t)ob + 1);
    BrickInfo& bi = g_info[(size_t)ob];
    bi.seed = seed; bi.kind = kind; bi.rest = rest; bi.lying = lying;
    return bi;
  };
  for (const Brick& b : S.bricks) {
    const Kind& k = ks[(size_t)b.kind];
    int crack0 = (int)g_cracks.size();
    g_cracks.insert(g_cracks.end(), b.cracks.begin(), b.cracks.end());
    auto part = [&](int mesh, int piece) {
      bool moves = b.unit >= 0 && S.m.moves(b.unit);
      int ob = s.add(moves ? "loose" : "wall", mesh, brick_mat, b.rest());
      float tint = 0.75f + 0.25f * u01(hash32(b.seed + 60));
      s.objects[(size_t)ob].guide_color = (moves ? Vec3(0.30f, 0.50f, 1.0f) : Vec3(0.16f, 0.32f, 0.85f)) * tint;
      BrickInfo& bi = note(ob, b.seed, b.kind, b.rest(), false);
      bi.crack0 = crack0; bi.cracks = (int)b.cracks.size();
      if (moves) g_moving.push_back({ob, b.unit, piece, b.rest()});
    };
    const size_t wear = (size_t)(hash4(b.seed, 61u) % (uint32_t)WEAR);
    if (b.pattern < 0) { part(k.meshes[wear], b.piece); continue; }
    const std::vector<PieceDef>& ps = k.patterns[(size_t)b.pattern];
    for (size_t i = 0; i < ps.size(); ++i) part(ps[i].meshes[wear], (int)i);
  }
  // Rubble from before.
  {
    int bat[4];
    bat[0] = ks[LOOSE].meshes[0];
    for (int shape = 1; shape <= 3; ++shape) {
      float cut = Rubble::bat_cut(shape);
      Vec3 n = normalize(Vec3(1, 0.2f * (shape - 2), 0.25f));
      Mesh m = brick_mesh(ks[LOOSE], {{n, n.x * cut}}, LOOSE, shape);
      m.transform(Mat4::translate(Vec3(-0.5f * (cut - BRICK_HALF.x), 0, 0)));  // about the middle of its body
      bat[shape] = s.add_mesh(m);
    }
    for (const Rubble::Item& it : S.rubble.items) {
      Mat4 xf = Mat4::translate(it.pose.p) * Mat4::rotate(it.pose.q);
      int ob = s.add("rubble", it.shape == 0 ? ks[LOOSE].meshes[(size_t)(it.seed % (uint32_t)WEAR)] : bat[it.shape], brick_mat, xf);
      s.objects[(size_t)ob].guide_color = Vec3(0.15f, 0.55f, 0.55f);
      note(ob, it.seed, LOOSE, xf, true);
    }
  }

  // The ball, its eye, a shackle, a short chain and the wire rope that leaves the top of the frame.
  Material iron = Material::metal(Vec3(0.30f, 0.27f, 0.25f), 0.42f);
  iron.shader = ball_shader;
  g_ball = s.add("ball", shape::sphere(BALL_R, 128, 64), iron);
  s.objects[(size_t)g_ball].guide_color = Vec3(1, 0, 0);
  Material steel = Material::metal(Vec3(0.22f, 0.20f, 0.19f), 0.55f);
  steel.shader = [](const ShadeCtx& c, Surface& sf) {
    float rust = smoothstep(-0.1f, 0.3f, noise::fbm(c.po * 14.0f, 3, 45));
    sf.base_color = lerp(sf.base_color, Vec3(0.23f, 0.11f, 0.06f), 0.8f * rust);
    sf.metallic = lerp(1.0f, 0.2f, rust);
    sf.roughness = lerp(0.45f, 0.85f, rust);
  };
  {
    Mesh rig;
    float y = BALL_R - 0.02f;
    Mesh collar = shape::cylinder(0.21f, 0.12f, 32);
    collar.transform(Mat4::translate(Vec3(0, y + 0.04f, 0)));
    rig.append(collar);
    y += 0.10f;
    Mesh eye = shape::torus(0.105f, 0.042f, 32, 12);
    eye.transform(Mat4::translate(Vec3(0, y + 0.10f, 0)) * Mat4::rotate_x(radians(90.0f)));
    rig.append(eye);
    y += 0.20f;
    Mesh shackle = shape::torus(0.095f, 0.032f, 32, 12);
    shackle.transform(Mat4::translate(Vec3(0, y + 0.085f, 0)) * Mat4::rotate_z(radians(90.0f)) * Mat4::scale(Vec3(1.35f, 1, 1)));
    rig.append(shackle);
    y += 0.20f;
    for (int i = 0; i < 6; ++i) {
      Mesh link = shape::torus(0.058f, 0.021f, 24, 10);
      Mat4 turn = i % 2 == 0 ? Mat4::rotate_x(radians(90.0f)) : Mat4::rotate_z(radians(90.0f));
      link.transform(Mat4::translate(Vec3(0, y + 0.09f, 0)) * Mat4::scale(Vec3(1, 1.7f, 1)) * turn);
      rig.append(link);
      y += 0.155f;
    }
    Mesh socket = shape::cone(0.062f, 0.030f, 0.30f, 20);
    socket.transform(Mat4::translate(Vec3(0, y + 0.19f, 0)));
    rig.append(socket);
    y += 0.34f;
    g_rig = s.add("rigging", rig, steel);
    Mesh rope = shape::cylinder(0.019f, CABLE - y, 10);
    rope.transform(Mat4::translate(Vec3(0, y + 0.5f * (CABLE - y), 0)));
    g_rope = s.add("rigging", rope, Material::metal(Vec3(0.13f, 0.125f, 0.12f), 0.6f));
    s.objects[(size_t)g_rig].guide_color = s.objects[(size_t)g_rope].guide_color = Vec3(1, 0.8f, 0);
  }

  // Chips: one small object each, so they blur as they fly.
  if (envf("BREAK_CHIPS", 1) > 0) {
    Material chip = Material::diffuse(Vec3(0.36f, 0.12f, 0.07f), 0.95f);
    chip.shader = [](const ShadeCtx& c, Surface& sf) {
      if (!g_scene) return;
      uint32_t seed = (uint32_t)g_scene->objects[(size_t)c.object].tag;
      float kind = u01(hash32(seed + 1)), shade = 0.75f + 0.5f * u01(hash32(seed + 2));
      sf.base_color = (kind < 0.62f ? lerp(Vec3(0.44f, 0.20f, 0.12f), Vec3(0.27f, 0.125f, 0.085f), u01(hash32(seed + 3))) : MORTAR * 1.15f) * shade *
                      (1.0f + 0.25f * noise::fbm(c.po * 7.0f, 2, seed & 1023u));
    };
    int chip_mat = s.add_material("chip", chip);
    int shards[8];
    for (int i = 0; i < 8; ++i) shards[i] = s.add_mesh(proc::shard(900u + (uint32_t)i, Vec3(0.5f, 0.30f + 0.03f * i, 0.42f), 5, 0.45f));
    g_chips.first = (int)s.objects.size();
    g_chips.count = F.chips.size();
    for (int i = 0; i < F.chips.size(); ++i) {
      uint32_t seed = F.chips.parts[(size_t)i].seed;
      int ob = s.add("chips", shards[seed % 8u], chip_mat, Mat4::scale(0.0f));
      s.objects[(size_t)ob].visible = false;
      s.objects[(size_t)ob].tag = (int)(seed & 0x7fffffffu);
      s.objects[(size_t)ob].guide_color = Vec3(1.0f, 0.55f, 0.1f);
    }
  }

  if (dress) {
    // Stones lying on the dirt, thickest near the wall and where the cameras look across the ground.
    Material stone = Material::diffuse(Vec3(0.30f, 0.27f, 0.24f), 0.9f);
    stone.shader = [](const ShadeCtx& c, Surface& sf) {
      if (!g_scene) return;
      uint32_t seed = (uint32_t)g_scene->objects[(size_t)c.object].tag;
      float pick = u01(hash32(seed + 1));
      Vec3 tone = pick < 0.3f ? Vec3(0.34f, 0.13f, 0.08f) : pick < 0.55f ? Vec3(0.40f, 0.38f, 0.34f) : Vec3(0.24f, 0.22f, 0.20f);
      sf.base_color = tone * (0.7f + 0.6f * u01(hash32(seed + 2))) * (1.0f + 0.3f * noise::fbm(c.po * 2.5f, 2, 61));
    };
    int stone_mat = s.add_material("stone", stone);
    int rocks[6];
    for (int i = 0; i < 6; ++i) rocks[i] = s.add_mesh(proc::rock(400u + (uint32_t)i, 0.5f, 10, 0.35f));
    for (int i = 0; i < 4200; ++i) {
      Rng r = rng_for(4500u, (uint32_t)i);
      Vec3 p;
      if (i < 1800) p = Vec3((r.f() < 0.45f ? -1.0f : 1.0f) * (0.13f + 3.5f * sqr(r.f())), 0, r.range(Z0 - 2.0f, Z1));
      else p = Vec3(r.range(-12.0f, 10.0f), 0, r.range(-12.0f, 11.0f));
      if (std::fabs(p.x) < 0.13f && p.z > Z0) continue;
      if (puddle(Vec2(p.x, p.z)) > 0.0f) continue;
      float size = std::min(0.14f, 0.012f * std::pow(r.range(0.01f, 1.0f), -0.5f));
      p.y = 0.22f * size;
      Mat4 xf = Mat4::trs(p, Quat::axis_angle(normalize(r.v3() - Vec3(0.5f)), r.range(0.0f, TAU)), Vec3(size, size * r.range(0.45f, 0.8f), size * r.range(0.7f, 1.0f)));
      int ob = s.add("stones", rocks[i % 6], stone_mat, xf);
      s.objects[(size_t)ob].tag = (int)(hash4(4501u, (uint32_t)i) & 0x7fffffffu);
      s.objects[(size_t)ob].guide_color = Vec3(0.36f, 0.36f, 0.34f);
    }

    // What stands around the site. Everything here is seen through haze, so shape matters and texture does not.
    Material shellm = Material::diffuse(Vec3(0.20f, 0.11f, 0.08f), 0.9f);
    shellm.shader = [](const ShadeCtx& c, Surface& sf) {
      float n = noise::fbm(Vec3(c.p.x * 0.35f, c.p.y * 0.9f, c.p.z * 0.35f), 3, 71);
      sf.base_color = sf.base_color * (1.0f + 0.35f * n) * (0.55f + 0.45f * smoothstep(0.0f, 9.0f, c.p.y));  // soot and damp low down
    };
    int shell_mat = s.add_material("shell", shellm);
    // Weathered zinc, dull: as bright metal the tubes threw the low sun back as sparks that four
    // samples a pixel never settled.
    Material galv = Material::diffuse(Vec3(0.34f, 0.35f, 0.36f), 0.85f);
    int galv_mat = s.add_material("galvanised", galv);
    Material paint = Material::diffuse(Vec3(0.42f, 0.33f, 0.07f), 0.6f);
    int crane_mat = s.add_material("crane yellow", paint);
    const Vec3 guide_far(0.55f, 0.50f, 0.62f);
    auto place = [&](const char* name, Mesh mesh, int mat, const Mat4& xf) {
      int ob = s.add(name, s.add_mesh(std::move(mesh)), mat, xf);
      s.objects[(size_t)ob].guide_color = guide_far;
      return ob;
    };
    // Along the sun: a street between two gutted mills, with the sun at the end of it. Positions
    // are given as (metres toward the sun, metres to the left of that as the first camera sees it).
    const Vec2 sun_h = normalize(Vec2(to_sun().x, to_sun().z)), left(sun_h.y, -sun_h.x);
    auto at = [&](float ahead, float aside) { Vec2 q = sun_h * ahead + left * aside; return Vec3(q.x, 0, q.y); };
    const float street = std::atan2(sun_h.x, sun_h.y);  // bearing of the street
    // Left of the street as the first camera sees it, long side along the street.
    place("mill", shell(3.2f, 9, 4, 3.8f, 5, 11), shell_mat, Mat4::translate(at(34, 9)) * Mat4::rotate_y(street - radians(90.0f)));
    place("mill", shell(3.4f, 8, 4, 4.0f, 4, 21), shell_mat, Mat4::translate(at(30, -9 - 13.6f)) * Mat4::rotate_y(street - radians(90.0f)));
    place("mill", shell(3.0f, 12, 3, 3.6f, 2, 31), shell_mat, Mat4::translate(at(118, -18)) * Mat4::rotate_y(street));  // low, across the end of the street
    place("mill", shell(3.2f, 7, 3, 3.8f, 6, 41), shell_mat, Mat4::translate(at(74, 24)) * Mat4::rotate_y(street - radians(70.0f)));
    place("scaffold", scaffold(2.4f, 9, 2.0f, 7, 1.2f), galv_mat, Mat4::translate(at(34.5f, 9 - 1.3f)) * Mat4::rotate_y(street - radians(90.0f)));
    Mesh stack = shape::cone(1.9f, 1.15f, 44.0f, 20);
    stack.transform(Mat4::translate(Vec3(0, 22.0f, 0)));
    place("chimney", stack, shell_mat, Mat4::translate(at(96, -34)));
    g_crane = place("crane", tower_crane(46, 42, 13), crane_mat, Mat4::translate(at(150, 52)) * Mat4::rotate_y(street + radians(115.0f)));
    // On the ball's side, seen through the hole from the far side: one more mill, lit.
    place("mill", shell(3.2f, 11, 4, 3.8f, 4, 51), shell_mat, Mat4::translate(Vec3(-33, 0, -50)) * Mat4::rotate_y(radians(-90.0f)));
    place("mill", shell(3.4f, 6, 3, 4.0f, 3, 61), shell_mat, Mat4::translate(Vec3(-52, 0, -8)) * Mat4::rotate_y(radians(-80.0f)));

    // Site hoarding: painted ply sheets on tube frames in concrete feet. (Weld mesh would be truer
    // to a demolition site, but its wires are a third of a pixel wide from where the cameras stand.)
    Material mesh_m = Material::diffuse(Vec3(0.20f, 0.23f, 0.21f), 0.8f);
    mesh_m.shader = [](const ShadeCtx& c, Surface& sf) {
      float n = noise::fbm(Vec3(c.p.x * 1.3f, c.p.y * 0.5f, c.p.z * 1.3f), 3, 73);
      float low = 1.0f - smoothstep(0.1f, 0.9f, c.p.y + 0.3f * n);
      sf.base_color = lerp(sf.base_color * (1.0f + 0.3f * n), Vec3(0.17f, 0.14f, 0.11f), 0.6f * low);  // splashed with mud low down
    };
    int mesh_mat = s.add_material("hoarding", mesh_m);
    Material conc = Material::diffuse(Vec3(0.33f, 0.32f, 0.30f), 0.9f);
    int conc_mat = s.add_material("concrete", conc);
    Mesh frame;
    const float pw = 3.45f, ph = 2.0f;
    frame.append(strut(Vec3(0, 0.12f, 0), Vec3(0, ph + 0.12f, 0), 0.04f));
    frame.append(strut(Vec3(pw, 0.12f, 0), Vec3(pw, ph + 0.12f, 0), 0.04f));
    frame.append(strut(Vec3(0, ph + 0.10f, 0), Vec3(pw, ph + 0.10f, 0), 0.04f));
    frame.append(strut(Vec3(0, 0.16f, 0), Vec3(pw, 0.16f, 0), 0.04f));
    frame.append(strut(Vec3(0, 1.1f, 0), Vec3(pw, 1.1f, 0), 0.025f));
    int frame_mesh = s.add_mesh(frame);
    Mesh sheet = shape::plane(pw, ph - 0.06f);
    sheet.transform(Mat4::translate(Vec3(0.5f * pw, 0.13f + 0.5f * ph, 0)) * Mat4::rotate_x(radians(90.0f)));
    int sheet_mesh = s.add_mesh(sheet);
    int foot_mesh = s.add_mesh(shape::box(Vec3(0.11f, 0.07f, 0.36f)));
    auto fence = [&](Vec3 from, Vec3 to, uint32_t seed) {
      Vec3 d = to - from;
      int n = std::max(1, (int)(length(d) / (pw + 0.08f)));
      float yaw = std::atan2(-d.z, d.x);
      for (int i = 0; i < n; ++i) {
        Vec3 p = from + d * ((float)i / (float)n);
        Mat4 xf = Mat4::translate(p) * Mat4::rotate_y(yaw + radians(5.0f * (hash01(seed, (uint32_t)i) - 0.5f))) *
                  Mat4::rotate_x(radians(i == 2 ? 9.0f : 2.0f * (hash01(seed, (uint32_t)i, 1u) - 0.5f)));
        for (int k = 0; k < 2; ++k) {
          int ob = s.add("fence", k ? sheet_mesh : frame_mesh, k ? mesh_mat : galv_mat, xf);
          s.objects[(size_t)ob].guide_color = guide_far;
        }
        int ft = s.add("fence", foot_mesh, conc_mat, xf * Mat4::translate(Vec3(0, 0.07f, 0)));
        s.objects[(size_t)ft].guide_color = guide_far;
      }
    };
    fence(at(15, 13), at(17, -15), 1);              // across the street beyond the wall
    fence(Vec3(-13, 0, -17), Vec3(-9, 0, -3), 2);    // on the ball's side, seen through the hole
  }

  // Sun, sky and the haze of the yard.
  cine::SunSkyIds ids = cine::sun_sky(s, cine::TimeOfDay::GoldenHour, SUN_EL, SUN_AZ);
  s.lights[(size_t)ids.sun].visible = true;
  s.fog.height_falloff = 0.06f;
  s.fog.anisotropy = envf("BREAK_FOGG", 0.6f);  // a tighter lobe glows more round the sun but the sky-lit part of it never settles at these sample counts

  // Dust: volumes that the frame's grid fills, or (for the cost comparison only) soft cards.
  g_first_volume = (int)s.volumes.size();
  if (dust_mode == 1) {
    Dust* dust = &F.dust;
    for (int i = 0; i < Dust::SLOTS; ++i) {
      Volume v;
      v.name = "dust";
      v.density = [dust](Vec3 p) { return dust->density(p); };
      v.emission = [dust](Vec3 p) { return g_dust_glow * dust->density(p); };
      v.albedo = DUST_ALBEDO;
      v.anisotropy = 0.1f;
      v.visible = false;
      s.volumes.push_back(v);
    }
  } else if (dust_mode == 2) {
    Material card = Material::diffuse(Vec3(0.80f, 0.71f, 0.60f), 1.0f);
    card.opacity = 0.5f;
    card.shader = [](const ShadeCtx& c, Surface& sf) {
      float q2 = sqr(2.0f * c.uv.x - 1.0f) + sqr(2.0f * c.uv.y - 1.0f);
      float k = q2 < 1 ? sqr(1.0f - q2) : 0.0f;
      sf.opacity = k * (g_scene ? 0.001f * (float)g_scene->objects[(size_t)c.object].tag : 0.5f);
    };
    int card_mat = s.add_material("dust card", card);
    Mesh quad = shape::plane(2, 2);
    quad.transform(Mat4::rotate_x(radians(90.0f)));  // facing +Z, uv across it
    int quad_mesh = s.add_mesh(quad);
    for (size_t i = 0; i < F.dust.puffs.size(); ++i) {
      int ob = s.add("dustcard", quad_mesh, card_mat, Mat4::scale(0.0f));
      s.objects[(size_t)ob].visible = false;
      s.objects[(size_t)ob].casts_shadow = true;
    }
  }
  g_info.resize(s.objects.size());
  std::printf("[scene] %d objects, %d meshes, %d moving parts\n", (int)s.objects.size(), (int)s.meshes.size(), (int)g_moving.size());
}

void animate(const FrameCtx& f, Scene& s) {
  Sim& S = sim();
  Fx& F = fx();
  const double t = f.story;
  for (const Part& p : g_moving) s.objects[(size_t)p.object].xf = S.m.motion(S.bake, p.unit, p.piece, t) * p.rest;
  Mat4 arm = arm_xf(t);
  s.objects[(size_t)g_ball].xf = arm * Mat4::translate({0, -CABLE, 0});
  s.objects[(size_t)g_rig].xf = s.objects[(size_t)g_rope].xf = arm * Mat4::translate({0, -CABLE, 0});

  for (int i = 0; i < g_chips.count; ++i) {
    Object& ob = s.objects[(size_t)(g_chips.first + i)];
    Vec3 pos, vel;
    ob.visible = F.chips.state(i, t, pos, vel);
    if (!ob.visible) continue;
    const rigid::Particles::P& p = F.chips.parts[(size_t)i];
    double flying = p.rests ? std::min(t, (double)F.chips.arcs[(size_t)(p.first + p.arcs - 1)].t) : t;
    Vec3 axis = sample_sphere(Vec2(hash01(p.seed, 1), hash01(p.seed, 2)));
    float angle = TAU * hash01(p.seed, 3) + (4.0f + 22.0f * hash01(p.seed, 4)) * (float)(flying - (double)p.t0);
    ob.xf = Mat4::trs(pos, Quat::axis_angle(axis, angle), Vec3(F.chip_size[(size_t)i]));
  }

  // The haze thickens a little once the wall has gone into the air.
  s.fog.density = envf("BREAK_FOG", 1.0f) * (0.016f + 0.012f * ease::smooth(span(t, HIT + 0.2, HIT + 2.6)));

  const int dust_mode = (int)envf("BREAK_DUST", 1);
  if (f.guide() || f.shutter_close) {
    if (f.guide()) for (size_t i = (size_t)g_first_volume; i < s.volumes.size(); ++i) s.volumes[i].visible = false;
    return;
  }
  if (dust_mode == 1) {
    // Dust throws light on ahead and also back, and the kit's volumes have one lobe. Seen with the
    // sun behind the camera the back lobe is what shows; against the light, the forward one.
    const float lobe = envf("BREAK_DUSTG", f.shot == 0 || f.shot == 3 ? 0.5f : -0.25f);
    F.dust.lay(t);
    const float thick = dust_thickness(f.shot);
    // Small: a path that scatters keeps gathering it, so thick dust ends near three times this, a pale tan in the shade.
    g_dust_glow = Vec3(0.027f, 0.0235f, 0.0205f) * (thick * envf("BREAK_GLOW", 1.0f));
    for (int i = 0; i < Dust::SLOTS; ++i) {
      Volume& v = s.volumes[(size_t)(g_first_volume + i)];
      v.visible = i < (int)F.dust.blocks.size();
      if (!v.visible) continue;
      v.bounds = F.dust.blocks[(size_t)i].box;
      v.density_max = F.dust.blocks[(size_t)i].peak;
      v.anisotropy = lobe;
      v.density_scale = thick;
    }
  } else if (dust_mode == 2) {
    int first = s.find("dustcard");
    Camera cam = camera_at_film(f.film_time);
    for (size_t i = 0; first >= 0 && i < F.dust.puffs.size(); ++i) {
      const Puff& pf = F.dust.puffs[i];
      Object& ob = s.objects[(size_t)first + i];
      float age = (float)(t - (double)pf.t0);
      ob.visible = age > 0;
      if (!ob.visible) continue;
      float r = pf.r0 + (pf.r1 - pf.r0) * (1.0f - std::exp(-age / pf.grow)) + 0.05f * age;
      Vec3 c = pf.p + pf.v * ((1.0f - std::exp(-pf.drag * age)) / pf.drag) + WIND * age + Vec3(0, pf.rise * age, 0);
      c.y = std::max(c.y, 0.35f * r);
      Onb face(normalize(cam.pos - c));
      ob.xf = Mat4::frame(face.to_world(Vec3(1, 0, 0)), face.to_world(Vec3(0, 1, 0)), face.to_world(Vec3(0, 0, 1)), c) * Mat4::scale(r);
      ob.tag = (int)(1000.0f * saturate(1.0f - std::exp(-pf.mass / (r * r) * 1.07f)));  // what the puff hides through its middle
    }
  }
}

// Sums over a square of 2r + 1 pixels, 4 channels, by running totals: the same on any number of threads.
std::vector<float> box_sums(const std::vector<float>& src, int w, int h, int r) {
  std::vector<float> tmp(src.size()), out(src.size());
  parallel_for(0, h, [&](int y, int) {
    for (int c = 0; c < 4; ++c) {
      const float* s = &src[(size_t)y * (size_t)w * 4 + (size_t)c];
      float* o = &tmp[(size_t)y * (size_t)w * 4 + (size_t)c];
      double acc = 0;
      for (int x = 0; x <= std::min(r, w - 1); ++x) acc += s[(size_t)x * 4];
      for (int x = 0; x < w; ++x) {
        o[(size_t)x * 4] = (float)acc;
        if (x + r + 1 < w) acc += s[(size_t)(x + r + 1) * 4];
        if (x - r >= 0) acc -= s[(size_t)(x - r) * 4];
      }
    }
  }, 16);
  parallel_for(0, w, [&](int x, int) {
    const size_t row = (size_t)w * 4;
    for (int c = 0; c < 4; ++c) {
      const float* s = &tmp[(size_t)x * 4 + (size_t)c];
      float* o = &out[(size_t)x * 4 + (size_t)c];
      double acc = 0;
      for (int y = 0; y <= std::min(r, h - 1); ++y) acc += s[(size_t)y * row];
      for (int y = 0; y < h; ++y) {
        o[(size_t)y * row] = (float)acc;
        if (y + r + 1 < h) acc += s[(size_t)(y + r + 1) * row];
        if (y - r >= 0) acc -= s[(size_t)(y - r) * row];
      }
    }
  }, 64);
  return out;
}

// ---------------------------------------------------------------------------------------------
// 7b. What the denoiser is told: about dust, about the crane, about the far mills.
// ---------------------------------------------------------------------------------------------
// The kit's denoiser steers by the albedo and the normal of the first thing each sample met. A
// sample that scatters in a volume reports the volume's albedo and no normal (render.h,
// trace_path), so behind dust a pixel's albedo is a chance mix of dust and brick, and its normal is
// shorter than one by the share of its samples the dust took. The filter multiplies two pixels'
// normals and raises the product to the 32nd power: with a tenth of the samples scattered that is
// 0.001. Nothing with dust in front of it was filtered at all, and the dust came out as rendered:
// salt and pepper, different in every frame.
//
// Before the filter reads them the two buffers are rewritten here to what endless samples would
// have left. How much of the light the dust takes on the way to the surface is known exactly from
// the frame's own grid (P). The share it took of this pixel's samples is read off the length of
// the normal, which gives back the surface's own albedo; the pixel then gets the mix by P. Normals
// are made whole again and turn to face the camera as the dust thickens, so thick dust counts as
// one soft surface. A pixel with no dust in front of it is not touched.
//
// What this does not get right: sunlit dust in front of a wall in shade adds light with none of the
// wall's pattern in it, and dividing by a mix of the two albedos prints the pattern onto that light,
// so such a wall comes out of the filter a little clearer than 160 samples a pixel show it. Fitting
// the dust's share of the light to the pixels round about (brightness against surface albedo, 21 x
// 21) corrected the tone and left the outlines of its own windows in the picture; it was taken out.
void dust_guides(const PostCtx& ctx, Frame& f) {
  static const bool on = envf("BREAK_GUIDES", 1) > 0 && (int)envf("BREAK_DUST", 1) == 1;
  const int w = f.color.w, h = f.color.h;
  const size_t n = (size_t)w * (size_t)h;
  if (!on || n == 0 || f.albedo.d.size() != n * 3 || f.normal.d.size() != n * 3 || f.depth.d.size() != n) return;

  // A grid of its own: the film's may already hold the dust of a neighbouring frame.
  static Dust G;
  static std::mutex guard;
  std::lock_guard<std::mutex> lock(guard);
  if (G.puffs.empty()) G.puffs = fx().dust.puffs;
  G.lay(ctx.f.story);
  if (G.blocks.empty()) return;
  Aabb all;
  for (const Dust::Block& b : G.blocks) all.grow(b.box);
  const float thick = dust_thickness(ctx.f.shot);
  const float aspect = (float)w / (float)h;
  const Camera& cam = ctx.cam;
  auto is_sky = [&](size_t i) { float d = f.depth.d[i]; return !std::isfinite(d) || d >= 1e30f; };

  // P: the chance that light from the surface is taken by dust before it reaches the lens.
  std::vector<float> P(n, 0.0f);
  std::atomic<int> some(0);
  parallel_for(0, h, [&](int y, int) {
    bool found = false;
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      Ray r = cam.ray(((float)x + 0.5f) / (float)w, ((float)y + 0.5f) / (float)h, aspect);
      float t0 = 0, t1 = is_sky(i) ? 1e30f : f.depth.d[i];
      for (int ax = 0; ax < 3 && t0 < t1; ++ax) {
        float o = r.o[ax], d = r.d[ax];
        if (std::fabs(d) < 1e-9f) { if (o < all.lo[ax] || o > all.hi[ax]) t1 = -1; continue; }
        float a = (all.lo[ax] - o) / d, b = (all.hi[ax] - o) / d;
        if (a > b) std::swap(a, b);
        t0 = std::max(t0, a); t1 = std::min(t1, b);
      }
      if (!(t0 < t1)) continue;
      const int steps = std::max(1, (int)std::ceil((t1 - t0) / 0.10f));
      const float dt = (t1 - t0) / (float)steps;
      float tau = 0;
      for (int k = 0; k < steps; ++k) tau += G.density(r.at(t0 + ((float)k + 0.5f) * dt));
      tau *= dt * thick;
      if (tau > 2e-3f) { P[i] = 1.0f - std::exp(-tau); found = true; }
    }
    if (found) some.store(1);
  }, 8);
  if (!some.load()) return;

  auto box = [&](const std::vector<float>& src, int r) { return box_sums(src, w, h, r); };

  // The surface's part of each pixel's albedo and its share of the samples; sky apart, because sky
  // has no normal to read the share from.
  std::vector<float> S(n * 4, 0.0f), K(n * 4, 0.0f);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      Vec3 A = f.albedo.rgb(x, y);
      if (!(std::isfinite(A.x) && std::isfinite(A.y) && std::isfinite(A.z))) continue;
      A = vmax(A, Vec3(0));
      if (is_sky(i)) {
        if (luminance(A) < 50.0f) { K[i * 4] = A.x; K[i * 4 + 1] = A.y; K[i * 4 + 2] = A.z; K[i * 4 + 3] = 1; }
        continue;
      }
      float share = P[i] > 0 ? std::min(1.0f, length(f.normal.rgb(x, y))) : 1.0f;
      Vec3 part = vmax(A - DUST_ALBEDO * (1.0f - share), Vec3(0));
      S[i * 4] = part.x; S[i * 4 + 1] = part.y; S[i * 4 + 2] = part.z; S[i * 4 + 3] = share;
    }
  }, 16);
  const std::vector<float> S5 = box(S, 2), S17 = box(S, 8), K7 = box(K, 3);

  // The surface's own albedo under the dust: the pixel's, where enough samples reached the surface,
  // else what the pixels round it say.
  std::vector<float> U(n * 3, 0.0f);
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      if (!(P[i] > 0) || is_sky(i)) continue;
      const float share = S[i * 4 + 3];
      const Vec3 own = Vec3(S[i * 4], S[i * 4 + 1], S[i * 4 + 2]) / std::max(share, 1e-3f);
      const float* a5 = &S5[i * 4];
      const float* a17 = &S17[i * 4];
      const Vec3 around = a5[3] > 1.0f ? Vec3(a5[0], a5[1], a5[2]) / a5[3]
                        : a17[3] > 1.0f ? Vec3(a17[0], a17[1], a17[2]) / a17[3] : DUST_ALBEDO;
      const Vec3 surface = vmin(lerp(around, own, smoothstep(0.15f, 0.5f, share)), Vec3(1.0f));
      U[i * 3] = surface.x; U[i * 3 + 1] = surface.y; U[i * 3 + 2] = surface.z;
    }
  }, 16);

  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      const float p = P[i];
      if (!(p > 0)) continue;
      const float g = smoothstep(0.004f, 0.02f, p);
      const Vec3 A = f.albedo.rgb(x, y);
      if (is_sky(i)) {
        // Sky reports its own light as albedo: the mix with the dust's is smooth, so smooth it.
        if (K[i * 4 + 3] > 0 && K7[i * 4 + 3] >= 1)
          f.albedo.set(x, y, lerp(A, Vec3(K7[i * 4], K7[i * 4 + 1], K7[i * 4 + 2]) / K7[i * 4 + 3], g));
        continue;
      }
      const Vec3 surface(U[i * 3], U[i * 3 + 1], U[i * 3 + 2]);
      f.albedo.set(x, y, lerp(A, surface * (1.0f - p) + DUST_ALBEDO * p, g));

      const Vec3 nr = f.normal.rgb(x, y);
      const float len = length(nr);
      const Vec3 view = -cam.ray(((float)x + 0.5f) / (float)w, ((float)y + 0.5f) / (float)h, aspect).d;
      Vec3 whole = (len > 0.05f ? nr / len : view) * (1.0f - p) + view * p;
      const float wl = length(whole);
      whole = wl > 1e-3f ? whole / wl : view;
      f.normal.set(x, y, lerp(nr, whole, g));
    }
  }, 16);
}

// The crane is a lattice two or three pixels wide, 160 m off in the haze. The filter lets a pixel
// borrow only from pixels of its own kind, and a strut has too few of them: the noise of the lit
// haze in front of it stayed on it as sparkle. For the filter the crane is made part of the sky
// (no depth, no normal, the albedo the sky round it reports), so that brightness alone tells its
// pixels from the sky's. The caller puts the depths back afterwards.
void crane_as_sky(Frame& f) {
  static const bool on = envf("BREAK_GUIDES", 1) > 0;
  const int w = f.color.w, h = f.color.h;
  const size_t n = (size_t)w * (size_t)h;
  if (!on || g_crane < 0 || n == 0 || f.id.d.size() != n || f.depth.d.size() != n || f.albedo.d.size() != n * 3 || f.normal.d.size() != n * 3) return;
  const float want = (float)(g_crane + 1);
  std::vector<size_t> at;
  for (size_t i = 0; i < n; ++i)
    if (f.id.d[i] == want && std::isfinite(f.depth.d[i]) && f.depth.d[i] < 1e30f) at.push_back(i);
  if (at.empty()) return;
  // Sums of the sky's albedo over 9 x 9 and 33 x 33 pixels, by summed-area table.
  std::vector<double> T((size_t)(w + 1) * (size_t)(h + 1) * 4, 0.0);
  auto tab = [&](int x, int y) { return &T[((size_t)y * (size_t)(w + 1) + (size_t)x) * 4]; };
  for (int y = 0; y < h; ++y) {
    double row[4] = {0, 0, 0, 0};
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      const float d = f.depth.d[i];
      if (!std::isfinite(d) || d >= 1e30f) {
        const Vec3 A = f.albedo.rgb(x, y);
        if (std::isfinite(A.x) && std::isfinite(A.y) && std::isfinite(A.z) && luminance(A) < 50.0f) {
          row[0] += A.x; row[1] += A.y; row[2] += A.z; row[3] += 1;
        }
      }
      const double* up = tab(x + 1, y);
      double* o = tab(x + 1, y + 1);
      for (int c = 0; c < 4; ++c) o[c] = up[c] + row[c];
    }
  }
  auto mean = [&](int x, int y, int r, Vec3& out) {
    const int x0 = std::max(0, x - r), x1 = std::min(w, x + r + 1), y0 = std::max(0, y - r), y1 = std::min(h, y + r + 1);
    const double *a = tab(x0, y0), *b = tab(x1, y0), *c = tab(x0, y1), *d = tab(x1, y1);
    const double count = d[3] - b[3] - c[3] + a[3];
    if (count < 1) return false;
    out = Vec3((float)((d[0] - b[0] - c[0] + a[0]) / count), (float)((d[1] - b[1] - c[1] + a[1]) / count), (float)((d[2] - b[2] - c[2] + a[2]) / count));
    return true;
  };
  // Read all the means first: the table was made from the frame as it came.
  std::vector<Vec3> sky(at.size());
  std::vector<char> have(at.size(), 0);
  for (size_t k = 0; k < at.size(); ++k) {
    const int x = (int)(at[k] % (size_t)w), y = (int)(at[k] / (size_t)w);
    have[k] = mean(x, y, 4, sky[k]) || mean(x, y, 16, sky[k]);
  }
  for (size_t k = 0; k < at.size(); ++k) {
    if (!have[k]) continue;   // no sky near it: it stays what it was
    const int x = (int)(at[k] % (size_t)w), y = (int)(at[k] / (size_t)w);
    f.depth.d[at[k]] = INF;
    f.normal.set(x, y, Vec3(0));
    f.albedo.set(x, y, sky[k]);
  }
}

// Beyond thirty metres everything is a mill in the haze: pierced walls seen at a slant, a wall seen
// through another wall's windows, scaffold tubes. Pixel by pixel the depth and the normal jump
// between pier and opening, the filter finds no neighbours of the same kind, and the lit haze in
// front keeps its noise there in speckled bands. Far off, depth, normal and albedo are replaced by
// their averages over 17 x 17 pixels (all the way from 32 m, not at all up to 22 m), so that what
// tells two far pixels apart is their brightness. The sky stays apart, so the skyline stays sharp.
void far_as_one(const PostCtx& ctx, Frame& f) {
  static const bool on = envf("BREAK_GUIDES", 1) > 0 && envf("BREAK_FAR", 1) > 0;
  const int w = f.color.w, h = f.color.h;
  const size_t n = (size_t)w * (size_t)h;
  if (!on || n == 0 || f.depth.d.size() != n || f.albedo.d.size() != n * 3 || f.normal.d.size() != n * 3) return;
  const float NEAR = 22.0f, FAR = 32.0f;
  std::vector<float> A(n * 4, 0.0f), Z(n * 4, 0.0f);
  std::atomic<int> some(0);
  parallel_for(0, h, [&](int y, int) {
    bool found = false;
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      const float d = f.depth.d[i];
      if (!std::isfinite(d) || d >= 1e30f || d <= NEAR) continue;
      const Vec3 a = f.albedo.rgb(x, y);
      if (!(std::isfinite(a.x) && std::isfinite(a.y) && std::isfinite(a.z))) continue;
      A[i * 4] = a.x; A[i * 4 + 1] = a.y; A[i * 4 + 2] = a.z; A[i * 4 + 3] = 1;
      Z[i * 4] = 1.0f / d;
      found = true;
    }
    if (found) some.store(1);
  }, 16);
  if (!some.load()) return;
  const std::vector<float> As = box_sums(A, w, h, 8), Zs = box_sums(Z, w, h, 8);
  const float aspect = (float)w / (float)h;
  const Camera& cam = ctx.cam;
  parallel_for(0, h, [&](int y, int) {
    for (int x = 0; x < w; ++x) {
      const size_t i = (size_t)y * (size_t)w + (size_t)x;
      if (!(A[i * 4 + 3] > 0)) continue;
      const float d = f.depth.d[i], count = As[i * 4 + 3];
      const float k = smoothstep(NEAR, FAR, d);
      f.albedo.set(x, y, lerp(f.albedo.rgb(x, y), Vec3(As[i * 4], As[i * 4 + 1], As[i * 4 + 2]) / count, k));
      f.depth.d[i] = 1.0f / lerp(1.0f / d, Zs[i * 4] / count, k);
      const Vec3 view = -cam.ray(((float)x + 0.5f) / (float)w, ((float)y + 0.5f) / (float)h, aspect).d;
      Vec3 nr = lerp(f.normal.rgb(x, y), view, k);
      const float len = length(nr);
      f.normal.set(x, y, len > 1e-3f ? nr / len : view);
    }
  }, 16);
}

// ---------------------------------------------------------------------------------------------
// 8. Sound, from the same story times and the simulation's own impacts.
// ---------------------------------------------------------------------------------------------
bool score(const std::string& wav) {
  Sim& S = sim();
  au::Mixer mix(FILM);
  // The film stores its sound as AAC, and the encoder adds a fraction of a decibel to the peaks:
  // mastered to the kit's -1 dBTP, the finished file read -0.9. Half a decibel of room.
  mix.master.ceiling_db = -1.5f;

  // The bed: wind over the yard and a low tone that the hit takes away.
  mix.add("air", au::wind(FILM, 280, 0.30f, 1), 0, -17);
  mix.add("air", au::drone(FILM, 41, 0.22f, 2), 0, -15);

  // Shot 1: the rope takes the load at the top of the swing, then the air the ball pushes aside.
  mix.add("fx", au::impact(1.2, 170, 0.35f, 3, au::Solid::Metal), apex_time(), -15, -0.5f);
  mix.add("fx", au::tick(0.12, 1700, 0.5f, 4), apex_time() + 0.07, -20, -0.45f);
  const double rise = 1.75;
  mix.add("fx", au::riser(rise, 70, 0.45f, 5), HIT - rise, -9);       // stops dead on the hit
  mix.add("fx", au::whoosh(1.5, 320, 0.35f, 6), HIT - 0.6 * 1.5, -10);  // peaks on the hit

  // The hit, first on the last frame of shot 1 and then again in slow motion: low, long, and the
  // tone drops out from under it.
  mix.add("hit", au::impact(0.5, 230, 0.8f, 18, au::Solid::Stone), HIT, -3, 0.1f);
  mix.add("hit", au::boom(3.6, 38, 0.55f, 7), HIT_FILM, -1);
  mix.add("hit", au::sub_drop(2.8, 84, 0.35f, 8), HIT_FILM, -5);
  mix.add("hit", au::impact(0.6, 210, 0.8f, 9, au::Solid::Stone), HIT_FILM, -2, 0.1f);
  mix.add("hit", au::impact(2.6, 96, 0.55f, 10, au::Solid::Metal), HIT_FILM + 0.02, -9, 0.15f);
  mix.add("hit", au::rumble(F3 - HIT_FILM, 44, 0.45f, 11), HIT_FILM - 0.05, -10);
  mix.add("hit", au::rumble(T3 + 0.4, 50, 0.35f, 12), F3 - 0.2, -14);

  // Every recorded impact, placed in each shot that shows it. A slowed shot plays it lower and longer.
  for (int k = 0; k < 4; ++k) {
    const Seg& sg = SEGS[k];
    std::vector<au::Event> stone, steel;
    for (const rigid::ContactEvent& e : S.bake.events) {
      double ts = (double)e.time;
      if (ts < sg.story0 || ts >= sg.story0 + sg.len * sg.rate || e.impulse < 1.2f) continue;
      double ft = sg.film0 + (ts - sg.story0) / sg.rate;
      bool ball = e.a == S.ball || e.b == S.ball;
      float pitch = (float)std::pow(sg.rate, 0.6) * (ball ? 0.8f : 1.0f);
      (ball ? steel : stone).push_back(au::Event(ft, std::min(e.impulse, 60.0f), e.point, pitch));
    }
    au::EventParams ep;
    ep.voice = au::impact_of(au::Solid::Stone);
    ep.hz = 520;
    ep.dur = 0.35 / std::sqrt(sg.rate);
    ep.bright = 0.6f;
    ep.ref_strength = 12.0f;
    ep.ref_distance = 6.0f;
    ep.rolloff = 0.6f;
    ep.max_gain_db = 6;
    ep.delay = false;  // cut to the picture, not to the speed of sound
    auto listener = [](double ft) { return au::Listener(camera_at_film(ft)); };
    if (!stone.empty()) mix.add("bricks", au::place_events(stone, listener, ep, FILM), 0, k == 3 ? -9.0f : -11.0f);
    ep.hz = 150;
    ep.ref_strength = 40.0f;
    ep.dur = 0.8 / std::sqrt(sg.rate);
    if (!steel.empty()) mix.add("bricks", au::place_events(steel, listener, ep, FILM), 0, -14);
  }

  // Shot 4: the ball comes back through its own hole. Find the moment from the swing itself.
  double back = HIT + 0.5;
  while (back < STORY_END && !(theta(back) > 0 && theta(back + 0.01) <= 0)) back += 0.01;
  const double back_film = F4 + (back - S4);
  if (back < STORY_END) {
    mix.add("fx", au::whoosh(1.6, 260, 0.3f, 13), back_film - 0.6 * 1.6, -8);
    mix.add("hit", au::boom(2.0, 46, 0.35f, 14), back_film, -11);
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
  std::printf("[score] hit at %.3f s and again at %.3f s (frame %.0f), ball back at %.3f s; %s\n", HIT, HIT_FILM,
              HIT_FILM * 24.0, back_film, mix.summary().c_str());
  return ok;
}

}  // namespace

int main(int argc, char** argv) {
  Film film("break", 1920, 804, 24);
  // What a saved frame of this film is. Raise the number with any change to this file that can
  // alter a rendered frame: frames saved before are then rendered again and never taken for
  // current. Every BREAK_ variable alters the picture too, so each one that is set becomes part of
  // the identity; the three that are read by the grade alone leave the saved passes usable.
  film.scene_revision = "3";
  film.grade_revision = "1";
  film.revise_from_env("BREAK_", {"BREAK_TEMP", "BREAK_SAT", "BREAK_EV"});
  film.build = build;
  film.animate = animate;

  film.shot("01-swing", T1, [](const FrameCtx& f, Scene&, Camera& cam) { cam = crop_dev(cam_swing(f.u, f.story)); })
      .lens(32)
      .story(S1)
      .describe("Wide, low, into the light, from the wall's shadow. The camera finds the ball at the top of its back swing and follows it down onto the wall. Cut on the touch.");
  film.shot("02-hit", T2, [](const FrameCtx& f, Scene&, Camera& cam) { cam = crop_dev(cam_hit(f.u, f.story)); })
      .lens(50)
      .story(S2)
      .rate(RATE2)
      .describe("One eighth speed, close and square to the sunlit face: ten frames of standing brickwork, then the joints open, it bursts and the ball comes through. Focus comes forward with the debris.");
  film.shot("03-fall", T3, [](const FrameCtx& f, Scene&, Camera& cam) { cam = crop_dev(cam_fall(f.u, f.story)); })
      .lens(40)
      .story(S3)
      .rate(RATE3)
      .describe("Half speed, medium, from the ground on the rubble side with the sun behind us. The ball swings out overhead; what stood over the hole lets go and the camera tilts down with it into its own dust.");
  film.shot("04-breach", T4, [](const FrameCtx& f, Scene&, Camera& cam) { cam = crop_dev(cam_breach(f.u, f.story)); })
      .lens(40)
      .story(S4)
      .describe("Real time, wide, the first axis again. The sun stands in the breach and its light comes through the dust; the ball swings back through its own hole and across the sun.");

  // What must be true of the picture, written down before rendering.
  auto& ex = check::expect();
  ex.film().shots(4).duration(FILM);
  ex.all().exposure().no_black_frames().no_clipping(0.03).no_flicker(0.03);
  ex.all().camera().above_ground(0, 0.2).speed_max(3);
  // 1: the ball starts on the left and ends at the wall. (That nothing in the wall moves before it
  // is touched is checked in the simulation itself, in world space: this camera pans.)
  ex.shot(1).object("ball").mostly(0.9).visible().at_start().x(0.0, 0.45).at_end().x(0.45, 0.8);
  ex.shot(1).object("ball").moves_right(0.15);
  ex.shot(1).object("chips").absent();
  // 2: standing brickwork for the first ten frames, then the ball comes through and fills a third of the height.
  ex.shot(2).object("loose").during_frames(0, 10).still(0.004);
  ex.shot(2).object("chips").during_frames(0, 10).absent();
  ex.shot(2).object("ball").during_frames(0, 10).absent();
  ex.shot(2).object("ball").during(0.4, 1.0).sometime().height(0.33, 1.0);
  ex.shot(2).camera().clear_of(0.25);
  // 3: the camera is clear of the debris and keeps the wall in frame.
  ex.shot(3).camera().clear_of(0.25);
  ex.shot(3).object("wall").mostly(0.9).visible(0.1);
  // 4: the ball comes back into frame, and the picture does not burn out around the sun.
  ex.shot(4).object("ball").sometime().visible(0.005);
  ex.shot(4).exposure().clip_high_max(0.02);

  // Quality per mode.
  film.preview_q.spp = 8;
  film.final_q.scale = 1.0f;   // every pixel rendered: at two thirds the enlargement softened every arris
  film.final_q.spp = 4;        // and the six neighbours in time bring a still surface to 28
  film.final_q.max_depth = 4;
  film.final_q.clamp_indirect = 6;
  film.temporal.radius = 3;
  film.temporal.tolerance = envf("BREAK_TTOL", film.temporal.tolerance);
  film.temporal.floor = envf("BREAK_TFLOOR", film.temporal.floor);
  // What blur mixes is drawn four times over, not the seven the neighbours would have lent: on a
  // crop of the bricks in flight nothing told the two apart, and seven costs half as much again.
  film.temporal.streak = envf("BREAK_STREAK", 4.0f);
  film.temporal.smooth = envf("BREAK_SMOOTH", film.temporal.smooth);
  post::DenoiseParams dn;
  // The first camera pans seven pixels a frame: at 3 nothing behind the ball was filtered at all.
  // At 10 the ball coming back through the breach (fifty pixels a frame) and every brick in the air
  // kept the grain of four samples, and at 40 the faster bricks still wore a fringe of it. At 100
  // only the ball in the last frames before the hit is left as rendered.
  dn.keep_motion = envf("BREAK_KEEP", 100.0f);
  dn.defocus = 0.5f;
  // The normal the filter steers by is the shading normal, sandy relief included. On a brick face
  // two neighbouring pixels then rarely count as the same surface, and almost nothing is averaged:
  // the filter took the noise of one four-sample frame of the dark wall in shot 1 down by half
  // where it should take nearly all of it. That face has only bounced light, the samples of seven
  // frames do not settle it, and it came out covered in bright specks (4.5% of its pixels more than
  // 10 steps above their surroundings on frame 41). With `flat_normal` the kit steers each pixel of
  // a flat face by the mean normal of its neighbourhood, and the count is 0. Texture is not
  // touched: it is in the albedo, which the filter divides out. Used in the two shots that look
  // into the light, 1 and 4. Shots 2 and 3 look at sunlit brick, where a trial frame showed next
  // to no difference, and were not rendered again; BREAK_FLATN_ALL=1 applies it everywhere,
  // BREAK_FLATN=0 nowhere.
  const float flat_agree = envf("BREAK_FLATN", 0.85f);
  const bool flat_everywhere = envf("BREAK_FLATN_ALL", 0) > 0;
  film.denoise = [dn, flat_agree, flat_everywhere](const PostCtx& c, Frame& f) {
    if (c.mode == Mode::Guide || !c.q.denoise || envf("BREAK_DN", 1) <= 0) return;
    const std::vector<float> depth = f.depth.d;   // two of the repairs change it; the true one goes back afterwards
    dust_guides(c, f);
    crane_as_sky(f);
    far_as_one(c, f);
    post::DenoiseParams p = dn;
    if (flat_everywhere || c.f.shot == 0 || c.f.shot == 3) p.flat_normal = flat_agree;
    post::denoise(c, f, p);
    f.depth.d = depth;
  };

  // One look; only exposure and the two end fades change from shot to shot.
  Look look;
  look.tone = post::Tone::AgX;
  look.temperature = envf("BREAK_TEMP", 6700);   // the sun is 3500 K: the stock is balanced part of the way to it
  look.contrast = 1.10f;
  look.saturation = envf("BREAK_SAT", 0.92f);
  look.bloom = 0.07f;
  look.halation = 0.25f;
  look.streaks = 0.06f;
  look.streak_threshold = 3.0f;
  look.vignette = 0.26f;
  look.grain = 0.008f;
  static const float STOPS[4] = {1.2f, 1.9f, 1.8f, 1.5f};
  film.grade = [look](const PostCtx& c, const Frame& f, Image& out) {
    Look l = look;
    l.exposure = STOPS[std::min(c.f.shot, 3)] + envf("BREAK_EV", 0.0f);
    // Up from a dim picture and down to one, never black: this is one section of a reel.
    if (c.f.shot == 0) l.fade = 0.55f * (1.0f - ease::smooth(span(c.f.film_time, 0.0, 0.5)));
    if (c.f.shot == 3) l.fade = 0.60f * ease::smooth(span(c.f.film_time, FILM - 0.6, FILM));
    grade_frame(l, c, f, out);
  };

  film.score = score;
  return lk::run(film, look, argc, argv);
}
