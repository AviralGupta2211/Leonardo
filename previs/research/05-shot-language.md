# Shot language in numbers

Checked 25 December 2026. Tags: [doc] a maker or standard says so, [meas] someone measured it, [ours] calculated or
inferred here. Thresholds tagged [ours] are starting values to tune on real films.

## What to do

1. **Keep two layers.** Numbers go to the scene, the crew sheet and the checker. Words go to the video model, because tests found that degrees and millimetres in text change little (note 03).
2. **Write field of view beside every focal length.** "35 mm" is 54 degrees wide on full frame and 39 on Super 35.
3. **Compute shot size from head height over frame height, then print the name and the cut point.** Names alone are read loosely.
4. **Measure moves in percent of frame, and write them as type, amplitude, speed.** Lens and distance decide what a metre per second looks like.
5. **Keep pans and background sweep under 14 percent of frame width per second at 24 fps.** That is RED's one width in seven seconds.
6. **Write one framing term, one main move and one action per shot.** The makers of FLUX 3 Video advise it, and combined moves in text often come out nearly still (note 03).
7. **Build handheld from slow noise: base 0.3 Hz, gain 0.4 per octave, 0.2 degrees RMS per axis.** This matches captured shake; Unity's mild handheld preset is about four times larger.
8. **Use roll to tell handheld from a supported camera.** Heads, dollies and rails do not roll; every captured hand did.
9. **Prefer six shots to eight in 30 seconds.** With a 3 second floor per shot, eight leave only 6 seconds for rhythm. (*Withdrawn on 26 December.* Six shots in 30 seconds were felt to be slow. The floor falls away when each shot is generated alone and trimmed: aim for 12 to 15.)
10. **Fail a cut when the angle changes under 30 degrees and the size under 1.5 times.** It reads as a jump.
11. **Accept shot size within one step in the checker.** The best vision model matches reference labels 70 percent of the time, but 94 to 97 percent within one step.

## Lens and sensor

W and H are the used sensor width and height in mm after the crop, f the focal length, d the distance, S the subject height.

- Field of view: `hfov = 2 atan(W / 2f)`, `vfov = 2 atan(H / 2f)`; full-frame equivalent: `f_eq = f 36 / W`
- Frame height at the subject: `F = d H / f`; subject share of the frame: `p = S f / (d H)`; distance for a wanted share: `d = S f / (p H)`
- Crop keeping the width: `H = W / aspect`, so full frame gives 20.25 mm at 16:9 and 15.06 mm at 2.39:1

| Horizontal field, degrees | 18 mm | 24 | 35 | 50 | 85 | 135 |
|---|---|---|---|---|---|---|
| Full frame, 36 mm wide | 90 | 74 | 54 | 40 | 24 | 15 |
| ARRI ALEXA 35, 4.6K modes, 27.99 mm | 76 | 61 | 44 | 31 | 19 | 12 |
| ARRI ALEXA 35, 4K 16:9, 24.88 mm (classic Super 35) | 69 | 55 | 39 | 28 | 17 | 11 |

One lens on one camera body has two fields of view, and "35 mm" on Super 35 is 1.45 times tighter than on full frame.
Write: `35 mm on full frame (54 degrees wide, 16:9)`. In Three.js set `camera.filmGauge = 36` first; the default is 35 (note 08).
At 2.39:1 the same lens needs 1.34 times the distance to keep the same shot size.

## Shot sizes

Derived from body proportions: standing adult of 1.70 m, head 0.13 of stature, 5 to 8 percent headroom [ours].
Names and cut points follow the seven-step rubric of the December 2026 shot size study, with its wide split into full and wide.

| Name | Bottom edge falls at | Head / frame height | Eyes from top | Distance, 35 mm full frame 16:9 |
|---|---|---|---|---|
| Extreme close-up | inside the face | over 1.0 | any | under 0.4 m |
| Close-up | collar or just below shoulders | 0.52 to 1.0 | 34% | 0.4 to 0.7 m |
| Medium close-up | mid chest | 0.36 to 0.52 | 28% | 0.7 to 1.1 m |
| Medium | waist | 0.24 to 0.36 | 23% | 1.1 to 1.6 m |
| Cowboy, medium wide | mid thigh to below the knee | 0.14 to 0.24 | 18% | 1.6 to 2.7 m |
| Full | feet in, body 60 to 95% of height | 0.08 to 0.14 | 14% | 2.7 to 4.9 m |
| Wide | body 25 to 60% | 0.033 to 0.08 | any | 4.9 to 12 m |
| Extreme wide | body under 25% | under 0.033 | any | over 12 m |

"Eyes on the upper third" therefore holds only for close-ups. "Medium" is the loosest word: the MovieShots data set uses it
for anything from the knees or the waist up. Print "medium shot, waist up".

## Heights and angles

- **Height**, standing adult: ground under 0.3 m, knee 0.5, hip 0.9, shoulder 1.4, eye 1.6 (seated about 1.2), aerial over 6.
- **Angle**: eye level, pitch within 10 degrees; low, looking up 10 to 60; high, looking down 10 to 60; overhead, looking down over 60; Dutch, roll over 5.

The words come from CineScale2 [doc], the values are ours. Store both: a knee-height camera can be level.

## Motion to word table

Work on the smooth path. Convert each part to its effect on the picture over the shot, in percent of frame:

- pan `100 dyaw / hfov`, tilt `100 dpitch / vfov`
- truck `100 dx f / (d W)`, pedestal `100 dy f / (d H)`, with dx and dy taken in the camera's starting heading
- push `100 ln(d0 / d1)`, zoom `100 ln(f1 / f0)`; size ratio `r = (f1 / d1) / (f0 / d0)`

Test in this order [ours]. A part counts when it reaches 5 percent. Keep the two largest.

| Test | Word |
|---|---|
| Subject travels over 0.5 m and 15% of d, camera path is over half of that in the same direction, r 0.75 to 1.33 | **follow from behind** if the subject heads within 45 degrees of the view, **lead, moving backward** if over 135, else **side tracking** |
| `abs(ln(f1/f0))` and `abs(ln(d1/d0))` both over 0.2, r within 10% of 1 | **dolly zoom** |
| Camera azimuth about the subject changes 45 degrees or more, distance within 25% | **orbit, arc**; 15 to 45 is a **short arc** |
| Zoom part | **zoom in, out** |
| 95th percentile yaw rate over 100% of width per second | **whip pan** |
| Pan part, tilt part | **pan left, right**; **tilt up, down** |
| Forward or back part | **push in, pull out** if r changes over 5%, else **dolly forward, back** |
| Side part | **truck left, right** |
| Vertical part | **pedestal up, down**; **crane** from 1.2 m of travel |
| Roll changes 3 degrees or more | **roll clockwise, counterclockwise** |
| Nothing passes | **static** |

Steadiness comes from RMS roll rate in a 4 second window: under 0.1 degrees per second **locked** or on rails, 0.1 to 1
**subtle handheld**, 1 to 6 **handheld, walking**, over 6 **violent shake**. A smoothing residual failed at this, because
calm hand motion sits below 0.5 Hz.

Test: 4,200 random single moves (18 to 85 mm, 1.2 to 8 m, three frame shapes) got the right word 100 percent of the time
with no shake, 99.8 with captured calm shake and 99.0 with walking shake. That checks the rules against their own
definitions, not against films. The E.T. film trajectory code calls a camera axis still below 0.02 m/s, a person below 0.22 [doc].

## Speeds

`pan speed = percent per second x hfov`; `truck speed = percent x d W / f`; `size growth per second = v / d`.

| Picture speed, % of width per second | Reads as [ours] | Pan at 24 / 35 / 85 mm, degrees per second | Truck at 3 m, 35 mm |
|---|---|---|---|
| 1 to 6 | slow | up to 4 / 3 / 1.4 | up to 0.19 m/s |
| 6 to 14 | normal | up to 10.5 / 7.8 / 3.4 | up to 0.43 m/s |
| 14 to 33 | judders unless a subject is followed | up to 24 / 18 / 8 | up to 1.0 m/s |
| 33 to 100 | hard to read | up to 74 / 54 / 24 | up to 3.1 m/s |
| over 100 | whip | above | above |

RED sets the 14 percent line for 24 fps and a 180 degree shutter [doc]. A judder study calls it the fast limit of
traditional shooting. It found frame rate the strongest factor, then brightness and speed; shutter angle had no
significant effect [meas].

Real gear [doc]: a Supertechno 50 crane telescopes at up to 2 m/s. The MRMC Bolt robot reaches 5 m/s on track and 350
degrees per second in pan and tilt. Flag anything faster as impossible to shoot.

Two consequences [ours]. An orbit sweeps the background like a pan: 90 degrees at 35 mm needs 11.6 seconds to stay under
the line, so arc about 30 degrees in 4 seconds. A push from waist to mid chest at 50 mm covers 0.57 m, or 0.1 m/s over 6
seconds: choose the start and end sizes and let the program derive the speed.

## Handheld shake

Measured here from the CC0 Camera Shakify clips, 24 fps, which their authors call captured shake. Rig and lens are not stated.

| Clip type | Tilt / pan / roll, degrees RMS | Rate, degrees per second RMS | Where the energy sits |
|---|---|---|---|
| Calm close-up, wedding | 0.24 / 0.18 / 0.22 | 0.3 to 0.4 | 97% below 0.5 Hz |
| Walking | 0.61 / 0.23 / 0.75 | 0.9 to 3.3 | step peak near 1.35 Hz |
| Searching, active | 1.6 / 1.3 / 1.1 | 2.7 to 3.6 | drift below 0.5 Hz |
| Running | 1.6 / 1.2 / 2.2 | 14 to 22 | tilt 2.4 Hz, pan and roll 1.2 Hz |

Recipe [ours, fitted to the table]: per axis, six octaves of smooth gradient noise, base 0.3 Hz, each octave twice the
frequency and 0.4 times the amplitude, scaled to the RMS above, separate seeds. Walking adds a sine at the step rate on
tilt (0.33 degrees RMS) and one at half that rate on roll and tilt (0.4). The calm version reproduced the measured band
shares within a few percent. Unity's Cinemachine manual agrees on shape: rotation over position, layers at 0.1 to 0.5,
0.8 to 1.5 and 3 to 4 Hz, less on long lenses [doc].

Convert by lens: 0.2 degrees is 0.34 percent of width at 35 mm and 0.82 at 85 mm. Position shake in the clips has no stated
scale, so it is unmeasured.

## Editing

**Length.** Mean shot length fell from about 10 seconds in the 1930s and 1940s to under 4 after 2000, across 160 films
(a later paper by the same group says 14 and 4.5) [meas]. In six films from 2000 and 2010 the widest shots last about
4.5 seconds and the tightest 2.5 [meas]. Trailers average 3.95 [meas]. By genre, 1997 to 2016,
from crowd-sourced Cinemetrics data: action 4.0, adventure 5.1, science fiction 6.2, drama 14.8 [meas]. A few long-take
films skew this: one ten-shot film lifts horror from 8.4 to 15.7.
Lengths are roughly lognormal with a shape near 0.8, and the median is 0.62 of the mean [meas].

**Eight in thirty.** The mean is 3.75 seconds, normal for current films. Meta advises 3 seconds or more per shot when a
draft is followed (note 01), which leaves 3, 3, 3, 3, 3.5, 4, 4.5, 6. Six shots allow 3, 3, 4, 5, 6, 9. Give long slots to
wide shots and moves, short slots to close-ups and reactions.

**Rules as tests.** An automatic editor for 3D scenes scored cuts this way, and 21 viewers rated edits higher with the rules on [meas]:

- 180 degree rule: the left to right order of two characters in frame must not reverse across a cut. In 3D [ours]: `sign(cross(B - A, camera - A).y)` holds, unless the camera crosses in shot or a view within 15 degrees of the line sits between.
- 30 degree rule: view angle and apparent size, judged together; worst when neither changes.
- A character's screen position, gaze direction and motion direction stay close across the cut. Matching singles look at each other: one right, one left.
- Match on action [ours]: cut inside the movement, with pose and velocity continuous across it.

## Previs practice

- **Left out:** secondary animation, detailed lighting, effects the story does not need, fine models. **Kept:** action, real lenses, a named camera and frame range per shot. A professional course adds: do not over-move the camera [doc].
- **Techvis** turns the approved shot into measurements: how fast and high the camera travels, all camera paths on one plan, eyeline heights. The Third Floor delivers anything from one PDF to hundreds of diagrams [doc].

A line for our spec [ours]:

`S03 | 8.0-11.5 s, 84 frames | 35 mm full frame, 54 deg wide | camera 1.4 m high, level, 1.3 m from Maya | medium, waist up, frame left, looks right | push in 0.4 m at 0.11 m/s, ends medium close-up | subtle handheld | line: left of A-B | ends on her turn`

## Draft checker

| Fault | Rule [ours] |
|---|---|
| Cut at a joint | a frame edge within 5% of frame height of a visible knee, 3% of an ankle, wrist, elbow or chin |
| Headroom | over 20%, or between 0 and 2%, for medium and tighter; close-ups may crop the crown by 3% or more |
| Eye line | eyes outside 20 to 45% from the top, medium and tighter |
| Camera in a wall or floor | a 0.25 m sphere swept along the path touches geometry, or height under 0.1 m |
| Blocked view | rays from camera to face and chest hit a set piece for over 20% of the shot, unless marked |
| Crossed line, twin cuts | the editing tests above |
| Unmatched singles | paired close-ups differ by over 15% in head share or 0.1 m in height against the eyes |
| Too fast | background over 14% per second with no followed subject, or subject over 33% across frame |
| Dead shot | static camera, no subject motion over 5% of frame, longer than 4 seconds |
| No time to read | under 1 second, or a wide shot under 2 |

## Words video models understand

MiniMax publishes the clearest official pattern: motion type, amplitude ("the range of compositional change"), speed, in a
plain sentence [doc]. That is what our numbers measure, so a program can write it:

| Measured [ours] | Words |
|---|---|
| Change over the shot under 25% of frame / 25 to 70 / over 70 | with small amplitude / nothing / with large amplitude |
| Under 6% per second / 6 to 14 / over 14 | at slow speed / nothing / at fast speed |
| Type, from the motion table | pushes in, pulls out, pans, tilts, trucks, pedestals, arcs, tracks, zooms, rolls, holds a static shot, shakes slightly or strongly |
| Field over 65 degrees / 40 to 65 / 25 to 40 / under 25 | wide view, strong perspective / natural view / slightly long lens / long lens, flattened background |
| Camera height against the subject | at her eye level, from hip height, from the floor looking up |

Example: "The camera pushes in with small amplitude at slow speed until she is framed from mid chest up."

- A recognition model trained on 43,000 clips is reliable for static, dolly, pan and truck. Zoom, roll and focus shift stay hard, and follow is mistaken for static or pan. It scores 72 on one move and 64 on two; untrained general models score 38 to 43 (CamChoreo) [meas].
- In generation from text, scores out of 100 were eye level 76, static 74, tracking 27, tilted frame 14 (MSBench, note 03) [meas]. Avoid Dutch angles; describe tracking through the subject's place in frame. With a draft video attached, most models tested held camera rotation within 1.7 to 3.6 degrees (PROWBench) [meas], so let the draft carry the exact path.
- MiniMax says to move the camera, not cut, when only distance or a slight angle changes [doc]: the 30 degree rule.

## Not settled

- Which sensor a video model assumes for "35 mm". Test: one scene at 24, 35 and 85 mm, with and without degrees, field of view by pose estimation.
- Whether amplitude and speed words are graded or only on and off. Test: three sizes of one push, five takes each.
- The head share limits between sizes. Test: label 100 film stills by hand and fit the edges.
- Shake above 4 Hz, which capture smoothing may have removed. Test: a phone gyroscope log on a shoulder rig.

## Sources

- ARRI ALEXA 35 recording formats, https://www.arri.com/resource/blob/296424/88454a5a3dee9fe1d3fd68e75aa3411e/alexa-35-recording-format-poster-data.pdf
- RED, Panning speed best practices, https://www.reddigitalcinema.com/red-101/camera-panning-speed
- Chapiro et al. 2019, https://achapiro.github.io/Cha19a/cha19a.pdf
- MRMC Bolt, https://www.mrmoco.com/motion-control/bolt/ ; Supertechno 50, https://www.afcinema.com/IMG/pdf/f/b/0/50_supertechno_specs.pdf
- MiniMax H3 prompt reference, https://github.com/MiniMax-AI/MiniMax-H3 (h3-prompt-writing, base-en.txt)
- Black Forest Labs, https://docs.bfl.ai/guides/prompting_video_camera_terms.md
- PROWBench, October 2026, https://arxiv.org/pdf/2610.02205 : camera error with a draft
- CamChoreo, August 2026, https://arxiv.org/pdf/2608.10932 ; CameraBench, 2025, https://arxiv.org/pdf/2504.15376 : motion words
- A framing problem, December 2026, https://arxiv.org/html/2612.00116 : shot size
- MovieShots, 2020, https://arxiv.org/pdf/2008.03548 : trailers
- CineScale2, 2023, https://pmc.ncbi.nlm.nih.gov/articles/PMC10562658
- E.T. trajectories, https://github.com/robincourant/the-exceptional-trajectories
- Cutting et al. 2011, https://pmc.ncbi.nlm.nih.gov/articles/PMC3485803 ; Cutting and Armstrong 2015, https://link.springer.com/article/10.3758/s13414-015-1003-5 : shot length
- Salt 2011, https://cinemetrics.uchicago.edu/article/616e7ecc-7915-4768-b84d-7dec79aa77c2
- Stephen Follows, 2017, https://stephenfollows.com/many-shots-average-movie/
- Galvane et al. 2015, https://ojs.aaai.org/index.php/AAAI/article/view/9288
- Camera Shakify 0.5.1, https://github.com/EatTheFuture/camera_shakify
- Unity Cinemachine, https://docs.unity3d.com/Packages/com.unity.cinemachine@3.1/manual/CinemachineNoiseProfiles.html
- SIGGRAPH Asia 2012 previs course, https://history.siggraph.org/wp-content/uploads/2025/08/2012-SA_Courses_Wong_Previsualization-Assisting-Filmmakers.pdf
- The Third Floor, What is techvis, https://thethirdfloorinc.com/?p=3879
