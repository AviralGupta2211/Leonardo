# proc.h: procedural worlds

Three namespaces in one header: `lk::noise` (seeded noise), `lk::sdf` (signed distance shapes and
their meshing) and `lk::proc` (terrain, scattering, shapes, clouds, stars, materials). Needs
`scene.h` and `anim.h`.

## What it is for

It makes a world when there is no asset library: ground, rocks, trees, a skyline, a sky, and
surfaces that hold up from a wide shot to a close-up. Everything is a pure function of its inputs
and seeds, so the same call gives the same result on any number of threads.

Do not use it for a model or texture you already have (`io.h`), for water or smoke that moves
(`fluid.h`), or for a hero prop: trees and buildings here are background shapes.

## Quick start: an eroded terrain with scattered rocks

```cpp
#include "kit/proc.h"
#include "kit/sketch.h"  // only for the picture at the end
using namespace lk;

int main() {
  proc::TerrainSpec spec;
  spec.seed = 11; spec.amplitude = 45; spec.feature = 140; spec.ridge = 0.6f;
  proc::Heightmap hm = proc::Heightmap::from(spec, 256, 400);  // 256 x 256 samples, 400 m a side
  hm.thermal_erode(10, 0.6f);     // 10 passes; slopes steeper than 0.6 rad crumble
  hm.hydraulic_erode(150000, 3);  // 150,000 raindrops, seed 3

  Scene s;
  s.add_light(Light::sun(Vec3(-0.6f, -0.5f, -0.35f), Vec3(1, 0.95f, 0.85f), 3));
  s.add("terrain", hm.mesh(), Material::diffuse(srgb(0.30f, 0.36f, 0.18f)));

  std::vector<int> rocks;  // four different boulders, each about 2 m across
  for (uint32_t k = 1; k <= 4; ++k) rocks.push_back(s.add_mesh(proc::rock(k, 1.0f, 20)));
  int stone = s.add_material(proc::concrete(srgb(0.42f, 0.40f, 0.38f), 2.0f));
  proc::ScatterMask where;
  where.min_slope = 0.25f; where.max_slope = 1.0f;  // radians: only on slopes of 14 to 57 degrees
  where.margin = 5;                                 // metres kept clear at the edge of the map
  proc::InstanceSpec how;
  how.scale_min = 0.6f; how.scale_max = 2.6f; how.tilt = 0.4f; how.sink = 0.3f;
  std::vector<Vec3> spots = proc::scatter(hm, 10.0f, 21, where);  // at least 10 m apart, seed 21
  proc::add_instances(s, "rock", rocks, stone, spots, 4, how);    // objects rock-0, rock-1, ...

  Camera cam;
  cam.pos = Vec3(-60, hm.height(-60, 70) + 9, 70);  // 9 m above the ground at x = -60, z = 70
  cam.target = Vec3(0, hm.height(0, 0) + 4, 0);
  write_png("renders/_scratch/docs/proc-terrain.png", sketch::view(s, cam, 480, 270));
  std::printf("%d rocks on %d triangles of ground\n", (int)spots.size(), s.meshes[0]->tris());
  return 0;
}
```

It prints `469 rocks on 130050 triangles of ground`. In a film the same lines go in `Film::build`.
Keep `hm` as a variable of `main`, so that shots can stand cameras and actors on `hm.height(x, z)`.

## Noise: `lk::noise`

Every function takes a `Vec2` or `Vec3` and a `uint32_t` seed (default 0). Patterns have about one
bump per unit, so divide a position in metres by the size you want.

| Function | Result | Use |
|---|---|---|
| `perlin(p, seed)` | [-1, 1], mean 0 | gradient noise; zero at whole-number points |
| `value(p, seed)` | [-1, 1], mean 0 | blobbier and a little cheaper |
| `fbm(p, octaves = 5, seed, lacunarity = 2, gain = 0.5)` | [-1, 1]; seen within 0.72 | the usual fractal sum |
| `ridged(...)`, `billow(...)`, same arguments | [0, 1] | sharp crests (mountains, veins); puffy lumps |
| `perlin_d`, `fbm_d` | `N2` or `N3{v, d}` | the value with its exact derivative |
| `warp(p, strength, octaves = 3, seed)` | `p` moved by up to about `strength` | swirl any other pattern |
| `worley(p, seed, jitter = 1)` | `Cell{f1, f2, id, point}` | cells: distance to the nearest and next feature point, and one random `id` per cell |
| `worley_fbm(Vec3, octaves = 3, seed)`, `perlin_worley(Vec3, seed)` | [0, 1] | cloud shapes |
| `curl(Vec3, seed)` | `Vec3`, mostly within 2 | a velocity field in which nothing piles up |
| `cell_hash(x, y, z, seed)`, `cell01(...)` | `uint32_t`; [0, 1) | a random number per whole-number cell |

```cpp
float hill = noise::fbm(Vec2(x, z) / 120.0f, 5, 7);  // [-1, 1]; hills about 120 m across; seed 7
Vec3 gust = noise::curl(p * 0.5f, 3) * 0.4f;         // a swirling velocity: nothing piles up
noise::Cell c = noise::worley(Vec2(x, z) / 2.0f);    // 2 m cells: c.f1 distance, c.id per cell
```

## Distance shapes and meshing: `lk::sdf`

A shape is a function of the query point that returns metres to its surface, negative inside.
Shapes sit on the origin with their axis along +Y.

- **Shapes**: `sphere(p, r)`, `box(p, half)`, `round_box(p, half, r)`, `torus(p, R, r)`,
  `capsule(p, a, b, r)`, `cylinder(p, r, half_h)`, `cone(p, r0, r1, half_h)`, `plane(p, n, d = 0)`,
  `prism(p, sides, radius, half_h)`, and `ellipsoid(p, radii)`, which is a lower bound, not exact.
- **Combine distances**: `op_union`, `op_subtract(a, b)` (a with b cut out), `op_intersect`, their
  smooth forms `op_smooth_union(a, b, k)`, `op_smooth_subtract`, `op_smooth_intersect` (blend over
  `k` metres), `op_round(d, r)`, `op_shell(d, thickness)`, `op_displace(d, amount)`.
- **Move the point, not the shape**: `translate(p, t)`, `rotate(p, axis, angle)`,
  `place(p, Rigid{t, q})`, `mirror(p, n)`, `twist(p, k)` and `bend(p, k)` in radians per metre,
  `repeat(p, cell)` and `repeat_limited(p, cell, cx, cy, cz)`, which return
  `Rep{p, ix, iy, iz, id}`, and `repeat_varied(p, cell, cx, cy, cz, shape)` for copies that differ
  from cell to cell.
- **Use it**: `implicit(name, fn, search, material = 0, safety = 1)` returns an `Implicit` that the
  renderer traces directly. `mesh(fn, bounds, resolution = 48)` returns triangles by marching
  cubes: shared vertices, outward faces, normals from the gradient, no `uv`.

```cpp
sdf::Fn blend = [](Vec3 p) {  // a ball melted into a rounded slab, with a ring cut out of it
  p = sdf::translate(p, Vec3(-3, 0.65f, 0));
  float ball = sdf::sphere(p - Vec3(0, 0.75f, 0), 0.8f);
  float slab = sdf::round_box(p, Vec3(1, 0.5f, 1), 0.15f);
  float ring = sdf::torus(sdf::rotate(p - Vec3(0, 0.75f, 0), Vec3(1, 0, 0), PI / 2), 0.8f, 0.22f);
  return sdf::op_smooth_subtract(sdf::op_smooth_union(ball, slab, 0.4f), ring, 0.08f);
};
Aabb box;  // any box that is sure to hold the shape
box.lo = Vec3(-5, 0, -2); box.hi = Vec3(-1, 2.5f, 2);
s.implicits.push_back(sdf::implicit("blend", blend, box, red));  // traced as it is, no triangles
Mesh solid = sdf::mesh(blend, box, 72);                          // or as triangles, 72 cells a side
sdf::Fn column = [](Vec3 p) {  // a square column twisted 1.3 rad per metre
  p = sdf::twist(sdf::translate(p, Vec3(0, 1.6f, 0)), 1.3f);
  return sdf::round_box(p, Vec3(0.5f, 1.6f, 0.5f), 0.06f);
};
box.lo = Vec3(-1, 0, -1); box.hi = Vec3(1, 3.2f, 1);
// A twist stretches distances, so the last argument scales them down to keep the march safe.
s.implicits.push_back(sdf::implicit("column", column, box, marble, 0.7f));
```

`safety` is 1 for the shapes, unions and smooth unions. Use about 1 / (1 + steepest slope of the
displacement) after `op_displace`, and 1 / sqrt(1 + (k x widest radius)^2) after `twist` or `bend`.
Too high a value lets rays step through the surface.

## Terrain and erosion

`TerrainSpec{amplitude = 30, feature = 120, octaves = 8, ridge = 0.5, warp = 0.25, seed = 1}`:
metres from lowest to highest ground, metres across one large hill, 0 for rolling hills to 1 for
sharp ridges, and how much the pattern is swirled. `terrain_height(x, z, spec)` gives the height in
[0, amplitude] anywhere without a map.

`Heightmap::from(spec, n, size)` samples it on `n` x `n` points over a square centred on the
origin; `Heightmap(nx, nz, sx, sz)` with `fill(f)` takes any `f(x, z)`.

- `height(x, z)` is bilinear and clamped at the border. `normal(x, z)`, `gradient(x, z)`,
  `slope(x, z)` in radians, `min_height()`, `max_height()`, `volume()`.
- `thermal_erode(iterations, talus = 0.6, rate = 0.5)`: slopes steeper than `talus` radians crumble
  onto their neighbours. It softens cliffs and conserves material exactly.
- `hydraulic_erode(droplets, seed = 1, Erosion())`: raindrops carve gullies and fill valley floors.
  `Erosion{inertia = 0.05, capacity = 0.6, min_slope = 0.02, erode = 0.3, deposit = 0.3,
  evaporate = 0.02, gravity = 0.3, radius = 3, max_steps = 48}` suits maps of 128 to 512 samples a
  side. About one droplet per sample is light wear; the quick start uses 2.3.
- `mesh(step = 1)` returns the ground with smooth normals; `step` 2 keeps every second sample.

## Scattering

- `poisson_disk(lo, hi, r, seed = 1)` returns `Vec2` points in a rectangle, none closer than `r`.
- `scatter(hm, spacing, seed = 1, mask)` returns `Vec3(x, height, z)` points on a height map where
  `ScatterMask{min_height, max_height, min_slope = 0, max_slope = 0.6, margin = 0}` allows; slopes
  in radians, the rest in metres.
- `add_instances(scene, name, meshes, material, points, seed = 1, spec)` adds one object per point,
  named `name-0`, `name-1`, with a random pick from `meshes`, a random turn about Y, and
  `InstanceSpec{scale_min = 0.8, scale_max = 1.25, tilt = 0, sink = 0}` (lean in radians; metres
  buried, times the scale). It returns the index of the first object.

```cpp
proc::Tree tree = proc::tree(1, 7.0f);  // seed 1, 7 m tall
std::vector<int> woods = {s.add_mesh(tree.wood)}, crowns = {s.add_mesh(tree.leaves)};
proc::add_instances(s, "trunk", woods, bark, spots, 8);
proc::add_instances(s, "leaves", crowns, leaf, spots, 8);  // same points and seed: same placing
```

## Shapes

- `rock(seed, radius = 0.5, resolution = 28, roughness = 0.3)`: a closed boulder centred on the
  origin, so a rock placed on a point is half buried.
- `tree(seed, height = 6)` returns `Tree{wood, leaves}`, two meshes that stand on the origin.
- `building(width, depth, height, seed = 1, setbacks = 2)`: stacked boxes standing on y = 0. The
  roof block adds 2 m to `height`.
- `city_block(CitySpec{lots_x = 4, lots_z = 3, lot = 28, gap = 4, min_height = 10,
  max_height = 80, seed = 1})`: one mesh, mostly low buildings with a few towers.

### Cut shapes

For things that are worn, chipped or broken: bricks, stone, concrete, and what comes off them.

```cpp
Mesh brick = proc::bevel_box(half, 0.003f);                       // 24 vertices, 44 triangles
brick = proc::cut_convex(brick, normalize(Vec3(1, 1, 0.2f)), d);  // strike a corner off: keeps dot(n, p) <= d
Mesh chip = proc::shard(seed, Vec3(0.02f, 0.008f, 0.015f));       // a sharp fragment inside that box
float v = proc::mesh_volume(brick);                               // cubic metres
```

- `bevel_box(half, bevel)`: a box with its twelve edges cut at 45 degrees, `bevel` metres in from
  each edge, and its corners cut to match. The six faces keep their own normals and the cuts blend
  between them, so an edge catches the light as a worn arris does. Texture coordinates run 0..1
  across each face. The bevel is held to 49% of the smallest half size.
- `cut_convex(mesh, n, d, cap_uv = (2, 0))`: the part of a closed convex mesh where
  `dot(n, p) <= d`, closed with a flat cap. Normals and texture coordinates are carried to the new
  edge. The cap's own vertices take the plane's normal and `cap_uv`: keep the skin's coordinates in
  0..1 and give the cap something outside, and a material `shader` can tell a broken face from the
  fired one by `uv.x`. Returns the mesh itself when the plane misses it and an empty mesh when
  nothing is on that side. A brick broken in two is two calls with opposite planes, and the two
  halves add up to the whole (48.0000 of 48 in the test).
- `shard(seed, half, cuts = 5, depth = 0.5)`: a box with corners and sides struck off by random
  planes. Convex, closed, flat faces. Of 300 made from a brick-sized box in the test, all were
  closed and inside the box, and held 63% to 98% of its volume. A thin box gives flakes.
- `mesh_volume(mesh)`: what a closed mesh encloses. Negative if it is wound inside out.

## Clouds and stars

```cpp
proc::CloudSpec cs;
cs.coverage = 0.6f;
cs.offset = Vec3(8, 0, 3) * (float)f.story;  // wind in m/s; rebuild the volume every frame
s.volumes.push_back(proc::cloud_volume("clouds", Vec2(-4000, -4000), Vec2(4000, 4000), cs));
s.sky.kind = Sky::Custom;       // a night sky: nothing but stars
s.sky.fn = proc::star_field();  // StarSpec::size should be about one pixel: hfov / width
```

`CloudSpec{base = 800, thickness = 500, coverage = 0.5, feature = 900, density = 0.03,
detail = 0.35, offset, seed = 1}`: height of the cloud bottoms and depth of the layer in metres,
metres across one cloud, extinction per metre in the thickest parts, and how much the edges are
eaten into wisps. `coverage` is not a share of the sky: looking straight through the layer, 0.3
hides 2% of the sky, 0.5 hides 17%, 0.7 hides 51% and 0.9 hides 83%. `cloud_density(spec)` is the
bare density function. `StarSpec{density = 1, brightness = 1, size = 0.002, seed = 7}`: density 1
is about twenty thousand stars, `size` is the angular radius in radians.

## Materials

Each call returns a `Material` for `Scene::add_material`. Sizes are metres in the object's own
space, so a pattern stays put on a moving object. Every one takes a `seed` last (default 1).

| Material | Looks like | Parameters and defaults |
|---|---|---|
| `checker` | squares of two colours | `a` light grey, `b` near black, `size = 0.5`, `roughness = 0.5` |
| `brick` | red bricks in running bond, each a little different, grey mortar set back | `BrickSpec{width = 0.215, height = 0.065, mortar = 0.010, color, color2, mortar_color, roughness = 0.85, seed}` |
| `tiles` | glazed off-white squares with dark grout, each tile tilted a hair | `color`, `size = 0.3`, `grout = 0.004`, `grout_color`, `roughness = 0.08` |
| `wood` | growth rings and fine grain of a log lying along X; plain brown from afar | `light`, `dark`, `ring = 0.009`, `roughness = 0.45` |
| `marble` | polished pale stone with dark veins | `base`, `vein`, `scale = 0.5` (metres between veins), `roughness = 0.12` |
| `concrete` | blotchy grey, pitted up close | `color`, `scale = 1.0` |
| `brushed_metal` | metal with fine grooves along one axis | `color`, `roughness = 0.28`, `axis = 0` (0 X, 1 Y, 2 Z) |
| `rust` | bare metal with orange-brown rust in patches | `metal`, `amount = 0.5` (0 clean, 1 rusted through), `scale = 0.3` |
| `sand` | dry sand with wind ripples | `color`, `ripple = 0.14`, `ripple_height = 0.012`, `wind = 0.4` (radians from +X) |
| `snow` | soft drifts, faint blue in the hollows, glints up close | `color` |
| `asphalt` | dark road: stones in binder, worn shinier patches | `color`, `stone = 0.008` |
| `car_paint` | metallic paint under clear lacquer; flakes show within centimetres | `color`, `flake = 0.5` |
| `worn(m, ...)` | any material with scratches and fingerprints added, in roughness only | `m`, `scratches = 0.5`, `prints = 0.5` |

```cpp
proc::BrickSpec bs;
bs.width = 0.30f; bs.height = 0.10f;  // metres; the other fields keep their defaults
int wall = s.add_material(proc::brick(bs));
Material blue = proc::car_paint(srgb(0.05f, 0.20f, 0.50f));
int car = s.add_material(proc::worn(blue, 0.3f, 0.0f));  // light scratches, no fingerprints
```

### How materials filter detail by footprint

The renderer gives every shader `ShadeCtx::footprint`: the width of one pixel at the point being
shaded, in metres (distance along the ray times `hfov / width`). The rule every material here
follows is that detail smaller than the footprint is replaced by its average, never sampled. That
is why a brick wall does not shimmer in a pull-back.

- `tex::keep(feature, footprint)` is 1 while a feature spans eight pixels or more and 0 once it is
  down to two. Each layer of a material is weighted by it.
- `tex::fbm(p, wavelength, octaves, footprint, seed)` drops octaves as they shrink below the pixel.
  `tex::pulse` averages stripes exactly; `tex::grid` does bricks and tiles; `tex::bump(n, g)` tilts
  a normal by a height gradient; `tex::planar(c)` gives flat pattern coordinates.
- `tex::finish(material, coarsest, detail)` measures the average of the detailed surface once and
  stores it in the material's plain fields. The shader fades to that average as the footprint
  nears `coarsest`, the material's largest feature, and then stops running. Guide mode and distant
  views therefore show the right mean colour. Tested: at a 30 m footprint every material has zero
  contrast, and brick far away equals the mean of brick up close to 0.001.

A shader of your own can filter the same way:

```cpp
Vec3 grass = srgb(0.23f, 0.33f, 0.12f), rock = srgb(0.36f, 0.33f, 0.30f);
Material ground = Material::diffuse(grass);
ground.shader = [=](const ShadeCtx& c, Surface& sf) {
  float steep = 1 - std::fabs(c.ng.y);                         // 0 on level ground
  float n = proc::tex::fbm(c.po, 12.0f, 4, c.footprint, 5).v;  // 12 m blotches, pixel-filtered
  float rocky = smoothstep(0.10f, 0.26f, steep + 0.08f * n);
  sf.base_color = lerp(grass, rock, rocky) * (1 + 0.25f * n);
};
```

## Speed

Measured once on a shared four-core machine at `-O2`. Per-call times are on one thread.

| Job | Time |
|---|---|
| `perlin` 2D, 3D; `fbm` 3D, 5 octaves | 24 ns, 34 ns; 178 ns |
| `worley` 2D, 3D; `curl`; `perlin_worley` | 69 ns, 208 ns; 149 ns; 777 ns |
| a material up close | 27 ns (`checker`) to 716 ns (`concrete`) |
| a material beyond its coarsest feature | 6 to 13 ns; `sand` 94 ns at a 1 m footprint |
| cloud density inside the layer; a star lookup | 768 ns; 187 ns |
| `Heightmap::from`, 256 x 256 | 41 ms |
| `hydraulic_erode`, 150,000 droplets; `thermal_erode`, 10 passes | 1.06 s; 24 ms |
| `rock(1, 1.0, 20)` (1,364 triangles) | 48 ms |
| `sdf::mesh` of a sphere at 96 cells a side (51,368 triangles) | 27 ms |
| `scatter`, 469 points kept | 3.5 ms |

## Limits and traps

- **Flat patterns break on objects turned by their transform.** `checker`, `brick`, `tiles` and
  `worn` choose their plane from the world normal but read object-space coordinates. On a wall
  turned 90 degrees about Y the bricks vanish along the wall (contrast 0.002 against 0.050). Bake
  the rotation into the mesh with `Mesh::transform`, or build walls along the axes.
- **A scaled object scales its pattern**, and the footprint is not corrected for it.
- **`implicit()` uses material index 0 unless told otherwise**, and a displaced, twisted or bent
  shape needs `safety` below 1.
- **`sdf::mesh` closes a surface only if it lies inside the box.** Meshes from it have no `uv`.
- **`height(x, z)` outside the map repeats the border.** Keep cameras and actors inside, and use
  `ScatterMask::margin`.
- **The default `ScatterMask` skips ground steeper than 0.6 rad.** Raise `max_slope` for cliffs.
- **Droplet erosion loses a little soil off the edges**: 0.37% of the volume in the quick start.
  It runs on one thread.
- **Every instance is its own object** with its own name. Meshes are shared, objects are not.
- **Clouds are slow**: each density lookup costs 0.8 microseconds and a ray makes many. A moving
  layer must be rebuilt every frame with a new `offset`.
- **Stars flicker if `StarSpec::size` is far below one pixel.** A `Custom` sky lights the scene
  with star light alone.
- **`brushed_metal` fakes its stretched highlight**: the kit has no anisotropic reflection.
- **`cut_convex` is for convex solids.** On any other mesh the cap covers the whole of the cut,
  hollows included: cut the convex parts one by one. Every cut adds a fan of cap vertices, so a
  shard of five cuts has about 150 vertices. Make a few dozen and share them among thousands of
  chips.
- **Noise coordinates must stay within about 2e9**, and gradient noise is zero at whole numbers,
  so do not sample it only there.
