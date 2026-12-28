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

> **No person has approved the look.** Codex went through the cuts of `cf00106` frame by frame and measured the
> sound. The touch on frame 78 reads well, and Codex would keep the arm's pass. It asked for a glint on the dial as it
> leaves, and for light on the engraving a little longer. Both are in now. Nobody has reported yet on this
> version, on the film at full speed or on its sound as a whole.
> The tools say `approved` for the take that a revision starts from. That is only a name.

| First cut, frames 62 and 108 | Revised cut, frames 62 and 108 |
|---|---|
| ![Seven straight spokes](first-0062.jpg) | ![Nine swept spokes](revision-0062.jpg) |
| ![Last frame of the first cut](first-0108.jpg) | ![Last frame of the revised cut](revision-0108.jpg) |

**Still to come with the next commit:** the edits and planted faults on a small copy, the references with 1,024 samples, the second setup and the timing.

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

With every frame of both cuts in the store, the undo gave back the first film in 15 seconds, byte for byte.
A softer knock took 14 seconds. Neither rendered a frame. What a render from nothing costs comes with the timing.

## The judge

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

## Repeat or undo

```bash
bash experiments/gear_reveal/replay.sh OUT          # both cuts, all checks and boards
bash experiments/gear_reveal/replay.sh OUT small    # the edit tools and the planted faults only
```

Needs Python 3.11 with `bpy` 4.5.18, NumPy and FFmpeg. About ten hours on 4 cores. An interrupted run goes on where
it stopped. The records [first-take.json](first-take.json) and
[revision-take.json](revision-take.json) hold the checksum of every frame, project, sound and film
and of the code that made them. Both were written by the code of commit [`6b81948`](https://github.com/AviralGupta2211/Leonardo/commit/6b81948ead11fc6e4e99d49682b221b7ea06b483),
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
