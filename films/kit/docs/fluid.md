# fluid.h: water and smoke

Namespace `lk::fluid`. Needs `scene.h` only. A film gets it through `kit/kit.h`.

## What it is for

Three kinds of fluid, each made so that any frame can be computed on its own:

- **Shallow water over terrain**: a dam break, a flood, a river. The simulation runs once in
  `Film::build`, every step is recorded, and frames look the water up by story time.
- **Ocean**: open deep sea to the horizon. It is a closed-form function of place and time, so
  nothing is simulated or stored.
- **Smoke**: a plume in a box of air, baked like the water and given to the renderer as a `Volume`.

Do not use it for water that splashes, pours, breaks or fills a glass: the water is one depth per
ground cell, and foam is a number on the surface, not spray. The ocean has no shore and nothing
disturbs it. The smoke box holds no obstacles. A still pond needs only a flat mesh with
`water_material()`.

## Quick start: a dam break

```cpp
#include "kit/kit.h"
using namespace lk;

// A valley that falls toward +x, with a mound in the flood's way.
static float ground(float x, float z) {
  return 0.05f * (60 - x) + 0.012f * z * z + 1.8f * std::exp(-(sqr(x - 5) + sqr(z - 2)) / 18);
}

int main(int argc, char** argv) {
  Film film("dam-break", 1280, 720, 24);
  fluid::WaterBake flood;  // filled once by build, looked up by animate
  int surface = -1;        // index of the mesh that animate rewrites

  film.build = [&](Scene& s) {
    fluid::WaterParams wp;
    wp.nx = 240; wp.nz = 160;                      // 0.5 m cells
    wp.lo = Vec2(-60, -40); wp.hi = Vec2(60, 40);  // (x, z) corners of the ground covered
    wp.terrain = ground;
    // A lake standing at 12 m behind the dam. A surface below the ground means dry.
    wp.surface = [](float x, float) { return x < -30 ? 12.0f : -100.0f; };
    fluid::Wall dam;
    dam.a = Vec2(-30, -41); dam.b = Vec2(-30, 41);
    dam.top = 14; dam.remove_at = 1.0; dam.lower_seconds = 0.3;
    wp.walls.push_back(dam);
    wp.open[1] = true;  // water may leave through the +x edge
    wp.duration = 9;    // seconds; must cover the story time of every shot
    flood = fluid::bake_water(wp);
    std::printf("bake: %.1f s, %.1f MB\n", flood.bake_seconds, flood.bytes() / 1048576.0);

    s.add_light(Light::sun(Vec3(-0.5f, -1, -0.35f), Vec3(1, 0.96f, 0.9f), 3));
    Material soil = Material::diffuse(Vec3(0.42f, 0.36f, 0.26f));
    s.add("ground", shape::heightfield(120, 80, 240, 160, ground), soil);
    s.add("dam", shape::box(0.5f, 7, 28), Material::diffuse(Vec3(0.5f)));
    surface = s.add_mesh(Mesh());
    int water = s.add("water", surface, s.add_material(fluid::water_material()));
    s.objects[(size_t)water].guide_color = Vec3(0.2f, 0.5f, 0.9f);  // or guide mode shows it white
  };
  film.animate = [&](const FrameCtx& f, Scene& s) {
    fluid::water_mesh(flood, f.story, *s.meshes[(size_t)surface]);
    // A wall exists only in the simulation. The film draws the dam and sinks it in step.
    s["dam"].xf = Mat4::translate(Vec3(-30, 14 * flood.walls[0].standing(f.story) - 7, 0));
  };
  film.shot("01-break", 8.0, [](const FrameCtx&, Scene&, Camera& cam) {
    cam.pos = Vec3(52, 30, 46); cam.target = Vec3(-2, 3, 0);
  }).lens(30);
  return lk::run(film, argc, argv);
}
```

`build` runs once, before the first frame. `animate` runs for every instant drawn, twice a frame
when motion blur is on. `water_mesh` rewrites the mesh and bumps `Mesh::version`, which makes the
renderer rebuild its acceleration data. Here the bake took 4 to 8 s (21 s while another render
shared the machine) and each mesh 1 to 2 ms.

## Shallow water

### `WaterParams`

| Field | Default | Meaning |
|---|---|---|
| `nx`, `nz` | 256, 256 | cells along x and z, 2 to 65535 |
| `lo`, `hi` | (-50, -50), (50, 50) | opposite corners of the ground covered, as `Vec2(x, z)`, metres |
| `terrain` | level at 0 | `float(float x, float z)`: ground height, read once at each cell centre |
| `surface` | dry | starting height of the water surface; below the ground means dry |
| `walls`, `sources` | none | see below |
| `open[4]` | all false | water may leave through the -x, +x, -z, +z edge; a closed edge is a wall |
| `duration` | 10 | seconds recorded, from story time 0 |
| `record_fps` | 24 | recorded steps per second; lookups blend between them |
| `manning` | 0.025 | bed roughness: 0 frictionless, 0.03 a natural channel, 0.06 scrub |
| `gravity` | 9.81 | m/s^2 |
| `foam_squeeze`, `foam_gain` | 0.6, 1.5 | flow that converges faster than `foam_squeeze` (1/s) turns white: fronts, bores |
| `rapid_speed`, `rapid_foam` | 6, 0.35 | water faster than this (m/s) carries some foam of its own |
| `foam_life` | 2.5 | seconds for foam to fade to a third |
| `cfl`, `theta`, `dry`, `max_substeps` | 0.35, 1.3, 1e-4, 400 | solver settings; the defaults pass the tests below |

`Wall{a, b, thickness = 1, top = 10, remove_at = 1e30, lower_seconds = 0}` blocks the cells along
the line from `a` to `b` (`Vec2(x, z)`), at least one cell thick, up to world height `top`. It goes
at time `remove_at`, at once or sinking over `lower_seconds`. `standing(t)` is 1 while whole, 0
when gone.

`Source{pos, radius = 2, rate = 1, t0 = 0, t1 = 1e30}` adds `rate` cubic metres per second within
`radius` of `pos` between `t0` and `t1`. A negative rate drains. A river is a source at its head
and an open edge at its foot.

### Bake and lookups

- `bake_water(params)` returns a `WaterBake`. Time 0 of the bake is story time 0.
- `bake.sample(x, z, t)` returns `WaterSample{depth, height, bed, foam, vel}`: metres of water,
  world height of the surface (the ground where dry), ground height, foam 0 to 1, and velocity
  along x and z in m/s. It is bilinear in space and linear in time.
- `bake.fields(t)` returns `WaterFields{depth, foam, u, v, bed}`, one float per cell at
  `[j * nx + i]`, with centres at `bake.cell_x(i)`, `bake.cell_z(j)`.
- `bake.volume(t)` in cubic metres, `bake.duration()`, `bake.bytes()`, `bake.bake_seconds`.

```cpp
fluid::WaterSample w = flood.sample(10.0f, 0.0f, f.story);  // world x and z, then the time
if (w.depth > 0.05f)                                        // the flood has reached the crate
  s["crate"].xf = Mat4::translate(Vec3(10, w.height, 0));   // it rides the surface
```

Look at a bake before rendering it:

```cpp
// One pixel per cell at t = 5 s. The last argument: 0 depth, 1 foam, 2 speed.
write_png(dir + "flood-foam.png", fluid::water_picture(flood, 5.0, 1), false);
```

### The mesh, and foam and depth in `uv`

`water_mesh(bake, t, mesh, opts)` writes the surface at time `t` in world coordinates, with smooth
normals, cut along the line where the depth equals `min_depth` so that the shore is a curve and
not cell steps. `WaterMeshOpts{min_depth = 0.03, stride = 1, tuck = 0.05, smooth = 1}`: only water
deeper than `min_depth` metres is drawn; `stride` 2 uses every second cell (a quarter of the
triangles); the rim is pushed `tuck` metres into the ground; `smooth` is the number of blur passes.

The mesh's `uv` is data, not texture coordinates: each vertex carries **`uv.x` = foam, 0 to 1**,
and **`uv.y` = depth in metres** (from `ocean_mesh`, height above the mean sea level). The renderer
blends them across each triangle and passes them to the material's shader as `ShadeCtx::uv`.
`water_material(tint, foam_color)` is clear water (`ior` 1.333, `tint` is the colour left after one
metre) that turns white, opaque and rough as `uv.x` goes from 0.15 to 0.75. A shader of your own
can use both channels:

```cpp
Material m = fluid::water_material();
m.shader = [](const ShadeCtx& c, Surface& s) {
  float foam = smoothstep(0.15f, 0.75f, c.uv.x);  // uv.x: foam, 0 to 1
  float deep = saturate(c.uv.y / 4.0f);           // uv.y: metres of water at this point
  Vec3 body = lerp(Vec3(0.16f, 0.42f, 0.60f), Vec3(0.03f, 0.12f, 0.30f), deep);
  s.base_color = lerp(body, Vec3(0.95f), foam);
  s.transmission = 0;                             // opaque paint: cheap, and it reads in a preview
  s.roughness = lerp(0.05f, 0.7f, foam);
};
```

## Ocean

```cpp
fluid::OceanParams op;
op.significant_height = 2.0f;  // metres
op.wind_dir = 0.5f;            // radians from +X toward +Z: the way the waves travel
fluid::Ocean sea = fluid::Ocean::make(op);  // once; it must outlive the material that points to it
int sea_mesh = s.add_mesh(Mesh());
s.add("sea", sea_mesh, s.add_material(fluid::ocean_material(&sea)));

// Every frame, in the shot's function once `cam` is set (animate is not given the camera):
fluid::ocean_mesh(sea, cam, f.story, 16.0f / 9.0f, *s.meshes[(size_t)sea_mesh]);
fluid::OceanPoint q = sea.at(20, 5, f.story);  // the surface straight above world (20, 5)
s["buoy"].xf = Mat4::trs(Vec3(20, q.pos.y, 5), Quat::from_to(Vec3(0, 1, 0), q.normal), Vec3(1));
```

| `OceanParams` field | Default | Meaning |
|---|---|---|
| `significant_height` | 2.0 | metres: mean height of the highest third of the waves, four times the surface's standard deviation |
| `wind_dir` | 0 | radians; the heading the waves travel toward: 0 is +X, pi/2 is +Z |
| `peak_wavelength` | 0 | metres between the dominant crests; 0 picks a fully developed sea, 39 times the height |
| `peak_sharpness` | 1.0 | 1 an old, fully developed sea; 3.3 a young wind sea |
| `spread` | 12 | how tightly headings follow the wind: 2 confused, 12 a wind sea, 60 a long swell |
| `min_wavelength` | 0.6 | metres; the shortest wave train |
| `waves` | 96 | number of wave trains; the cost of a lookup is proportional to it |
| `choppiness` | 0.85 | 0 rounded sine waves, 1 the sharp crests of real deep-water waves |
| `foam` | 0 | more or fewer whitecaps. Share of the sea more than half white: 0.01% at -1, 0.56% at 0, 10.6% at +1 |
| `depth` | 0 | metres of water, used for the wave speed only; 0 means deep |
| `gravity`, `seed` | 9.81, 1 | m/s^2; another seed gives another sea with the same statistics |

- `Ocean::make(params)` builds the sea in 0.2 ms. The default has trains from 191 m down to 0.63 m.
- `sea.at(x, z, t)` returns `OceanPoint` for the surface straight above world (x, z): `pos.y` is
  the height above the mean level, `normal` is unit and points up, `foam` is 0 to 1.
  `sea.height(x, z, t)` is the height alone. Neither includes `OceanMeshOpts::sea_level`.
- `sea.displace(x0, z0, t, min_wavelength = 0)` says where the water that rests at (x0, z0) is now.
  It is one pass over the trains; `at` makes five. Trains shorter than `min_wavelength` are
  left out.
- `sea.significant_height()`, `sea.phase_speed(i)` in m/s (train 0 is the longest), `sea.waves`.
- `ocean_mesh(sea, cam, t, aspect, mesh, opts)` writes a fan of rings around the point under the
  camera that covers the view. Cells grow with distance and each vertex carries only the waves its
  cell can show. `OceanMeshOpts{segments = 256, rings = 448, near = 0, far = 4000, margin = 0.12,
  sea_level = 0, horizon = true}`: vertices across and outward, metres to the first ring (0 chooses)
  and to the last, radians added beside the view, world height of the mean surface, and one flat
  ring far out to meet the sky. `aspect` is the film's width over its height.
- `ocean_material(&sea)` is `water_material` with a shader that works out the normal and the foam
  under every pixel from the trains, so ripples finer than the mesh still catch the light.

## Smoke

```cpp
fluid::SmokeParams sp;  // by default a box of air from (-2, 0, -2) to (2, 6, 2)
fluid::SmokeSource fire;
fire.pos = Vec3(0, 0.35f, 0);
fire.radius = 0.35f;
sp.sources.push_back(fire);
sp.wind = Vec3(0.25f, 0, 0);
sp.duration = 5;
std::shared_ptr<fluid::SmokeBake> smoke = fluid::bake_smoke(sp);  // once, in Film::build
s.volumes.push_back(Volume());                                    // a slot to fill on every frame

// Every frame, in Film::animate. 5 is the extinction per metre that a density of 1 stands for.
s.volumes.back() = fluid::smoke_volume(smoke, f.story, 5.0f);
```

| `SmokeParams` field | Default | Meaning |
|---|---|---|
| `nx`, `ny`, `nz` | 48, 72, 48 | cells; odd counts are rounded up |
| `lo`, `hi` | (-2, 0, -2), (2, 6, 2) | the box of air, metres. Sides and floor are walls; smoke leaves through the top |
| `buoyancy`, `weight` | 4.0, 0.25 | upward acceleration per unit of heat, downward per unit of density, m/s^2 |
| `vorticity` | 1.5 | puts back the small swirls the grid blurs away; 0 is off |
| `fade`, `cooling` | 0.12, 0.55 | share of the density, and of the heat, lost per second |
| `turbulence`, `wind` | 0.6, (0, 0, 0) | random stirring inside the sources; a steady drift; m/s |
| `duration`, `fps` | 6, 24 | seconds recorded; recorded grids per second |
| `substeps`, `pressure_iterations` | 1, 32 | solver steps per recorded grid; rounds of the pressure solve |
| `record_heat`, `seed` | false, 1 | also record heat, for a glow of your own through `Volume::emission` |

`SmokeSource{pos, radius = 0.4, density = 1, heat = 1, velocity = (0, 0, 0), t0 = 0, t1 = 1e30,
flicker = 0.35}` is a ball in which density and heat are held at those values, like a burner.
`smoke->density(p, t)` and `smoke->heat(p, t)` read the bake at a world point; both are zero
outside the box. `smoke_volume(smoke, t, thickness = 6, albedo = Vec3(0.75))` wraps one instant as
a `Volume`.

## Memory used by a bake

- **Water**: 8 bytes for each stored cell of each recorded step, and a row stores only the cells
  between its first and last wet one. Add 6 bytes per row per step and 4 bytes per cell for the
  ground. The quick start (240 x 160, 217 steps) holds 17.9 MB with 28% of its cells stored; all
  wet it would be 63.6 MB. 512 x 512 for 10 s, all wet, is 482 MB. While baking, the solver also
  holds about 130 bytes per cell. `fields`, `water_mesh` and `water_picture` allocate 20 bytes per
  cell for the length of the call.
- **Smoke**: one byte per cell per recorded grid, two with `record_heat`. The example above
  (48 x 72 x 48, 121 grids) holds 19.1 MB.
- **Ocean**: nothing but its 96 trains.

## Speed

The fastest of three runs on a shared four-core machine, four threads, `-O2`. While another render
was running, the same jobs took two to five times as long: the smoke bake 37 to 38 s and
`ocean_mesh` 0.3 to 0.4 s.

| Job | Time |
|---|---|
| Water bake, 240 x 160 for 9 s (875 solver steps) | 3.9 s: 8.6 million cell steps per second |
| `water_mesh`, 11,000 to 28,000 triangles | 0.7 to 1.3 ms |
| `bake.sample` | 92 ns; 639 ns with the quick start's 320 wall cells |
| `ocean_mesh`, default options (229,376 triangles) | 99 ms |
| `sea.displace`, `sea.at`, one `ocean_material` hit | 2.6, 13.6 and 8 to 9 microseconds |
| Smoke bake, 48 x 72 x 48 for 5 s | 7.4 s |
| `smoke->density` | 45 ns |

## Tests it passes

`kit/tests/fluid_test.cpp` runs in under 4 s and holds the module to these results.

- **Volume**: a closed basin drifts by 1.2e-8 of its volume over 3 s, and a dam break down a steep
  bumpy valley by 6.3e-8 (limit 1e-3). Depth is never negative. A source of 12 m^3/s for one
  second leaves 12.000 m^3.
- **Lake at rest**: still water over bumps, islands and a sloping shore stays still: fastest
  4e-6 m/s after 2 s.
- **Ritter's dam break** on a dry, frictionless bed: the depth profile is within 0.18% of the
  exact solution (limit 3%). The front runs at 5.80 m/s against 2 sqrt(g h) = 6.26 (limit 10%).
- **Ocean**: a single train of 50 m or 3 m travels at sqrt(g L / 2 pi) to four digits. A sea asked
  for 2.5 m measures 2.505 m. `at` lands within 2.4 mm of the point asked for, and the normal
  agrees with finite differences to 0.004.
- **Smoke**: the pressure step cuts the divergence to 1% (limit 25%), and the plume rises.
- **Repeatability**: water, smoke and both meshes give identical bytes on one thread and on two.

## Limits and traps

- **Height field only.** No splashes, overturning waves or spray. The front of a flood is a smooth
  tongue with foam on it.
- **Nothing is drawn for a wall.** Add your own object and move it with `standing(t)`.
- **Time is clamped.** After `duration` the water or smoke holds its last recorded step. A bake
  starts at story time 0.
- **Water has no motion blur of its own.** The mesh is rewritten, not moved, so only camera motion
  blurs it. The same holds for smoke.
- **Guide mode draws `water_material` white**, because its base colour is white. Set
  `Object::guide_color`.
- **The ground you draw is not the ground the solver saw** unless both come from the same function
  at a similar resolution. The mesh also stops half a cell inside the grid's edge.
- **`ocean_mesh` needs the camera**, so call it in the shot's function, and leave the sea object's
  transform alone: mesh and shader work in world coordinates.
- **`ocean_material` is clear water with no scattering.** With nothing under the sea it shows the
  sky's ground colour and looks grey-brown; a dark floor 30 m down gave deep blue.
- **`OceanParams::depth` only slows the waves**: no shoaling, no surf. Below about a tenth of a
  train's wavelength its length comes out wrong (48 m in place of 42 m at a depth of 2 m).
- **`bake.sample` slows with long walls** (see Speed). Use `fields(t)` for many lookups at one time.
- **Smoke is coarse**: the default cell is 8 cm, and the box's sides act as walls. Keep the plume
  away from them.
