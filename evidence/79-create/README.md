# Scenes as code: 12 unseen briefs

![The third test frame of each finished shot](sheet.jpg)

**All 12 briefs ended `checked`. The bar was 8.** The earlier planners accept 1 of these 12 each:
the shipped draft planner takes "a pink bowl", and the experimental one takes the beach.

That is a measured result, not an artistic one. The author of the scenes also built the engine and
wrote the requirements. No independent reviewer has judged the pictures.

The sections "Question" to "Limits known in advance" were committed before the briefs were drawn.

## Question

Can a language model turn a brief it has not seen into an editable Blender project that passes
Leonardo's independent checks, within a fixed number of attempts?

## Rules

- Briefs come from the prompt list of VBench 0.1.5 (Apache-2.0), a public text-to-video benchmark.
  `draw.py` picks 3 each from its subject motion, spatial relationship, color and overall groups,
  ordered by a hash with a fixed seed. No brief may be swapped, dropped or reworded.
- VBench's human action group is left out, because the kit has no human figure. A person who
  appears in a drawn brief still counts as an attempt.
- Every shot is 4 seconds at 24 fps, with seed 1, 3 takes and 1 look at the test frames.
- The engine in `src/leonardo/create` stays frozen until all 12 have ended. A fault found in it is
  recorded here and fixed afterwards. It does not earn a rerun.
- Each brief is run once. Every attempt is reported.

## Bar

8 of the 12 must end `checked`. That says the project opens, every named part is attached and the
locked requirements hold. It does not say that the shot is beautiful.

## Limits known in advance

- The scene author is Claude Opus 5.6, which also built the engine. It writes the requirements that it is
  then measured against, so a weak requirement can pass a weak scene. Requirements are locked
  before the first program and must quote the brief, but nobody independent wrote them.
- The author judges its own frames once. No blind reviewer has seen the results.
- An earlier run on two known briefs, a toy car and a pencil, was used to debug the engine. Those
  do not count here.

## Results

| Brief | Failed on the way | Final take |
|---|---|---|
| A motorcycle accelerating to gain speed | None measured. The first look found a smeared last frame | 2 |
| An elephant taking a peaceful walk | Eyes and toenails not attached, twice | 3 |
| A person giving a presentation to a room full of colleagues | Eyebrows not attached | 2 |
| A zebra on the left of a giraffe, front view | None measured | 2 |
| A traffic light on the left of a fire hydrant, front view | None measured. The first look found the red lens out of frame | 2 |
| A microwave on the bottom of an oven, front view | None measured. The first look found both appliances cropped | 2 |
| A white cat | Mouth not attached. The fur also formed a beard | 3 |
| A pink bowl | None measured | 2 |
| A green chair | None measured | 2 |
| Aerial video of a fantasy land | Camera below the middle of the mountains | 3 |
| Origami dancers in white paper | Too little contrast, white on white | 2 |
| A coastal beach in spring, Hokusai style | Beach out of frame, sea too calm, blossom barely in view | 3 |

Six of the 12 passed every measured check on the first take. The other six needed one or two
repairs. No shot used more than 3 takes. Building, measuring and test frames took 28 minutes of
worker time in total on 4 CPU cores, with two jobs at a time. Author time is not counted.

`jobs/` holds the locked requirements, every scene program, every check report, the look notes
and three final frames for each brief.

## What is still wrong in the pictures

- Zebra and giraffe: a dark patch breaks the stripes on the zebra's chest, and its feet are cut off.
- Fantasy land: a dark band sits behind the mountains. The revision meant to remove it did not.
- Cat: it looks stern, and the last frame crops the ears.
- Elephant: the knees bend more than a real elephant's, and the back is too smooth.
- Presentation: the people are simple figures and the jacket hem is wrong.
- Beach: the sea reads as cut paper, not as a woodblock print.
- Motorcycle: the acceleration is in the motion, but no check measures it.

## What the test says about the engine

These were found during the test and were not fixed, because the engine was frozen.

- `visible` passes when an important part is outside the frame. The first traffic light passed with
  its red lens cut off. A framing check is the most useful next addition.
- `above` compares the middle of two bounding boxes, which is a poor test for terrain.
- `kit.fur` needs a finished surface. On a remeshed body it draws hair across open gaps.
- A sharp-eyed look did more for quality than the measured checks. It started 9 of the 12 final
  takes.

One setup slip: the 12 job folders were first created with the default seed and take limit, then
created again with the settings above. No requirement or program had been written by then.

## Repeat it

Requirements and programs can be replayed without a model. Start a job with the same brief, seed
1 and 3 takes, copy the files from `jobs/<name>/` except `result.json`, `settings.json` and
`reports.json` into its folder, then run `leonardo create <folder>` again.
