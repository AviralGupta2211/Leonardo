# temporal.h: frames that share their samples

Namespace `lk::temporal`. Needs `scene.h` only. The film driver uses it by itself once a film
sets `film.temporal.radius`.

## What it is for

A path-traced frame at 16 samples a pixel is noisy, and a denoiser that sees one frame at a time
smooths every frame differently, so in motion the picture boils. A film is a function of time,
though: the surface seen in a pixel can be followed exactly into the frames before and after,
because depth and object id say what the pixel saw and the cameras and object transforms of both
frames say where that point is in the other one. `accumulate()` gathers the samples found there.
With three frames on each side a still surface ends up with seven times the samples at the cost
of one frame.

Do not use it to hide a scene that needs more light paths than the frame count can pay for
(caustics, a room lit through a keyhole): seven times too few is still too few. And it does
nothing for a single still, which costs `2 * radius + 1` renders.

## Quick start

```cpp
film.final_q.spp = 16;
film.temporal.radius = 3;     // final frames also use three frames on each side
```

That is all a film does. Guide and preview frames are not touched. On the command line
`--temporal N` overrides the radius and `--temporal 0` switches the step off, which is the
reference to compare against. The settings are part of the cache key, so a cached pass made with
other settings is rendered again.

## What it does, in order

1. **Follow.** For each pixel of the centre frame, the point it saw (camera position plus depth
   along the pixel's ray; for a moved object, carried through `xf_other * inverse(xf_centre)`) is
   projected into each neighbour.
2. **Turn away what is something else.** Of the four pixels around that place, those with another
   object id or another depth are dropped (`depth_tolerance`, plus twice the centre's own slope
   so a floor seen at a low angle still matches).
3. **Turn away what changed.** The neighbour's colour, blurred over five pixels, may differ from
   the centre's by `tolerance` deviations of the noise that the two half images show, and always
   by `floor` of the local brightness. A shadow that moved or a highlight that slid is left out.
4. **Leave blur alone.** A pixel that motion blur or lens blur mixed from two surfaces belongs to
   neither, and no other frame holds the same mix. `mark_trails()` finds these pixels (below).
   They keep their own samples, lend none, and the renderer draws them `streak` times over.
5. **Smooth the blur, keep what is under it.** The frames around still help a marked pixel: where
   the same wall point is clear of the blur they show it sharp and nearly free of noise. That is
   set aside as the pixel's plate. What remains, the blur laid over it, is smooth by nature: a
   plane is fitted through it over a few pixels of the same object and put back on the plate.
   The noise of the streak goes and the mortar lines under it stay.

What comes out is still an unfiltered `Frame`. `half_a` and `half_b` stay independent of each
other, so the denoiser that follows can still read the noise from them, and has less to remove.
Depth, id and motion are the centre frame's own.

## Which pixels are marked

`mark_trails(frame, min_px, trail, cam, moving)` reads the motion buffer, which holds each
pixel's travel on screen while the shutter is open.

- **A streak.** Something travels `min_px` or more and passes over a pixel that showed something
  else when the shutter opened, or moves off a pixel and uncovers what is behind. The two must
  also move against each other by a quarter of `min_px`: in a pan everything streaks together
  and each pixel holds the same mix in every frame, so a pan marks nothing, while a truck past a
  near post marks the post's edges. What passes behind a nearer surface marks nothing.
- **A soft rim.** With `cam` given and an aperture set: the rim of a surface that is out of focus,
  and everything behind it within its circle of confusion, if the two move against each other.
  A ball in focus has a hard edge and is not marked, however soft the wall behind it is.
- **A travelling object.** With `moving` given: every pixel of an object that changes place
  during the exposure and streaks by `min_px` or more. A brick that tumbles is smeared along
  another line in every frame and turns its faces to the sun.

A marked pixel holds the size of the blur that marked it, in pixels, which sets how far step 5
reaches (`smooth` times that size, between one and four pixels).

The motion buffer is filled only when motion blur is on. A film rendered with
`motion_blur = false` marks nothing, and a soft rim that moves is then followed like a surface.

## Settings

`film.temporal` is a `temporal::Params`.

| Field | Default | Meaning |
|---|---|---|
| `radius` | 0 | Frames on each side whose samples a frame may use. 0 is off. Frames beyond the ends of a shot are not used: nothing crosses a cut. |
| `tolerance` | 2.5 | Colour difference a neighbour may show, in deviations of the noise. |
| `floor` | 0.03 | ... and always this share of the local brightness. |
| `depth_tolerance` | 0.02 | How far from its expected place a surface may be, as a share of its distance. |
| `trail` | 2.0 | `min_px` for `mark_trails`: the shortest streak that keeps its own samples. 0 marks nothing. |
| `streak` | 0 | Samples the renderer gives a marked pixel, as a multiple of the frame's. 0 means `2 * radius + 1`, what a still surface ends up with. |
| `smooth` | 0.3 | Share of the blur a marked pixel is averaged over. 0 leaves marked pixels as rendered. |

The renderer's side is `Quality::streak` and `Quality::streak_px`. The driver sets them from the
table above; a film that sets `final_q.streak` itself keeps its value. The extra samples follow
on from the frame's own, so no sample is drawn twice and every other pixel keeps its bytes.

## Entry points

- `temporal::Source` holds one rendered frame with its camera, its object transforms at shutter
  open and what `prepare()` derives.
- `temporal::prepare(source, params)` fills the blurred colour, the noise estimate and the mask.
  Once per rendered frame.
- `temporal::accumulate(centre, others, params, out, &weight)` writes the centre frame with its
  neighbours' samples. `weight` receives, per pixel, how many frames' worth were used.
- `temporal::mark_trails(frame, min_px, trail, cam, moving)` is the mask alone.
- `Film::render_with_neighbours(...)` in `film.h` renders and keeps the frames a shot needs as it
  is walked in order, so a film costs one render per frame either way. The kept frames belong to
  one state of the film: they are dropped as soon as anything that identifies a saved pass
  differs (scene revision, seed, lens, shutter, quality, these settings, the kit's revision), and
  the scene is left posed for the frame that was asked for, at both ends of the shutter.

## What it costs and what it gives

Measured on a 4-core machine at 1920 by 804.

| Case | Without | With radius 3 |
|---|---|---|
| Chess still, glass pieces, 16 samples: mean error against a 112-sample reference, 8-bit steps | 3.34 | 1.19 |
| The same on the king | 5.32 | 2.36 |
| Chess film, shot 1: mean change of the glass pieces from one frame to the next, 8-bit steps (boxes in `films/endgame/README.md`) | 6.9 to 10.7 (rendered at two thirds size) | 1.6 to 4.3 |
| Chess film: `flicker.py` worst patch, shot 1 | 4.66 (rendered at two thirds size) | 1.66 |
| Mean brightness of the still against the reference | 3.4% low (the denoiser dims what it cannot resolve) | 0.4% high |
| Time for one film frame, chess | 13 s | 9 to 22 s over the film (63 minutes for 240 frames); about four minutes for a lone still |

The step itself takes about 0.7 s a frame at this size: 0.1 s to prepare a frame and 0.6 s to
gather seven, measured while a render had all four cores. Where the picture is mostly blur the
saving shrinks, because marked pixels are drawn in full. In the wall film's close slow-motion
shot (4 samples, `streak = 4`, f/2.8) a frame of the standing wall takes 12 s, and a frame in
which bricks in flight fill the picture takes 55 to 70 s.

## Traps

- **Judge it in motion and at full size.** A contact sheet averages noise away, and a frame mean
  hides a subject. Look at three frames in a row of the same crop, and at `flicker.py`'s worst
  patch.
- **A lone still is slow.** `--frame N` renders all its neighbours. Use `--temporal 0` for look
  development and switch the step back on for the film.
- **Light that changes on a surface that does not move** (a flickering lamp, a moving shadow's
  soft edge) is shared only inside `tolerance`. Faint changes are averaged over the seven frames,
  which softens them in time. Lower `floor` if a slow fade of light looks late.
- **Volumes have no depth or id.** Smoke in front of a wall is carried by the wall's pixels. It
  is shared while it changes slowly and left alone when it does not; it is never marked.
- **Transparent and refracting objects** are followed by their own surface, not by what shows
  through them. The colour test decides, and what it turns away stays at the frame's own
  samples. Glass that turns quickly gains least.
- **The first and last three frames of a shot** have fewer neighbours and so more noise. In a
  shot that starts on a fade nobody sees it; in one that starts on a held frame, look.
- **`Settings::firefly` reaches across the mask.** The renderer hands a pixel's rare bright
  samples to its neighbours, so a marked pixel that is drawn again can change the pixels a few
  steps away. The tests switch it off to compare bytes.

## Tests

`kit/tests/temporal_test.cpp`, 48 checks on small rendered scenes with a known answer: seven
frames of a still wall carry the noise of seven times the samples (error down 2.59 times, the
ideal is 2.65) at the same brightness; a wall is followed through a truck and a pan and a plate
through its transforms; another object, another depth and a moved shadow are turned away; a
ball's streak is kept with the mask (mean error 0.007) and wiped out without it (0.066), and no
copy of the neighbours' streaks is left on the wall; the renderer draws marked pixels again and
no others, with the same bytes on one thread and on two; a pan and an orbit mark nothing, a
truck marks the near object's rim; a ball out of focus is marked as far as its blur reaches and
only if it moves. And the driver: a frame made alone has the bytes of the same frame made while
its shot is walked in order, a shot costs one render per frame, the first and last frames of a
shot take nothing from across the cut, and preview frames are rendered as before.
