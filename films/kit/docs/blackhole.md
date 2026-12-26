# blackhole.h: a black hole with an accretion disk

## What it is for

`lk::bh` is a separate renderer for one non-rotating (Schwarzschild) black hole with a thin
accretion disk, a lensed star field and a few lit spheres. Every sample follows a light path
through curved space, so the far side of the disk arches over the shadow, a second image of its
underside loops below it, and a thin photon ring hugs the shadow's edge. A film assigns it to
`film.render`, where it replaces the path tracer.

Do not use it for anything with meshes, lights, fog or a sky map: it draws only what its `Config`
describes and ignores the `Scene`. It has no rotating (Kerr) hole and no depth of field.

## Quick start

```cpp
#include "kit/kit.h"

int main(int argc, char** argv) {
  lk::Film film("event-horizon", 1920, 1080, 24);

  lk::bh::Config hole;                   // hole at the origin, rs = 1 m, disk in the XZ plane
  hole.disk.relativity = 0.6f;           // 1 is physical, 0 symmetric
  film.render = lk::bh::renderer(hole);  // replaces the path tracer for every shot of this film

  film.shot("01-approach", 4.0, [](const lk::FrameCtx& f, lk::Scene&, lk::Camera& cam) {
    float dist = 60.0f - 30.0f * (float)f.u;  // 60 rs down to 30 rs
    cam.pos = lk::orbit(lk::Vec3(0), dist, 0.4f * (float)f.u, lk::radians(10.0f));
    cam.target = lk::Vec3(0);
  }).lens(35);

  return lk::run(film, argc, argv);  // denoiser and look come from kit.h
}
```

`./film --mode preview --frame 48 --png look.png` writes one frame. The view from 10 degrees
above the disk plane is the one in `renders/_scratch/blackhole/a10.png`.

## Setting up a shot

- **Units.** `Config::rs` is the Schwarzschild radius in world units. Disk radii are multiples of
  rs; the camera, `center` and the spheres are in world units.
- **Camera.** `pos`, `target`, `up`, `roll`, `focal_mm`, `sensor_mm` and `shift` are used; `fstop`
  and `focus` are ignored. A camera inside 1.0001 rs is treated as standing at that radius.
- **Framing.** From 45 rs on a 35 mm lens the default disk spans about half the width of a 16:9
  frame. `shadow_angle(r)` is the shadow's angular radius seen from r rs; the lens recipe below
  uses it. `renders/_scratch/blackhole/wide.png` shows the hole small in a wide star field.
- **Time.** Story time turns the disk, one orbit of the inner edge per `disk.period` seconds.
- **Guide mode** draws flat key colours with one sample and no stars: `guide_disk`, `guide_sky`,
  each sphere's `color`, and black for the shadow.

## Configuration

`lk::bh::renderer(cfg)` copies the configuration and returns a `lk::RenderFn`.
`lk::bh::render(cfg, job, frame)` renders one frame with a configuration you build per frame.

| `Config` field | Default | Meaning |
|---|---|---|
| `center` | (0, 0, 0) | world position of the hole |
| `rs` | 1.0 | Schwarzschild radius, world units |
| `axis` | (0, 1, 0) | normal of the disk plane |
| `background` | none | `Vec3(Vec3 dir)`: smooth radiance for a ray's exit direction |
| `spheres` | empty | `Sphere{centre, radius = 1, color, emission}`, world units |
| `light_dir`, `light` | (0.3, 0.4, 0.85), 2.5 | direction to the spheres' light, its irradiance |
| `disk_light` | 1.0 | how strongly the disk lights the spheres |
| `orders` | 5 | disk-plane crossings per ray: 1 direct image, 2 lensed images, 3+ ring |
| `exposure` | 1.0 | multiplies all radiance |
| `fps` | 24 | only smears fast disk texture when there is no shutter |
| `guide_disk`, `guide_sky` | orange, dark blue | guide-mode colours, as display values |

| `Config::disk` field | Default | Meaning |
|---|---|---|
| `on` | true | draw the disk |
| `r_in`, `r_out` | 3.0, 12.0 | inner and outer edge, rs; `r_in` is raised to at least 1.6 |
| `soft_in`, `soft_out` | 0.35, 3.5 | width of the fade at each edge, rs |
| `temperature` | 5800 | kelvin at the inner edge, before any shift |
| `temp_falloff` | 0.75 | temperature goes as r^-temp_falloff |
| `brightness` | 1.7 | scene-linear radiance near the inner edge |
| `falloff` | 1.4 | brightness goes as r^-falloff |
| `opacity` | 0.96 | how much the densest parts hide what is behind |
| `relativity` | 0.6 | 0 to 1: strength of Doppler shift, beaming and redshift |
| `beaming` | 4.0 | brightness goes as (frequency shift)^beaming |
| `period` | 14.0 | seconds per orbit at the inner edge; outer parts follow Kepler |
| `spin` | +1 | +1 counter-clockwise seen from the tip of `axis`, -1 reversed |
| `streaks` | 1.0 | amount of turbulent structure; 0 is a smooth disk |
| `seed` | 7 | pattern of the streaks |

| `Config::stars` field | Default | Meaning |
|---|---|---|
| `on` | true | draw the procedural stars and band |
| `cell_deg` | 0.8 | sky cell size in degrees (0.25 to 10), about two stars per cell |
| `brightness` | 1.0 | multiplies the stars |
| `size_px` | 0.75 | blur of a star in rendered pixels; below about 0.6 stars twinkle |
| `disc_px` | 0.3 | apparent size of the star itself; sets how long lensed arcs grow |
| `band` | 1.0 | strength of the faint galactic band; 0 removes it |
| `band_normal` | (0.42, 0.87, 0.25) | pole of the band's plane |
| `seed` | 11 | which stars |

Buffers: `id` is 0 for sky and shadow, 1 for the disk and 2, 3, … for the spheres; `depth` is the
straight-line distance to the first thing seen, infinite for sky and shadow; `motion` is zero.

## What is and is not modelled

Modelled: exact light paths around a Schwarzschild hole for the disk, stars, background and
spheres; every image of the disk up to `orders` crossings; gas on circular Kepler orbits, whose
Doppler shift, beaming and gravitational redshift change the disk's colour and brightness; stars
stretched into arcs near the Einstein ring.

Not modelled: spin; the camera's own velocity (no aberration); light travel time; disk thickness,
self-shadowing and limb darkening; physical flux (brightness and temperature are power laws;
`period` and `relativity` are artistic); gas plunging inside 3 rs; shadows on the spheres; depth
of field; motion vectors.

## Recipes

One still without a film:

```cpp
lk::bh::Config hole;
lk::RenderJob job;
job.cam.pos = lk::orbit(lk::Vec3(0), 30.0f, 0.0f, lk::radians(10.0f));
job.cam.target = lk::Vec3(0);
job.cam.focal_mm = 35;
job.cam_end = job.cam;
job.width = 960; job.height = 540;
job.q.spp = 4;
job.mode = lk::Mode::Final;
job.time = 1.0;  // story time, seconds
lk::Frame frame;
lk::bh::render(hole, job, frame);
lk::write_png("still.png", lk::bh::quick_look(frame.color, 1.0f, 0.18f), false);
```

A hole away from the origin with a moving planet. `renderer()` copies the configuration, so
anything that changes with time is set per frame:

```cpp
lk::bh::Config hole;
hole.center = lk::Vec3(0, 50, 0);
hole.rs = 2.0f;
lk::bh::Sphere planet;
planet.radius = 2.6f;
planet.color = lk::srgb(0.25f, 0.33f, 0.50f);
hole.spheres.push_back(planet);
film.preview_q.denoise = false;  // keeps the stars bright (see the traps)
film.final_q.denoise = false;
film.render = [hole](const lk::RenderJob& job, lk::Frame& frame) {
  lk::bh::Config c = hole;
  float a = 0.25f * (float)job.time;  // story time
  c.spheres[0].centre = c.center + lk::Vec3(36 * std::sin(a), 4.4f, 36 * std::cos(a));
  lk::bh::render(c, job, frame);
};
film.build = [](lk::Scene& s) {  // names for ids 1 and 2 in the driver's measurements
  s.add("disk", lk::Mesh(), lk::Material());
  s.add("planet", lk::Mesh(), lk::Material());
};
```

The lens that makes the shadow a given share of the frame height (asked 0.5, got 0.504):

```cpp
float lens_for_shadow(float share, float dist_world, float rs, float aspect, float sensor_mm = 36) {
  float alpha = (float)lk::bh::shadow_angle(dist_world / rs);  // angular radius of the shadow
  return share * sensor_mm / (2.0f * aspect * std::tan(alpha));
}
```

## Numeric tests

`films/kit/tests/blackhole_test.cpp` runs 29 checks; all pass. The main ones:

- Deflection of a distant ray is 2 rs/b within 0.75% for b from 200 to 5,000 rs.
- Capture and escape split at the critical impact parameter (3√3/2) rs to one part in a million.
- The shadow's radius matches the formula from 2 to 100 rs (error 1e-13 rad).
- The path table agrees with direct integration: radius to 1.3e-4, exit direction to 3.1e-5 rad.
- A light behind the hole renders as an Einstein ring at the predicted radius (36 px).
- The redshift factor matches the closed forms to 5e-13.
- With `relativity` 1 the approaching side is 6.9 times brighter; with 0 the sides match.
- One and four threads give identical bytes in every buffer.

## Speed

Four threads on a 4-core machine shared with other jobs. 1920×1080 at 4 samples (10.4 million
rays) took 3.0 s on a quiet machine and 10.5 s on a busy one; processor time was 1.6 to 1.8 s per
thread, and the test's 3 s target is met on that figure. Quiet: a 480×270 frame at 8 samples
(the preview of a 1080p film) 0.8 s, a 1080p guide frame 0.35 s. The path table takes 0.02 to
0.04 s and 4.7 MB and is rebuilt when the camera's distance changes.

## Limits and traps

- The `Scene` is not drawn. The driver names its measurements by scene objects, so nothing is
  measured without placeholder objects, as in the planet recipe.
- `Config` spells `center`; `Sphere` spells `centre`.
- The kit's denoiser dims the stars: at 960×540 and 4 samples the brightest star fell by 20% and
  the sky's total light by 3.6%; the disk changed by 1.2%.
- `size_px` counts rendered pixels, so stars look larger in a quarter-size preview.
- `quick_look` returns display-encoded pixels: pass `false` as the last argument of `write_png`.
