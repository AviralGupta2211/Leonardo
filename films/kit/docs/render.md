# render.h: the renderer

Namespace `lk::rt`; the entry point `lk::render_frame` sits in `lk`. Needs `scene.h`, `sketch.h`
and the standard library. Every final and preview frame of a film goes through it, and so does
guide mode.

## What it is for

`render_frame` turns a `RenderJob` (a `Scene`, two cameras, a size, a `Quality`) into a `Frame`:
colour, two half-sample images for the denoiser, albedo, normal, depth, object id and motion. It is
a path tracer: it follows light the way a camera receives it, so soft shadows, bounce light,
reflections, glass, depth of field and motion blur all come from the same few rules and need no
per-shot tricks. The price is noise, which falls as samples rise and which `post.h` removes.

The same job gives the same bytes on any number of threads, and a frame depends on nothing but
the job.

## The interface

```cpp
#include "kit/render.h"

lk::RenderJob job;
job.scene = &scene;
job.cam = job.cam_end = cam;          // cam_end differs when the camera moves during the exposure
job.width = 480; job.height = 270;
job.mode = lk::Mode::Final;           // Guide, Preview and Final; Preview and Final differ only in Quality
job.q.spp = 32;
lk::Frame f;
lk::render_frame(job, f);
lk::write_png("look.png", f.color);   // scene-linear; write_png applies the sRGB curve
```

A film does not call this itself: `film.render` is set to `lk::render_frame` by `kit.h`.

`lk::rt::settings()` holds the switches that are not part of `Quality`:

| Field | Default | Meaning |
|---|---|---|
| `guide_style` | `Shaded` | `Shaded`: key colour times a gentle form shading and a shadow, exactly as `sketch.h` draws it. `Flat`: the key colour alone, one ray per pixel, so the sRGB encoding gives back the key bytes |
| `flat_aa` | `false` | Flat guides blend edges with a 2 x 2 grid (edge pixels are then mixtures of keys) |
| `caustics` | `false` | `false`: shadow rays pass through solid glass, dimmed by its Fresnel loss and tint, and glass does not focus light. `true`: glass blocks shadow rays and focused light is found by chance (very noisy) |
| `filter_width` | `1.5` | Width in pixels of the Blackman-Harris pixel filter |
| `filter_glossy` | `0.25` | Least roughness of a surface met after a diffuse bounce |
| `firefly` | `0.1` | See "Bright specks" below. `0` hands back every sample where it fell |
| `cache_triangles` | 30 million | Mesh trees kept between frames |

`lk::rt::clear_cache()` drops the cached mesh trees; `lk::rt::cache_size()` counts them.

### What the scene fields do here

- **Meshes and objects.** One tree per `Mesh`, built with a binned surface-area heuristic and kept
  between frames for as long as the same `shared_ptr<Mesh>` has the same `version`. Change vertices
  and bump `version`, or the old tree is used. Objects are instances: a thousand objects sharing a
  mesh cost one tree. `xf` to `xf_end` gives motion blur. `visible`, `camera_visible` and
  `casts_shadow` do what `scene.h` says.
- **Materials.** Layers from the top: clearcoat; then metal or dielectric by `metallic`; the
  dielectric is glass by `transmission`, or a specular coat over diffuse with `sheen`. Each layer
  passes down what the one above did not reflect, so a white surface returns the light it
  receives: within 0.3% in a white furnace, 0.6% for rough glass. `opacity` lets rays straight
  through. `thin` glass is a pane: no bending, no absorption, tinted by `base_color`. Solid glass
  bends light and absorbs by `transmission_color` per metre. `two_sided = false` removes back
  faces for every ray, shadow rays included. `emission` makes the object a light that other
  surfaces sample. `shader` runs at every hit.
- **Lights.** Units as in `scene.h`. A sun of irradiance E on Lambert ground of albedo a at angle t
  gives a E cos(t) / pi. `radius` gives soft shadows. `visible` shows the emitting shape to the
  camera; reflections always show it. A light's shape never blocks rays.
- **Sky.** All six kinds light the scene and are sampled in proportion to brightness. `Map` builds
  its table at the map's own size up to 2048 x 1024, so a sun a few texels wide is aimed at
  directly. `Physical` is the Preetham daylight model with a separate sun disc of irradiance about
  3 at midday. `camera_visible = false` shows `backdrop` behind everything.
- **Fog.** Absorption and single scattering from every light, with height falloff and
  anisotropy. Lamps make visible beams and shadow shafts.
- **Implicit.** Sphere traced with the step rule of `sketch.h`; ids count after the objects.
- **Volume.** Delta tracking with multiple scattering, lit by every light; `emission` glows.
- **Camera.** `Camera::ray` as given, with a round or polygonal (`blades`) aperture, `squeeze`,
  `shift` and `roll`. `cam` to `cam_end` blurs camera moves.

### What comes back

| Buffer | Content |
|---|---|
| `color` | Mean of all samples, scene-linear |
| `half_a`, `half_b` | Means of the even and the odd samples; their mean is `color` |
| `albedo`, `normal` | Base colour and shading normal at the first surface, averaged over the samples (so edges and motion blur are soft in them too). Sky pixels hold the sky colour and a zero normal |
| `depth`, `id`, `motion` | From one ray through the pixel centre at shutter open. Depth is distance along that ray, INF for sky. Id is object index + 1, implicit surfaces after the objects, 0 for sky. Motion is where the surface point is at shutter open minus where it is at shutter close, in pixels. The point is taken from the ray wherever the hit's weights within its triangle disagree with it, as they do on slivers |
| `seconds`, `rays` | Wall time and rays traced |

## Recipes

**Preview.** `film.h`'s preset (quarter size, 8 samples, depth 4) is right for judging light and
staging. For blocking only, switch off `q.motion_blur` and `q.depth_of_field`.

**Final frames, to be denoised.** Starting points, judged from the test room and the 48-sample
test pictures, not from a study of finished shots:

| Shot | `spp` | `max_depth` |
|---|---|---|
| Daylight exterior, sun and sky | 16 | 4 |
| Interior lit by lamps and bounce light; glossy floors; fog | 32 | 6 |
| Smoke, heavy depth of field with small bright highlights, light mostly from emitting meshes | 48 to 64 | 6 (12 for dense white smoke) |
| A lot of glass seen through glass | 32 | 10 |

Leave `clamp_indirect` at 12. If a denoised frame still shows specks, lower it before raising
samples. It darkens bounce light a little: at 2 the test room lost 1.2% of its light.

**Adaptive sampling** pays only with a high ceiling: `q.adaptive = true; q.spp = 96;
q.min_spp = 16; q.noise_target = 0.05f;`. The target is the error of a single pixel before
denoising. With the default target of 0.02 nothing stopped early at 64 samples or fewer in the
test scenes, so with `spp = 32` and the default target it saves nothing.

**Samples where blur mixes two things.** `q.streak = 4` gives four times the samples to the
pixels that motion blur or a lens out of focus mixed from two surfaces moving against each
other, and to objects in flight; `q.streak_px` is the shortest streak that counts (2 pixels).
`temporal::mark_trails` chooses the pixels, so read `temporal.md`. A film that sets
`film.temporal.radius` gets this by itself. It needs `motion_blur`, and every other pixel keeps
its bytes.

**Choosing lights.** Key and fill from `Light::quad`, `disk`, `point`, `spot` or `sun`: these are
sampled exactly. An emitting mesh is right for things seen in shot (a neon tube, a screen). As the
only light it is noisier than a quad of the same size, because points on it are chosen by area
whichever way they face: the neon ring in the test pictures was visibly grainy. A flame in a
`Volume` lights its surroundings with the right amount of light but with speckle, because that
light is found by chance: put a point light inside it and lower the volume's `emission` to match.

**Guide mode.**

```cpp
scene["car"].guide_color = {0.9f, 0.1f, 0.1f};           // display-referred key colour
lk::rt::settings().guide_style = lk::rt::GuideStyle::Flat;
job.mode = lk::Mode::Guide;
```

**Glass that focuses light** (a lens, a glass of water on a table): `lk::rt::settings().caustics =
true`, 256 samples or more, and expect noise.

## Bright specks

Light that leaves a lamp, glances off something shiny and lands on a matt wall is found only when
the wall's own bounce happens to hit the lamp's reflection: about one sample in 2,000 in the test
room, and that sample is as bright as the lamp. At 32 samples such a sample is a white dot; the
dots fade only near 256 samples. They carry real light: clamping them away at 2 takes 1.2% of the
room's light with them.

`render.h` keeps the light and moves it. Only light that reaches the camera by way of a matt
bounce and at least one more bounce is eligible, and that light is smooth nearly everywhere. One
sample of it may raise its pixel by at most `settings().firefly` (a tenth) of the pixel's own
level. The rest is spread over the nearby pixels of the same object with a tent 9 to 25 pixels
wide. The total light in the frame is unchanged. The allowance grows with the sample count, so
the share shrinks as samples rise and the converged picture is the one the plain estimator gives.

Measured on the room, as the share of pixels more than 0.12 above the median of their neighbours
(the same room without the metal ball measures 0.14%):

| Samples | Before | After |
|---|---|---|
| 16 | not measured | 0.36% |
| 32 | 1.74% | 0.20% |
| 48 | not measured | 0.17% |

The mean level at 32 samples is 0.3138 before and after. At 256 samples the pictures with and
without sharing have the same mean (0.31356) and, after a 7 x 7 blur, differ by 0.0007 at the
99th percentile and by 0.0017 at most.

## Measured speed

Machine: 4 cores, shared with other jobs throughout (load average 12 to 15). Wall times on it
were four to seven times longer than the work needs, so the table gives processor seconds divided
by 4. That is an estimate of the wall time on four free cores, not a measurement of one. The wall
time actually seen is in brackets. Scene: the test room (six walls of 32,768 triangles each, a
glass ball, a metal ball, a box, one quad light; 6.6 rays per sample), `max_depth` 6, built with
`-O3 -march=native -ffp-contract=off`, 4 threads.

| Frame | 16 samples | 32 samples | 64 samples |
|---|---|---|---|
| 1280 x 536 | 12.6 s (53 s) | 24.6 s (110 s) | 45.8 s (194 s) |
| 1920 x 804 | 26.1 s (144 s) | about 52 s, not run | about 105 s, not run |

The two entries marked "not run" are the 16-sample figure times 2 and times 4. Each of the others
is one run, and they differ by up to 10% in cost per sample, which is the spread to allow for.

Every run cost 4.2 to 4.6 processor microseconds per pixel and sample, so time is proportional to
pixels times samples: about 1.1 microseconds times width times height times samples on four free
cores.

The room at 960 x 540, 16 samples: 8.7 s by the same estimate (34.8 processor seconds; 51 s and
60 s of wall time in two runs), 1.57 million rays per processor second. The target of 8 seconds
was not confirmed on this machine.

Other kinds of scene were timed only as 240 x 135 tiles at 48 samples on 2 threads, wall time on
the loaded machine: a sunlit stage 2.6 s, fog with a spotlight 1.7 s, an implicit gyroid 2.5 s,
smoke at `max_depth` 12 3.6 s. The room needs about 3.3 s for such a tile on two free cores by the
table's estimate, so these cost about as much per sample as the room or less. They hold little
geometry. For a real shot, time one frame at quarter size and multiply by 16.

A mesh tree of 500,000 triangles builds in 0.35 to 0.37 s (wall time on the loaded machine, 4
threads); it is built once and reused while the mesh is unchanged. The tree over the objects is
rebuilt every frame; its cost was not measured on its own.

## Limits

- Glass does not focus light unless `caustics` is on, and then it is noisy. Light reflected by
  glass onto matt surfaces is left out when `caustics` is off.
- Thin glass is never frosted: `roughness` is ignored when `thin` is set. Rough solid glass
  ignores microfacet shadowing on the outgoing side: energy is kept (0.6% low in the furnace) but
  the spread of light at grazing angles is approximate. One glass inside another is treated as
  one medium.
- Fog scatters light once. Light that would bounce around inside fog is missing, so thick fog is
  darker than it should be. Fog ends at twice the scene's size along rays that leave the scene.
- Light emitted by a `Volume`, and emission that only a material's `shader` produces, are found by
  chance, not sampled: they show correctly to the camera but light their surroundings noisily.
- `Volume::density_max` must really bound the density, or the smoke comes out too thin.
- An implicit surface gives up after 512 steps, so a ray that skims a large flat one for a long
  way can pass through. Shadows of transparent implicit surfaces are a flat 85%. Motion vectors of
  implicit surfaces follow the camera only.
- Motion blur moves objects in a straight line between `xf` and `xf_end`; a fast spin shrinks
  slightly mid-exposure. A mesh that changes shape between frames is not blurred.
- More than 64 lights are chosen evenly instead of by brightness, which is noisier.
- The polygonal aperture has straight blades and no rotation control. `squeeze` narrows the
  aperture; it does not change the field of view.
- Emitting meshes with a great many triangles facing every way (a torus, a sphere) waste half
  their samples on the far side.
- Sharing bright samples moves light up to 12 pixels within one object. It stops at object
  boundaries but not at creases inside one mesh or at edges seen in a mirror, where it can soften
  bounce light slightly at low sample counts. Pixels that show sky or smoke first are left as
  sampled, so specks inside smoke remain. `settings().firefly = 0` switches sharing off.
- Sample patterns repeat after 65,536 samples per pixel.
- Cross-compiler byte equality needs `-ffp-contract=off`, which the film Makefile sets.

## Tests

`kit/tests/render_test.cpp`, 86 checks in about 6 seconds: tree traversal against brute force and
against `lk::sketch`; the tree cache; a white furnace for 12 materials; every light kind against
its closed form; every sky kind; byte equality on 1 and 4 threads with every feature switched on;
Flat guide keys exact and Shaded guide equal to `lk::sketch`; id, depth, motion, albedo and normal
on a known scene; the motion of a floor cut into 20,000 slivers against the same floor as one
triangle, under a sliding camera and as a sliding object (the weights of a hit in a triangle a thousand times longer than wide put the point up to
27 pixels off in the chess film, and everything that reads motion then took a still board for a
moving one); fog transmittance, single scattering and anisotropy against the integral; smoke
by delta tracking; an implicit sphere against a mesh sphere; opacity, thin and tinted glass;
motion blur of an object and of the camera; depth of field, blades and squeeze; adaptive sampling;
and that sharing bright samples keeps the frame's total light.
