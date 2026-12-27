# Films written in C++

![Stills from the reel: two cards and four films](reel-sheet.jpg)

**Four short films with sound, one motion guide and a 55-second reel were made by writing C++
and nothing else, on four CPU cores.** The first person to watch them turned two of the four
down on sight, and the review tools had passed both. This page records what the review missed,
what was built to repair the films, what a second look at the repaired films still found, and
what the versions on disk measure.

That is a measured result, not an artistic one. **No independent reviewer has judged the films.**
Three attempts to have them judged blind were stopped by usage limits before a report was
written. The only scores are the directors' own.

## Question

Can an agent make video that holds up as film by writing C++ alone, with a method another agent
can pick up and repeat?

This serves the part of Leonardo's goal that says a film should be created and revised
autonomously while the director keeps control: a shot here is a function of time, any frame can
be computed on its own, and one shot can be rendered again without touching the others.

## What was built

| Part | Where | Size |
|---|---|---|
| Film kit, header-only C++17 | `films/kit` | 20 headers: driver, scene, path tracer, frames that share samples, denoiser and look, sound, rigid bodies and bonded masonry, water, black hole, procedural worlds, mannequins, camera craft, 2D type, file formats, checks |
| Tests | `films/kit/tests` | 16 programs, 1,167 checks, run by `make -C films test` and by CI |
| Reference pages | `films/kit/docs` | 13, each with a quick start, measured numbers and its limits |
| Review tools | `films/tools` | 7 command-line tools and their tests |
| Research | `films/research` | 14 sourced notes, about 68,000 words |
| The method | `.claude/skills/cpp-film/SKILL.md`, `films/template` | A skill and a starter film |

## What the first viewing caught

The verdict on the first versions: the black hole was decent, the later films very basic. The
chess film had too much shimmer and noise and looked degraded. The wrecking-ball film lacked
texture, depth and physics. Every one of those films had passed `review.py`.

| Complaint | What full-size frames showed | Why the review passed it | What changed |
|---|---|---|---|
| Chess: shimmer, noise, degraded picture | The glass pieces changed by 7 to 11 8-bit steps from one frame to the next, the dark room behind them by 1.7. The film was rendered at two thirds size and enlarged, which softened every edge | Shimmer was one mean over the whole frame, 2.1 against a limit of 3, with the quiet room behind the pieces counted in. Noise was judged on contact sheets, which average it away | `kit/temporal.h`: every final frame also uses the samples of three frames on each side. Full-size render. `flicker.py` reports the worst patch of the picture |
| Wall: no texture | Perfect boxes with mortar painted on | No tool measures texture; the director's own score stood in for a viewer | Each brick is its own mesh with worn edges, its own clay, pits and relief, and carries its recessed mortar |
| Wall: no depth | Everything in focus under a flat sky | The same | A lens at f/2.8 with a focus pull, dust as lit volumes, haze, a yard and mills behind |
| Wall: no physics | A dry stack that spilled like toy blocks | The checks asked only that the wall stood before the hit and fell after it | `rigid::Masonry`: a wall bonded until its joints fail, bricks that split, clumps that hang and let go |

The repair of the review is the part a future production can reuse most directly: a film that
shimmers on its subject now fails, whoever makes it.

## What the second look caught

The new versions were looked at again at full size, three frames in a row, before and after
they were sent. Three more faults turned up that no measure reports. The falling king of the
chess film was speckled for eight frames; that one is blur, which frames cannot share, and its
repair is described under "What sharing samples between frames gives". The other two sat in what
the steps after the renderer are told, not in the samples.

| Fault | What it was | Repair |
|---|---|---|
| Wall film: the wall in shade was covered in fine bright specks. On frame 41, 4.5% of its pixels stood more than 10 steps above their surroundings | The denoiser is steered by the shading normal, and the brick's sandy relief gives every pixel its own direction, so few neighbours counted as the same surface. It took the noise of that wall down by half where it should take nearly all | `post::DenoiseParams::flat_normal`: a pixel whose 7 x 7 neighbourhood agrees on a direction is steered by the neighbourhood's mean. The count on that frame is 0, and the brick's texture, which is in the albedo, stays |
| Chess film: a band of sparkle along the front of the board, about 60 pixels high, in every shot | The cap of the board's rounded inlay is a fan of triangles a thousand times longer than wide. The weights of a hit within such a triangle are badly conditioned, the point rebuilt from them lay up to 4 mm off, and 45 pixels of a board that stands still reported up to 27 pixels of motion. The film keeps unfiltered samples around whatever moves | `rt::centre_ray` takes the point from the ray wherever the weights disagree with it. No pixel of that frame reports more than 1.5 pixels of motion, 99.5% of the motion buffer keeps its bytes, and the frame costs 12% fewer rays because nothing is drawn again as blur |

Both were found the same way, and that way is the reusable part: save the picture before and
after each step that follows the renderer, and look at one crop of each. The speckle was already
in the denoiser's output; the sparkle was absent there and back one step later.

![Crops of the delivered files, the version before on the left](before-now.jpg)

Top: the front of the chess board, frame 31, enlarged three times. Middle: the falling king,
frame 189, enlarged twice. Bottom: the wall in shade, frame 41, enlarged and brightened twice.

| Film | Worst patch per shot, 8-bit steps (limit 4) | Result |
|---|---|---|
| event-horizon | 1.40, 1.91, 3.68, 1.82 | passes |
| endgame, first version | 4.66, 4.64, 2.85 | fails |
| endgame, new | 1.66, 1.58, 1.07 | passes |
| flood | 4.23, 4.79, 5.87 | fails; not rendered again |
| break, first version | 2.61, 4.16, 4.46, 2.49 | fails |
| break, new | 2.37, 3.34, 6.33, 1.80 | fails in shot 3, under a tilting camera (see below) |

The measure has a blind side of its own, found on the new wall film. It counts a pixel as still
when the blurred picture around it changes by two steps or less, and brick that slides under a
slowly tilting camera passes that test on its flat faces while its grain slides underneath. Shot
3 of the wall film reads 4.28 on the frame and 6.33 on its worst patch for that reason. With
three frames lined up by hand, flat brick faces change by 2.3 steps from frame to frame, against
1.5 to 1.8 where the camera holds still, and three frames in a row at full size show nothing
crawling. The review is left failing that shot: the number was not argued into a pass.

## What a review of the code caught

A second agent then read the code instead of the films and built small probes of its own. It
found three ways in which a frame or a simulation made earlier could be handed on as current.
Each was confirmed here by a test that fails on the code as it was, and repaired.

| Fault | Shown by | Repair |
|---|---|---|
| The frames a final keeps in memory for their neighbours were told apart by shot, size and sample count alone. After a change of scene, seed or settings they were still used | A film of 2 by 2 pixels: 4 of the next 8 frames carried the old state, for each of seven kinds of change, and again after a change that was undone | They follow everything that identifies a saved pass, and are dropped when any of it differs |
| A saved pass could not say which build of the kit, or which state of a film's source, had made it. A film resumed after a repair to the renderer kept its older shots and reported a complete delivery; the wall film here is such a mix | A film whose shots were saved under one kit revision and resumed under the next: left out of the description, the older shots are accepted | The kit and every film carry revisions that are part of what a saved pass, clip and bake is. A test fails while source differs from what was recorded with those revisions. Environment variables that alter a film join its description |
| A baked simulation did not record which joints of a wall were already broken | A corbelled arm with one joint cut was handed the bake of the whole arm: 0.250 m where a fresh bake gives 0.065 m | Every joint and unit goes into the bake's fingerprint with its state |
| After a frame that shares samples, the scene was left posed for the wrong instant at shutter close | An object read 0.25 m where 0.05 m was right | Both ends of the shutter are set again |

None of the repairs changes what an unchanged film renders. Frame 190 of the chess film without
shared samples and frame 31 with them come out with the same bytes from the build that rendered
the delivered film and from this one.

**What this means for the films on this page: none of them is a current build any more.** All
were rendered before a saved file could say what had made it, the wall film by two builds. A
build from this revision refuses to grade or check their saved frames and would render every
shot again. The film files, stills and reviews here describe those earlier builds and are kept
as that. They were not rendered again.

The same review tried the shimmer measure on two controls with a known answer, and both read as
it reported: a card of fine grain that only slides fails at 6.7, and a card that flickers on
pixels the tool does not read passes at 0. A third came up on the way: an area of 1% of the
frame that flickers as a whole passes every check. All three are written down with their
controls in `films/tools/README.md`. No limit was changed.

## What was rendered

All at 1920x804, 24 frames a second, stereo sound at 48 kHz, on a 4-core cloud machine without a GPU.

| Film | Frames | Renderer settings | Final render | Measured review |
|---|---|---|---|---|
| event-horizon | 474 | 9 samples, no denoiser | 29.1 min (2.4 to 5.1 s a frame) | [all passed](reviews/event-horizon-review.md) |
| endgame | 240 | full size, 16 samples (48 on 7 frames), three frames each side, denoised | 63.2 min (9 to 22 s a frame, 37 to 44 on those 7) | [all passed](reviews/endgame-review.md) |
| flood | 264 | 16 samples, denoised | about 31 min in two parts, with other work on the machine | [faults](reviews/flood-review.md): shimmer over the limit in all three shots |
| break | 240 | full size, 4 samples, three frames each side, blur drawn four times over, denoised | 123 min (4 to 72 s a frame) | [one fault](reviews/break-review.md): shimmer in shot 3 |
| chase (guide) | 300 | flat key colours | seconds per shot | [52 of 52 expectations](reviews/chase-guide-check.md) |
| reel | 1,314 | cards from `films/reel`, joined by [reel.sh](reel.sh) | joined in 98 s | container and sound pass (-15.1 LUFS, -1.7 dBTP); steadiness fails on the wall film's third shot, as in the film itself |

The first versions of endgame and break (two thirds size, 16 samples, 25.6 and 34.5 minutes) are
kept as reviews only: [endgame](reviews/endgame-v1-review.md), [break](reviews/break-v1-review.md).
Both are judged there by today's tool, and both fail.

A review checks the container, codec, colour tags, frame count, that sound and picture are the
same length, that cuts fall where the shot list says, black and frozen frames, flicker and
shimmer over the frame and in its worst patch, loudness and true peak.

## What sharing samples between frames gives

Measured on the chess film at 1920x804 (`films/kit/docs/temporal.md` has the method and its limits).

| | One frame at a time | Three frames each side |
|---|---|---|
| Mean error of a 16-sample still against a 112-sample reference, 8-bit steps | 3.34 | 1.19 |
| The same on the glass king | 5.32 | 2.36 |
| Mean change of the glass pieces from one frame to the next in shot 1, 8-bit steps | 6.9 to 10.7 (first version, two thirds size) | 1.6 to 4.3 |
| Seconds a frame over the film | 13 | 9 to 22 |

Sharing costs nothing over a shot, because every frame is rendered once and kept while its
neighbours need it. What costs is what cannot be shared, which is blur: where motion blur or a
lens out of focus mixes two surfaces that move against each other, no other frame holds the same
mix. Those pixels are found from the motion buffer, keep their own samples, are drawn again by
the renderer and are smoothed over what the other frames show of the surface behind. Without
that step a fast ball came out frozen with faint copies of its streak beside it, and the chess
film's falling king was speckled; with it the ball's streak is a smooth blur and the king keeps
a line of grain on one edge (the middle row of the picture above). The step is why the chess
film went from 48 to 63 minutes, and in the wall film's slow-motion shots blur is most of the
picture, which is why that film takes two hours.

## How the method was tested

Two fresh agents were each given the skill and a one-line subject, and nothing else.

- One directed the first `films/break`. It wrote the shot list first, then the film with its
  expectations and its sound, passed the guide checks and rendered stills. Its notes on what the
  skill failed to tell it are in `films/break/SKILL-NOTES.md`; all seven findings were folded into
  the skill. That film is the one that was turned down.
- One made `films/chase`, a motion guide of three shots whose 52 expectations pass.

The second `films/break` was rebuilt by another agent from the verdict and from full-size
frames of the first one.

## What a future production can reuse

- The loop in the skill: shot list, guide, stills, preview, final, each step cheaper than the one after it.
- `film.temporal.radius = 3`: frames that share their samples. Whatever holds still gets seven
  times the samples for the cost of one frame, which is what made full-size renders affordable.
- `flicker.py`'s worst patch, and the rule behind it: judge noise in motion, on the subject, at
  full size. A contact sheet and a frame mean passed two films a viewer rejected in seconds.
- The way both later faults were found (`films/kit/docs/post.md`, "Finding which step leaves the
  noise"): save the picture before and after each step that follows the renderer and compare one
  crop. It takes one test still and points at the step, where guessing at sample counts costs a
  render a guess.
- `post::DenoiseParams::flat_normal` for rough surfaces in shade, and a motion buffer that can be
  trusted on any mesh: a frame where nothing moves now holds no motion beyond the camera's.
- `rigid::Masonry` for anything bonded that must fail along its joints, and `proc::bevel_box`,
  `cut_convex` and `shard` for worn and broken shapes.
- `--regrade`: a new look from the saved frames in about a minute for ten seconds of film.
- `--check`: expectations stated before rendering, judged on measurements of every frame.
- The budget table in the skill, measured on this machine.
- A render repeats exactly: the same command gives the same bytes (`films/tools/compare.py`).

## What is still wrong

- No blind review, and now a proof of what that costs: the directors scored the first chess and
  wall films 7 to 7.5 out of 10.
- The shimmer measure cannot tell a camera that moves over fine texture from noise (above). It
  should line frames up before it compares them. Until it does, a moving shot can fail clean.
  It also looks at one pixel in sixteen, and leaves out an area that flickers as a whole, so a
  clean reading does not prove a steady film.
- No film here is a current build under the rule that a saved file must say what made it. Each
  would have to be rendered again from this revision: about an hour for the chess film, two for
  the wall film, half an hour each for the other two.
- A shot that is rendered again replaces its saved frames. A film that has been accepted is
  kept only if its folder is, and the compiler and the machine are not part of what a saved
  file says about itself.
- The chess film: the falling king still shows comb-like ribs and a line of grain for about ten
  frames, and in its three fastest frames thin dark lines where a smooth streak belongs.
- The ocean film fails the tightened review and has not been rendered again or looked into. Its
  water glitters, which the new step shares only where the light holds still, and its camera
  moves in every shot, so part of the reading may be the blind side above.
- People. The kit's figures are mannequins. They serve a guide and nothing more.
- The wall film: its bricks are identical boxes that break along flat planes, its dust is a haze
  without a billow, the wall bulges as a sheet before it bursts, the far mills look painted at
  full size, and it takes two hours to render. Its shots 2 and 3 were not rendered again after
  the two later repairs, so the film on disk comes from two builds. Its README lists the rest.
- `flat_normal` is off by default and has been measured on flat faces only. The denoiser's test
  for stray samples has a fixed offset that makes it blind on dark surfaces once frames share
  samples (`films/kit/docs/post.md`); that is recorded and not repaired.
- Speed. Ten seconds of film now cost one to two hours on four cores.
  The extra samples for blur are spread evenly over every marked pixel; most of them are spent
  where the blur is already smooth.
- Volumes carry no depth or id, so smoke and dust are shared between frames only through the
  surface behind them.
- Each film's README lists its own faults, and each module page ends with its limits.
- Faults that were reported and not yet repaired: the black hole module gathers light from
  beyond the disk's outer edge and its disk has no thickness; the sound mixer can lift a quiet
  mix by 30 dB; the path tracer cannot make dark glass at centimetre scale; particle water
  renders as a white mass; a sample that scatters in a volume reports the volume's albedo and no
  normal, which blinds the denoiser behind dust (the wall film corrects for it in its own code).

## Reproduce

```sh
make -C films test
for n in reel break endgame flood event-horizon; do
  make -C films film NAME=$n && ./films/build/$n --mode final
done
evidence/80-cpp-films/reel.sh renders/reel.mp4
python3 films/tools/review.py renders/endgame --mode final
python3 films/tools/flicker.py renders/endgame/final/endgame-final.mp4
```
