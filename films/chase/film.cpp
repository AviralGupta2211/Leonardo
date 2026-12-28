// chase - a MOTION GUIDE, not a finished film: code as the storyboard.
// A runner is chased by a car down a street between buildings and round a corner. Three shots,
// 12.5 seconds, flat key colours, no light, no text, no sound. A reference-to-video model follows
// it for timing, framing and camera; the look comes from the prompt in README.md.
//
//   make -C films film NAME=chase
//   ./films/build/chase --list
//   nice -n 10 ./films/build/chase --mode guide --check --threads 2      the guide, then the expectations
//   ... --aa                                                            the same with blended edges (5x the time)
#include "kit/kit.h"

using namespace lk;
namespace rig = lk::rig;

namespace {

// 1. The shot list: lengths in seconds, and the story times the shots share.
constexpr double T1 = 4.0, T2 = 4.0, T3 = 4.5;
constexpr double FILM = T1 + T2 + T3;
constexpr double CUT1 = T1, CUT2 = T1 + T2;
constexpr double TURN = CUT2 + 0.5;                          // the runner leaves the straight
constexpr double BRAKE0 = CUT2 + 0.3, BRAKE1 = CUT2 + 1.0;   // the car brakes for the corner
constexpr double GAS0 = CUT2 + 2.2, GAS1 = CUT2 + 3.8;       // and accelerates out of it

// 2. The set, in metres. Street A runs along +Z and ends in a T on street B, which runs along X.
constexpr float ROAD_HALF = 4.5f;                         // centre line to kerb: a two-lane road
constexpr float WALL_HALF = 7.5f;                         // centre line to building face: 3 m pavements
constexpr float A_START = -120.0f, MOUTH = 60.0f;         // street A: z from A_START to its mouth on B
constexpr float B_FAR = MOUTH + 2 * (WALL_HALF - 1.5f);   // street B lies between z = MOUTH and B_FAR
constexpr float B_MID = 0.5f * (MOUTH + B_FAR);
constexpr float B_KERB_NEAR = MOUTH + 3.0f, B_KERB_FAR = B_FAR - 3.0f;
constexpr float B_WEST = -80.0f, B_EAST = 150.0f;
constexpr float KERB = 0.15f, BLOCK = 16.0f;              // kerb height; depth of a building

// 3. The motion. Both follow a straight, a quarter circle to the left (toward +X) and a straight.
constexpr float PATH_Z0 = -60.0f;                               // where both paths begin
constexpr float RUN_X = -1.0f, RUN_R = 7.5f, RUN_SPEED = 7.0f;  // the runner swings wide: a sprint, 25 km/h
constexpr float CAR_X = -1.2f, CAR_R = 7.0f, CAR_TURN_Z = MOUTH - 1.5f;  // the car cuts inside
constexpr float CAR_V1 = 7.8f, CAR_V2 = 7.0f, CAR_V3 = 10.0f;   // m/s: down the street, round the corner, away
constexpr float GAP0 = 13.0f;                                   // car centre behind the runner when the guide starts

// The key. One colour means one thing in every shot. Display-referred sRGB, 0..1.
const Vec3 KEY_ROAD(0.25f, 0.25f, 0.27f), KEY_PAVEMENT(0.62f, 0.62f, 0.60f), KEY_MARKS(0.95f, 0.95f, 0.92f);
const Vec3 KEY_BUILDING_A(0.52f, 0.62f, 0.50f), KEY_BUILDING_B(0.40f, 0.50f, 0.40f), KEY_OPENING(0.20f, 0.28f, 0.22f);
// Runner: rig::key::red() body, rig::key::skin() head. Car: rig::key::blue() body, key::glass() cabin,
// key::tyre() wheels. Sky and horizon are the kit's own guide backdrop.

rig::Mannequin runner(1.75f);
rig::Vehicle car;  // the kit's 4.4 m saloon

// A point `s` metres along a lane: straight up +Z from (x, z0), a quarter circle of radius r that
// begins at z = zc and turns toward +X, then straight along +X.
Vec3 lane_point(float x, float z0, float zc, float r, float s) {
  float straight = zc - z0, arc = 0.5f * PI * r;
  if (s <= straight) return Vec3(x, 0, z0 + s);
  if (s <= straight + arc) {
    float a = (s - straight) / r;
    return Vec3(x + r * (1 - std::cos(a)), 0, zc + r * std::sin(a));
  }
  return Vec3(x + r + (s - straight - arc), 0, zc + r);
}
// Evenly spaced points, so the smooth curve through them keeps the straights straight.
rig::Path lane(float x, float zc, float r, float length) {
  std::vector<Vec3> p;
  for (float s = 0; s <= length; s += 1.5f) p.push_back(lane_point(x, PATH_Z0, zc, r, s));
  return rig::Path(p);
}
const rig::Path& runner_path() {
  static const rig::Path p = lane(RUN_X, MOUTH, RUN_R, 270);
  return p;
}
const rig::Path& car_path() {
  static const rig::Path p = lane(CAR_X, CAR_TURN_Z, CAR_R, 270);
  return p;
}

// Motion is a function of story time. The runner holds one speed and reaches the corner at TURN.
double runner_dist(double t) { return (double)(MOUTH - PATH_Z0) + (double)RUN_SPEED * (t - TURN); }
Vec3 runner_ground(double t) { return runner_path().pos(runner_dist(t)); }
// Time spent on a smooth ramp from 0 to 1 over [a, b]: the integral of the ramp up to t.
double ramp_time(double t, double a, double b) {
  if (t <= a) return 0;
  if (t >= b) return 0.5 * (b - a) + (t - b);
  double u = (t - a) / (b - a);
  return (b - a) * (u * u * u - 0.5 * u * u * u * u);
}
// The car: steady, then braking for the corner, then pulling away. Distance is the exact integral
// of that speed, so any frame can be worked out on its own.
double car_dist(double t) {
  return runner_dist(0) - (double)GAP0 + (double)CAR_V1 * t - (double)(CAR_V1 - CAR_V2) * ramp_time(t, BRAKE0, BRAKE1) +
         (double)(CAR_V3 - CAR_V2) * ramp_time(t, GAS0, GAS1);
}

// A unit view direction from a compass angle and a tilt. `yaw` is measured from `from_z` (+1 looks
// up the street along +Z, -1 back down it) toward +X.
Vec3 view_dir(float yaw_deg, float pitch_deg, float from_z) {
  float y = radians(yaw_deg), p = radians(pitch_deg);
  return Vec3(std::sin(y) * std::cos(p), std::sin(p), from_z * std::cos(y) * std::cos(p));
}

// Repeatable numbers in 0..1 for building widths and heights.
float rnd(int i, int salt) {
  uint32_t h = (uint32_t)i * 2654435761u + (uint32_t)salt * 40503u + 977u;
  h ^= h >> 15; h *= 2246822519u; h ^= h >> 13; h *= 3266489917u; h ^= h >> 16;
  return (float)(h & 0xFFFFFFu) / 16777216.0f;
}
void put_box(Mesh& m, Vec3 a, Vec3 b) {
  Vec3 lo(std::min(a.x, b.x), std::min(a.y, b.y), std::min(a.z, b.z)), hi(std::max(a.x, b.x), std::max(a.y, b.y), std::max(a.z, b.z));
  m.append(shape::box((hi - lo) * 0.5f), Mat4::translate((lo + hi) * 0.5f));
}
// Doors and windows on one street face: plain dark panels, so a tracking camera has something to
// pass. `a` is the face's first ground corner, `along` runs along the face, `in` points into the block.
void facade(Mesh& open, Vec3 a, Vec3 along, Vec3 in, float width, int floors, int k) {
  int bays = std::max(1, (int)((width - 1.0f) / 3.4f));
  float pitch = width / (float)bays;
  for (int b = 0; b < bays; ++b) {
    float c = ((float)b + 0.5f) * pitch;
    for (int f = 0; f < floors; ++f) {
      bool door = f == 0 && (b + k) % 3 == 0;
      float hw = door ? 0.6f : 0.8f;
      float y0 = f == 0 ? (door ? KERB : 1.0f) : 3.2f * (float)f + 1.0f;
      float y1 = f == 0 ? 2.5f : 3.2f * (float)f + 2.5f;
      Vec3 p0 = a + along * (c - hw) - in * 0.06f, p1 = a + along * (c + hw) + in * 0.06f;
      put_box(open, Vec3(p0.x, y0, p0.z), Vec3(p1.x, y1, p1.z));
    }
  }
}
// A row of buildings with their street faces on the ground line from `from` to `to`, three to seven
// floors, in two alternating tones so the joins between buildings show in flat colour.
void row(Mesh tone[2], Mesh& open, Vec3 from, Vec3 to, Vec3 in, int salt) {
  Vec3 along = normalize(to - from);
  float len = distance(from, to), s = 0;
  for (int i = 0; s < len - 0.01f; ++i) {
    float w = 8.0f + 7.0f * rnd(i, salt);
    if (len - s - w < 7.0f) w = len - s;  // the last building takes what is left
    int floors = 3 + (int)(4.99f * rnd(i, salt + 17));
    Vec3 a = from + along * s, b = from + along * (s + w) + in * BLOCK;
    put_box(tone[(i + salt) & 1], Vec3(a.x, 0, a.z), Vec3(b.x, 3.2f * (float)floors + 0.8f, b.z));
    facade(open, a, along, in, w, floors, i + salt);
    s += w;
  }
}

// 4. The world, built once. No lights: a guide is not lit.
void build(Scene& s) {
  auto add = [&](const char* name, Mesh m, Vec3 key) {
    int i = s.add(name, std::move(m), Material::diffuse(srgb_decode(key)));
    s.objects[(size_t)i].guide_color = key;
  };
  Mesh road = shape::plane(900, 900);
  add("road", std::move(road), KEY_ROAD);

  Mesh pave;
  put_box(pave, Vec3(-WALL_HALF, 0, A_START), Vec3(-ROAD_HALF, KERB, MOUTH));       // street A, west
  put_box(pave, Vec3(ROAD_HALF, 0, A_START), Vec3(WALL_HALF, KERB, MOUTH));         // street A, east
  put_box(pave, Vec3(B_WEST, 0, MOUTH), Vec3(-ROAD_HALF, KERB, B_KERB_NEAR));       // street B, near side west of the mouth
  put_box(pave, Vec3(ROAD_HALF, 0, MOUTH), Vec3(B_EAST, KERB, B_KERB_NEAR));        // street B, near side east of it
  put_box(pave, Vec3(B_WEST, 0, B_KERB_FAR), Vec3(B_EAST, KERB, B_FAR));            // street B, far side
  add("pavement", std::move(pave), KEY_PAVEMENT);

  Mesh marks;  // centre-line dashes, wider than real ones so they read from a distance
  for (float z = A_START + 3; z < MOUTH - 5; z += 9) put_box(marks, Vec3(-0.15f, 0, z), Vec3(0.15f, 0.03f, z + 3));
  for (float x = B_WEST + 3; x < B_EAST - 5; x += 9) put_box(marks, Vec3(x, 0, B_MID - 0.15f), Vec3(x + 3, 0.03f, B_MID + 0.15f));
  add("marks", std::move(marks), KEY_MARKS);

  Mesh tone[2], open;
  row(tone, open, Vec3(-WALL_HALF, 0, A_START), Vec3(-WALL_HALF, 0, MOUTH), Vec3(-1, 0, 0), 1);       // street A, west side
  row(tone, open, Vec3(WALL_HALF, 0, A_START), Vec3(WALL_HALF, 0, MOUTH), Vec3(1, 0, 0), 2);          // street A, east side
  row(tone, open, Vec3(B_WEST, 0, B_FAR), Vec3(B_EAST, 0, B_FAR), Vec3(0, 0, 1), 3);                  // street B, far side: closes the view down A
  row(tone, open, Vec3(B_WEST, 0, MOUTH), Vec3(-WALL_HALF - BLOCK, 0, MOUTH), Vec3(0, 0, -1), 4);     // street B, near side, west
  row(tone, open, Vec3(WALL_HALF + BLOCK, 0, MOUTH), Vec3(B_EAST, 0, MOUTH), Vec3(0, 0, -1), 5);      // street B, near side, east
  facade(open, Vec3(-WALL_HALF - BLOCK, 0, MOUTH), Vec3(1, 0, 0), Vec3(0, 0, -1), BLOCK, 3, 0);       // the corner blocks' faces on B
  facade(open, Vec3(WALL_HALF, 0, MOUTH), Vec3(1, 0, 0), Vec3(0, 0, -1), BLOCK, 3, 1);
  add("buildings", std::move(tone[0]), KEY_BUILDING_A);
  add("buildings", std::move(tone[1]), KEY_BUILDING_B);
  add("openings", std::move(open), KEY_OPENING);

  runner.add_to(s, "runner", rig::key::red());
  car.add_to(s, "car", rig::key::blue());
  // The checks measure objects that share a name as one. Every part takes its figure's name, so
  // "runner" is the whole figure, head to foot, and "car" is body, cabin and wheels together.
  for (Object& o : s.objects) {
    if (o.name.rfind("runner.", 0) == 0) o.name = "runner";
    if (o.name.rfind("car.", 0) == 0) o.name = "car";
  }

  // The staging in numbers, for the log: how close the car's nose gets to the runner.
  double closest = 1e9, when = 0;
  for (double t = 0; t <= FILM; t += 1.0 / 24) {
    Vec3 nose = car_path().pos(car_dist(t) + 2.2);
    double d = (double)distance(nose, runner_ground(t));
    if (d < closest) { closest = d; when = t; }
  }
  std::printf("[chase] gap, car nose to runner: %.1f m at 0 s, %.1f m at cut 1, %.1f m at cut 2, closest %.1f m at %.2f s\n",
              (double)distance(car_path().pos(car_dist(0) + 2.2), runner_ground(0)),
              (double)distance(car_path().pos(car_dist(CUT1) + 2.2), runner_ground(CUT1)),
              (double)distance(car_path().pos(car_dist(CUT2) + 2.2), runner_ground(CUT2)), closest, when);
}

}  // namespace

int main(int argc, char** argv) {
  Film film("chase", 1920, 804, 24);  // 2.39:1 at 24 frames a second
  // What a saved frame of this film is: raise it with any change to this file that can alter a
  // rendered frame, so that frames saved before are rendered again and never taken for current.
  film.scene_revision = "1";
  film.build = build;
  film.animate = [](const FrameCtx& f, Scene& s) {
    static const rig::Gait gait = rig::run_gait(runner, RUN_SPEED);
    runner.apply(s, rig::locomote(runner, runner_path(), runner_dist(f.story), gait));
    car.apply(s, car.state(car_path(), car_dist, f.story));
  };

  // Truly flat colour, no form shading: one ray through each pixel centre, so every pixel is exactly
  // a key colour. --aa (this film's own option) blends the edges instead, for five times the rays.
  rt::settings().guide_style = rt::GuideStyle::Flat;
  for (int i = 1; i < argc; ++i)
    if (std::string(argv[i]) == "--aa") {
      rt::settings().flat_aa = true;
      for (int j = i; j + 1 < argc; ++j) argv[j] = argv[j + 1];
      --argc;
      --i;
    }

  // 5. One function per shot. Every camera stays on the runner's right-hand side of the path, so
  // runner and car travel left to right in all three shots, the car on the left.

  // High over the left pavement, looking up the street, travelling forward slower than the runner
  // and sinking: the runner pulls away to the right, the car comes in under the camera from the left.
  film.shot("01-street", T1, [](const FrameCtx& f, Scene&, Camera& cam) {
        static const Vec3 start = runner_ground(0) + Vec3(-5.6f, 5.2f, -8.5f);
        cam.focal_mm = 24;
        cam.pos = start + Vec3(0, -0.25f, 4.4f) * (float)f.t;  // constant velocity, m/s
        cam.target = cam.pos + view_dir(28, -11, 1) * 20.0f;
      })
      .lens(24)
      .describe("WIDE, high angle. Crane travelling up the street behind the runner, sinking from 5 m to 4 m. "
                "The runner sprints away to the right; the car enters bottom left and goes after them.");

  // Low, ahead of the runner and to their right, backing up the street a little slower than they
  // run: the runner grows and drifts right, the car closes in over their shoulder.
  film.shot("02-pursuit", T2, [](const FrameCtx& f, Scene&, Camera& cam) {
        static const Vec3 start = runner_ground(CUT1) + Vec3(-3.5f, 1.1f, 7.6f);
        cam.focal_mm = 35;
        cam.pos = start + Vec3(0, 0, 6.2f) * (float)f.t;
        cam.target = cam.pos + view_dir(28, -1.5f, -1) * 8.0f;
      })
      .lens(35)
      .describe("FULL SHOT, waist height. Camera leads the runner, tracking backward at 6.2 m/s. "
                "The runner gains on the lens; the car closes from 7.6 m to 4.4 m behind them, frame left.");

  // Kerb height on the far side of the cross street, on the outside of the bend. The camera stays
  // put and pans right with the action: runner out of the street mouth and round, then the car.
  film.shot("03-corner", T3, [](const FrameCtx& f, Scene&, Camera& cam) {
        cam.focal_mm = 24;
        cam.pos = Vec3(-4.5f, 0.6f, B_FAR - 2.5f);
        float yaw = lerp(22.0f, 74.0f, ease::smooth(span(f.story, CUT2 + 0.3, CUT2 + 3.0)));
        cam.target = cam.pos + view_dir(yaw, 3, -1) * 10.0f;
      })
      .lens(24)
      .describe("WIDE, low angle, locked position, pan right 52 degrees. The runner bursts out of the street and "
                "swings wide round the corner; the car cuts inside, rolling, and draws level as both go away right.");

  // 6. What must be true of the guide, written down before rendering. --check judges it.
  auto& ex = check::expect();
  ex.film().shots(3).duration(FILM).fps(24).size(1920, 804);
  ex.all().seconds(2.0, 6.0);
  // Subject sizes: wide, full, wide. Heights are shares of the frame height.
  ex.shot(1).object("runner").in_frame().height(0.10, 0.36).shrinks(1.3);
  ex.shot(1).object("car").during(0.75, 1.0).visible(0.01).left_of("runner");
  ex.shot(2).object("runner").in_frame().height(0.42, 0.80).x(0.38, 0.72).grows(1.2);
  ex.shot(2).object("car").in_frame().left_of("runner").grows(1.2);
  ex.shot(3).object("runner").in_frame().height(0.06, 0.45).sometime().height(0.30, 0.45);
  ex.shot(3).object("car").visible().left_of("runner").sometime().width(0.30, 0.70);
  // Screen direction: left to right in every shot and across both cuts, the car behind on the left.
  ex.all().object("runner").moves_right(0.10);
  ex.all().object("car").moves_right(0.05);
  ex.cuts().keeps_direction("runner");
  ex.cuts().keeps_sides("car", "runner");
  // Camera: nothing a crane, a tracking vehicle or a fluid head could not do.
  ex.all().camera().lens_fixed().accel_max(1.0);
  ex.shot(1).camera().travels(15).speed_max(5.0).above_ground(0, 3.0);
  ex.shot(2).camera().travels(22).speed_max(7.0).above_ground(0, 0.8).turn_max(1);
  ex.shot(3).camera().locked().turn_max(32).above_ground(KERB, 0.3);

  return lk::run(film, argc, argv);
}
