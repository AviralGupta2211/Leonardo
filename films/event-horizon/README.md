# event-horizon

A black hole and its accretion disk in four shots and 19.75 seconds, ending on a title. The idea is
restraint: one warm light against black, a camera that moves like something heavy and already under
way, and a picture that looks photographed rather than simulated. The film goes wide, full, close,
wide: a small wrong thing among the stars, then the moment the far side of the disk unfolds over the
shadow as the camera rises through the disk plane, then a low pass over the disk with the hole
looming, then a long pull back on which the name lands. Every pixel is from `kit/blackhole.h`
(light paths bent exactly), the look from `kit/post.h`, the title from `kit/gfx2d.h`'s built-in
font, every audio sample from `kit/audio.h`.

    g++ -std=c++17 -O3 -march=native -ffp-contract=off -pthread -I films films/event-horizon/film.cpp -o films/build/event-horizon
    ./films/build/event-horizon --mode preview
    ./films/build/event-horizon --score out.wav      (review aid: the soundtrack alone)
    EH_GRAIN=0 ./films/build/event-horizon ...        (review aid: grain off, for comparing consecutive frames)

Lengths are in Schwarzschild radii (rs): the hole is at the origin with rs = 1 m.

## Shot list (1920x804, 24 fps, 474 frames, 19.75 s)

The table was written before the code and corrected as the film changed; the changes are listed in
the review rounds.

| # | Shot | Frames | Size | Lens | Camera move | Light | The viewer should feel | Sound |
|---|---|---|---|---|---|---|---|---|
| 1 | 01-drift | 0-101 (4.25 s) | very wide: disk 13 to 17 % of frame width, right of centre | 35 mm | constant radial drift in, 190 to 142 rs, 8 degrees above the disk plane, slow pan (the hole slides 9 % of the width) | the disk is the only light; +0.35 stop so the stars and the galactic band carry the frame | distance; something small and wrong among the stars | drone fades up from nothing, mostly sub-bass |
| 2 | 02-rise | 102-215 (4.75 s) | full: disk 72 to 79 % of frame width | 50 mm | rise from 1.5 degrees below the disk plane to 9.5 above, quickest through the plane; slight push, 47 to 43 rs | exposed for the disk; shadow black | the far side of the disk unfolding over the shadow: space is bent | the drone opens, a second voice an octave up enters |
| 3 | 03-skim | 216-335 (5 s) | close: hole on the right third and bigger than the frame, disk streaming under the lens | 21 mm | low arc against the flow, 13.5 to 11 rs out, 1.7 to 1.2 rs above the disk, banked 6 degrees | stopped down 0.9; approaching side white, photon ring a hairline | speed, heat, mass | slow swell and rumble that crest in the pass |
| 4 | 04-title | 336-473 (5.75 s) | wide: hole above centre, title on the lower third | 40 mm | pull back 36 to 68 rs, decelerating but never stopping, tilting down a little | as shot 2 | release, scale; the name lands | half a second of held breath, then a low hit with a long dark reverb tail on the first letters (15.0 s); an open fifth hangs under the title |

## Look, and why

- **The hole** is the kit's default film disk (5,800 K at the inner edge cooling outwards, Doppler
  and redshift at 0.6 of their physical strength). I left it alone: it already keeps the asymmetry
  (the approaching side is clearly brighter and whiter) without losing the receding side, and one
  disk for all four shots keeps continuity.
- **Sky.** The pole of the galactic band is turned so the band crosses the frame behind the hole on
  a rising diagonal in every shot. It is faint (band 1.0): enough to give the wide shot depth and to
  let the lensing show, not enough to lift the blacks.
- **Lens** (`lk::Look`): bloom 0.10 with no threshold, which is how glass behaves; halation 0.12;
  short anamorphic streaks 0.12 with a pale blue tint off the hottest part of the disk only
  (threshold 2.5); chromatic aberration 0.0012; vignette 0.22. Sharpening is turned down to 0.06
  because the renderer is already sharper than any lens.
- **Grade:** contrast 1.05, saturation 0.95, AgX curve, nothing added to the blacks. The shadow of
  the hole must stay black.
- **Exposure per shot**, as an operator would ride it: +0.35 stop wide, 0 on the full views, -0.9
  on the close pass so the disk keeps its texture instead of burning out.
- **Grain** 0.016, fine (1.1 px at 1080 lines). The title is laid in after the kit's look and the
  grain is added after the title, so the type sits under the same grain as the picture. The title
  is skipped in guide mode (the driver skips the whole grade there).
- **Title:** built-in font at weight 0.072, caps 6 % of frame height, tracking 0.44 em opening to
  0.50 over five seconds so the type is never quite still. Letters arrive from the middle outwards
  over 1.3 s, with a faint halo; the small line follows 0.8 s later.
- **Motion.** Every camera value is a smooth function of shot time. Shots 1 and 3 run at constant
  speed (a heavy craft that is already moving does not ease), shot 2 is quickest through the plane
  and still moving at both cuts, shot 4 decelerates. Motion blur is the kit's, 180 degrees.
- **No denoiser:** the black hole renderer has no Monte Carlo noise, and a denoiser would eat stars.

## Sound, and why

Root D. A dark drone on D1 (36.7 Hz) for the whole film; a mono sub-bass of two sines 0.33 Hz apart,
so the floor beats once every three seconds; a second drone voice an octave up that enters half a
second before the cut to the rise; a brighter drone on the fifth (A1) and a rumble that rise from
2.6 s before the cut to the close pass, crest in the pass and are gone before the title. Everything
pulls back over the last 0.7 s before the title (a held breath, momentary loudness falls to -25 LUFS)
so the hit lands in near silence: a boom with its crack filtered off (24 dB an octave above 600 Hz:
a weight landing, not a strike) and a falling sub, into a reverb of 7.5 s (size 1.6, damped above
2.2 kHz), leaving an open fifth D2 + A2 under the title. Nothing above about 4 kHz carries energy.
Mixed by the kit's master chain to -14.0 LUFS integrated and -1.1 dBTP (the AAC in the preview
measures -14.1 LUFS, -1.0 dBTP), loudness range 10.4 LU; the limiter takes at most 3.5 dB.
Loudest moments, from `sound.py`: the hit, -9.3 LUFS momentary at 15.2 s (the hit is at 15.0 s,
on the frame the first letters appear), then the crest of the pass, -10.3 at 11.5 s.

## Review rounds

Scores are mine, 1 to 10, judged harshly on stills, consecutive-frame crops and the tools' numbers.

| Round | Light | Composition | Motion | Materials and detail | Sound | Overall |
|---|---|---|---|---|---|---|
| 1: first blocking stills | 6 | 5 | 6 | 6 | - | 5 |
| 2: after recomposing, first preview | 7 | 7 | 7 | 7 | 5 | 6.5 |
| 3: after the preview review | 7.5 | 7.5 | 7.5 | 7 | 7 | 7.5 |

**Round 1** (12 stills at 960x402). Wrong: the close pass was a blown-out cream wash with the hole
cropped by the top of the frame; the wide shot was almost empty; a thin blue line ran across the
top-left of the wide shot (traced to the kit, see below); the gap between the two words of the
title was too small. Changed: close pass to a 21 mm lens from further out and higher, banked, and
stopped down 0.9; galactic band turned to cross the frame; the wide shot's disk rendered in a
window to remove the line; two spaces in the title.

**Round 2** (stills, full-size crops of consecutive frames, first complete preview, sound meter).
Wrong: the band at 1.6 lifted the blacks to 9 % grey; the anamorphic streak put a blue band across
the shadow; the title's halo read as neon and the first letters collided with the bottom of the
lensed ring; the title's small line was up for under a second at full strength; the sound was flat
(range 5.2 LU) and the hit had a bright click up to 16 kHz; 14 black frames at the head. Changed:
band to 1.0; streaks 0.16 to 0.12 and paler; halo 0.30 to 0.18; title 0.4 s later and the last shot
a quarter second longer (taken from the first); the score reworked (quieter opening, deeper pull
back before the hit, crack filtered off the boom, range now 8.9 LU); fade-in 1.4 s to 0.9 s.

**Round 3** (grain-free consecutive frames at full size, the tools on the preview). Wrong: on the
one frame in which the camera was in the disk plane a hairline ran right across the frame (the same
kit fault), and the disk's own edge, which has no thickness, blinked out for that frame. Changed:
the frames near the plane use the same window work-around, and the camera path steps over the
edge-on instant while the shutter is closed (the crossing is tuned to fall at frame 24.75 of the
shot and 0.045 degrees is added on whichever side of the plane the camera is). Measured on six
grain-free frames round the crossing, the light in the disk's edge now falls and rises smoothly
(609, 495, 404, 403, 516, 657) where it had gone 95, 18, 90.

**Shimmer check** (the brief's worry). Grain-free full-size crops of three consecutive frames in
the rise and in the close pass show the same streaks displaced smoothly, no sparkle and no crawl
(`renders/event-horizon/wip/ng/`). `review.py` on the finished preview: no measured fault. Shimmer
0.85, 1.01, 1.77 and 1.08 eight-bit steps for the four shots against a limit of 3 (grain included),
no pumping, no luma jumps; the three cuts are on frames 102, 216 and 336, no flash or frozen
frames. It notes 9 dark frames at the head and 5 at the tail: the fade in and the fade out.

**Measured placement** (disk id, every frame): shot 1 the disk stays inside x 0.53 to 0.76, y 0.36
to 0.54; shot 2 inside x 0.13 to 0.87, y 0.10 to 0.89; shot 4 inside x 0.12 to 0.88, y 0.08 to
0.82, clear of the title (cap top at 0.74) from the moment the letters start. In shot 3 the disk
leaves the frame on all sides, on purpose. Exposure: p99 luma 0.82 to 0.87 on the full views,
clip_high 0 in every measured frame.

## Final render time

Settings: `final_q.scale = 1`, 9 samples per pixel (a full 3 by 3 grid in every pixel), no
denoiser, 474 frames. The wide shot costs one sky pass and a small window; about 17 frames of the
rise are rendered twice (the work-around).

Four full-size final-mode frames with `--threads 4` under `nice -n 10`, each run on its own (so
every figure includes starting the program and writing a PNG). They were timed three times: at
17:36 UTC with the machine heavily loaded by other jobs (load average 15 to 16 on its 4 cores), at
17:48 with the load at 10, and at 17:49 when the other jobs had stopped and the render got 3.4 to
3.8 of the 4 cores:

| Film frame | Shot | Wall s, cores free (17:49) | CPU s | Wall s, load 10 | Wall s, load 15 to 16 |
|---|---|---|---|---|---|
| 60 | 01-drift | 2.55 | 8.7 | 5.3 | 14.0 |
| 160 | 02-rise | 2.29 | 8.6 | 5.4 | 11.7 |
| 270 | 03-skim | 2.95 | 11.2 | 7.7 | 14.3 |
| 400 | 04-title | 2.20 | 8.2 | 5.1 | 10.3 |

Weighted by each shot's frame count (102, 114, 120, 138) the film needs 1,180 seconds on four free
cores: **about 20 minutes of rendering; I estimate 22 to 25 with the encode and the frame cache**,
which were not measured. That is inside the 40-minute budget. The CPU time was the same in all
three series (8.1 to 11.6 s a frame, about 4,340 CPU seconds for the film; one frame on a single
thread took 8.1 s), so the cost is steady and it is other load that sets the wall time: by the
same arithmetic the film takes 46 minutes at load 10 and about 100 at load 15 to 16. The final
should be run when the cores are free.

If it must be cheaper, `--spp 4` (the kit author's test setting) halves it: measured 4.5 and 5.7
CPU seconds for frames 160 and 270 against 8.6 and 11.2. Sixteen samples (a 4 by 4 grid) would be
a little cleaner on the photon ring; from those two points it would cost about 1.7 times as much
as nine, 33 to 38 minutes with no margin, so I stayed at nine.

## Files

- `film.cpp`: the film. Compiles without warnings under `-Wall -Wextra`.
- `tools/window_test.cpp`: checks that the crop window used by the work-around lines up with the
  full frame (difference 0.0017 in place, 0.016 to 0.029 when moved one pixel either way).
- `tools/sheet.py`: tiles stills into one sheet for looking at.
- `renders/event-horizon/preview/`: the preview film with sound, its shot files, the per-frame
  metrics (they name the disk), the timeline, and `review/` from `review.py`.
- `renders/event-horizon/look/`: three final-quality stills per shot at 960x402, `contact-sheet.png`.
- `renders/event-horizon/wip/ng/`: grain-free full-size consecutive frames and the crops cut from
  them for the shimmer check and the edge-on crossing (`cross.png`).

## Kit bugs and gaps

1. **`blackhole.h`, `shade_ray`, disk loop: light from outside the disk.** A ray almost parallel
   to the disk plane crosses it far outside `r_out`. Its footprint `fr` is then so large that
   `cov = (running(hi) - running(lo)) / fr_e` is above the `1e-5` cut although the crossing point is
   nowhere near the disk, and the emission is computed with `rc = clampf(r, r_in, r_out)` but the
   ray's own impact parameter `b`, so `redshift_factor(rc, r0, b_axial)` has `1 - omega * b_axial`
   near zero (clamped to 0.02) and the gain `ge^beaming` reaches thousands. What happens: (a) from
   far away with a wide lens (r0 * sin(alpha) above about 40 rs, here 190 rs and 35 mm) a one-pixel
   blue line along the disk plane's horizon on the approaching side; (b) with the camera within
   about 0.1 rs of the disk plane, a hairline across the whole frame. Expected: nothing outside
   `r_out`. A fix would be to evaluate the shift at the true `r`, or to drop crossings whose centre
   is beyond `r_out` by more than a bounded footprint. Worked round in `render_disk_in_window`.
2. **`blackhole.h`: the disk has no thickness**, so seen exactly edge-on its near edge is thinner
   than a pixel and vanishes for a frame. A scale height would fix it. Worked round in the shot.
3. **`blackhole.h` writes object id 1 for the disk but nothing names it**, so the driver's metrics
   have no objects. Worked round with one empty `Object` named "disk" in `film.build`.
4. **`blackhole.h`, `star_field`:** where the sky is compressed (inside the Einstein ring) stars are
   replaced by their mean, so the ring's interior has glow but no points and reads as a faint dark
   disc around the hole in wide shots. Not wrong enough to work round.
5. **`post.h`:** the grain cannot be asked for separately from `grade_frame`, so a film that lays a
   title in after the look has to copy the grain code (as here, `add_grain`).
6. `film.h` writes the preview at full size from a quarter-size render (ARCHITECTURE.md says
   "quarter size"); stars are four pixels wide in the preview and one in the final.

## What is still wrong

- I could not listen to the sound. It was judged by loudness curve and spectrogram only. The
  limiter takes 3.5 dB off the first transient of the hit.
- The full film was never rendered in final mode (by instruction). Final quality was checked on
  stills and on consecutive-frame crops, not in motion.
- Near the edge-on crossing the ends of the disk's line are a little too white for about four
  frames: the kit's footprint filter averages along the radius there, not along the line of sight.
- In the close pass the lower lensed image shows faintly through the near side of the disk. It is
  what a thin, gappy disk does, but it may read as a mistake.
- Stars near the Einstein ring are drawn out into short arcs, some of them close to the title.
  That is the lensing, but next to type it can look like smear.
- The wide shot is quiet by design; it is the weakest frame as a still and leans on the sound.
- The preview is a quarter-size render, so its stars are larger and softer than the final's.
