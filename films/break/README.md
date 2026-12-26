# break

A wrecking ball swings through a brick wall at the end of the day. Four shots, ten seconds: the
swing in real time, the hit at quarter speed, the fall seen from above at half speed, and the
breach with the sun standing in it while the ball swings back. The wall is 19 courses of 17 bricks, simulated
with `kit/rigid.h`; the ball is a pendulum; brick, mortar, rust and paving are procedural; the
sound is synthesized from the same story times as the picture.

    make -C films film NAME=break
    ./films/build/break --list
    ./films/build/break --mode guide --check
    ./films/build/break --mode preview --check
    ./films/build/break --mode final --resume --keep-cache
    ./films/build/break --mode final --regrade --check     # a new look from the saved frames, about a minute

This film is also a test of the `cpp-film` skill. A fresh agent was given only the skill and a
one-line subject. It wrote the shot list, the film, its expectations and its sound, passed the
guide checks and rendered stills, and kept notes on what the skill failed to tell it
([SKILL-NOTES.md](SKILL-NOTES.md)). A usage limit stopped it before its review rounds. The final
size was then set and the film rendered as it stood. The one change since is the grain, which the
measured review asked for (below).

## Shot list (1920x804, 24 fps, 240 frames)

| # | Shot | Frames | Lens | Speed | Camera and action |
|---|---|---|---|---|---|
| 1 | 01-swing | 0-53 | 25 mm | real time | Wide, low, backlit. The wall stands between us and the sun; the ball tops its back swing on the left and falls toward it. Slow push. |
| 2 | 02-hit | 54-125 | 35 mm | quarter | Far side, low: six frames of a still sunlit wall, then the ball comes through it left to right. The camera creeps in and follows it out. |
| 3 | 03-fall | 126-173 | 24 mm | half | Straight down from under the jib. Bricks fan across the slabs and land with their long shadows; the ball rises toward the lens. |
| 4 | 04-breach | 174-239 | 32 mm | real time | The first axis again. The sun stands in the breach; the last bricks settle; the ball swings back through its own hole and up over us. |

## Look and sound

Golden-hour sun low behind the wall, haze for depth, the AgX curve with contrast 1.10, halation
and short streaks off the sun, fine grain (0.010). Exposure is ridden per shot (+1.3, +0.6, +0.8, +1.0
stops) because the first and last shots look into the light. The film comes up from a dim picture
and goes down to one, never to black, so it can sit in a reel.

The score is cut to the impacts: air and a low drone, the hit on film frame 60, brick-on-stone
impacts from the simulation's own contact times, and a tail under the breach.

## Cost

Rendered inside at 1280x536 with 16 samples and enlarged by the grade. The final took 34.5 minutes
on four cores: 4.5, 14.5, 9.7 and 5.8 minutes for the four shots, which is 4.4 to 11.5 seconds a
frame. The two slow-motion shots cost the most, with every loose brick in front of the lens.

## What the review found

The final holds all 50 of the expectations written before it was rendered (`--check`, measured on
the final frames). Its first review failed on steadiness in every shot: shimmer of 3.72, 4.95, 4.24
and 3.63 8-bit steps against a limit of 3. The same level in four very different pictures pointed
at the look and not at the render, so the saved frames were graded again without grain
(`-DBREAK_GRAIN=0.0f` and `--regrade`): 0.82, 1.63, 1.22 and 0.79. The render and the denoiser are
steady; grain of 0.022 was simply heavy on a picture this bright, and it showed in the sky. The
grain went to 0.010 and the film was graded again from the saved frames in 65 seconds, with no
frame rendered twice. `review.py` now gives `result: ok` on all five parts, with shimmer of 1.66,
2.60, 2.06 and 1.62. Running the regrade a second time gave the same file, byte for byte.

## What is still wrong

- Nobody has reviewed it in motion, and no blind judge has seen it.
- The bricks never break: each one is a rigid box, so there is no dust, no chips and no cracked
  mortar. The hit reads as blocks being pushed, not masonry failing.
- The slow-motion shots are the same simulation played slower, sampled between its stored steps.
- The ball leaves frame in shot 4 before the film ends.
- A few bright single-pixel specks sit on brick edges in the slow-motion hit.
