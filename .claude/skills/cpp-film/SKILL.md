---
name: cpp-film
description: Make a film, shot, title sequence, simulation or motion guide by writing C++ with the film kit under films/. Use when asked to render video from code, direct a code-written film, build a grey-box motion guide for a video model, or review and fix a film made this way.
---

# Films written in C++

`films/` holds a film kit: a header-only C++17 library (`films/kit`, namespace `lk`) with a path
tracer, frames that share their samples, a denoiser, a lens and grade, rigid bodies and masonry,
water, a black hole, procedural worlds,
mannequins, camera craft, 2D type and synthesized sound. A film is one program,
`films/<name>/film.cpp`. It needs a C++ compiler and the `ffmpeg` command, nothing else. There is
no GPU in the loop: everything runs on the CPU, so budget is the constraint that shapes every
choice below.

If `films/kit/kit.h` is not in the working tree, this skill does not apply. Say so and stop.

Read `films/ARCHITECTURE.md` once (units, exposure, what a frame is). Then start from
`films/template/film.cpp`, which is the whole method in 150 lines.

## Two jobs, one program

| Job | Mode | What comes out |
|---|---|---|
| Code is the film | `--mode final` | Finished frames with lens, grade, grain and sound. |
| Code is the storyboard | `--mode guide` | Flat key colours, no text, no fades, silent: a motion guide a video model follows for timing, framing and camera, while a reference image and a prompt supply the look. |

Use the first for what code draws well: hard surfaces, glass, metal, stone, water seen from above,
space, light, type, anything whose motion is physics or geometry. Use the second whenever the
picture needs people, faces, cloth, hair, animals or plants up close. Code-drawn people are the
weak point of every film made this way; keep them small, backlit or out of the frame, or hand the
shot to a video model with a guide. The video-model half of that job (reference pictures, prompts,
takes, the finish) belongs to the `draft-to-film` skill and the tools under `previs/`.

## The loop

The order matters. Each step is cheap compared with the one after it, so faults are caught where
they cost least.

1. **Write the shot list before any code.** One row per shot: length in seconds, shot size, lens,
   camera move, light, what the viewer should feel, sound. 24 frames a second. Shots of 2 to 6
   seconds. One idea per shot. Decide the story times that picture and sound share (the hit, the
   stop, the cut) and give them names.
2. **Copy the template.** `cp -r films/template films/<name>`, rename the film in `Film film(...)`.
   Put shot lengths and shared times at the top as constants. Never type a time twice.
3. **Build the world in metres**, +Y up. Name every object a check or a guide should know about and
   give it a guide colour from a fixed key (red hero, blue second subject, yellow prop, grey
   ground, and keep that key for the whole film). Objects that share a name are measured as one,
   and a check can name a pattern (`"brick.*"`), so a wall of 300 bricks can be one subject.
   Shapes, materials, lights and the camera's fields are listed in `films/kit/scene.h` itself;
   a surface is textured by giving its material a `shader` function.
4. **Make motion a function of story time.** `film.animate` and each shot's camera function get the
   time and must return the same answer whenever they are asked. Run simulations once in
   `film.build` and store them, so any frame can be rendered on its own and a changed shot does not
   disturb the others. A shot can run slower than the story: `.rate(0.25)` plays it at quarter
   speed and `.story(t)` sets the story time its first frame shows. Sound follows film time.
5. **State expectations before rendering** with `lk::check::expect()`: how big the subject is, where
   it sits, which way it moves, how fast the camera travels, that no frame is black or clipped.
   `films/kit/docs/check.md` lists them all.
6. **Build and read the shot list.**
   `make -C films film NAME=<name>` then `./films/build/<name> --list`.
7. **Guide pass.** `--mode guide --check`. Look at a contact sheet. Fix timing, framing and screen
   direction here, where a frame costs a fraction of a second.
8. **Stills for the look.** `--stills 2` renders two full-quality frames per shot. Judge light,
   material, exposure and focus on these, at full size. Change one thing at a time. Add
   `--temporal 0` while the look is still moving: once frames share samples (step 10) a lone
   still renders its neighbours too and costs seven frames.
9. **Preview with sound.** `--mode preview --check` (quarter-size render, full-size file, sound on).
   Then `python3 films/tools/review.py renders/<name> --mode preview`.
10. **Final.** Render at full size and set `film.temporal.radius = 3`: every final frame then also
    uses the samples of the three frames on each side of it. That removes the boiling a denoiser
    leaves when it sees one frame at a time, and over a shot it costs no extra renders
    (`films/kit/docs/temporal.md`). Before it starts, say what this source is: raise
    `film.scene_revision` if a rendered frame can differ from the last final (`film.grade_revision`
    if only the look can), run `make -C films revisions`, and put the line it prints into
    `films/<name>/REVISION`. Then `--mode final --resume --keep-cache`, in the background,
    logged to a file. Redo one shot with `--shot N`; change only the look with `--regrade` (no
    rendering). `--resume` keeps a shot only if this build would save it under the same
    description (kit revision, scene revision, seed, lens, quality, set environment variables);
    any other shot is rendered again and replaces its saved frames, so send a new version of an
    accepted film to another folder with `--out`.
11. **Review the final as a stranger would.** Contact sheet, cut sheet (`--cuts 3`), the sound
    report, and native-size crops of the subject in three frames in a row. `review.py` must pass,
    and its stability table must show no patch over the limit. Then give stills to a reviewer that has not seen the code or the shot
    list and ask for a list of defects, not a score. Fix the worst first. Stop when a round finds
    nothing a viewer would notice in motion, or when two rounds in a row change nothing measurable.
12. **Hand over** the video, the contact sheet, and a README beside the film with the shot list,
    the look and why, the costs, and a plain list of what is still wrong.

## Rules that keep quality up

- **Measure the frame; do not trust an impression of it.** Every run writes
  `metrics-shot-NN.jsonl` with exposure, camera and the screen box of every named object. Gate on
  those numbers. A model looking at a small sheet misses more than half of planted defects.
- **Look at native-size crops.** A contact sheet shows composition and continuity. Noise,
  stair-stepped edges, speckles and banding only show at one screen pixel per image pixel:
  `contact_sheet.py --at N --crop X,Y,W,H`.
- **Judge noise in motion, on the subject.** Take the same native-size crop from three frames in
  a row and flip between them. Noise that looks like fine grain in one frame boils when it
  changes every frame, and a shimmer figure averaged over the whole frame hides it behind a
  quiet background. Two films here passed a review made of contact sheets and a frame mean and
  were turned down on first viewing for exactly this. `flicker.py` reports the worst patch of
  the picture for that reason.
- **Render the final at full size.** Rendering at two thirds and enlarging softens every edge
  and every texture, and it is the first thing a viewer sees. Save time with shared samples and
  a lower sample count, not with fewer pixels.
- **Exposure convention.** A white diffuse surface facing the key renders as about 1.0; mid grey is
  0.18. `cine::sun_sky`, `cine::three_point` and `cine::set_irradiance` set lights to that level.
  Ride exposure per shot with `Look::exposure`, in stops, as an operator would.
- **One look for the whole film**, in one `lk::Look`, changed per shot only by exposure and fades.
- **Camera moves like a heavy object.** Solve a start position once, derive every frame from it
  with `cine::push_in` (`push_in_on` for a subject off centre), `truck`, `arc`, `crane`,
  `rack_focus`. Constant speed or eased, never a jump. Leave room in front of a moving subject.
  Keep the subject on the same side of the line across a cut. Vary shot size across cuts (wide,
  full, close), not just angle.
- **Never fade fully to black at either end** if the film may be cut into a reel.
- **Titles go in `Look::overlay`**, a function that draws on the graded picture before the grain,
  so the type carries the picture's grain, fades with it, stays sharp on a quarter-size preview and
  never reaches a guide. See `films/kit/docs/post.md` and `gfx2d.md`.
- **The cut is half the film.** Change shot size across a cut, cut on movement, and let the sound
  lead or trail the picture by a few frames. A film that is only well rendered reads as a demo.
- **Sound is part of the film.** Synthesize it from the same story times, in `film.score`. Exactly
  as long as the picture. A bed, the events, one or two tones; send some of each to the shared
  reverb; let the mixer normalise to -14 LUFS.
- **Same bytes for the same inputs.** Random numbers come from `lk::rng_for(seed, frame, ...)`, never from the clock.
  Build with `-ffp-contract=off` (the Makefile does) so compilers agree.
- **Do not edit other people's renderers.** Work only under `films/`. Scratch files go under
  `renders/`, which git ignores.

## Budget on four CPU cores

Measured on a 4-core cloud machine at 1920x804:

| Kind of frame | Setting | Seconds a frame |
|---|---|---|
| Guide | full size, flat colour | 0.5 to 2 |
| Preview | quarter size, 8 samples | 0.3 to 1.5 |
| Black hole, no denoiser | 9 samples | 2.2 to 3 |
| Ocean at dawn | 16 samples, denoised | 5 to 6.5 |
| Glass and brass close-up | full size, 16 samples, three frames each side, denoised | 9 to 22 |
| Brick wall and yard, wide | full size, 4 samples, three frames each side, denoised | 5 to 15 |
| The same wall bursting in slow motion | the same, with blur drawn four times over | 42 to 72 |
| A new look from saved frames | `--regrade` | 0.25 |

So a 10-second film is 240 frames and a quarter of an hour to two hours. Before a final, render
`--stills 1` and multiply the seconds per frame by the frame count; a shot where most of the
picture is in flight or out of focus costs three to four times its still frames, because blur is
the one thing frames cannot share. Ways to buy time, best first: let frames share samples and cut
the samples to match (16 where glass and metal fill the frame, 4 on matt surfaces in sunlight);
keep shots short; lower `film.temporal.streak` where blur covers most of the picture; raise
samples only on the frames that need them (wrap `film.render` and change `job.q.spp`); `--resume`
after any stop. Do not buy time by rendering below full size: the enlargement softens every edge,
and the first viewer of two films made that way called them degraded. Subagents on the same
machine share the same cores: rendering two films at once takes as long as one after the other.

## Module map

Each module has a reference page in `films/kit/docs/` with a quick start, the interface, measured
numbers and a list of limits. Read the page before using the module.

| Need | Header | Namespace | Page |
|---|---|---|---|
| Film, shots, modes, cache, encode | `film.h` | `lk` | `films/ARCHITECTURE.md` |
| Meshes, materials, lights, camera | `scene.h` | `lk`, `lk::shape` | `films/ARCHITECTURE.md` |
| Easing, tracks, splines | `anim.h` | `lk`, `lk::ease` | header comments |
| Path tracing, sky, fog, volumes | `render.h` | `lk::rt` | `render.md` |
| Frames that share their samples | `temporal.h` | `lk::temporal` | `temporal.md` |
| Denoise, lens, grade, grain | `post.h` | `lk::post`, `lk::Look` | `post.md` |
| Framing, lenses, moves, light rigs | `cine.h` | `lk::cine` | `cine.md` |
| Expectations on measured frames | `check.h` | `lk::check` | `check.md` |
| Synthesized sound and mixing | `audio.h` | `lk::audio` | `audio.md` |
| Rigid bodies, stacking, breaking, bonded masonry | `rigid.h` | `lk::rigid` | `rigid.md` |
| Ocean, particles, smoke | `fluid.h` | `lk::fluid` | `fluid.md` |
| Black hole with bent light | `blackhole.h` | `lk::bh` | `blackhole.md` |
| Noise, terrain, scatter, clouds, stars | `proc.h` | `lk::noise`, `lk::sdf`, `lk::proc` | `proc.md` |
| Mannequins, walk cycles, vehicles | `rig.h` | `lk::rig` | `rig.md` |
| Type, shapes, title cards | `gfx2d.h` | `lk::g2d` | `gfx2d.md` |
| PNG, EXR, OBJ, PLY, glTF, WAV | `io.h` | `lk::io` | `io.md` |

`#include "kit/kit.h"` brings all of it, and `lk::run(film, look, argc, argv)` wires the path
tracer, the denoiser, the look and `--check` into the film.

## Commands

```text
make -C films film NAME=<name>      build films/<name>/film.cpp into films/build/<name>
make -C films test                  build and run every kit test
make -C films revisions             is each film's source the one its REVISION file records?

./films/build/<name> --list                      the shot list
                     --mode guide|preview|final
                     --check                     judge the film's expectations after the run
                     --shot 2 | 2,4-5 | name     only these shots (numbered from 1)
                     --frame N --png out.png     one film frame
                     --stills K                  K full-quality stills per shot
                     --resume                    keep the shots on disk that this build would make the same
                     --regrade                   new look from cached frames, no rendering
                     --temporal N                frames on each side that share samples (0 is off)
                     --res WxH --scale S --spp N --threads N --out DIR --no-audio

python3 films/tools/review.py renders/<name> --mode preview    probe, cuts, flicker, sound, one report
python3 films/tools/contact_sheet.py FILM.mp4 --per-shot 3 | --cuts 3 | --at N --crop X,Y,W,H
python3 films/tools/probe.py FILM.mp4 --audio required
python3 films/tools/sound.py FILM.mp4 --target-lufs -14
python3 films/tools/flicker.py FILM.mp4
python3 films/tools/compare.py A B                    what changed between two renders
```

Output lands in `renders/<name>/<mode>/`: the joined film, one file per shot, `timeline.json`,
`shotlist.md`, the per-frame metrics, `check.md` and the soundtrack.

## Rules for a motion guide

A guide is read by a video model, not by a person.

- Flat key colours on simple shapes; the same colour means the same thing in every shot.
- No text, no titles, no fades, no grain, no sound. Guide mode already skips the grade.
- 1080 lines, 24 frames a second, one clip per shot or per beat, each within the model's length
  limit (about 15 seconds for current reference-to-video models; check before rendering).
- The guide carries timing, framing, camera path and staging. The look comes from a reference
  image and the prompt. Do not light or texture a guide: a guide that looks finished is copied
  with its faults.
- Send the guide together with one finished picture per shot. In this project's tests that made
  the model follow the guide almost frame for frame.
- Tell the model what the colours stand for, in the prompt, in the same words every time. Do not
  name anything that is off screen, or the model draws it; say only where its light comes from.
- A stiff figure in the guide gives a stiff person. For walking, running and acting use recorded
  human movement (the `previs/` tools hold a set), not a procedural cycle.

## Faults you will meet

| What you see | Cause | What to do |
|---|---|---|
| Single bright pixels that change every frame | A small bright light found only by reflection | Leave `rt::settings().firefly` on, set `final_q.clamp_indirect`, enlarge the light, or raise samples on those frames |
| The subject boils or crawls in motion though each still looks clean | Each frame was denoised alone, so what the denoiser could not resolve changes every frame | `film.temporal.radius = 3`, then `flicker.py`: the worst patch must be under 4 |
| Stair-stepped, ragged or speckled edges on fast objects | Too few samples where blur mixes two surfaces, and the denoiser cannot tell blur from noise | With `film.temporal.radius` set the kit finds those pixels, draws them again (`film.temporal.streak` times the samples) and smooths the blur. Without it: `post::DenoiseParams::keep_motion = 3` and three times the samples on those frames |
| Speckled or waxy out-of-focus areas | Too few lens samples for a large blur | `post::DenoiseParams::defocus = 0.5`, or stop down a little. What moves while out of focus is covered by the row above |
| The sun lights the scene but is not in the picture | `cine::sun_sky` uses a gradient sky with no disc | Put fog between the lens and the sun, or add a small visible light where the sun should be |
| Stars or fine sparkle dimmed | Denoiser on a render that had no noise | Set `film.denoise` to a function that does nothing |
| Flicker report fails on a preview | Eight-sample grain reads as shimmer | Judge flicker on the final or on stills, not on previews |
| Shimmer over the limit at the same level in every shot of a final | The look's grain, not the render: 0.02 is heavy on a bright picture | Build with the grain at 0, `--regrade`, measure again. If that is steady, lower the grain (0.009 to 0.012 on bright pictures) and `--regrade`; more samples will not help |
| Shimmer over the limit only in a shot whose camera pans or tilts over brick, gravel or foliage | Fine texture sliding a pixel or two a frame: `flicker.py` takes slow movement for stillness and counts the sliding grain as wobble | Take the worst patch from three frames in a row at full size. If the surface is the same in all three, say so in the film's README with the numbers and leave the review failing; do not raise the limit. If it crawls, it is noise: see the rows above |
| Fine bright speckle on a rough surface in shade, which the denoiser leaves | The filter steers by the shading normal: relief in `Surface::normal` gives every pixel its own direction, so few neighbours count as the same surface | `post::DenoiseParams::flat_normal = 0.85` in `film.denoise`: each pixel of a flat face is steered by the mean normal around it (`films/break` does it in two shots). Texture is in the albedo and stays |
| Grain in a band or patch of a surface that is clean beside it, in a shot where nothing there moves | A step after the filter gave those pixels their unfiltered samples back, because something reported them as moving (`keep_motion`, the blur marking, or a film's own repair) | Save `f.color` before and after each step of `film.denoise` and compare one crop: the step after which the grain is back is the cause. Then count the pixels of `f.motion` longer than 3 px on that frame. The chess film's board had 45, on triangles a thousand times longer than wide (repaired in the kit, and the test is in `render_test.cpp`) |
| `--regrade` or `--check` says it needs a compatible cache, or `--resume` renders a finished shot again | The saved frames were made by other code or settings than this build's: the kit's revision, the film's `scene_revision`, a set environment variable the film reads, the seed or a quality setting | That is the rule working (`films/ARCHITECTURE.md`, "What a saved file is"). Render the shot again, or go back to the source and settings that made it. Never copy frames from another build into `cache/` |
| `make -C films test` fails in `revision_test` | The kit's headers or a film's source differ from what its `REVISION` file records | `make -C films revisions` shows what to decide: raise the revision if a rendered frame can differ, then record the line it prints. Do it before a final, not after |
| The review passes and something still flickers by eye | `flicker.py` reads one pixel in sixteen, and an area that flickers as a whole counts as movement; under about 2% of the frame it also escapes the pump figure | Believe the eye: three frames in a row at full size. The controls are in `films/tools/README.md` under "Limits and traps" |
| `review.py` reports a true peak over -1 dBTP although the score's own line says -1.07 | The film file carries AAC, and the encoder adds a fraction of a decibel where the limiter works hard | `mix.master.ceiling_db = -1.5f` in `film.score`, then run the final again with `--resume`: the shots are kept and only the sound and the join are redone |
| A particle fluid renders as a white blob | Splashing particles without a meshed surface | Use the ocean surface for open water; keep particle water for spray |
| A check fails with "no clear motion" | The camera tracks the object, so it is still on screen | Check `still()` in that shot and direction in the shots around it |
| The first or last frame is dead in a reel | A fade that reaches black | Fade from and to a dim picture, not to black |
| The mix is far louder than intended | Normalising lifts a quiet mix to -14 LUFS | Add a bed under sparse cues, or set `mix.master.target_lufs` lower |
| A title looks pasted on | It was drawn over the grain | Draw it in `Look::overlay`, which runs before the grain |

Every reference page ends with "Limits and traps". Read that section before blaming your scene.

## Research library

`films/research/` holds fourteen sourced notes behind these rules: what the source films did
(`00`), CPU path tracing (`01`), denoising (`02`), colour and delivery (`03`), lenses and film
look (`04`), simulation (`05`), procedural sound (`06`), black holes and space (`07`), procedural
modelling and volumes (`08`), characters in code (`09`), checking rendered video (`10`),
performance and GPU paths (`11`), other code-film kits (`12`), cinematography and editing (`13`).
Each ends with what it means for the kit. Open the one that matches the problem in front of you.

## Worked films

`films/event-horizon` (a black hole, four shots, a title), `films/endgame` (a chess endgame in
glass and brass, rack focus, a falling king), `films/flood` (an ocean at dawn), `films/break` (a
wrecking ball through a bonded brick wall that fails along its joints, with dust and two shots in
slow motion) and `films/chase` (a motion
guide: a runner, a car, a corner). Each README gives the shot list, the look and why, the costs
and what is still wrong. Read one before directing your own.
