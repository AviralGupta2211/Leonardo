# Film kit architecture

The film kit makes finished video from C++ source. Every pixel and every audio sample comes from
code in this folder; `ffmpeg` is used only to compress and join. It sits beside Leonardo's renderer
and Blender pipeline and changes neither.

Background: [what six videos on this workflow teach](research/00-source-videos.md).

## Layout

```text
films/
  kit/                 the library, header-only C++17, namespace lk
    core.h             math, random numbers, threads, images, colour
    scene.h            meshes, materials, objects, lights, sky, fog, camera, the render contract
    anim.h             easing, keyframe tracks, splines, smooth noise, camera move helpers
    film.h             shots, command line, frame loop, encoder, frame cache, measurements
    render.h           ray tracing: acceleration, materials, lights, path tracer, guide renderer
    post.h             denoiser and the look: tone curve, bloom, lens, grain, resampling
    audio.h            synthesis, mixing, loudness, WAV
    rigid.h            rigid bodies, particles, destruction
    fluid.h            shallow water, ocean, smoke
    blackhole.h        curved-space ray tracing
    proc.h             noise, signed distance shapes, terrain, clouds, procedural materials
    gfx2d.h            2D drawing, type, titles, overlays
    rig.h              skeletons, inverse kinematics, mannequins
    io.h, json.h       models, images, environment maps, EXR, JSON
    check.h            expectations a shot must meet, evaluated on measured frames
    kit.h              includes everything and provides lk::run
    tests/             one test program per module
    docs/              one reference page per module
  tools/               review tools: contact sheets, cut check, sound check
  research/            research notes with sources
  <film>/film.cpp      one program per film
```

## Conventions

- Right-handed world, +Y up, metres, seconds. Angles are radians, except lens and shutter values,
  which use the units a camera crew uses (millimetres, f-stops, shutter degrees).
- Colour is scene-linear with Rec.709 primaries until the look is applied. `srgb()` and `hex()`
  convert colours picked by eye.
- Images are row-major with the origin at the top-left and pixel centres at +0.5.
- Triangles are counter-clockwise seen from outside.
- **A frame depends only on its inputs.** Randomness comes from `rng_for(seed, frame, pixel,
  sample)` or `hash4`, never from the clock or thread order. A shot rendered alone is identical to
  the same shot in a full run, on any number of threads.
- **Any frame can be computed on its own.** Animation is a function of time with no state carried
  between frames. A simulation runs once in `Film::build`, stores every step, and is looked up.
- No dependencies beyond the C++17 standard library and POSIX `popen`. `ffmpeg` is called as a
  program for encoding and for decoding foreign image formats.
- Portable code: Linux and macOS, x86-64 and ARM. No intrinsics without a plain fallback.

## How a frame is made

1. `Film::run` reads the command line and lays out the shot table.
2. For each frame the scene is evaluated twice, at shutter close and shutter open, by calling
   `film.animate` and then the shot's own function. The first pass fills `Object::xf_end` and
   `RenderJob::cam_end`, which gives motion blur for everything that moves, the camera included.
3. `film.render(job, frame)` fills a `Frame`: colour, two half-sample images, albedo, normal, depth,
   object id and motion.
4. `film.denoise` cleans `frame.color` in place. In final mode the result is cached as half floats.
5. `film.grade` applies the look and returns display-encoded RGB.
6. The driver measures the frame (exposure percentiles, clipping, each named object's area and box
   on screen), writes one line to `metrics-shot-NN.jsonl`, dithers to 8 bits and pipes to `ffmpeg`.
7. When every shot has a file they are joined, and `film.score` supplies the soundtrack.

Three modes share the same scene code:

| Mode | Purpose | Output |
|---|---|---|
| `guide` | Motion guide for a video model, or a blocking pass | Full size, flat colour per object from `Object::guide_color`, no text, no grain, no blur, silent |
| `preview` | Judge light, staging and timing quickly | Quarter size, few samples, full look, sound |
| `final` | The finished film | Full size, full samples, cached linear frames, sound |

## Contracts between modules

- `render.h` provides `void lk::render_frame(const RenderJob&, Frame&)` and must fill every buffer
  in `Frame`. In guide mode `Frame::color` holds the flat colours in linear form, so that the sRGB
  encoding returns exactly the colours in the key.
- `post.h` provides `void lk::denoise_frame(const PostCtx&, Frame&)`, a `struct Look`, and
  `void lk::grade_frame(const Look&, const PostCtx&, const Frame&, Image& display)`. A grade must
  work when only `Frame::color` is filled, because re-grading reads frames back from the cache.
- `audio.h` writes a WAV at 48 kHz. A film sets `film.score` to a function that renders the whole
  soundtrack to a given path. Cues are placed in seconds of film time, so they stay on their frame.
- Simulations write plain data the scene model already understands: object transforms per frame,
  or a `Mesh` per frame with its `version` bumped.
- `check.h` reads the `metrics-shot-NN.jsonl` and `timeline.json` files. It does not link the
  renderer.
- A film may replace any stage: `film.render`, `film.denoise`, `film.grade`.

## Rules for module authors

- One header per module in `kit/`, everything `inline`, everything in `namespace lk` (private
  helpers in a nested namespace named after the module). Include only `core.h`, `scene.h`, `anim.h`
  and the standard library unless the table above says otherwise.
- A test program `kit/tests/<module>_test.cpp` that checks numbers, not only that the code runs.
  It prints one line per check and returns non-zero if any fails. Keep it under ten seconds.
- A reference page `kit/docs/<module>.md`: what it is for, the interface with one example per main
  use, recipes, measured speed, and limits stated plainly.
- Look at what you make. Render a small image and view it before claiming it works.
- Compile clean with `g++ -std=c++17 -O2 -Wall -Wextra -pthread -I films`.

## Build

```bash
cd films
g++ -std=c++17 -O3 -march=native -pthread -I. my-film/film.cpp -o build/my-film
./build/my-film --list
./build/my-film --mode preview
```
