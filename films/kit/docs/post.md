# post.h: denoising and the look

Namespace `lk::post`; `lk::denoise_frame`, `lk::Look` and `lk::grade_frame` sit directly in `lk`.
Needs `film.h` only.

## What it is for

It takes the renderer's `Frame` to the picture on screen. `denoise_frame` cleans path-tracing noise
out of `frame.color`; `grade_frame` applies a `Look` and returns the display image. Do not use it
for titles or drawing (`gfx2d.h`), or to rescue a render with far too few samples: the denoiser
sees one frame at a time. What the frames around it know is added before it, by `temporal.h`.

## Quick start

`lk::run` plugs both stages in; a film only chooses a look.

```cpp
#include "kit/kit.h"

int main(int argc, char** argv) {
  lk::Film film("post-demo", 480, 270, 24);
  film.build = [](lk::Scene& s) {
    s.add("ground", lk::shape::plane(40, 40), lk::Material::diffuse(lk::Vec3(0.45f)));
    s.add_light(lk::Light::sun(lk::Vec3(-0.4f, -1.0f, -0.5f), lk::Vec3(1), 3.0f));
  };
  film.shot("wide", 1.0, [](const lk::FrameCtx&, lk::Scene&, lk::Camera& cam) {
    cam.pos = lk::Vec3(0, 1.2f, 5);
  });
  lk::Look look;           // the defaults are a finished look
  look.exposure = 0.3f;    // stops
  look.letterbox = 2.39f;
  return lk::run(film, look, argc, argv);  // path tracer, lk::denoise_frame, lk::grade_frame
}
```

## Entry points

- `lk::denoise_frame(ctx, frame)` cleans `frame.color` in place. It does nothing in guide mode or
  when `ctx.q.denoise` is false.
- `lk::grade_frame(look, ctx, frame, display)` fills `display` with sRGB-encoded RGB in 0..1 at
  `ctx.out_w` by `ctx.out_h` (the frame's own size when those are 0). It reads only `frame.color`,
  so it works on cached frames. Grain follows `ctx.seed` and `ctx.f.frame`.

## Order of operations

1. Exposure, a gain of 2^`exposure`.
2. Lens, on scene-linear light: distortion and chromatic aberration, then bloom, halation, streaks
   and vignette. Glows keep the frame's total light.
3. Grade, still scene-linear: white balance, CDL, contrast, saturation, `custom`.
4. Tone curve: scene light of any size to display light in 0..1.
5. sRGB encoding and resampling to the output size, then `custom_display`, then sharpening.
6. Grain, made at output size.
7. Fade, then letterbox, so the bars are exactly black.

Guide mode skips all of it: it only resamples and encodes.

## Look fields

Radii are fractions of the frame height, so preview and final match. Thresholds are scene-linear
luminance after exposure.

| Field | Default | Unit | Sensible range |
|---|---|---|---|
| `exposure` | 0 | stops | -2 to 2 |
| `temperature` | 6500 | kelvin of the light | 4000 warm to 10000 cold |
| `tint` | 0 | -1 green to +1 magenta | -0.3 to 0.3 |
| `slope`, `offset`, `power` | 1, 0, 1 | CDL, `(in * slope + offset) ^ power` | 0.8 to 1.2, ±0.02, 0.8 to 1.2 |
| `contrast` | 1 | steepness about 0.18 | 0.85 flat to 1.3 hard |
| `saturation` | 1 | multiplier | 0 (grey) to 1.4 |
| `custom` | none | function on scene-linear RGB | |
| `tone` | `Tone::AgX` | `None`, `Reinhard`, `Filmic`, `AgX` | table below |
| `custom_display` | none | function on sRGB-encoded RGB | a `.cube` table |
| `bloom` | 0.06 | share of light scattered | 0 to 0.25 |
| `bloom_radius` | 0.012 | tightest of four layers | 0.005 to 0.03 |
| `bloom_threshold` | 0 | only light above it blooms | 0, or 1 to 4 |
| `halation` | 0 | red glow at bright edges | 0.2 to 0.6 |
| `halation_radius` | 0.006 | frame heights | 0.003 to 0.012 |
| `halation_threshold` | 1.0 | luminance | 0.5 to 2 |
| `streaks` | 0 | horizontal streaks | 0.1 to 0.5 |
| `streak_length` | 0.5 | frame widths | 0.2 to 1 |
| `streak_threshold` | 2.0 | luminance | 1 to 8 |
| `halation_tint`, `streak_tint` | (1, 0.28, 0.06), (0.4, 0.62, 1) | RGB | |
| `vignette` | 0.2 | light lost at the corner | 0 to 0.5 |
| `chromatic_aberration` | 0 | corner shift, half diagonals | 0.001 to 0.004 |
| `distortion` | 0 | + barrel, - pincushion | -0.1 to 0.1 |
| `sharpen` | 0.15 | unsharp mask amount | 0 to 0.5 |
| `sharpen_radius` | 1.0 | pixels at 1080 lines | 0.6 to 2 |
| `grain` | 0.02 | RMS at display value 0.5 | 0 to 0.05 |
| `grain_size` | 1.2 | pixels at 1080 lines | 1 to 2.5 |
| `grain_chroma` | 0.25 | 0 shared pattern, 1 per channel | 0 to 0.5 |
| `fade` | 0 | 0 picture, 1 `fade_color` | 0 to 1 |
| `fade_color` | (0, 0, 0) | display RGB | `Vec3(1)` is white |
| `letterbox` | 0 | aspect ratio, 0 off | 1.85, 2.0, 2.39 |

`Look::neutral()` is tone `None` with bloom, vignette, sharpening and grain off; `grade_frame` then
returns exactly `srgb_encode(color)`.

Tone curves, by where they put mid grey (0.18) and a white wall (1.0) in display-linear light:
`AgX` 0.180 and 0.610, and bright colours go to white without changing hue; `Filmic` 0.106 and
0.619, dark and hard, so expose up half a stop; `Reinhard` 0.154 and 0.531, soft; `None` clips
at 1, for graphics and tests.

## Three looks

```cpp
// Clean and neutral: the AgX curve, no lens, no film stock.
lk::Look clean_neutral() {
  lk::Look l;
  l.bloom = 0.02f;
  l.vignette = 0.0f;
  l.grain = 0.0f;
  l.sharpen = 0.1f;
  return l;
}

// Warm and filmic: the Filmic curve lifted back to mid grey, halation, coarse grain.
lk::Look warm_filmic() {
  lk::Look l;
  l.tone = lk::post::Tone::Filmic;
  l.exposure = 0.5f;  // Filmic alone puts 0.18 at 0.106
  l.temperature = 5000;
  l.saturation = 0.9f;
  l.bloom = 0.10f;
  l.halation = 0.3f;
  l.vignette = 0.3f;
  l.grain = 0.035f;
  l.grain_size = 1.6f;
  return l;
}

// Cold and hard: steep contrast, thin colour, blue streaks through the lights.
lk::Look cold_contrast() {
  lk::Look l;
  l.temperature = 8500;
  l.tint = -0.1f;
  l.contrast = 1.25f;
  l.saturation = 0.8f;
  l.bloom = 0.04f;
  l.streaks = 0.2f;
  l.vignette = 0.35f;
  l.sharpen = 0.25f;
  l.grain = 0.015f;
  return l;
}
```

Measured: all three put mid grey at 0.17 to 0.18, and a white wall at 0.61, 0.72 and 0.70.

## Denoiser

`lk::post::denoise(frame, params)` is an edge-avoiding wavelet filter for one frame. It replaces
fireflies using `half_a` and `half_b`, divides colour by `albedo` so texture is not filtered, and
averages each pixel with neighbours that share its `normal` and `depth` plane and differ by no
more than the noise measured from the two halves. Missing buffers are skipped.

`DenoiseParams`: `iterations` 5 (reach 62 pixels), `sigma_l` 3 (brightness tolerance in noise
deviations; higher smooths more), `sigma_z` 1, `firefly` 4 (0 keeps all), `albedo_floor` 0.02.
For other settings set `film.denoise` to a function that calls `lk::post::denoise(frame, params)`.

Three repairs are off by default, so existing films render as before:

- `keep_motion` (pixels, try 3): what travels further than this during the exposure is found from
  `Frame::motion`, kept out of the averages of what stands still, and given back its unfiltered
  samples. It stops the filter from stair-stepping the outline of a motion-blurred object. Give
  those frames more samples, because the streak is no longer cleaned.
- `defocus` (share of a pixel's blur circle, try 0.5): out-of-focus pixels are averaged over that
  share of their own circle of confusion as a last step, which removes the speckle sixteen lens
  samples leave in a large blur. It needs the camera: `lk::post::denoise(frame, params, &cam)`,
  with `ctx.cam` from the `PostCtx`.
- `flat_normal` (agreement between 0 and 1, try 0.85): `Frame::normal` is the shading normal, so
  relief in `Surface::normal` gives every pixel of a rough face its own direction and the filter
  finds few neighbours to average with. With this set, a pixel whose 7 x 7 neighbourhood agrees on
  a direction (the mean of its normals is at least this long) is steered by that mean; edges and
  corners keep their own. On the test's rough wall in shade the default filter leaves half of the
  rendered error and this leaves a quarter. On the wall film's dark brick, bright specks on 4.5%
  of the pixels became none, and the brick's texture, which is in the albedo, stayed.

The test holds it to this on a synthetic render with 25% noise: error falls 7 times, pixel-fine
texture survives, edges of geometry and shadow keep 96% of their contrast, fireflies go.

## Building blocks in `lk::post`

- `gaussian_blur(img, sigma)`: in place, sigma in pixels.
- `resize(img, w, h, Filter::Lanczos3)`: also `Box`, `Tent`, `Mitchell`. Lanczos3 rings beside
  scene-linear highlights.
- `tone_map(tone, c)`: one colour through a curve.
- `lens_effects(img, look)`, `lens_geometry(img, distortion, ca)`: step 2 on an image.
- `ColorPipe(look).apply(c)`: steps 3 and 4 for one colour.
- `fade_in_out(ctx.f, in_seconds, out_seconds)`: the value for `Look::fade` across a shot.
- `grain_field(w, h, size, seed, frame)`: noise with mean 0 and deviation 1.
- `apply_grain(display, look, ctx)`: step 6 on its own, for a film that composes its finish itself.
- `Lut3D`: `load`, `save`, `bake(n, fn)`, `identity(n)`, `apply(c)` for 3D `.cube` tables.
- `histogram(display, bins)`, `waveform(display, w, h)`: scopes.

## Recipes

A look per shot, with a fade in and out on every shot:

```cpp
static lk::GradeFn per_shot_grade() {
  lk::Look day = clean_neutral(), night = cold_contrast();
  return [day, night](const lk::PostCtx& c, const lk::Frame& f, lk::Image& out) {
    lk::Look l = c.f.shot == 1 ? night : day;       // FrameCtx::shot counts from 0
    l.fade = lk::post::fade_in_out(c.f, 0.5, 0.5);  // seconds in, seconds out
    lk::grade_frame(l, c, f, out);
  };
}
```

Set `film.grade = per_shot_grade();` before `lk::run(film, argc, argv)`; `lk::grade_with(look)`
makes a `GradeFn` from one look. A table from a grading tool, and teal in the shadows:

```cpp
static bool add_table_and_custom(lk::Look& look, const std::string& cube_path) {
  lk::post::Lut3D lut;
  if (!lut.load(cube_path)) return false;
  look.custom_display = [lut](lk::Vec3 c) { return lut.apply(c); };
  look.custom = [](lk::Vec3 c) {
    return c + lk::Vec3(0.0f, 0.004f, 0.008f) / (1.0f + 8.0f * lk::luminance(c));
  };
  return true;
}
```

## Speed

Measured at 1920x1080 on a shared four-core machine, four threads, `-O2`. Denoise: 2.4 to 3.3 s
of processor time over three runs, 134 MB of working memory, and 0.8 s of wall time on free
cores (1.7 to 3.8 s on busy ones). Default look: 0.9 s of processor time, 0.3 to 0.5 s wall. A
480x270 preview frame at 1920x1080 output: denoise 0.11 s, default look 0.24 s.

## Finding which step leaves the noise

When part of a finished frame is noisy, do not start with the renderer. Three steps stand between
its samples and the picture (frames sharing samples, this filter, and whatever the film does
after it), and each can leave or bring back noise. Save the colour around each step of
`film.denoise` and look at one crop of all of them:

    film.denoise = [](const PostCtx& c, Frame& f) {
      const char* dir = std::getenv("FILM_STAGES");   // a folder, set for one test still
      if (dir) io::save_png(std::string(dir) + "/1-in.png", f.color);
      post::denoise(c, f, params);
      if (dir) io::save_png(std::string(dir) + "/2-filtered.png", f.color);
      own_repair(c, f);
      if (dir) io::save_png(std::string(dir) + "/3-out.png", f.color);
    };

    FILM_STAGES=renders/_scratch/stages ./films/build/<film> --mode final --frame 41 --png f.png

Noise that is gone in 2 and back in 3 was put back by the film's own step. Noise that is still in
2 was left by the filter, and the cause is then usually in a buffer it steers by: count or save
`f.normal`, `f.albedo`, `f.depth` and `f.motion` the same way. Both faults found like this so far
were of that kind. On the wall film the normal carried the brick's relief (`flat_normal` above).
On the chess film 45 pixels of a board that stands still reported up to 27 pixels of motion,
because the renderer worked motion out from badly conditioned weights on sliver triangles, and
the film gave a band around them its unfiltered samples back; that is repaired in `render.h`. A
frame where nothing moves should hold no motion longer than the camera gives it.

## Limits and traps

- **No filtering across frames.** On a still wall with 25% noise the error fell 9 times, yet two
  denoised frames still differed by 0.015 RMS: flat areas boil. More samples cure it.
- **A rough surface blinds the filter.** `Frame::normal` is the shading normal, so a surface with
  relief in `Surface::normal` gives every pixel its own direction, few neighbours count as the
  same surface and little is averaged. On a brick wall lit only by bounced light the filter took
  the noise of a four-sample frame down by half and left the wall speckled. Set
  `DenoiseParams::flat_normal = 0.85` for such surfaces (above); `films/break` does it in the two
  shots that look into the light. It is not the default: it would change the picture of every
  film that has relief, and it has been measured on flat faces only, not on curved rough ones.
- **Stray samples are only caught when they are bright.** A sample counts as stray when it
  stands `firefly` times above its surroundings plus 0.3. On a dark surface that is a high bar:
  at a level of 0.02 a sample must pass 0.38, nineteen times the surface. The test also runs
  after frames have shared their samples (`temporal.h`), when a stray is a seventh as strong.
- **Halation and streaks need highlights.** With no pixel above their thresholds they change
  nothing; a white wall at 1.0 is not above 1.0.
- **Default bloom has no threshold**, so it softens the whole picture slightly. A
  `bloom_threshold` of 1 confines it to highlights.
- **There is no `film.look`**, whatever `kit.h` says. Pass the look to `lk::run` or set
  `film.grade`.
- `custom` and `custom_display` run on several threads and must not share state.
  `custom_display` gets display values: a table built for log or linear input is wrong here.
- `ColorPipe` leaves exposure out. It holds its own copy of the look's `custom`, so it may outlive
  the `Look` it was built from.
- **Titles belong in `Look::overlay`**, a function that draws on the display image after sharpening
  and before grain, fade and letterbox, so the type carries the picture's grain and fades with it:
  `look.overlay = [card](const lk::PostCtx& c, lk::Image& display) { ... };`. A title drawn after
  `grade_frame` sits on top of the grain. The overlay is never called in guide mode.
- Distortion crops the picture slightly. Output is sRGB only: no HDR, no 1D tables.
