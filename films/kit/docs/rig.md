# rig.h: skeletons, the mannequin, the vehicle and motion without state

`rig.h` (`lk::rig`) poses jointed things as a function of time: a skeleton with forward and
inverse kinematics, a human mannequin that stands, sits, reaches, looks, walks and runs with
planted feet, a car that follows a path, springs and lag computed from the past of a function, and
a reader for BVH motion capture. Nothing is stored between frames, so any frame can be rendered
alone and repeat runs give the same poses.

Do not use it for skinned characters (every part is a rigid box, capsule or sphere), for faces or
fingers (there are none), or for things that collide and fall (use `rigid.h`).

Units are metres, seconds and radians, +Y up. A figure faces +Z in its own space, so its left is
+X. A heading is an angle about +Y: 0 faces +Z and positive turns toward +X.

## Quick start: walk a mannequin along a path

```cpp
#include "kit/kit.h"
namespace rig = lk::rig;

int main(int argc, char** argv) {
  rig::Mannequin hero(1.75f);                             // stature in metres
  rig::Path path({{-4, 0, 0}, {0, 0, 1.5f}, {4, 0, 0}});  // a smooth curve through these points
  const float speed = 1.4f;                               // metres per second

  lk::Film film("walk", 640, 360, 24);
  film.build = [&](lk::Scene& s) {
    s.add("ground", lk::shape::plane(40, 40), lk::Material::diffuse(lk::Vec3(0.5f)));
    s.add_light(lk::Light::sun({-0.4f, -1, -0.3f}, lk::Vec3(1), 3.0f));
    hero.add_to(s, "hero", rig::key::red());              // adds "hero.hips" to "hero.foot.R"
  };
  film.animate = [&](const lk::FrameCtx& f, lk::Scene& s) {
    hero.apply(s, rig::walk_along(hero, path, speed, f.story));
  };
  film.shot("01-side", 2.0, [&](const lk::FrameCtx&, lk::Scene&, lk::Camera& cam) {
    cam.pos = {0, 1.2f, 9};
    cam.target = {0, 0.9f, 0.5f};
  }).lens(35);
  film.shot("02-follow", 2.0, [&](const lk::FrameCtx& f, lk::Scene&, lk::Camera& cam) {
    double d = speed * f.story;                           // metres walked so far
    cam.target = path.pos(d) + lk::Vec3(0, 1.0f, 0);
    // 4 m behind the figure, 0.5 m above and 1.5 m to its right
    cam.pos = lk::follow(cam.target, path.tangent(d), 4.0f, 0.5f, 1.5f);
  }).lens(50);
  return lk::run(film, argc, argv);
}
```

`walk_along(m, path, speed, t)` puts the figure `speed * t` metres along the path and derives the
gait (step length, arm swing, lean) from the speed and the stature. `f.story` is the story clock,
so the walk carries on across the cut. Declare the `Mannequin` outside the callbacks and capture
it by reference: it holds the list of parts that `apply` moves.

## What gets created: names

`Mannequin::add_to(scene, name, color, skin = key::skin())` adds 17 objects, in this order:
`<name>.hips`, `.spine`, `.chest`, `.neck`, `.head`, then `.upper_arm.L`, `.forearm.L`, `.hand.L`,
`.thigh.L`, `.shin.L`, `.foot.L`, then the same six ending in `.R`. `.L` is the figure's own left.
It also adds the materials `<name>.body` and `<name>.skin`, and leaves the figure in its rest
pose at the origin. The joints carry the same names without the prefix, and the members `hips`,
`spine`, `chest`, `neck`, `head`, `upper_arm[side]`, `forearm[side]`, `hand[side]`, `thigh[side]`,
`shin[side]` and `foot[side]` are their indices (`rig::Left` is 0, `rig::Right` is 1).

`Vehicle::add_to(scene, name, color, wheel_color = key::tyre(), cabin_color = key::glass())` adds
`<name>.body`, `<name>.cabin`, `<name>.wheel.FL`, `.wheel.FR`, `.wheel.RL`, `.wheel.RR` and the
materials `<name>.paint`, `<name>.glass` and `<name>.tyre`.

There is no object called `<name>` itself. Anything that looks objects up by exact name, such as
an expectation in `check.h`, must name a part: `"hero.head"`, `"car.body"`.

## Guide colours

Colours given to `add_to` are display-referred: what you want to see on screen. Each one becomes
the object's `guide_color`, which guide mode draws flat, and, through `srgb_decode`, the base
colour of a diffuse material, so all three modes show the same hue. The head takes `skin`;
every other part, hands included, takes the body colour. Give each figure its own key.

| `rig::key::` | RGB | | `rig::key::` | RGB |
|---|---|---|---|---|
| `skin()` | 0.94, 0.72, 0.58 | | `orange()` | 0.95, 0.50, 0.08 |
| `red()` | 0.86, 0.16, 0.14 | | `purple()` | 0.55, 0.22, 0.78 |
| `blue()` | 0.12, 0.36, 0.86 | | `cyan()` | 0.10, 0.72, 0.80 |
| `green()` | 0.13, 0.66, 0.25 | | `tyre()` | 0.10, 0.10, 0.11 |
| `yellow()` | 0.96, 0.80, 0.10 | | `glass()` | 0.20, 0.27, 0.34 |

## The interface by task

### Mannequin poses

`Mannequin(height_m = 1.75)` is built from standard body proportions; `leg_length()`,
`arm_length()` (shoulder to palm) and `hip_height()` report its measures. Every function below
takes the mannequin first. Those that return a `Pose` start a new one; the rest edit yours.

| Call | Result |
|---|---|
| `stand(m, pos = 0, heading = 0)` | Standing with the feet at `pos`. |
| `sit(m, pos, heading, seat_height = 0.45)` | Seated; `pos` is the ground point under the hips. |
| `reach(m, pose, side, point, weight = 1)` | Palm to `point`; the trunk leans when it is far. Returns false, with a straight arm, when out of reach. |
| `look_at(m, pose, point, weight = 1)` | Turns neck and head, capped near 80° of yaw and 50° up or down. |
| `place_foot(m, pose, side, ankle, foot_rot, knee_pole)` | One leg by IK. |
| `walk_along(m, path, speed, t)`, `run_along(...)` | Walking or running, `speed * t` metres along the path. |
| `locomote(m, path, distance, gait)` | The same with your own distance, for a speed that changes. |
| `walk_cycle(m, phase, speed = 1.4)`, `run_cycle(m, phase, speed = 3.5)` | One cycle along +Z; phase 0 is left heel strike, 0.5 right. |
| `walk_gait(m, speed)`, `run_gait(m, speed)` | A `Gait` to edit (`step`, `foot_lift`, `arm_swing`, `lean`, ...); `stride()` is two steps. |
| `foot_pose(m, path, gait, side, d)` | A `FootPose` with `stance`, `heel_down`, `toe_down`, `ground` and `step`: for footprints, dust and sound. |

After forward kinematics (`rig::World w = rig::fk(m.skel, pose)`), `m.heel_point(w, side)`,
`m.toe_point(w, side)`, `m.palm_point(w, side)`, `m.eye_point(w)`, `m.head_top(w)` and
`m.look_dir(w)` give points on the body in the world, for cameras, props and checks.

### Skeletons and poses

- `Skeleton::add(name, parent, pos, rot = Quat())` returns the joint's index. Add parents first;
  the parent of a root is -1. `find(name)` returns an index or -1.
- `Pose(skel)` holds `root` (a transform; only a uniform scale is used), `rot[j]` and `pos[j]`.
- `fk(skel, pose)` returns a `World` with `p[j]`, `q[j]` and `matrix(j)`. `joint_frame(skel, pose,
  j, p, q)` solves one joint; `set_world_rot` and `rest_world_rot` work in world space.
- `blend(a, b, u)` mixes two poses; `blend(a, b, weights, root_weight = 0)` mixes per joint, and
  `subtree_weights(skel, joint, w = 1)` builds the weights for one limb or the upper body.
- `Figure` joins a skeleton to scene objects: `attach(scene, object_name, joint, mesh, material,
  local, key_color)` and `apply(scene, pose)`. `attach` uses the name as given, so pass the full
  object name.

### Inverse kinematics

| Call | Use |
|---|---|
| `two_bone(root, target, l1, l2, pole, soft = 0)` | Positions only. Returns `TwoBone{mid, end, axis, reached}`. |
| `two_bone_ik(skel, pose, upper, lower, end, target, pole, end_offset = 0, soft = 0)` | Turns two joints so `end` reaches `target`. |
| `aim_ik(skel, pose, j, local_axis, target, weight = 1, max_angle = PI)` | Points one joint's axis at a point. |
| `chain_ik(skel, pose, chain, target, tolerance = 1e-4, max_iterations = 32)` | FABRIK for tails and tentacles; `chain` lists joints base to tip. |
| `fabrik(points, target, tolerance, max_iterations)` | The same on bare points. |

`pole` is the direction the middle joint bends toward. A target out of reach leaves the limb
straight and pointing at it, with `reached` false and no jump; `soft = 0.03` eases the last 3% of
the length so the knee or elbow does not snap straight.

### Paths

`Path(points, closed = false)` is a smooth curve through the points, addressed by metres
travelled: `length()`, `pos(d)`, `tangent(d)`, `heading(d)` and `curvature(d)` (1/m, positive
turning left). Two points give an exact line. An open path carries on straight past both ends; a
closed one wraps. `Path::line(from, to)` and `Path::circle(centre, radius, start_angle = 0,
turn_left = true)` build the common ones.

### Vehicle

`VehicleSpec` defaults describe a saloon: `length` 4.4, `width` 1.8, `height` 1.45, `wheelbase`
2.7, `track` 1.55, `wheel_radius` 0.33, `wheel_width` 0.24 and `clearance` 0.20 m; `roll_per_g`
0.10 and `pitch_per_g` 0.06 rad; `max_lean` 0.14 and `max_steer` 0.62 rad.

- `drive(car, path, speed, t)` returns the state at a constant speed.
- `car.state_at(path, distance, speed = 0, accel = 0)` takes the numbers from you.
- `car.state(path, distance_at, t)` takes a function of time and finds speed and acceleration by
  differences, so the car pitches when it brakes.
- `car.apply(scene, state)` moves the six objects.

A `VehicleState` has `pos`, `heading`, `speed`, `accel`, `curvature`, `lateral_accel`, `steer[2]`,
`spin` (wheel angle, distance / radius), `roll` (positive leans right) and `pitch` (positive is
nose down). Wheels are ordered FL, FR, RL, RR.

### Secondary motion and motion capture

- `springy(f, t, frequency = 2, damping = 0.35)` follows `f` like a damped spring (Hz; damping 1
  is critical). `lagged(f, t, lag)` follows `lag` seconds behind, smoothed. `f` takes a time in
  seconds and returns a `float` or a `Vec3`.
- `Bvh::load(path, clip, unit_scale = 1)` reads a file and `clip.parse(text, unit_scale)` a
  string; on failure they return false and set `clip.error`. `clip.frames`, `clip.frame_time`,
  `clip.duration()`, `clip.frame(i)` and `clip.sample(t, loop = false)` read it.
- `retarget(clip, source_pose, mannequin)` carries a captured pose to a mannequin. `map_bvh(skel)`
  finds the joints by name (Mixamo, MotionBuilder, CMU, Poser, Blender and Biped spellings);
  check `usable()` on its result.

## Recipes

Stand, reach and look, then check the result:

```cpp
rig::Pose p = rig::stand(ann, {-1.5f, 0, 0}, lk::radians(20));  // feet, heading
bool reached = rig::reach(ann, p, rig::Left, cup);              // false when out of reach
rig::look_at(ann, p, cup);
ann.apply(scene, p);
rig::World w = rig::fk(ann.skel, p);
float miss = lk::distance(ann.palm_point(w, rig::Left), cup);   // 0.0001 mm here
```

Legs from a walk, upper body from another pose (for carrying something):

```cpp
rig::Pose walk = rig::walk_cycle(cat, 0.25);                    // a quarter cycle after heel strike
rig::Pose still = rig::stand(cat);
rig::Pose carry = rig::blend(walk, still, rig::subtree_weights(cat.skel, cat.chest));
```

A car at a constant speed, and one pulling away:

```cpp
rig::VehicleSpec spec;  // a 4.4 m saloon unless changed
rig::Vehicle car(spec);
car.add_to(scene, "car", rig::key::orange());
rig::Path ring = rig::Path::circle({0, 0, 0}, 8.0f);
rig::VehicleState steady = rig::drive(car, ring, 6.0f, t);      // constant 6 m/s: rolls 2.6 degrees
auto travelled = [](double s) { return 1.5 * s * s; };          // 3 m/s^2 from rest
rig::VehicleState pulling = car.state(ring, travelled, t);      // nose lifts 1.05 degrees
car.apply(scene, steady);
```

Overshoot and lag without stored state:

```cpp
auto step = [](double s) { return s < 1.0 ? 0.0f : 1.0f; };
float bounce = rig::springy(step, t, 2.0f, 0.3f);               // 2 Hz, damping 0.3: 1.36 here
auto place = [&](double s) { return ring.pos(6.0 * s); };
lk::Vec3 trail = rig::lagged(place, t, 0.25f);                  // 0.25 s behind
```

A figure of your own with two-bone IK:

```cpp
rig::Figure lamp;
int base = lamp.skel.add("base", -1, {2.5f, 0, 1.0f});
int upper = lamp.skel.add("upper", base, {0, 0.1f, 0});
int lower = lamp.skel.add("lower", upper, {0, 0.6f, 0});
int tip = lamp.skel.add("tip", lower, {0, 0.5f, 0});
int steel = scene.add_material("lamp.steel", lk::Material::metal(lk::Vec3(0.8f)));
lamp.attach(scene, "lamp.upper", upper, lk::shape::box(0.03f, 0.30f, 0.03f), steel,
            lk::Mat4::translate({0, 0.30f, 0}), rig::key::yellow());
lamp.attach(scene, "lamp.lower", lower, lk::shape::box(0.03f, 0.25f, 0.03f), steel,
            lk::Mat4::translate({0, 0.25f, 0}), rig::key::cyan());
rig::Pose lp(lamp.skel);
// the target, then the pole: the elbow bends upward
rig::TwoBone tb = rig::two_bone_ik(lamp.skel, lp, upper, lower, tip, target, {0, 1, 0});
lamp.apply(scene, lp);
```

Motion capture onto a mannequin:

```cpp
rig::Bvh clip;
if (!rig::Bvh::load(take, clip, 0.01f)) {                       // 0.01: the file is in centimetres
  std::fprintf(stderr, "%s\n", clip.error.c_str());
  return 1;
}
rig::Pose src = clip.sample(0.5 * clip.duration(), true);       // any time in seconds; true loops
rig::Pose captured = rig::retarget(clip, src, cat);
```

## Speed and cost

Measured once on this machine at `-O2`, one thread. Posing costs nothing next to rendering.

| Operation | Time |
|---|---|
| `walk_along` and `apply` for one mannequin | 8 µs (16 µs with the machine busy) |
| `fk` of the 17 joints | 0.5 µs |
| `two_bone` | 0.08 µs |
| `stand`, `reach` and `look_at` together | 1.3 µs |
| Vehicle state and `apply` | 1.4 µs |
| `springy` with 64 samples of a cheap function | 3.4 µs |

`springy` and `lagged` call your function about 65 and 25 times per call: keep it cheap. A program
that includes `kit/kit.h` took 13 to 22 s to compile.

The module's test (`films/kit/tests/rig_test.cpp`) measures the accuracy: a planted foot slides
less than 0.001 mm at walking and running speeds, one cycle covers exactly one stride, two-bone
IK lands within 0.0002 mm, and a 24-point circle of 10 m radius stays within 1.1 mm of round.

## Limits and traps

- Pose moving figures in `film.animate`. `apply` writes the same transform to both ends of the
  shutter; the driver evaluates `animate` at each end and so recovers the motion blur.
- A mannequin is 17 rigid parts with gaps at the joints. It reads well from a full shot outward;
  in a close-up it looks like a dummy.
- `walk_along` uses the size of `speed` for the gait and its sign for the distance: a negative
  speed slides the figure backwards while it walks forwards. Gaits are floored at 0.05 m/s for
  walking and 1.0 m/s for running; hold a `stand` pose when the figure stops.
- `Path::circle` measures `start_angle` from +X toward -Z, not as a heading: with 0 the path
  starts at `centre + (radius, 0, 0)` heading toward -Z.
- `retarget` keeps the capture's travel in the hips joint, not in `pose.root`, and scales it to
  the mannequin (1.0 m became 1.97 m for hips twice as high). It takes the capture's ground as
  y = 0 and does not re-plant feet: expect sliding when proportions differ. With joint names it
  cannot map it returns the rest pose.
- BVH end sites become joints named `<parent>.end`. Rotations compose in the file's channel order.
- `joint_frame` follows at most 96 joints up a chain.

Every example on this page is compiled and run by `renders/_scratch/docs/rig_examples.cpp`.
