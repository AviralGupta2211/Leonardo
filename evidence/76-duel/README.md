# A paired test of C++ repair priorities

**Choose A for finding more defects per inspected block. Keep B when the cost of ranking dominates. Neither selector can approve a frame.** At a quarter of the grid the Astra 6.3 submission caught 99,223 more failing blocks than the Astra 6.2 submission. At half the grid the difference shrank to 4,078. A spent about twice as long in the planning step. The simpler control left fewer frames with any miss at the half budget, despite missing more blocks overall.

[Review of the seven video references](references.md) · [Recorded scores and clocks](study.json) · [Model-independent instructions](brief.txt) · [Pinned submissions](lock.json)

## What we tested

Two separate agents received the same brief, reasoning effort and C++17 interface. Only their output paths differed in the prompt. They were instructed to use synthetic data alone. A temporary agent capacity limit staggered their starts. We compare the programs, with no authoring speed or general model ranking. There was one submission per model, no search for a winning seed and no code edits to either submission after scoring. The brief and source hashes were committed before running the image comparison in revision `8f6d133e64974adca75203c7321a4b817af00451`. The archived images are known development inputs, never sealed evaluation data.

* [A, GPT-6.3 Astra](../../experiments/duel_a.cpp) uses multiscale brightness variation, local contrast and motion-compensated differences. It blends in risk from four neighbors.
* [B, GPT-6.2 Astra](../../experiments/duel_b.cpp) uses local gradients, texture ranges and a coarse motion search to assess brightness and structural changes.
* [Simple](../../experiments/duel.py) ranks by the larger drop in local similarity after box blur or after a one-frame lag. This uses Mend's two signals and continues ranking below its alarm threshold. It runs in Python with Pillow.

We ran all three programs on the current preview and optional previous preview in each sequence. The first image had no previous frame. All six sequences had their rankings fixed before the scorer decoded any Direct reference for comparison. A quarter selects 2,040 of 8,160 blocks. Half selects 4,080 including the first 2,040. This counts cells, including the partial bottom row. Higher risk goes first and ties use scan order. The labels are the original 16-pixel luma SSIM failures against independently rendered Direct at the .92 floor. They measure disagreement with that specific render, which has its own noise.

## Results

All six combinations of two moving layouts and three preview pipelines used 96 full 1920 × 1080 frames. The 576 observations overlap in subject, motion and reference. The pooled fraction divides caught failures by all 798,771 failing blocks. Adjacent frames are correlated. Uniform random sampling has expected recall equal to its selection fraction.

| Program | Recall at 25% | Recall at 50% | Misses at 50% | Frames with misses at 50% | Median scoring ms | All planning s | Build and load s |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 64.88% | 95.81% | 33,474 | 529 | 5.62 | 3.997 | 1.448 |
| B | 52.46% | 95.30% | 37,552 | 532 | 2.12 | 1.884 | 1.006 |
| Simple | 49.77% | 94.10% | 47,159 | 512 | 21.15 | 13.610 | — |

| Preview at 25% | A | B | Simple |
|---|---:|---:|---:|
| Rapid original | 59.51% | 54.83% | 52.59% |
| Rapid edit | 51.22% | 45.47% | 43.44% |
| Cycles4 original | 82.25% | 61.61% | 60.38% |
| Cycles4 edit | 81.07% | 53.88% | 49.80% |
| Relay8 original | 74.69% | 59.48% | 57.52% |
| Relay8 edit | 71.38% | 51.15% | 46.46% |

A had the highest recall on each pipeline and layout at both fractions. Scores alone exclude common RGB extraction and sorting. Planning includes the scoring call, Python conversion and sorting for both budgets. The 57.65-second offline study includes compilation, decoding, hashing, selection and reference evaluation. It excludes source film production and agent time. The M3 Pro, 18 GB ran overlapping analysis and a GPU probe during part of this measurement. Different algorithms, implementation languages and infrastructure confound direct throughput attribution. No corrective shading was timed or inferred.

## Replay

Set Y to native Python 3.11 with Pillow and D to the existing delivery directory containing the pinned Dispatch and Direct studies under fresh and direct3. Supply FFmpeg, ffprobe and a trusted C++17 compiler. Run from the repository root with a new report path. The tests build only the bundled source, check cold and motion responses, the partial row, score finiteness, mask integrity, ties and undefined ratios.

```sh
export PYTHONPATH=src
mkdir -p output
"$Y" -m experiments.duel "$D" output/duel-replay.json
python -m pytest -q tests/test_duel.py
```

The comparison feeds neither implementation into production. To roll back, keep using the full independent scorer and conventional render. A subsequent sampling experiment must charge preview generation as well as the actual new rays and test the entire image independently.
