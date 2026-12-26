# Films written in C++

![Stills from the reel: two cards and four films](reel-sheet.jpg)

**Four short films with sound, one motion guide and a 55-second reel were made by writing C++
and nothing else, on four CPU cores.** Every delivered file passes the delivery, cut and sound
measurements. One shot of one film is over the limit for shimmer; everything else is steady.

That is a measured result, not an artistic one. **No independent reviewer has judged the films.**
Three attempts to have them judged blind were stopped by usage limits before a report was
written. The only scores are the directors' own: 7 to 7.5 out of 10.

## Question

Can an agent make video that holds up as film by writing C++ alone, with a method another agent
can pick up and repeat?

This serves the part of Leonardo's goal that says a film should be created and revised
autonomously while the director keeps control: a shot here is a function of time, any frame can
be computed on its own, and one shot can be rendered again without touching the others.

## What was built

| Part | Where | Size |
|---|---|---|
| Film kit, header-only C++17 | `films/kit` | 19 headers: driver, scene, path tracer, denoiser and look, sound, rigid bodies, water, black hole, procedural worlds, mannequins, camera craft, 2D type, file formats, checks |
| Tests | `films/kit/tests` | 14 programs, 1,055 checks, run by `make -C films test` and by CI |
| Reference pages | `films/kit/docs` | 12, each with a quick start, measured numbers and its limits |
| Review tools | `films/tools` | 7 command-line tools and their tests |
| Research | `films/research` | 14 sourced notes, about 68,000 words |
| The method | `.claude/skills/cpp-film/SKILL.md`, `films/template` | A skill and a starter film |

## What was rendered

All at 1920x804, 24 frames a second, stereo sound at 48 kHz, on a 4-core cloud machine without a GPU.

| Film | Frames | Renderer settings | Final render | Measured review |
|---|---|---|---|---|
| event-horizon | 474 | 9 samples, no denoiser | 29.1 min (2.4 to 5.1 s a frame) | [all passed](reviews/event-horizon-review.md) |
| endgame | 240 | 1280x536 inside, 16 samples (48 on 7 frames), denoised | 25.6 min | [all passed](reviews/endgame-review.md) |
| flood | 264 | 16 samples, denoised | about 31 min in two parts, with other work on the machine | [one fault](reviews/flood-review.md): shimmer 3.48 against a limit of 3 in the buoy shot |
| break | 240 | 1280x536 inside, 16 samples, denoised | 34.5 min (4.4 to 11.5 s a frame), then a regrade in 65 s | [all passed](reviews/break-review.md) after its grain was lowered |
| chase (guide) | 300 | flat key colours | seconds per shot | [52 of 52 expectations](reviews/chase-guide-check.md) |
| reel | 1,314 | cards from `films/reel`, joined by [reel.sh](reel.sh) | joined in 100 s | container, steadiness and sound pass |

A review checks the container, codec, colour tags, frame count, that sound and picture are the
same length, that cuts fall where the shot list says, black and frozen frames, flicker and
shimmer, loudness and true peak. The break film was also judged against the 50 expectations its
author wrote down before rendering: all 50 held [in preview](reviews/break-preview-check.md) and
[in the final](reviews/break-final-check.md).

## What the review caught, and what the fix cost

The break film's first final failed on shimmer in all four shots (3.6 to 5.0 against a limit of
3). Grading its saved frames again without grain measured 0.8 to 1.6, so the render was steady and
the look's grain was the fault. The grain was lowered and the film graded again from the saved
frames in 65 seconds; no frame was rendered twice, and the second regrade gave the same bytes.
The reel's first join peaked 0.1 dB over the true-peak limit and was lowered by 0.7 dB.

This is the case Leonardo cares about: a director's note that changes the look costs a minute,
not the half hour the pictures took, because the driver keeps every rendered frame in linear
light beside the film (`--regrade`). The ocean film's remaining fault is not of this kind: its
grain is already at 0.009, so the likely cause is sun glitter on moving water, which a denoiser
that sees one frame at a time handles worst. That was not measured: the current driver would not
reuse that shot's saved frames, which an earlier build wrote the day before.

## How the method was tested

Two fresh agents were each given the skill and a one-line subject, and nothing else.

- One directed `films/break`. It wrote the shot list first, then the film with its expectations
  and its sound, passed the guide checks and rendered stills. Its notes on what the skill failed
  to tell it are in `films/break/SKILL-NOTES.md`; all seven findings were folded into the skill.
- One made `films/chase`, a motion guide of three shots whose 52 expectations pass.

A usage limit stopped both before their own review rounds, so both stand as first versions.
The break film was rendered as its author left it, with only the final size set and, after the
review, the grain.

## What a future production can reuse

- The loop in the skill: shot list, guide, stills, preview, final, each step cheaper than the one after it.
- `--regrade`: a new look from the saved frames in about a minute for ten seconds of film.
- `--check`: expectations stated before rendering, judged on measurements of every frame, with a
  hint that says how far to move the camera or which lens to use.
- The budget table in the skill, measured on this machine.
- A render repeats exactly: the same command gives the same bytes (`films/tools/compare.py`).

## What is still wrong

- No blind review. A model looking at its own film is a weak judge; the research note on
  checking video says such judges miss more than half of planted defects.
- People. The kit's figures are mannequins. They serve a guide and nothing more.
- Nothing breaks, tears or splashes convincingly: bricks are rigid boxes, water is a surface.
- Speed. A frame costs 2 to 9 seconds, so a ten-second film is about half an hour. The research
  points at a wider ray tree and adaptive sampling as the next factor of two each; neither is built.
- The denoiser sees one frame at a time, so glitter on water and other fine moving light can boil.
- Each film's README lists its own faults, and each module page ends with its limits.
- Faults that were reported and not yet repaired: the black hole module gathers light from
  beyond the disk's outer edge and its disk has no thickness; the sound mixer can lift a quiet
  mix by 30 dB; the path tracer cannot make dark glass at centimetre scale; particle water
  renders as a white mass.

## Reproduce

```sh
make -C films test
for n in reel break endgame flood event-horizon; do
  make -C films film NAME=$n && ./films/build/$n --mode final
done
evidence/80-cpp-films/reel.sh renders/reel.mp4
python3 films/tools/review.py renders/endgame --mode final
```
