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

> **No person has approved the look.** Codex went through the first cut frame by frame and measured
> the sound. The touch on frame 78 reads well. Its main worry is the pace, because the arm hides the picture
> completely. No judgement of the film at full speed, or of its sound as a whole, is in yet.
> The tools say `approved` for the take that a revision starts from. That is only a name.

| First cut, frame 62 | Revised cut, frame 62 |
|---|---|
| ![Seven straight spokes](first-0062.jpg) | ![Nine swept spokes](revision-0062.jpg) |

**Still to come with the next commit:** the second setup and the timing.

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
the coded films a shared frame can differ by up to 1.5 steps of 255 on average, because the encoder weighs
each frame against later ones.

The map shows the old frame, the new frame and every pixel that moved by more than 2 steps
of 255. The new web also changes what its neighbours, the bearing and the stone mirror and how they
are lit. The arm is untouched, but it mirrors the wheel. Changed pixels on the arm are blue. A
helper render in which nothing but the changed wheel gives light shows that they see the wheel.
[All values](changes.json).

| Frame | Picture changed | Arm in the picture | Arm pixels changed | Largest change on the arm | Changed arm pixels that see the wheel |
|---|---|---|---|---|---|
| 58 | 16% | 73.5% | 0.2% | 56 | 100% |
| 60 | 55% | 2.9% | 3.5% | 9 | 100% |
| 62 | 51% | none | | | |
| 70 | 42% | 0.4% | 24.4% | 34 | 100% |
| 78 | 37% | 0.2% | 7.3% | 9 | 100% |
| 96 | 32% | 0.3% | 8.2% | 13 | 100% |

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
| The first cut | 108 | 0 | 121 s | 95 s |
| The director's note | 82 | 26 | 72 s | 96 s |
| Contact and knock two frames later | 39 | 69 | 53 s | 114 s |
| Dimmer lamp | 108 | 0 | 96 s | 87 s |
| Softer knock | 0 | 108 | 8 s | 8 s |
| Undo, back to the first cut | 0 | 108 | 7 s | 7 s |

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
| Full renders (frames): largest difference | 4 (55, 56, 59, 78): 0 | 6 (1, 25, 55, 56, 59, 78): 0 |
| Largest difference to a small render (limit 45) | 26 | 25 |
| Largest error of a frame time | 0.3 µs | 0.3 µs |
| Lowest likeness of the coded picture (SSIM) | 0.986 | 0.986 |
| Shift of the coded sound, and signal to error | 0 samples, 34 dB | 0 samples, 34 dB |
| Knock after the measured contact, master / film | 0.4 / 0.4 ms | 0.4 / 0.4 ms |
| Most blown out frame | 0.08% of frame 13 | 0.08% of frame 13 |
| Most black frame | 7.5% of frame 51 | 7.4% of frame 51 |

These faults were planted in the small copy, one at a time. Each was refused, by the tests named here.
Then the clean take passed again, and a spoiled store rendered the one wrong frame again and gave
the right film, byte for byte.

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
it does not in the references. [All values](reference.json).

| Crop | Largest error | Noise of the reference | Largest flicker | Smallest real change |
|---|---|---|---|---|
| bearing, frames 85 to 86, at 1100, 800 | 3.7 | 5.5 | 5.3 | 59 |
| fast teeth, frames 42 to 43, at 400, 500 | 2.9 | 3.9 | 3.7 | 48 |
| hub, frames 66 to 67, at 1160, 400 | 3.0 | 3.5 | 4.2 | 42 |
| teeth, frames 94 to 96, at 300, 420 | 3.9 | 4.5 | 5.6 | 35 |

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
| The judge looked at the single worst block | Noise in one block refused a clean film | The mean of the worst hundredth of all blocks |

The first row shows frame 1 as a whole. The crops below are frame 62 at (0, 210), frame 96 at
(300, 420), frame 76 at (120, 0) and frame 42 at (400, 500). They belong to rows 1, 2, 3, 4 and 6 of
the table. The pictures on the left come from earlier commits of this branch.

## Limits

- **No person has reported on the look at full speed, or on the sound.** Codex reviewed the first cut frame
  by frame.
- The metal is clean. It has tool marks and a thin film of oil, but no dust, dents or finger marks.
- In the first half of the close-up the front teeth are soft, because the lens is wide open.
- All times are from one machine with 4 processor cores and no graphics card.
- Same pixels again means the same build of Blender on the same kind of processor. The build and the
  processor are part of every frame's name, so another machine renders its own set.
- When frames ask for different numbers of samples, Blender's own animation render carries some of
  the old sampling over. Turn off Persistent Data there, or render with the script, which does it.

## Repeat or undo

```bash
bash experiments/gear_reveal/replay.sh OUT          # both cuts, all checks and boards
bash experiments/gear_reveal/replay.sh OUT small    # the edit tools and the planted faults only
```

Needs Python 3.11 with `bpy` 4.5.18, NumPy and FFmpeg. About ten hours on 4 cores. An interrupted run goes on where
it stopped. The records [first-take.json](first-take.json) and
[revision-take.json](revision-take.json) hold the checksum of every frame, project, sound and film
and of the code that made them. Both were written by the code of commit [`5442daf`](https://github.com/AviralGupta2211/Leonardo/commit/5442daf7b020cb051c620777ea4b4877254f2156).
It took every frame from the store and gave the same two films again, byte for byte. The frames were
rendered at commits up to [`1e2bb9b`](https://github.com/AviralGupta2211/Leonardo/commit/1e2bb9bd5501ce0434a4c3c059d9d2eeae83389c). Their names in the store
cover all that shapes a pixel, so none of that changed since. A frame's file also holds the time of its render. To compare with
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
