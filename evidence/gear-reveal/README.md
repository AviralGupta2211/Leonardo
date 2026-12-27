# Gear reveal • a hidden design change behind a passing arm

[Moving proof, 1.2 seconds](proof.mp4) · [Scene and tools](../../experiments/gear_reveal) · [Issue 229](https://github.com/AviralGupta2211/Leonardo/issues/229)

![Approved cut, frame 1](wide.jpg)

**The shot.** 108 frames at 1920 × 1080 and 24 fps with 48 kHz sound, built in Blender 4.5 from
public code. The camera drops from the whole gearbox to the large wheel. The workshop light goes
down as the inspection lamp comes across. A steel inspection arm swings close to the lens and
covers it for three frames. On frame 78 its ruby ball touches a hardened pin with a knock, and for
that moment the focus goes to the ball.

**The note.** While the arm covers the lens, the wheel changes from seven straight spokes to nine
swept ones. The opening also lasts three frames longer. The teeth, their pitch and phase, the
close camera with its focus pull, the arm and the sound stay as approved.

> **First checkpoint.** Both films are still rendering. The proof shows frames 52 to 79 of the
> approved cut with their own sound. The look needs an outside visual review before anybody calls it
> approved, and nobody has listened to the sound.

![Frame 78, the ball meets the pin](contact.jpg)

## The two designs on the same frame

| Approved, frame 62 | Revised, frame 62 |
|---|---|
| ![Seven straight spokes](approved-0062.jpg) | ![Nine swept spokes](revision-0062.jpg) |

## Against Forge

[Forge](../44-forge/README.md) is the picture to beat. Its frame 48 was reproduced first from the
public scripts (mean difference 0.87 of 255). The crops are 480 × 270 pixels, neither enlarged nor
sharpened. Forge is on the left. From the top: tooth flanks and hub on frame 1, where both are about
as large as Forge's, and the bearing in the close-up on frame 78. Forge is a still. This shot is in
motion, with motion blur and lens blur. The bearing is larger here and out of focus, so that pair
does not settle which one is sharper. A crop of the same size follows with the approach frames.

![Native crops, Forge left, this shot right](forge-crops.png)

## Faults found at full size

![Before on the left, after on the right](fixes.png)

| Tried first | What was wrong | Now |
|---|---|---|
| Lamp and strip light only, empty bench | 45% of the opening was close to black, and it had no depth | Workshop light that goes down between frames 24 and 52, a lighter stone, spare parts out of focus |
| Bronze wheel, coarse marks, orange lamp | The teeth and the arm looked like wood | Brass with finer marks, a less orange lamp |
| Blender's own denoiser setup | It describes polished steel by what the steel mirrors, so tool marks were smeared | Every material hands over its own color and normal, the compositor denoises with those |
| Focus on the wheel all the time | At the knock the ball was blurred over 16 pixels, easy to hear and hard to see. Codex found it | The focus eases to the ball and the iris closes, 3 pixels |
| The arm passed in 13 frames, its dial had a flat face | For five of them the picture was a frozen reflection. A blind review by Codex asked for a faster pass | 8 frames, and a domed glass on the dial, so the light on it travels |

The first row shows frame 1 as a whole. The crops below are frame 62 at (0, 210), frame 62 at
(660, 620) and frame 76 at (120, 0). The pictures on the left come from earlier commits of this branch.

![Frames 49 to 62, before above, after below, in two blocks of seven](pass.jpg)

The last row of the table as small previews: frames 49 to 62, the slow pass above, the new one below.

## Measured in the saved project

The audit ([approved](approved-audit.json), [revised](revision-audit.json)) opens the project and measures teeth, pitch, rotation, clearance,
cover and contact at three moments of every exposure. It also compares the web on screen with the
plan. Both designs pass. The arm hides the whole picture on frames 55 to 57, the web changes on
frame 56, and the ball meets the pin on frame 78.0.

## Repeat

```bash
python -m experiments.gear_reveal.stage experiments/gear_reveal/shot.json take.blend
python -m experiments.gear_reveal.render take.blend frames --frames 52-79
```

About two and a half minutes for each frame on 4 cores. Needs Python 3.11 with `bpy` 4.5 and NumPy.
A plan goes with the code of its own commit. To open an earlier version of the shot, check out the
commit that made it, for example `57a2002` for the slow pass.
