# flood

Open ocean at dawn. A low camera skims a heavy swell toward a lighthouse on a rock, passes a bell
buoy that the swell is throwing about, and rises in front of the tower as the lamp comes round and
floods the lens. The film is about the weight of water: the long swell lifts and drops the camera,
then several tonnes of steel, and the only fixed thing in the frame is the light. 11.0 s, three
shots, 1920x804 at 24 fps, stereo at 48 kHz. Everything is `films/flood/film.cpp`.

    g++ -std=c++17 -O3 -march=native -ffp-contract=off -pthread -I films films/flood/film.cpp -o films/build/flood
    ./films/build/flood --mode preview            whole film, quarter size, with sound
    ./films/build/flood --mode final              the finished film
    ./films/build/flood --score-only out.wav      the soundtrack alone

## Which idea, and why

Both ideas were rendered with the path tracer before choosing (`films/flood/ideas.cpp`, stills in
`renders/flood/test/idea*.png`).

- **Dam break in a canyon.** The canyon was good at once (banded sandstone in a low sun). The water
  was not: the shallow-water surface is one height per cell, so the flood is a smooth lobe with no
  spray, and in a canyon large enough to be believable it covers a few percent of the frame. A
  mist volume fed from the bake's foam field made it a grey noisy block at preview samples and
  doubled the render time. The subject of the film was its weakest part.
- **Open ocean.** The first still already had a place, a destination and a mood. Its faults were
  all in the material (black patches, an oily mirror), which is work a film can do in an hour.
  The sea is closed-form, so there is no bake, and wave speed follows from wavelength, so scale is
  right by construction.

The ocean won.

## Shot list (written before the code)

| # | Shot | Frames | Size | Lens | Camera | Light | The viewer should feel | Sound |
|---|---|---|---|---|---|---|---|---|
| 1 | skim | 0-107 (4.5 s) | wide, low | 24 mm | flies at 14 m/s under two metres above the swell, riding it; tower, sun and buoy ahead | back light, sun 4.7 degrees up to the right of the tower, mist on the horizon | speed and scale: this is a big sea | wash that follows the water under the camera, wind, a far bell, the bed enters low |
| 2 | buoy | 108-179 (3.0 s) | medium | 35 mm, f/4 | tracks in and across at under a metre above the water, 13 m from a bell buoy; the swell lifts the buoy above the horizon | sun behind the buoy, tower beyond | weight: the swell throws tonnes of steel about | bell struck as the roll turns over, lapping and gurgle, wind drops |
| 3 | light | 180-263 (3.5 s) | wide | 32 mm | cranes from 2.6 m to 19.5 m and pushes in 50 m on the sun's bearing, so the sun stays behind the tower until the lamp's flash meets the lens on the last frames | sun eclipsed by the tower, glitter path at its foot | arrival and release | surf on the rock, the bed climbs a ninth and peaks with the flash |

Changes from the first plan: shot 2 went from 50 mm at 8 m to 35 mm at 13 m (at 50 mm the buoy
did not fit and the water was out of frame), and the beam drawn in the mist was dropped (below).

## Scale

Research note 05 says gravity sets the clock and that a sea reads small when its dominant waves
are quick. The swell here has a significant height of 3.6 m and a peak wavelength of 88 m, which
deep-water dispersion turns into 7.5 s between crests travelling at 11.7 m/s. Nothing is slowed or
sped up: story time equals film time in every shot. The camera in shot 1 does 14 m/s (27 knots),
the speed of a fast boat, and bobs with the waves longer than 40 m only. The buoy follows waves
longer than 5 m in position and longer than 9 m in tilt, a third of a second late, as a heavy hull
would. Mist (fog with a 25 m scale height) hides the horizon at about a kilometre.

## Look

- **Sea.** The mesh from `fluid::ocean_mesh` carries the swell. The film's own shader finds the
  surface under each pixel from the wave trains (as `ocean_material` does), adds wind ripples from
  two scrolling noise fields, and makes the mirror rougher with distance, because waves too small
  for a pixel still tilt the surface and that is what stretches the sun into a path. Index of
  refraction 1.333. Within 5 to 12 m of the lens the water is clear glass with absorption
  (0.55, 0.85, 0.84 per metre) over a glowing bed 7 m down, so the buoy's hull is seen bent
  through the surface; beyond that the same glow is added at the surface with a Fresnel weight
  and no ray is sent down, which halves the noise and the cost. Foam comes from the trains'
  Jacobian torn by noise, plus a ring of surf round the rocks and froth round the buoy.
- **Sky.** `Sky::Physical`, turbidity 2.6, sun 4.7 degrees up. High cloud is one sheet at 2.4 km
  with a thin, unbending glass material whose shader dims what is behind it and glows toward the
  sun: one hit, no noise, and the sea has something to reflect.
- **Fog** for depth: density 0.0021 per metre at sea level, halving every 25 m, forward scattering.
- **Grade.** Exposure +0.5 stop, contrast 1.14, saturation 1.18, a little magenta against the
  model's green-gold dawn, bloom, halation, anamorphic streak through the sun and the lamp,
  vignette, fine grain (0.009; see round 4 for why it was halved). The palette is two colours: gold sky, slate-blue water.
- **Lamp.** The lantern holds an emissive ball whose shader adds a flash when a beam's bearing
  lines up with the eye. The beams turn once in 14 s and are timed so the flash peaks on the
  film's last frames.

## Sound

Synthesised in `score()`, cut to the picture by computing it from the same functions that move
the picture:

- **Wash**: pink noise whose level and brightness follow the height and vertical speed of the
  water under the shot-1 camera, frame by frame, so the crest is heard when it is seen.
- **Surf**: lower noise that follows the swell at the foot of the rock, rising through shot 3.
- **Lapping and gurgle** in shot 2 from the buoy's heave, with `audio::water` bubbles.
- **Bell**: struck at the frames where the buoy's roll changes direction (found from the tilt
  function); three faint far strikes in the wide shots.
- **Wind**, low in the mix, lower still down at the water in shot 2. **Rumble** under everything.
- **Bed**: D drone with D2 and A2 from the start, F3 joins at the buoy, A3 D4 E4 swell through
  shot 3, a riser and a boom on the flash. Whooshes soften the two cuts.
- Mastered by the kit to -14.0 LUFS integrated, true peak -1.1 dBTP, loudness range 4.2 LU. The
  loudest moment is at 10.7 s, on the flash.

## Review rounds

Scores are mine, 1 to 10, judged from stills and frame strips (`renders/flood/test/`).

| Round | Seen on | Light | Composition | Motion | Materials | Sound | Overall |
|---|---|---|---|---|---|---|---|
| 1 | 9 blocking stills, quarter size (`b1`) | 6 | 5 | not judged | 4 | none yet | 5 |
| 2 | 960 px stills (`c-`, `d-`, `e-`) | 7 | 6.5 | not judged | 6 | 5 (first mix, measured only) | 6.5 |
| 3 | preview film strips, 9 final stills, review tools | 7.5 | 7 | 7 | 6 | 6.5 (measured, not heard) | 7 |
| 4 | joined preview with sound, `review.py`, contact sheet | 7.5 | 7 | 7 | 6 | 6.5 (measured, not heard) | 7 |

**Round 1, what was wrong and what changed.** The sea was a soft orange blur: no swell, no
glitter, and black patches where refracted rays found nothing. The buoy did not fit a 50 mm
frame. The tower floated over a pancake of rock. The beams were solid white wedges. A preview
frame of shot 1 took 17 s. Changes: a steeper sea (3.6 m, 88 m), the camera half a metre lower,
roughness that grows with distance, 35 mm at 13 m for the buoy, a plinth and a taller rock, shot
3 moved in to 215-165 m on the sun's bearing. For speed: hits from under water skip the wave
sum, the bed glows and so ends the path, 48 trains with noise ripples in place of 72, and
the sea casts no shadow. Preview frames fell to 2-5 s.

**Round 2.** The sky was an empty gradient; the water by the lens was murk, then (with a brighter
bed) swimming-pool turquoise; at turbidity 4.5 the sun's irradiance was 0.14 and nothing had a
lit side; the beams showed only as outlines. Changes: the cloud sheet; turbidity 2.6 with a stop
less exposure; a darker bed and a Fresnel-weighted glow beyond 12 m; froth round the buoy; the
beams hidden; the mix rebalanced toward the bed (wind -7 dB, pads +5 dB) so the loudest moment
moved from 9.5 s to the flash at 10.7 s.

**Round 3.** Frame strips of the preview showed three faults. (a) A straight line across the sky
three degrees above the horizon: the far edge of the cloud sheet. The sheet now reaches 2000 km.
(b) Orange lozenges by the rock in shot 3: three small wet rocks mirroring the sky. Removed.
(c) A turquoise wedge in the bottom right corner of shot 1 for about ten frames: the sea mesh
ended inside the frame and the bed showed. The mesh margin for that shot went from 0.12 to
0.5 rad, and the camera now also clears the true surface over the next second of travel.
What holds up: shot 2 (the buoy rolls, its lamp blinks, the swell lifts it against the sky and
drops the tower behind a crest), and the last twelve frames (the flash grows evenly, no pop).

**Round 4.** `films/tools/review.py` on the joined preview failed on ten counts of two kinds.
(a) Seven came from a three-frame fade up from black at the head: three abrupt changes, a flash
frame and three luma jumps of +0.10. The fade is gone; the film opens on a full picture and the
sound still fades in over a quarter of a second. (b) Shimmer of 3.96, 4.11 and 4.12 8-bit steps
in the three shots against a limit of 3. I rendered frames 229-231 four ways and measured them
the way `flicker.py` does: 3.86 with grain 0.018 at 4 samples, 3.86 at 8 samples, 0.97 with no
grain at 4 samples, 0.92 at 8. So it was the look's grain, not render noise, and more samples
would not have helped. Grain went from 0.018 to 0.009.
All three shots were rendered again and joined with the sound. The second run of `review.py`
gives `result: ok` on all five parts (probe, cuts, flicker, sound, shots): shimmer 2.50, 2.73
and 2.48 (95th percentile in shot 2 is 3.50, over the limit that applies to the mean), both cuts
found on frames 108 and 180, no luma jumps, pump at most 0.0015. The contact sheet in
`renders/flood/look/` is from this run. Scores did not move: nothing in the picture changed
but its first three frames and the grain.

## Numbers the driver measured

From the last preview run (`renders/flood/preview/review/review.md` and
`metrics-shot-NN.jsonl`): mean luma of the encoded picture 0.41-0.46 in shot 1, 0.35-0.54 in
shot 2, 0.51-0.52 in shot 3; clipped white is at most 0.07 %, 0.10 % and 0.43 % of a frame (the
last is the lamp's flash). Nothing important leaves
the frame by accident: in shot 1 the tower sits at x 0.44-0.46 and the buoy at 0.52-0.56; in shot
2 the buoy is deliberately lifted until the tower drops behind the swell; in shot 3 the tower is
at x 0.42-0.47 and grows from 31 % to 37 % of the frame height.

## Final render time

`final_q`: scale 0.667 (1280x536, resampled to 1920x804 by the look), 8 samples per pixel,
depth 4, denoised. Measured at 18:00 UTC, once the machine had gone quiet, with
`--mode final --frame N --threads 4` at full size on film frames 60, 150 and 230:
**5.1, 6.5 and 5.4 s of wall time** per frame (19.5, 24.7 and 20.6 CPU-seconds). The mean of
5.7 s times 264 frames is **25 minutes**, inside the 40-minute budget. An earlier measurement
under a load average of 14 gave 22.1, 22.0 and 20.6 CPU-seconds for the same frames, which
agrees. Three frames are a small sample and the encode is not in it. If the run is long,
lowering `final_q.spp` from 8 to 6 should take about a fifth off; I did not time that.

## What is still wrong

- **No beam in the mist.** The lamp flashes, but the shaft of light is gone (see the kit notes).
- **The sea casts no shadow**, so crests do not shade troughs and foam is lit as if on a flat
  sea. The tower, rock and buoy do shade the water.
- **Nothing disturbs the water.** The swell passes through the rock and the buoy; there is no
  breaking, wake or spray. The surf ring and the buoy's froth are painted by distance.
- **Water close to the lens is soft**: 0.667 scale and 8 samples leave the denoiser to smooth it,
  and shot 1's 180 degree shutter at 14 m/s smears the first few metres. Foam patches near the
  camera read as flat pale shapes, not bubbles.
- **The cloud is one flat sheet** that neither drifts nor has thickness.
- **The mist band at the horizon is blotchy** in the final stills (fog noise at 8 samples,
  smoothed into patches by the denoiser), and `shot3-f262-final.png` has a faint dotted line on
  the horizon at the left edge, probably the far rim of the sea mesh. Neither was chased.
- **The sun never comes out from behind the tower** in shot 3 as first planned; the flash arrives
  first and covers it. It reads as one event, which may be better, but it is not the plan.
- **The preview was rendered at 4 samples per pixel** (`--spp 4`; the film's own preview
  setting is 8) to fit the time. All three shots come from the last build.
- **Sound was measured, not heard.** Levels, peaks and the timing of the loud moments are
  checked; whether the noise layers sound like water is not.
- Shot 1's camera height is a hard maximum of three terms, so its vertical speed has corners.

## Kit notes (bugs, gaps, things that helped)

1. **A thin glass sheet seen against open sky leaves a bright line along its edge** after the
   render and denoise. Material: `transmission 1, thin true, ior 1.0`, colour set in a shader.
   Seen twice: the outline of a glowing cone (the lighthouse beam showed as two bright edge lines
   and no body) and a line across the sky at the far edge of the cloud plane. Expected: no line
   where the light behind is continuous. I did not isolate the stage; my guess is the albedo
   buffer (white for the sheet, sky colour for sky) meeting at that edge in `denoise_frame`.
   There is no command-line switch to turn the denoiser off, which would have settled it.
2. **`fluid::ocean_mesh` ends inside the frame when the camera is within about 2 m of the water**:
   `OceanMeshOpts::margin` is an angle (0.12 rad), but the trains push vertices sideways by a
   metre or more, which close to the camera is far more than that angle. `margin = 0.5` hid it.
3. **`fluid::ocean_material` gives an oily sea under a physical sky**: fixed roughness 0.04 and
   no colour for the body of the water, so refracted rays return black and the sun has no path.
   A roughness from the slope of the trains shorter than the pixel footprint (the Ocean knows
   each train's amplitude and wavenumber) and a term for light coming back up would fix both.
4. **`film.h` gives a shot no way to know which of its two calls per frame it is in.** A film
   that rebuilds a mesh from the camera (as `ocean_mesh` needs) pays twice unless it works out
   the shutter pass from `f.t * f.fps - f.local`. The camera is also not known in
   `film.animate`, so camera-dependent meshes have to be built in every shot's own function.
5. **`ShadeCtx` does not say whether a hit is a camera ray, a bounce or a shadow ray.** The sea
   shader costs a sum over wave trains and was being run for shadow rays leaving the water; I
   used `ng.y < 0` to spot them.
6. **Shadow rays toward a low sun over the ocean mesh are slow.** With the sun 5 degrees up
   they travel hundreds of metres just above the surface. `casts_shadow = false` on the sea was
   one of four changes that took a preview frame of shot 1 from 17 s to about 4 s.
7. `Sky::Physical` at a 5 degree sun and turbidity 4.5 gives the sun an irradiance of 0.14 (the
   convention is 3 for a key): correct for the model, but worth a line in the docs.
8. Helped: a thin glass sheet with ior 1 and a shader is a noise-free way to tint and add light
   (the cloud layer); `shot.story()`; the per-frame metrics; `sound.py`'s list of loud moments.
