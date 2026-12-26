// Tests for kit/rigid.h. One line per check, starting "ok" or "FAIL"; exits non-zero if any fails.
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -I films films/kit/tests/rigid_test.cpp -o films/build/tests/rigid_test
#include "kit/rigid.h"

#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <stdexcept>
#include <unistd.h>

using namespace lk;
namespace fs = std::filesystem;

static int failures = 0;

static void check(bool pass, const char* what, const std::string& detail) {
  std::printf("%s %s (%s)\n", pass ? "ok  " : "FAIL", what, detail.c_str());
  if (!pass) ++failures;
}

// A folder for this run alone, in the temporary folder the caller chose ($TMPDIR). Removed at the end.
struct Scratch {
  std::string path = (fs::temp_directory_path() / "lk_rigid_test_XXXXXX").string();
  Scratch() {
    if (!mkdtemp(path.data())) throw std::runtime_error("cannot make a scratch folder like " + path);
  }
  ~Scratch() {
    std::error_code ignored;
    fs::remove_all(path, ignored);
  }
  Scratch(const Scratch&) = delete;
  Scratch& operator=(const Scratch&) = delete;
};

static std::vector<uint8_t> file_bytes(const std::string& path) {
  std::vector<uint8_t> out;
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return out;
  uint8_t buf[65536];
  size_t n;
  while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) out.insert(out.end(), buf, buf + n);
  std::fclose(f);
  return out;
}

// The shot the pictures in the reference page show: a wall of bricks and a heavy ball thrown at it.
static rigid::Group build_wall_shot(rigid::World& w, int bricks, int rows, int* ball_out) {
  w.add_ground(0);
  rigid::WallSpec spec;
  spec.bricks = bricks; spec.rows = rows; spec.brick = Vec3(0.3f, 0.15f, 0.15f);
  rigid::Group g = rigid::wall(w, spec);
  int ball = w.add_sphere(0.45f, Vec3(0.4f, 1.3f, -7.0f), 3000);
  w[ball].vel = Vec3(0, 2.2f, 14.0f);
  w[ball].friction = 0.4f;
  if (ball_out) *ball_out = ball;
  return g;
}

static int run(const std::string& scratch) {
  // 1. A tumbling box in free flight keeps its angular momentum and its energy.
  {
    rigid::World w;
    int b = w.add_box(Vec3(0.3f, 0.2f, 0.1f), Vec3(0, 0, 0), Quat::axis_angle(Vec3(1, 2, 3), 0.7f));
    w[b].vel = Vec3(1, 4, 0.5f);
    w[b].ang = Vec3(3, 5, 2);
    w.step();  // fills in the mass
    Vec3 L0 = rigid::angular_momentum(w[b]);
    float m = w[b].mass, g = 9.81f;
    float E0 = rigid::kinetic_energy(w[b]) + m * g * w[b].pos.y;
    float worstL = 0, worstE = 0;
    for (int i = 0; i < 720; ++i) {
      w.step();
      worstL = std::max(worstL, length(rigid::angular_momentum(w[b]) - L0) / length(L0));
      worstE = std::max(worstE, std::fabs(rigid::kinetic_energy(w[b]) + m * g * w[b].pos.y - E0) / E0);
    }
    check(worstL < 1e-3f, "free flight keeps angular momentum", strf("worst relative error %.2e over 3 s", worstL));
    check(worstE < 2e-3f, "free flight keeps energy", strf("worst relative error %.2e over 3 s", worstE));
    // The centre follows the parabola exactly.
    float t = (float)w.time, y = 4 * t - 0.5f * g * t * t;
    check(std::fabs(w[b].pos.y - y) < 2e-3f, "free flight follows the parabola", strf("y %.4f, formula %.4f", w[b].pos.y, y));
  }

  // 2. A box at rest on the ground does not drift.
  {
    rigid::World w;
    w.add_ground(0);
    int b = w.add_box(Vec3(0.2f, 0.1f, 0.3f), Vec3(1, 0.1f, 2), Quat::axis_angle(Vec3(0, 1, 0), 0.4f));
    Vec3 p0 = w[b].pos;
    w.cfg.sleeping = false;
    float worst = 0;
    for (int i = 0; i < 1200; ++i) { w.step(); worst = std::max(worst, length(w[b].pos - p0)); }
    check(worst < 1e-3f, "box at rest does not drift", strf("%.4f mm in 5 s, awake throughout", worst * 1000));
  }

  // 3. A stack of ten boxes stays standing for ten seconds.
  {
    rigid::World w;
    w.add_ground(0);
    int top = 0;
    for (int i = 0; i < 10; ++i) top = w.add_box(Vec3(0.25f), Vec3(0, 0.25f + 0.5f * i, 0));
    Vec3 p0 = w[top].pos;
    w.cfg.sleeping = false;
    float worst = 0;
    for (int i = 0; i < 2400; ++i) { w.step(); worst = std::max(worst, length(w[top].pos - p0)); }
    check(worst < 0.01f, "stack of 10 stands for 10 s", strf("top moved at most %.3f mm, awake throughout", worst * 1000));
  }

  // 4. A dropped sphere rebounds to restitution squared times its drop height.
  {
    rigid::World w;
    int ground = w.add_ground(0);
    const float r = 0.1f, H = 2.0f, e = 0.7f;
    int s = w.add_sphere(r, Vec3(0, r + H, 0));
    w[s].restitution = e; w[ground].restitution = e;
    float apex = 0;
    bool bounced = false;
    for (int i = 0; i < 480; ++i) {
      w.step();
      if (w[s].vel.y > 0) bounced = true;
      if (bounced && w[s].vel.y > 0) apex = std::max(apex, w[s].pos.y - r);
      if (bounced && w[s].vel.y < 0) break;
    }
    float want = e * e * H;
    check(std::fabs(apex - want) < 0.02f * want, "sphere rebounds to e^2 h", strf("apex %.4f m, e^2 h = %.4f m", apex, want));
    bool event_ok = !w.events.empty() && std::fabs(w.events[0].time - std::sqrt(2 * H / 9.81f)) < 0.01f &&
                    std::fabs(w.events[0].speed - std::sqrt(2 * 9.81f * H)) < 0.05f;
    check(event_ok, "impact is recorded as an event",
          w.events.empty() ? std::string("no event") : strf("t %.3f s, speed %.2f m/s, impulse %.2f Ns", w.events[0].time, w.events[0].speed, w.events[0].impulse));
  }

  // 5. A box on a slope slides only when the slope is steeper than the friction angle.
  {
    const float mu = 0.5f;  // friction angle 26.57 degrees
    float moved[2] = {0, 0}, want_slide = 0;
    for (int k = 0; k < 2; ++k) {
      float th = radians(k == 0 ? 24.0f : 30.0f);
      rigid::World w;
      Quat rot = Quat::axis_angle(Vec3(0, 0, 1), th);
      Vec3 n = rotate(rot, Vec3(0, 1, 0)), along = rotate(rot, Vec3(1, 0, 0));
      int slope = w.add_static_box(Vec3(6, 0.25f, 2), Vec3(0, 0, 0), rot);
      int b = w.add_box(Vec3(0.2f, 0.1f, 0.2f), n * 0.35f + along * 4.0f, rot);
      w[slope].friction = mu; w[b].friction = mu;
      w.cfg.sleeping = false;
      Vec3 p0 = w[b].pos;
      for (int i = 0; i < 480; ++i) w.step();
      moved[k] = length(w[b].pos - p0);
      if (k == 1) want_slide = 0.5f * 9.81f * (std::sin(th) - mu * std::cos(th)) * 4.0f;
    }
    check(moved[0] < 0.002f, "box holds on a 24 degree slope (friction angle 26.6)", strf("moved %.3f mm in 2 s", moved[0] * 1000));
    check(std::fabs(moved[1] - want_slide) < 0.05f * want_slide, "box slides on a 30 degree slope at the right rate",
          strf("slid %.3f m in 2 s, formula %.3f m", moved[1], want_slide));
  }

  // 6. Two runs give identical bytes; a bake survives the round trip through a file.
  {
    std::vector<uint8_t> bytes[2];
    rigid::Bake first;
    for (int k = 0; k < 2; ++k) {
      rigid::World w;
      build_wall_shot(w, 8, 6, nullptr);
      w.explode(0.9, Vec3(0, 0.2f, 0.5f), 2.0f, 5.0f);
      rigid::Bake b = w.simulate(1.5);
      std::string path = scratch + (k == 0 ? "/a.bake" : "/b.bake");
      b.save(path);
      bytes[k] = file_bytes(path);
      if (k == 0) first = b;
    }
    check(!bytes[0].empty() && bytes[0] == bytes[1], "two runs give identical bytes", strf("%zu bytes each", bytes[0].size()));
    rigid::Bake back;
    bool loaded = back.load(scratch + "/a.bake");
    bool same = loaded && back.bodies() == first.bodies() && back.steps == first.steps && back.events.size() == first.events.size() &&
                back.fingerprint == first.fingerprint;
    for (int i = 0; same && i < first.bodies(); ++i)
      for (double t : {0.0, 0.31, 0.777, 1.2, 1.5}) same = same && back.pose(i, t) == first.pose(i, t);
    check(same, "bake saves and loads", strf("%d bodies, %d steps, %zu events", back.bodies(), back.steps, back.events.size()));
    // Looking a time up between two steps gives the point between their two poses.
    int ball = first.bodies() - 1;
    Vec3 a = first.at_step(ball, 100).p, b = first.at_step(ball, 101).p, mid = first.position(ball, 100.5 * first.dt);
    check(length(mid - (a + b) * 0.5f) < 1e-5f && length(b - a) > 1e-3f, "pose is interpolated between steps",
          strf("ball moves %.1f mm in the step, midpoint error %.1e m", length(b - a) * 1000, length(mid - (a + b) * 0.5f)));
    // Between two steps every body moves along the straight line between its two poses, at an even
    // rate, and its rotation stays a rotation.
    float worst_line = 0, worst_rot = 0;
    for (int i = 1; i < first.bodies(); ++i)
      for (int s = 230; s < 330; s += 7) {
        Vec3 p0 = first.at_step(i, s).p, p1 = first.at_step(i, s + 1).p;
        for (float f : {0.25f, 0.5f, 0.75f}) {
          double t = ((double)s + (double)f) * (double)first.dt;
          worst_line = std::max(worst_line, length(first.position(i, t) - lerp(p0, p1, f)));
          Mat4 m = first.pose(i, t);
          Vec3 cx(m.m[0][0], m.m[1][0], m.m[2][0]), cy(m.m[0][1], m.m[1][1], m.m[2][1]), cz(m.m[0][2], m.m[1][2], m.m[2][2]);
          worst_rot = std::max(worst_rot, std::fabs(dot(cross(cx, cy), cz) - 1.0f) + std::fabs(dot(cx, cy)) + std::fabs(length(cx) - 1.0f));
        }
      }
    check(worst_line < 2e-5f && worst_rot < 1e-4f, "poses between steps lie on the line and stay rotations",
          strf("off the line by %.1e m, off a rotation by %.1e, during the blast", worst_line, worst_rot));
    // The impacts are in time order, each with a positive finite impulse, a speed above the floor, and two bodies.
    bool events_ok = !first.events.empty();
    float strongest = 0;
    for (size_t e = 0; e < first.events.size(); ++e) {
      const rigid::ContactEvent& ev = first.events[e];
      events_ok = events_ok && ev.impulse > 0 && std::isfinite(ev.impulse) && ev.speed >= 0.3f && is_finite(ev.point) && ev.a >= 0 &&
                  ev.b > ev.a && ev.b < first.bodies() && std::fabs(length(ev.normal) - 1.0f) < 1e-3f && ev.time >= 0 && ev.time <= 1.5f + 1e-3f &&
                  (e == 0 || ev.time >= first.events[e - 1].time);
      strongest = std::max(strongest, ev.impulse);
    }
    // The ball weighs 1,145 kg and flies at 14.2 m/s: no single impact can pass on more than that.
    check(events_ok && strongest < 1145.0f * 14.2f, "contact events are ordered and sensible",
          strf("%zu events, strongest %.0f Ns, ball momentum %.0f Ns", first.events.size(), strongest, 1145.0f * 14.2f));
    rigid::World w2;
    build_wall_shot(w2, 8, 6, nullptr);
    uint64_t f1 = w2.fingerprint(1.5);
    w2[3].friction = 0.71f;
    check(f1 != w2.fingerprint(1.5), "fingerprint changes when the world changes", strf("%016llx", (unsigned long long)f1));
  }

  // 7. A kinematic pusher shoves a box along the ground, and an explosion throws boxes outward.
  {
    rigid::World w;
    w.add_ground(0);
    int box = w.add_box(Vec3(0.2f), Vec3(1.0f, 0.2f, 0));
    w.add_kinematic_box(Vec3(0.1f, 0.3f, 0.5f), [](double t) { rigid::Pose p; p.p = Vec3((float)t, 0.3f, 0); return p; });
    for (int i = 0; i < 480; ++i) w.step();
    // After 2 s the pusher's front face is at x = 2.1, so the box centre must be at 2.3 or beyond.
    check(w[box].pos.x > 2.29f && w[box].pos.x < 2.6f && std::fabs(w[box].pos.y - 0.2f) < 0.005f, "kinematic pusher moves a box",
          strf("box at x %.3f, y %.3f", w[box].pos.x, w[box].pos.y));
    rigid::World x;
    x.add_ground(0);
    int left = x.add_box(Vec3(0.1f), Vec3(-0.6f, 0.1f, 0)), right = x.add_box(Vec3(0.1f), Vec3(0.6f, 0.1f, 0));
    x.explode(0.25, Vec3(0, 0, 0), 2.0f, 6.0f);
    for (int i = 0; i < 59; ++i) x.step();
    bool still = length(x[left].vel) < 1e-3f;
    for (int i = 0; i < 10; ++i) x.step();
    check(still && x[left].vel.x < -1 && x[right].vel.x > 1 && x[left].vel.y > 0, "explosion throws bodies outward at its time",
          strf("left vx %.2f, right vx %.2f, vy %.2f", x[left].vel.x, x[right].vel.x, x[left].vel.y));
  }

  // 8. Particles: the formula for any time agrees with stepping, and nothing goes through the ground.
  {
    rigid::Particles ps;
    ps.drag = 0.8f;
    rigid::EmitStyle st;
    st.speed_min = 2; st.speed_max = 5; st.life_min = 3; st.life_max = 4;
    rigid::emit_burst(ps, 0.5, Vec3(0, 1, 0), Vec3(0, 1, 0), 200, st, 7);
    // Before the first bounce the flight is one arc: compare with small explicit steps.
    Vec3 p, v;
    ps.state(0, 0.5, p, v);
    double dt = 1e-4;
    for (int i = 0; i < 3000; ++i) { v += (ps.gravity - v * ps.drag) * (float)dt; p += v * (float)dt; }
    Vec3 pf, vf;
    ps.state(0, 0.8, pf, vf);
    check(length(pf - p) < 2e-3f && length(vf - v) < 5e-3f, "particle formula matches stepping", strf("position differs by %.2e m after 0.3 s", length(pf - p)));
    float lowest = INF;
    int alive = 0;
    for (double t = 0; t < 5; t += 0.01)
      for (int i = 0; i < ps.size(); ++i)
        if (ps.state(i, t, p, v)) { lowest = std::min(lowest, p.y - 0.5f * ps.parts[(size_t)i].size); ++alive; }
    check(lowest > -1e-4f && alive > 0, "particles stay above the ground", strf("lowest underside %.2e m over 5 s", lowest));
    Vec3 q0, q1, vv;
    ps.state(17, 2.345, q0, vv);
    for (double t = 4.9; t > 0; t -= 0.37) ps.state(17, t, q1, vv);  // asking for other times first changes nothing
    ps.state(17, 2.345, q1, vv);
    Mesh m = rigid::particles_mesh(ps, 1.0);
    check(q0 == q1 && m.tris() == 200 * 12 && ps.alive(3, 1.0) && !ps.alive(3, 0.4), "particles can be asked for any time",
          strf("%d triangles at t = 1", m.tris()));
    // Dust from recorded impacts.
    rigid::World w;
    int g = w.add_ground(0);
    (void)g;
    int b = w.add_box(Vec3(0.1f), Vec3(0, 1.0f, 0));
    (void)b;
    rigid::Bake bake = w.simulate(1.0);
    rigid::Particles dust;
    rigid::emit_from_events(dust, bake.events, 10.0f, 40, st, 3);
    check(!bake.events.empty() && dust.size() > 0 && std::fabs(dust.parts[0].t0 - bake.events[0].time) < 1e-6f, "impacts emit particles",
          strf("%zu events, %d particles", bake.events.size(), dust.size()));
  }

  // 9. Scene glue: one object per body, moved by time.
  {
    rigid::World w;
    int ball = 0;
    rigid::Group wall = build_wall_shot(w, 6, 4, &ball);
    rigid::Bake bake = w.simulate(1.0);
    Scene scene;
    rigid::Dress bricks;
    bricks.prefix = "brick";
    bricks.guide_colors = {Vec3(0.8f, 0.3f, 0.2f)};
    rigid::add_objects(scene, bake, wall, bricks);
    rigid::Dress iron;
    iron.prefix = "ball";
    rigid::Group one; one.first = ball; one.count = 1;
    rigid::add_objects(scene, bake, one, iron);
    rigid::apply(scene, bake, 0.75);
    bool ok = (int)scene.objects.size() == wall.count + 1 && scene.find("brick.0005") >= 0 && scene.find("ball.0000") >= 0 &&
              scene.meshes.size() == 3 && scene["ball.0000"].xf == bake.pose(ball, 0.75) && scene["brick.0005"].guide_color == Vec3(0.8f, 0.3f, 0.2f);
    check(ok, "scene glue names and moves one object per body", strf("%zu objects, %zu meshes", scene.objects.size(), scene.meshes.size()));
  }

  // 10. A wall of 1,012 bricks (40 wide, 25 rows, half bricks at the ends) struck by a heavy ball: 5 s of simulation in under 20 s of computing.
  {
    rigid::World w;
    int ball = 0;
    rigid::Group wall = build_wall_shot(w, 40, 25, &ball);
    // Before the ball arrives nothing may move by itself.
    // The time counted is the processor time this thread used: the machine is shared, and the clock
    // on the wall has shown anything from 7 to 18 s for the same work.
    Timer timer;
    std::clock_t cpu0 = std::clock();
    float worst_before = 0;
    std::vector<Vec3> start;
    for (int i = wall.first; i < wall.end(); ++i) start.push_back(w[i].pos);
    // Energy can only be lost. The ball's own (per kilogram, leaving out its spin) and everything's
    // together are watched; a solver that makes momentum out of nothing shows up here at once.
    auto ball_energy = [&]() { return 0.5f * length2(w[ball].vel) + 9.81f * w[ball].pos.y; };
    auto total_energy = [&]() {
      double e = 0;
      for (int i = 0; i < w.size(); ++i)
        if (w[i].motion == rigid::Motion::Dynamic) e += (double)rigid::kinetic_energy(w[i]) + (double)w[i].mass * 9.81 * (double)w[i].pos.y;
      return e;
    };
    float ball_e0 = ball_energy(), ball_gain = 0;
    double e0 = 0, total_gain = 0;
    for (int s = 0; s < 96; ++s) {  // 0.4 s; the ball reaches the wall at about 0.47 s
      w.step();
      if (s == 0) e0 = total_energy();  // the first step fills in the masses
    }
    for (int i = wall.first; i < wall.end(); ++i) worst_before = std::max(worst_before, length(w[i].pos - start[(size_t)(i - wall.first)]));
    for (int s = 96; s < 1200; ++s) {
      w.step();
      ball_gain = std::max(ball_gain, ball_energy() / ball_e0 - 1.0f);
      if (s % 8 == 0) total_gain = std::max(total_gain, total_energy() / e0 - 1.0);
    }
    double seconds = (double)(std::clock() - cpu0) / CLOCKS_PER_SEC, by_the_clock = timer.seconds();
    int displaced = 0, sunk = 0, flying = 0;
    for (int i = wall.first; i < wall.end(); ++i) {
      const rigid::Body& b = w[i];
      if (length(b.pos - start[(size_t)(i - wall.first)]) > 0.05f) ++displaced;
      if (b.pos.y < 0.07f) ++sunk;       // the thinnest half size is 0.075 m, so lower means in the ground
      if (b.pos.y > 6 || !is_finite(b.pos)) ++flying;
    }
    check(wall.count == 1012 && worst_before < 0.001f, "1,012-brick wall stands still until struck",
          strf("largest movement in the first 0.4 s: %.3f mm", worst_before * 1000));
    check(displaced > 30 && sunk == 0 && flying == 0, "the ball breaks the wall and nothing sinks or flies off",
          strf("%d bricks displaced, %d in the ground, %d far away, ball at z %.1f", displaced, sunk, flying, w[ball].pos.z));
    check(seconds < 20.0, "1,012 bricks, 5 s simulated in under 20 s", strf("%.2f s of computing on one thread, %.2f s by the clock", seconds, by_the_clock));
    check(ball_gain < 1e-3f && total_gain < 1e-3, "the strike adds no energy",
          strf("largest rise: ball %.2e, everything %.2e of the starting energy; %.0f%% is left at the end", ball_gain, total_gain, 100.0 * total_energy() / e0));
    int still_moving = 0;
    for (int i = wall.first; i < wall.end(); ++i)
      if (!w[i].asleep && length(w[i].vel) > 0.02f) ++still_moving;
    std::printf("note %d of %d bricks are still moving faster than 2 cm/s after 5 s\n", still_moving, wall.count);
  }

  // 11. A slender wall (25 rows of 15 cm bricks) woken at the start and never allowed to sleep still stands.
  {
    rigid::World w;
    w.add_ground(0);
    rigid::WallSpec spec;
    spec.bricks = 12; spec.rows = 25; spec.brick = Vec3(0.3f, 0.15f, 0.15f);
    rigid::Group wall = rigid::wall(w, spec);
    rigid::wake(w, wall);
    w.cfg.sleeping = false;
    std::vector<Vec3> start;
    for (int i = wall.first; i < wall.end(); ++i) start.push_back(w[i].pos);
    float worst = 0, fastest = 0;
    for (int s = 0; s < 480; ++s) w.step();
    for (int i = wall.first; i < wall.end(); ++i) {
      worst = std::max(worst, length(w[i].pos - start[(size_t)(i - wall.first)]));
      fastest = std::max(fastest, length(w[i].vel));
    }
    check(worst < 0.002f && fastest < 0.005f, "a 25-row wall left awake stands for 2 s",
          strf("%d bricks, largest movement %.3f mm, fastest %.2f mm/s", wall.count, worst * 1000, fastest * 1000));
  }

  std::printf("%s: %d failure%s\n", failures == 0 ? "PASS" : "FAILED", failures, failures == 1 ? "" : "s");
  return failures == 0 ? 0 : 1;
}

int main() {
  try {
    Scratch scratch;
    return run(scratch.path);
  } catch (const std::exception& error) {
    std::printf("FAIL %s\n", error.what());
    return 1;
  }
}
