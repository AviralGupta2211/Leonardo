# Scenes as code: 12 unseen briefs

Written and committed before the briefs were drawn.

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
