# Signal

Thirty seconds, six shots, one shouted word. At night, in the rain, a railway signalman finds his bridge
broken with a train coming, and runs to stop it with a red lantern.

![The draft on the left, the film on the right](draft-and-film.jpg)

`film.js` is the draft and `edit.json` says which take was chosen for each shot. This was the film on
which the method was worked out, so it carries many takes and pictures that were made only to compare
one way with another. [High pass](../high-pass/README.md) shows what a film costs once it is known.

## The film

| Shot | Take | Checker |
|---|---|---|
| 1. The gap, 6 s | s1-draft-b | pass, 96 of 100 points move as drafted |
| 2. The light, 4 s | p1-draft-a, from frame 140 | pass |
| 3. The run, 6 s | s3-draft-b | pass, 76 |
| 4. The warning, 4 s | s4-draft-g | pass, 99 |
| 5. The brakes, 3 s | p3-draft-a | pass, the camera could not be measured |
| 6. The brink, 7 s | s6-draft-b | warn, 85: the man is 1.3 times too large at the start |

It runs at 24 frames a second and 1680x720, with every cut on its drafted frame, at -14 LUFS. All 19
takes are listed in [CHECKING.md](../../CHECKING.md) with what was wrong with them.

## What it cost

| | Made | Higgsfield credits |
|---|---|---|
| Takes, Muse Video 2 | 19 | 119 |
| Key pictures, mostly GPT Image 2.6 and Nano Banana 3 | 45 | 36.5 |
| Reference sheets and two small tests | | 4.5 |
| All | | **160** |

The first version was finished at 91 credits. Three of its shots had the man too large, and the other
69 went into finding out why and making those shots again.

## What is still wrong

- In shot 6 the man is 1.3 times too large when the shot begins.
- Muse Video guesses how far away the background is. In shots 3 and 6 a quarter and a seventh of it
  slides past a little faster or slower than drafted.
- Nobody has listened to it. The sound was measured, and a program recognised the word "ruko".

The takes are not in the repository. It holds the draft, the edit and this record.
