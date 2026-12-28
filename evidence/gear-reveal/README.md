# Gear reveal • a hidden design change behind a passing arm

[First cut](first.mp4) · [Revised cut](revision.mp4) · [Scene and tools](../../experiments/gear_reveal) · [Issue 229](https://github.com/AviralGupta2211/Leonardo/issues/229)

![First cut, frame 1](wide.jpg)

**The shot.** 108 frames at 1920 × 1080 and 24 fps with 48 kHz sound, built in Blender 4.5 from
public code. The camera drops from the whole gearbox to the large wheel. The workshop light goes
down as the inspection lamp comes across. A steel inspection arm swings close to the lens and
covers it for three frames. On frame 78 its ruby ball touches a hardened pin with a knock, and for
that moment the focus goes to the ball.

**The note.** While the arm covers the lens, the wheel changes from seven straight spokes to nine
swept ones. The opening also lasts three frames longer. The teeth, their pitch and phase, the
close camera with its focus pull, the arm and the sound stay as they were.

**What a later production can reuse.** A store that files each frame under everything that can
change its pixels, a judge that starts again from the saved project, planted faults that the judge
must refuse, and a test that finds where a hidden change reaches the light.
Keeping all light that the change does not touch makes frames 1.3 times faster where more
than half of the picture changes, and 3.3 times where about an eighth does.

> **No person has approved the look.** Codex went through the cuts of `cf00106` frame by frame and measured the
> sound. The touch on frame 78 reads well, and Codex would keep the arm's pass. It asked for a glint on the dial as it
> leaves, and for light on the engraving a little longer. Both are in now. Nobody has reported yet on this
> version, on the film at full speed or on its sound as a whole.
> The tools say `approved` for the take that a revision starts from. That is only a name.

| First cut, frames 62 and 108 | Revised cut, frames 62 and 108 |
|---|---|
| ![Seven straight spokes](first-0062.jpg) | ![Nine swept spokes](revision-0062.jpg) |
| ![Last frame of the first cut](first-0108.jpg) | ![Last frame of the revised cut](revision-0108.jpg) |

## Against Forge

[Forge](../44-forge/README.md) is the picture to beat. Its frame 48 was reproduced first from the
public scripts (mean difference 0.87 of 255). The crops are 480 × 270 pixels, neither enlarged nor
sharpened. Forge is on the left. From the top: tooth flanks and hub on frame 1, bearing on frame 52.
Forge is a still. This shot moves, with motion blur and lens blur.

![Native crops, Forge left, this shot right](forge-crops.png)

## What the revision changed

![Frames 52 to 60, first cut above, revised cut below](cover-steps.jpg)

**The change itself cannot be seen.** The wheel changes on frame 56. That frame was rendered again and is
the same in every pixel. On frame 57 the largest difference is 0.02 steps of 255. Only on frame 58 the
arm gives the wheel free.

Frames 1 to 25 and frame 55 need no new render, they are those of the first cut. On frames 26 to 54 only the
camera differs, from frame 56 on only the wheel. The checksums of all pixels show it, for the
[first](first-pixels.txt) and the [revised cut](revision-pixels.txt). This holds for the rendered pictures. In
the coded films a shared frame can differ by up to 1.8 steps of 255 on average, because the encoder weighs
each frame against later ones.

The map shows the old frame, the new frame and every pixel that moved by more than 2 steps
of 255. The new web also changes what its neighbours, the bearing and the stone mirror and how they
are lit. The arm is untouched, but it mirrors the wheel. Changed pixels on the arm are blue. A
helper render in which nothing but the changed wheel gives light shows that they see the wheel.
[All values](changes.json).

| Frame | Picture changed | Arm in the picture | Arm pixels changed | Largest change on the arm | Changed arm pixels that see the wheel |
|---|---|---|---|---|---|
| 58 | 15% | 73.5% | 0.1% | 40 | 100% |
| 60 | 54% | 2.9% | 0.0% | 3 | 100% |
| 62 | 51% | none | | | |
| 70 | 42% | 0.4% | 24.4% | 34 | 100% |
| 78 | 37% | 0.2% | 7.3% | 9 | 100% |
| 96 | 32% | 0.3% | 8.3% | 13 | 100% |

![First cut, revised cut and the change map for six frames](change-map.jpg)

## Every part can be edited

[shot.json](../../experiments/gear_reveal/shot.json) holds the wheels, finishes, bench, camera path,
lens, shutter, focus, arm, contact frame, lights, sound levels and render settings. A revision is a
second file with only what differs, for example [revision.json](../../experiments/gear_reveal/revision.json).
`--set arm.contact_frame=80` changes one value for one take.

The audit ([first cut](first-audit.json), [revised cut](revision-audit.json)) opens the saved project
and measures teeth, pitch, rotation, clearance, cover and contact at three moments of every
exposure. Both cuts pass. The arm hides the whole picture on frames 55 to 57 at every
moment of the exposure, and on frame 54 no ray from the lens reaches the wheel any more. The web
changes on frame 56. The ball meets the pin on frame 78.0.

Each edit below was made twice on a small copy of the film (320 × 180 pixels). The first time it could
use every picture that earlier edits had left. The second time its changed pictures were rendered
for it alone. Both times gave the same pixels, the same sound samples and the same film, byte for
byte. After the undo the film is the first one again, also byte for byte.

| Edit | Frames rendered | Frames reused | With the store | Apart |
|---|---|---|---|---|
| The first cut | 108 | 0 | 357 s | 350 s |
| The director's note | 82 | 26 | 288 s | 372 s |
| Contact and knock two frames later | 39 | 69 | 162 s | 386 s |
| Dimmer lamp | 108 | 0 | 329 s | 453 s |
| Softer knock | 0 | 108 | 30 s | 27 s |
| Undo, back to the first cut | 0 | 108 | 25 s | 28 s |

These times come from a busy machine and only compare the two columns. [All results](edits-and-faults.json).

## The judge and what it refuses

The judge trusts nothing that a take says about itself. It opens the saved project, audits it and
decodes the delivered film. It renders every changed frame and eight others again, small, and
compares them with the delivered pictures. A few frames it renders again in full, in a new process
and without the store. These must match exactly. The reports: [first cut](first-judge.json),
[revised cut](revision-judge.json).

| | First cut | Revised cut |
|---|---|---|
| Verdict | passed | passed |
| Full renders (frames): largest difference | 5 (55, 56, 59, 78, 108): 0 | 7 (4, 22, 55, 56, 59, 78, 108): 0 |
| Largest difference to a small render (limit 45) | 26 | 25 |
| Largest error of a frame time | 0.3 µs | 0.3 µs |
| Lowest likeness of the coded picture (SSIM) | 0.985 | 0.985 |
| Shift of the coded sound, and signal to error | 0 samples, 34 dB | 0 samples, 34 dB |
| Knock after the measured contact, master / film | 0.4 / 0.4 ms | 0.4 / 0.4 ms |
| Most blown out frame | 0.08% of frame 13 | 0.08% of frame 13 |
| Most black frame | 7.5% of frame 51 | 7.4% of frame 51 |

These faults were planted in the small copy, one at a time. Each was refused, by the tests named here.
Then each spoiled store was repaired. That took one frame at the most and brought back the same pictures,
sound and film, read from the files.

| Planted | Refused by |
|---|---|
| Reflections and shadows of the old wheel on frame 62 | shadows keep their detail; every frame looks like its project; full renders match |
| Frame 62 of the first cut in the revised one | every frame looks like its project; full renders match |
| Frame 61 shown twice | no picture stands still; every frame looks like its project; full renders match |
| The new web turned by 0.004 radians | project passes the audit; full renders match |
| The first cut, sold as the revision | project passes the audit |
| Knock 10 ms late in the master and the film | knock is on the contact; the sound changed only where the plan says |
| Knock 10 ms late in the film only | film sound is the master; knock is on the contact |
| Sound that stops 32 samples early | sound ends with the picture; no gap in the film's sound |
| A lamp half as strong again, so that the metal burns out | lights keep their detail |
| Frame 63 filed under the name of frame 62 | the store refuses it |
| The same with its own record | the store refuses it |
| The film track of the first cut under the name of the revised one | the store refuses it |
| Frame 63 with a record that claims to be frame 62 | no picture stands still; every frame looks like its project; full renders match |
| The film track of the first cut with a new checksum | every frame is its picture; coding keeps the picture |

## Noise and flicker

Each crop of 480 × 270 pixels was rendered twice more without a denoiser, with 512 samples each and
other random numbers. The error is the distance of the rendered frame, before grain and coding, from what
these two agree on, in steps of 255. The two are independent, so their own noise cancels out of this
distance on average. It is listed next to it. Flicker is what moves between neighbouring frames although
it does not in the references. In the revised cut the crops show the arm as it leaves the new wheel, and the
new spokes mirrored in the balls of the bearing. All values: [first cut](reference.json),
[revised cut](reference-revised.json).

| Crop | Largest error | Noise of the reference | Largest flicker | Smallest real change |
|---|---|---|---|---|
| First cut: bearing, frames 85 to 86, at 1100, 800 | 3.7 | 5.5 | 5.3 | 59 |
| First cut: fast teeth, frames 42 to 43, at 400, 500 | 2.9 | 3.9 | 3.7 | 48 |
| First cut: hub, frames 66 to 67, at 1160, 400 | 3.0 | 3.5 | 4.2 | 42 |
| First cut: teeth, frames 94 to 96, at 300, 420 | 3.8 | 4.1 | 5.4 | 40 |
| Revised cut: mirror, frames 62 to 63, at 560, 680 | 3.1 | 4.5 | 4.3 | 74 |
| Revised cut: reveal, frames 59 to 60, at 700, 230 | 2.5 | 4.5 | 3.0 | 84 |

## Speed

**Twice as fast was not reached for the new wheel.** Both ideas together render the timed frames 1.40 times faster than the fastest usual way found here. For the whole note that gives about 1.2 times, because 29 of its 82 frames have another camera, and old light cannot help there. A note that touches less of the picture gains more: when only the rack of pins leaves the bench, frames come 3.3 times faster. The films above hold no old light. All their frames are whole renders with at least 48 samples, and their denoiser already gets the tool marks.

### Where the time goes

| Part of frame 64 | Seconds | Share |
|---|---|---|
| Light that comes straight from a lamp or a light panel | 94.7 | 50% |
| Light that one more surface sends on | 35.0 | 18% |
| Light from later bounces | 43.2 | 23% |
| Denoiser | 12.8 | 7% |
| Scene, one sample and writing the picture | 4.8 | 3% |
| **Everything** | 190.4 | |

### Timed trials

Every trial starts a new process, opens the project and writes frames 64, 77 and 90 of the revised cut,
while the machine has nothing else to do. The order turns around after each round. The errors are
distances to references with 1,024 samples, in steps of 255.

| | Samples | 3 frames, middle of 3 rounds | Slowest and fastest round | Times faster | Peak memory | Error, lettering | Error, bearing |
|---|---|---|---|---|---|---|---|
| Whole frames, Blender's usual denoiser setup | 48 | 512 s | 520 / 482 s | 1.00 | 2.4 GB | 4.54 | 2.67 |
| Whole frames, the denoiser gets the tool marks | 45 | 455 s | 485 / 433 s | 1.13 | 2.6 GB | 3.92 | 2.62 |
| Old light kept where nothing changed | 48 | 407 s | 416 / 386 s | 1.26 | 3.0 GB | 4.54 | 2.67 |
| Old light and tool marks together | 45 | 367 s | 369 / 356 s | 1.40 | 2.9 GB | 3.92 | 2.62 |

The first row is the fastest usual way found here: only the frames that change, all cores, and a scene
that stays in memory between frames. The two ideas:

- **Old light.** Blender gives a pixel the same random numbers every time. A light path that meets
  neither the old nor the new wheel therefore comes out the same to the last bit. Two samples in every pixel of both
  projects show where the film would change. Only there the frame is rendered again, through black
  stencils before the lens. The denoiser then gets one picture of old and new light. If more than 90%
  would be open, the whole frame is rendered.
- **Tool marks for the denoiser.** With them, 45 samples come closer to a clean picture than 48 without them, on both crops.

The first cut has to keep its raw light, 42 MB a frame, and needs the two quick samples too,
8 s a frame. With its 3 whole frames, which are needed anyway, that took 9 minutes.

### Is it the same picture?

Every frame from 57 to 108 was compared with the finished whole one. On average 55% of the picture
is open, between 0% and 77%. Of 51 million kept pixels, 164 would be off by more than
8 steps of 255, the worst by 20.4. The largest group over 4 steps has 103 pixels. 333 pixels would
flicker by more than 8 steps. The way back to the old wheel finds exactly the same places.

In the timed frames 64, 77 and 90, 7 of 6.2 million pixels are off by more than 8 steps with old light alone, the
worst by 10.1, and 2 with both ideas, against whole frames with the same samples and guides.
Some frames were then really made this way and compared after the denoiser. Frames 58 to 64, from the
moment the arm gives the wheel free: none of 14.5 million pixels is off by more than 8 steps, the worst by 5.9, and none flickers by more than that from one frame to the next. The way back on frames 62 to 64: none of 6.2 million pixels is off by more than 8 steps, the worst by 5.3, and none flickers by more than that from one frame to the next.

Frame 63 is in there because Codex found a pixel on it, at (61, 616), that is 8.004 steps off on its own
machine. Its reference with 131,072 samples is about equally far from both pictures there, 3.9 steps,
so it names no winner.

### A small note

How much old light saves depends on how much of the picture a note touches. The new wheel touches more than
half of the close-up. [small-note.json](../../experiments/gear_reveal/small-note.json) only takes the rack of
pins off the bench. On frames 10, 40 and 90 that opens 14%, 17% and 7% of the picture: the place where the rack stood,
the table that it shaded, and metal that mirrored it. Old light makes these frames **3.3 times faster**, 142 s
instead of 464 s in the middle of three rounds. 11 of 5.5 million kept pixels are off by more than 8 steps of 255,
the worst by 19.6. This note was only timed, it is in neither film.

![Above the new frames 10, 40 and 90, below the first cut with the parts that get new light](small-note.jpg)

### The whole delivery

| | Frames rendered | Render | Project, audit, names, sound | Film | Judge | Together |
|---|---|---|---|---|---|---|
| **From nothing.** First film, or the revised film with an empty store | 108 | 4.9 hours | 9 s | 31 s | 28 minutes | 5.4 hours |
| **Revision.** The note, with the frames of the first film at hand | 82 | 3.9 hours | 9 s | 31 s | 28 minutes | 4.4 hours |
| The same with both ideas | 82, of these 53 in part | 3.1 hours | 9 s | 31 s | 28 minutes | 3.6 hours |
| **Small note.** The rack of pins leaves the bench, in every frame | 108 | 4.9 hours | 9 s | 31 s | 28 minutes | 5.4 hours |
| The same with old light | 108 in part | 1.7 hours | 9 s | 31 s | 28 minutes | 2.2 hours |
| **Rebuild.** Softer knock, all frames at hand | 0 | 1 s | 9 s | 0 s | 28 minutes | 29 minutes |
| Undo, all frames at hand | 0 | 1 s | 9 s | 0 s | 28 minutes | 29 minutes |

The render times of the first five rows are worked out: the timed frames above stand for the close-up,
frame 10 (138 s) for the start and frames 30 and 46 (140 and 156 s) for the camera move. The
four frames with twice the samples count twice. The gain of the small note on its three timed frames stands for the whole film.
The rows with old light also count the quick look at the first cut, 8 s a frame. The real renders shared the machine with tests, so
their own clocks say little. Everything else was measured on the quiet machine, the judge once, on
the revised cut. All of it ran on 4 processor cores without a graphics card. The store holds 1.0 GB of finished frames for the first cut and 0.75 GB more for the revised one. One person decides once: which wheel,
and how many frames longer the opening lasts.

Raw numbers: [trials](speed.json), [parts of one frame](profile.json), [old light on every frame](kept.json),
[frames really made with it](made.json), [the way back](made-undo.json), [single times](times.json),
[trials of the second setup](second-speed.json),
[trials of the small note](small-note-speed.json).

### What brought no gain

Errors in steps of 255 on frame 62 of the revised cut, lettering or bearing, if nothing else is said.

| Idea | Result |
|---|---|
| Fewer samples, with the tool marks as guide | The error falls slowly with the samples. Lettering: 3.44 with 16, 2.62 with 48. Blender's setup needs 48 for 2.87, the tool marks 45 at the most. Below that the picture gets worse |
| Light of the frames before and after, moved along with each part | Lettering 3.50 → 3.81 and bearing 4.22 → 4.43. With a guard against wrong light 3.40 and 4.11. The gain is lost in blur |
| More samples where the noise is, fewer elsewhere | Lettering 2.87 → 2.75 with 54 samples on average instead of 48. Bearing 3.01 → 3.86 with 39, and 2.89 with 66. No gain for the time |
| Path guiding, Blender learns where light comes from | Lettering 2.62 → 2.34 for 20% more processor time, bearing 2.93 → 2.91 for 31% more. It also mixes the random numbers, so old light could not be kept |
| 16 samples first, the other 32 only where two denoised halves differ | Frame 90. The denoiser wipes the tool marks off softly lit steel when it gets 16 samples, and both halves lose the same marks. So the places that need more samples cannot be found this way |
| Fewer samples only on the stone table | Not built. The table fills 35% of frame 30, 13% of frame 46 and nothing from frame 54 on, so the revision could gain 9% at best |
| Finished old light plus the difference that 16 samples show | Correct on average. But most of the changed part shows the new wheel itself, and there the noise grows too much. Only 10% of the changed part of frame 62 would profit |
| Guides from more samples | Lettering 2.61 with guides from 48 samples as well as from 16. The noise of the light decides, not the guides |
| Memory in pages of 2 MB, a setting of the C library | The same pixels. On a quiet machine 3% less time over nine renders, which is within their spread. While other jobs ran, two pairs took 18% less processor time, so most of the revised cut was rendered this way |
| The picture of the first cut as a guide for the denoiser | Helps only where nothing changed, and there the old light is kept anyway |
| Finishes worked out beforehand and kept as pictures | Not built. With plain constants in place of all finishes a small frame 64 took 10% less processor time, so nothing more can be won there |
| Parts that move as one joined into one mesh, 10 moving meshes instead of 30 | 5% less processor time on the same small frame |
| Light tree, spatial splits, compact tree, time steps for motion, one process for each core | Slower, or no difference |

## The second case

[second.json](../../experiments/gear_reveal/second.json) is another machine. A brass wheel with six swept
spokes becomes one with nine round holes. Lens, camera path, arm, contact and light differ too. It was last
changed in `ed32b23`, before the first version of the fast way.

![Second setup, frames 52, 70 and 84, before above, after below](second.jpg)

**A miss.** As a small film (480 × 270, 16 samples) the judge refuses both cuts, for one and the same
reason: the strip light burns out on the brass, up to 1.0% of frame 43. The limit is 0.2%. They pass
every other test ([first cut](second-first-judge.json), [revised cut](second-revision-judge.json)). The setup was fixed before
the tuning, so it stays as it is. One note mends it: with the strip light at 60%
([second-light.json](../../experiments/gear_reveal/second-light.json)) the film passes, 0.18% at the most
([report](second-light-judge.json)).

The other note, the new web, changes 74 of 96 frames. The other 22 are the old ones, bit for bit.

At full size, frames 52, 70 and 84 come 1.28 times faster with old light, 386 s instead of
495 s in the middle of three rounds. Of 3.3 million kept pixels, 6 are off by more than 8 steps of 255, the worst by 10.9.

## What was rejected on the way

![Before on the left, after on the right](fixes.png)

| Tried first | What was wrong | Now |
|---|---|---|
| Lamp and strip light only, empty bench | 45% of the opening was close to black, and it had no depth | Workshop light that goes down between frames 24 and 52, a lighter stone, spare parts out of focus |
| Bronze wheel, coarse marks, orange lamp | At full size the teeth and the arm looked like wood | Brass with finer marks, a less orange lamp |
| Blender's own denoiser setup | It describes polished steel by what the steel mirrors, so tool marks were smeared | Every material hands over its own color and normal, the compositor denoises with those |
| Focus on the wheel all the time | At the knock the ball was blurred over 16 pixels, easy to hear and hard to see. Codex found it | The focus eases to the ball and the iris closes, 3 pixels |
| The arm passed in 13 frames, its dial had a flat face | For five of them the picture was a frozen reflection. A blind review by Codex asked for a faster pass | 8 frames, and a domed glass on the dial, so the light on it travels |
| 48 samples in every frame | Bright faces of fast teeth were grainy in frames 41 to 44 | 96 samples in these four |
| Pure tones for the machine | They read as music, a helicopter or a beep | Struck parts, small random impacts and a room |
| A movie clock of 1,000 ticks a second | The film could end 32 samples before the picture. Codex found it with a newer FFmpeg | 48,000 ticks, one for each sample |
| The dial mirrored a dark corner of the room as it left | Frame 58 fell to a third of the brightness of its neighbours, like a blink. Codex had asked for a reflection there | A card of light that only the arm sees, on frames 57 to 60 |
| The strip light moves on and leaves the engraving dark | For the last half second the letters could not be read. Codex saw it | A second card, seen only by the steel wheel, comes up from frame 90 |
| Blender's scene kept in memory for every frame | When a card came in, the noise of a frame depended on the frames before it. The judge refused the first cut for that | Such a frame starts from scratch. The delivered frames stayed, they equal a render of each frame alone |
| The judge looked at the single worst block | Noise in one block refused a clean film | The mean of the worst hundredth of all blocks |

The first pair shows frame 1 as a whole. Then come crops of frame 62 at (0, 210), frame 96 at
(300, 420), frame 76 at (120, 0) and frame 42 at (400, 500), the whole of frame 58, and frame 107 at
(560, 400). They belong to rows 1, 2, 3, 4, 6, 9 and 10 of the table. The pictures on the left come
from earlier commits of this branch. Frame 96 on the right also has the later light on the engraving.

## Limits

- **No person has reported on the look at full speed, or on the sound.** Codex compared the cuts of
  `cf00106` frame by frame, before the light changed on the dial and the engraving.
- The metal is clean. It has tool marks and a thin film of oil, but no dust, dents or finger marks.
- In the first half of the close-up the front teeth are soft, because the lens is wide open.
- All times are from one machine with 4 processor cores and no graphics card.
- Same pixels again means the same build of Blender on the same kind of processor. The build and the
  processor are part of every frame's name, so another machine renders its own set.
- When the number of samples changes or a light comes in, Blender's own animation render carries some
  of the frames before over, and the noise differs. Turn off Persistent Data there, or render with the
  script, which starts such a frame from scratch.
- The second case was judged as a small film and in single full-size frames, not as a full-size film.
- The fast way is only for a change of parts. A new camera changes every pixel, so frames 26 to 54
  gain nothing. A glint smaller than about 3 pixels can slip through its quick look.

## Repeat or undo

```bash
bash experiments/gear_reveal/replay.sh OUT          # both cuts, all checks and boards
bash experiments/gear_reveal/replay.sh OUT small    # the edit tools and the planted faults only
bash experiments/gear_reveal/replay.sh OUT speed    # the speed trials, after both cuts, on a quiet machine
```

Needs Python 3.11 with `bpy` 4.5.18, NumPy and FFmpeg. Both cuts and their checks take about twelve hours on 4 cores, the speed trials five more. An interrupted run goes on where
it stopped. The records [first-take.json](first-take.json) and
[revision-take.json](revision-take.json) hold the checksum of every frame, project, sound and film
and of the code that made them. Both were written by the code of commit [`2b42c4b`](https://github.com/AviralGupta2211/Leonardo/commit/2b42c4b2ffd809bbf763c845d68678a6becd6159),
with every frame from the store. The 23 frames of each cut that the two cards of light change were rendered at
[`9b02ea1`](https://github.com/AviralGupta2211/Leonardo/commit/9b02ea14fba1fcdadf2bd5be53ca720339c8d0fd), the others at commits up to
[`1e2bb9b`](https://github.com/AviralGupta2211/Leonardo/commit/1e2bb9bd5501ce0434a4c3c059d9d2eeae83389c). Their names in the store cover all that shapes a pixel, so none of
that changed since. A frame's file also holds the time of its render. To compare with
renders of your own, use the checksums of the pixels, [first](first-pixels.txt) and [revised](revision-pixels.txt).

**Undo the note:** make `shot.json` again with the same store. It renders nothing and returns the
first film, byte for byte. **Remove everything:** revert this branch, it only adds files. A plan
belongs to the code of its commit. To open an older version of the shot, check out that commit, for
example `57a2002` for the slow pass of the arm.

```bash
python -m experiments.gear_reveal.take experiments/gear_reveal/shot.json OUT/approved --store STORE
python -m experiments.gear_reveal.take experiments/gear_reveal/revision.json OUT/revision --store STORE
python -m experiments.gear_reveal.judge OUT/revision OUT/judge.json --against OUT/approved
```
