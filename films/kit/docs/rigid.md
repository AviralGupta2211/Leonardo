# rigid.h: rigid bodies, destruction, particles

`#include "kit/rigid.h"`, namespace `lk::rigid`. Walls and towers knocked down, things that fall
and settle, debris and dust.

A simulation is run **once**, in `Film::build`. Every step is recorded into a `Bake`, and a frame
looks its poses up by time. So any frame can be computed on its own, slow motion is a matter of
asking for closer times, and the film driver's two evaluations per frame give motion blur.

## The world

```cpp
lk::rigid::World w;
w.add_ground(0);                                     // endless static plane at y = 0
int box  = w.add_box({0.2f, 0.1f, 0.3f}, {0, 2, 0}); // half sizes, centre; optional rotation, density
int ball = w.add_sphere(0.4f, {0, 1, -6}, 3000);     // radius, centre, density (kg per cubic metre)
w[ball].vel = {0, 2, 12};                            // m/s; also .ang, .friction, .restitution, .tag
w.add_static_box({3, 0.1f, 3}, {0, 1, 0});           // a shelf that never moves
w.add_plane({0, 0, -5}, {0, 0, 1});                  // any other endless static plane
```

Units are metres, kilograms and seconds, +Y up. Mass follows from density and size. A pair's
friction is `sqrt(a * b)` and its restitution the larger of the two.

- **Kinematic bodies** go exactly where a function of time says and push whatever they meet:
  `w.add_kinematic_sphere(r, [](double t) { Pose p; p.p = {...}; return p; })`, likewise
  `add_kinematic_box`. Nothing pushes them back, so a kinematic wrecking ball ploughs straight on.
- **Pushes**: `w.impulse_at(t, body, impulse)` through the centre, or with a fourth argument at a
  world point. `w.explode(t, centre, radius, speed, lift)` throws every dynamic body in range.
- **Settings** are in `w.cfg`: `dt` (1/240 s), `gravity`, `iterations`, `sleeping`, `shock`,
  `shock_speed`, `linear_damping`, `angular_damping`, `event_min_speed` and the rest, each with a
  comment in the header.

## Builders

All sizes are full sizes. Each returns a `Group {first, count}` of body numbers.

| Call | Makes |
|---|---|
| `wall(w, WallSpec)` | running bond; `bricks`, `rows`, `brick`, `origin`, `yaw`, `gap`, half bricks at the ends unless `flush_ends = false` |
| `tower(w, centre, per_ring, rings, brick)` | a round tower, each ring turned half a brick |
| `pyramid(w, centre, base, box, square)` | a triangle of rows, or a square pyramid |
| `dominoes(w, start, dir, count, size, spacing)` | a row to tip with `impulse_at` near the top of the first |
| `pile(w, centre, count, min_half, max_half, seed, spread)` | random boxes set out in the air, to fall and settle |

Wall, tower, pyramid and dominoes are **built asleep**: they stand exactly where they were put, and
cost nothing, until something awake touches them or a push or blast reaches them. Their contacts
are loaded with the structure's weight on the first step, so nothing sags on waking.
`wake(w, group)` starts a group at once; `rest(w, group)` puts one to sleep.

## Baking and looking up

```cpp
lk::rigid::Bake bake = w.simulate(5.0);            // or bake_cached(w, 5.0, "cache/wall.bake")
lk::Mat4 m = bake.pose(body, t);                   // any t, in any order; clamped to the bake
lk::Vec3 p = bake.position(body, t), v = bake.velocity(body, t);
bake.save("wall.bake");  bake.load("wall.bake");   // binary, little-endian; load returns false if damaged
```

Poses are interpolated between the two steps around `t` (position linearly, rotation by slerp).
A pose is stored only when it changed, so a sleeping wall costs a few bytes. `bake_cached` reuses a
file only if `World::fingerprint` matches: the kit's revision (`lk::kit_revision`), bodies,
settings, pushes and kinematic paths.

`bake.events` lists impacts in time order: `time`, `point`, `normal`, bodies `a` and `b`, `impulse`
(newton seconds) and closing `speed` (m/s). One event is recorded when a contact first carries
load at more than `cfg.event_min_speed`. Impulse is the natural loudness of an impact sound.

## Scene glue

```cpp
lk::rigid::Dress bricks;  bricks.prefix = "brick";
bricks.materials = {red, dark_red, orange};        // material numbers; spread by seed
lk::rigid::add_objects(scene, bake, wall_group, bricks);   // one Object per body: "brick.0007"
lk::rigid::apply(scene, bake, t);                  // sets Object::xf for time t
```

Bodies of the same shape and size share one mesh. Planes get no object. `apply` sets `xf` only; the
driver fills `xf_end` from its second evaluation.

## Particles

Dust, chips and sparks. A particle's whole flight (arcs under gravity and drag, joined at bounces)
is worked out when it is added, so its state at any time is a formula.

```cpp
lk::rigid::Particles dust;  dust.drag = 1.5f;
lk::rigid::EmitStyle st;  st.speed_max = 2;  st.life_max = 1.5f;
lk::rigid::emit_from_events(dust, bake.events, 0.05f, 12, st, 7, 20.0f);  // per Ns, at most, style, seed, min Ns
int ob = lk::rigid::add_particles_mesh(scene, "dust", material);
lk::rigid::apply_particles_mesh(scene, ob, dust, t);       // every frame
```

Also `emit_burst`, `emit_region`, `Particles::state(i, t, pos, vel)`, and `add_particle_objects` /
`apply_particle_objects` for one small object per particle, which get motion blur.

## Masonry: bonded until it fails

The builders above make dry-stacked structures. Every brick is loose from the first step, so a blow
spills them like toy blocks. `Masonry` is for mortar: its units are fixed bodies, and a unit
becomes an ordinary dynamic body only when something frees it.

| Cause | When |
|---|---|
| `Struck` | a kinematic body faster than `strike_speed` is about to touch it, or it stands within `punch_depth` behind what that body touches |
| `Shaken` | the shock of that first touch broke every joint that tied it to the ground: it is thrown outward with `bulge` of the striker's speed, less with distance |
| `Cut` | later failures took away its last unbroken path of joints to the ground or to an anchor |
| `Hung` | too little of its underside rests on units that are themselves carried: it hangs for about `hang_seconds` and lets go |

```cpp
lk::rigid::World w;
w.add_ground(0);
lk::rigid::Masonry wall;                                // settings in wall.spec, each with a comment in the header
wall.spec.topple = 1.3f;  wall.spec.loosen = 0.003f;  wall.spec.clump = 0.55f;
int u = wall.add_unit(w, half, centre);                 // a box, fixed in place: a brick, or a block of several
wall.add_piece(w, u, piece_half, local_centre);         // optional, once for each piece it breaks into
wall.units[u].anchor = true;                            // optional: never comes loose, and carries what is joined to it
int ball = w.add_kinematic_sphere(0.6f, path);          // the striker: any kinematic body with a path
wall.bond(w);                                           // mortar every pair of touching faces
wall.bonds[k].strength *= 0.2f;                         // optional: a joint that is already cracked
lk::rigid::Bake bake = wall.bake_cached(w, 6.0, "cache/wall.bake");   // or wall.simulate(w, 6.0)
ob.xf = wall.motion(bake, u, piece, t) * standing_xf;   // every frame; piece is -1 for a unit without pieces
```

- **Units** are boxes that lie along the structure's axes (`spec.frame`). Faces closer than
  `spec.join` are mortared. A unit that stands on `spec.ground_y` is founded and needs nothing
  under it.
- **Joints** differ in strength: by `spread` from one to the next and by `patch_depth` over patches
  `patch` metres across. The shock of a blow breaks average joints within `shock_radius` of the
  first touch (for a striker at `shock_speed`, and in proportion to its speed), weak ones farther
  out. A broken joint frees nothing by itself. A unit stays until it is cut off or has too little
  under it (`support_lo` to `support_hi` of its underside, by patch), which is what leaves a ragged
  hole with a toothed edge, cracks that step along the joints, and a wall that stands around it.
- **Pieces** are boxes given in the unit's own frame, which together fill it. They wait far away at
  `spec.park` and take the unit's place when a freed unit is hit harder than its `tough` (between
  `break_lo` and `break_hi` m/s), or at once for `strike_break` of the units the striker lands on.
  `motion()` follows the unit until it breaks and the piece from then on, so one object or one
  mesh per piece can be dressed while the wall stands, and is carried without a jump.
- **Reading the result**: `wall.moves(u)`, `wall.moved_at(bake, u)`, `wall.broke_at(bake, u)`
  (seconds, negative if never) and `wall.blows` (each first touch: time, point, striker's
  velocity). `units[u].state` and `cause` are set only when the simulation ran in this process.
  After a bake was read back from its file, use the three calls.
- `simulate_each(w, seconds, before)` is the loop underneath: `World::simulate` with a call before
  every step, for any rule of your own that frees, moves or changes bodies as the world runs.

Loose bricks over a hole do not fall by themselves. Boxes that fit exactly wedge between their
neighbours and stand as a loose arch: in the test wall, of 32 bricks that let go over the breach,
one came down. Three settings deal with that:

- `loosen` (metres, 0.002 to 0.004) is taken off each upright side of a unit as it comes loose:
  the room its lost mortar leaves.
- `topple` (m/s, 1 to 1.5) starts whatever a cut or gravity frees after a blow moving the way the
  blow went, so it leaves the wall. With 1.5 all 32 came down.
- `clump` (metres, 0.4 to 0.6) makes the overhang come away several courses at a time. When a
  hanging unit lets go, the units of its clump that are joined to it and are not carried either
  let go in the same step, with the same push and next to no spin. They part where they land.
  Units that are carried are never taken along.

## Complete example: a wall knocked down by a kinematic ball

```cpp
#include "kit/kit.h"
using namespace lk;

int main(int argc, char** argv) {
  Film film("wall", 1920, 1080, 24);
  rigid::Bake bake;  // filled once in build, read by every frame

  film.build = [&](Scene& scene) {
    scene.add("ground", shape::plane(60, 60), Material::diffuse(Vec3(0.45f, 0.43f, 0.40f)));
    scene.add_light(Light::sun(Vec3(-0.5f, -1.0f, 0.35f), Vec3(1, 0.97f, 0.9f), 3.0f));

    rigid::World w;
    w.add_ground(0);
    rigid::WallSpec spec;
    spec.bricks = 24;  spec.rows = 16;  spec.brick = Vec3(0.3f, 0.15f, 0.15f);
    rigid::Group wall = rigid::wall(w, spec);
    // The ball swings through the wall along +Z at 10 m/s and reaches it at about t = 0.55 s.
    int ball = w.add_kinematic_sphere(0.45f, [](double t) {
      rigid::Pose p;
      p.p = Vec3(0.3f, 1.2f, -6.0f + 10.0f * (float)t);
      return p;
    });

    bake = rigid::bake_cached(w, 6.0, "wall.bake");  // simulated once, then read back from the file

    rigid::Dress bricks;
    bricks.prefix = "brick";
    bricks.materials = {scene.add_material(Material::diffuse(Vec3(0.62f, 0.25f, 0.17f))),
                        scene.add_material(Material::diffuse(Vec3(0.70f, 0.32f, 0.20f)))};
    rigid::add_objects(scene, bake, wall, bricks);
    rigid::Dress iron;
    iron.prefix = "ball";
    iron.materials = {scene.add_material(Material::metal(Vec3(0.3f, 0.3f, 0.32f), 0.4f))};
    rigid::Group one;  one.first = ball;  one.count = 1;
    rigid::add_objects(scene, bake, one, iron);

    // The impacts, for the sound track: when, where, between which bodies, how hard.
    for (const rigid::ContactEvent& e : bake.events)
      if (e.impulse > 20)
        std::printf("%.3f s  bodies %d and %d  %.0f Ns at %.1f m/s  (%.2f, %.2f, %.2f)\n", e.time, e.a, e.b,
                    e.impulse, e.speed, e.point.x, e.point.y, e.point.z);
  };

  // Called for every frame, in any order, twice per frame for motion blur.
  film.animate = [&](const FrameCtx& f, Scene& scene) { rigid::apply(scene, bake, f.story); };

  film.shot("01-wide", 6.0, [](const FrameCtx&, Scene&, Camera& cam) {
    cam.pos = Vec3(8.0f, 3.0f, 9.0f);  cam.target = Vec3(0, 1.2f, 0.5f);  cam.focal_mm = 28;
  });
  return lk::run(film, argc, argv);
}
```

The whole program passes a syntax check, and its simulation was run as written: 392 bricks and the
ball, 6 s simulated in 2.3 s of computing, 568 events, the first at 0.550 s (46 to 119 Ns at 9.5 to
10 m/s: a 12 kg brick struck at 10 m/s), every brick at rest by 4 s, a breach to the top of the
wall with both sides standing. `f.story` is the
story clock, so a shot that slows the story down plays the fall in slow motion.

## Recipes

- **Slow motion**: call `apply(scene, bake, t0 + (t - t0) * 0.1)`. Poses are interpolated, so a
  tenth speed is smooth.
- **A dynamic ball instead**: `add_sphere` with a density and a velocity. It loses momentum to the
  wall, falls and rolls; a kinematic one does not.
- **Blow it up**: `w.explode(1.0, {0, 0.5f, 0}, 3.0f, 8.0f)` wakes and throws what is in range.
- **Debris that comes to rest sooner**: `w.cfg.angular_damping = 0.2f`.
- **Bring more of a wall down**: lower `w.cfg.shock_speed` (0.02 to 0.05); the table under Limits
  shows what each value did to the test wall. A kinematic ball, a lower hit or `explode` also help.
- **A mortared wall**: `Masonry`, above. A dry-stacked `wall()` struck by a ball falls as loose
  blocks whatever the settings.
- **No stabiliser at all**: `w.cfg.shock = false` conserves momentum; walls above about ten rows then lean.
- **Everything awake from the start**: `w.cfg.sleeping = false`, or `wake(w, group)` for one group.
- **Impact sounds**: one cue per event with `impulse` above a floor, gain from `impulse`,
  brightness from `speed`. Brick on brick is 5 to 150 Ns here; the ball on the ground thousands.

## How it works

Fixed step, single thread, float maths, no hash containers: the same inputs give the same bytes.
Broad phase: sort and sweep along the axis of greatest spread. Narrow phase: separating axes for
boxes with a clipped face manifold of up to four points, closest points for spheres. Solver:
sequential impulses, warm started from last step's contact points matched by position, a push-out
speed for overlap that a relax pass takes back out after the positions move, restitution above a
closing speed. Islands of slow bodies sleep.

**The shock pass** steadies tall structures. Bodies that began the step at rest (slower than
`shock_speed`, 10 cm/s, about what gravity adds in two and a half steps) are visited from the lowest up and brought to rest on those of their supports
that were also at rest, with the supports held still. It runs before the positions move and again
after. Its impulses act on one body only, so they are kept in sums of their own, share one friction
limit with the sweeps, and never reach the warm start.

That last point was the fault in the first version of this file. The pass added its one-sided
impulses to the cached ones, the next warm start applied them to both bodies, and the feedback
grew: a ten-box stack crept 174 mm in 10 s and a 1,012-brick wall flew apart during the rehearsal
of its first step. Two more faults of the same pass were found on the way: it handed a moving
support's speed to whatever lay on it whatever that weighed (a 12 kg brick threw a 1.1 t ball
upward, an "impact" of 10,600 Ns), and it steadied bodies that were arriving at speed.

## Measured

One thread, `-O2`, on a four-core machine shared with other jobs, so times vary from run to run:

| Scene | Simulated | Computing |
|---|---|---|
| 1,012-brick wall struck by a 1.1 t ball (the test) | 5 s | about 6 s of processor time; 7 to 18.5 s by the clock, depending on load |
| The same wall woken at the start and never asleep | 5 s | about 10 s of processor time |
| The example: 392 bricks and a kinematic ball | 6 s | 2.3 s |
| Tower of 192 bricks hit by a kinematic ball | 6 s | 0.6 s |
| Pile of 150 boxes settling | 6 s | 0.3 s |

Masonry: the wall of `films/break` (1,222 units of one to four bricks, 2,345 pieces, 4,146 joints,
3,806 bodies in all, 748 units freed and 209 broken) takes 5.2 s for 7 s of simulation. A standing
unit costs nothing: it is a static body.

From the test: a stack of ten moves 0.000 mm in 10 s while awake. The 1,012-brick wall moves
0.000 mm before it is struck; the ball knocks 43 bricks out, the rest stand, and nothing moves
after 4 s. A 25-row wall of 312 bricks woken at the start drifts 0.4 mm in 2 s; the 1,012-brick one
about 1 mm in 5 s. The strike never raises the total energy. Two runs give identical bytes.
A mortared wall of 126 units left alone has no unit move at all; struck at 8 m/s, nothing moves
before the touch, 28 units are freed (12 struck, 16 hung), the two lowest courses and everything
that still stands are exactly where they were, and every standing unit is carried. Across a break
`motion()` moves a point 18 mm in half a step while the ball covers 17 mm. Two runs write the same
bytes.

## Limits

- **How much of a slender wall comes down depends on `shock_speed`, and no value is right for
  every shot.** The plain solver (two sweeps a step) cannot hold a wall 25 rows high and one brick
  thick; the shock pass can, but only for bodies slower than `shock_speed`. The test shot (40 by 25
  bricks of 15 cm, a 1.1 t ball at 14 m/s) gives:

  | `shock_speed` | Bricks displaced | What happens |
  |---|---|---|
  | 0.02 | 603 | hole at 0.5 s, then one side of the wall leans and falls between 2 and 5 s; at rest by 7 s |
  | 0.05 | 65 | hole; a few bricks still settling at 5 s; at rest by 6 s |
  | 0.1 (default) | 43 | a clean hole; at rest by 4 s |
  | 0.25 | 115 | bricks wedged above the hole sag at 0.5 to 4 cm/s and never come to rest |

  At 0.02 the wall comes down in a way that looks right, but part of that fall is the solver's
  weakness and not the blow. At 0.1 the remains are firmer than dry-stacked bricks really are.
  Look at the result and choose.
- **The shock pass does not conserve momentum** for the bodies it touches: a brick at rest on
  bricks at rest is steadied as if they were fixed. In the test it never added energy.
- With `shock = false` an awake wall of 4 by 8 bricks stands (1 mm in 5 s), 12 rows lean 46 mm in
  5 s, and 16 rows fall.
- The count of displaced bricks in a strike is sensitive to small changes, as any pile of loose
  bricks is. Results repeat exactly on one build; another compiler may give another count.
- No continuous collision: a body moving more than its own thickness per step can pass through a
  thin one. At 1/240 s that is 36 m/s for a 15 cm brick.
- Boxes, spheres and planes only. No joints and no compound shapes. A body breaks into pieces
  only as a `Masonry` unit, and only into the box pieces it was given beforehand.
- **Masonry is rules, not stress.** Joints fail by distance from the blow, and units fall by the
  cut and support rules. Loads are not followed through the structure: a unit is carried or not
  by the area under it, so an arch or a lintel stands only through anchors or `hang_forever`.
  Freed units never bond again.
- **A Masonry unit is one box.** A toothed block of several courses cannot be one unit. `clump`
  makes separate units let go together, and they separate as soon as something touches them.
- **Only a kinematic body with a path breaks mortar.** A dynamic body bounces off fixed units,
  and a striker passes through the fixed units it does not free, anchors included.
- **A Masonry bake's fingerprint covers the spec, the units, the pieces and every joint with its
  state** (a joint broken or a unit set loose beforehand makes another bake), **and the code only
  through `lk::kit_revision`.** After changing how `Masonry` behaves, raise that number in
  `core.h`: `tests/revision_test.cpp` fails until it is decided.
- A whole island wakes when any of it is touched, so after a strike the entire wall is simulated
  until all of it is slow again. This is most of the cost.
- Contact points are matched to last step's by distance (2 cm), not by feature.
- Particles collide with the ground plane only.
- The test takes 7 to 10 s of CPU, most of it the 1,012-brick shot; on a busy machine it runs past
  ten seconds by the clock.
