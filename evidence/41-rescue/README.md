# Rescue · learning where to spend a repair

[Predictions, model, actual rerender coordinates and comparison receipts](study.json) · [Source projects](../40-finish/README.md)

The revised native path tracer misses the .92 local SSIM floor on every frame of two product animations. Could one find most of those blocks without running Cycles on the same frame? How much time would selective rendering save?

## Training and test design

Fit 24 depth-three trees on 65,280 blocks from Nightshift frames 1, 13, 25, 37, 49, 61, 73 and 85. The target is failure against a matching eight-sample Cycles render. There were 5,799 positive examples. Fitting including label preparation took 2.00 s. Producing the eight calibration references is an extra cost. Each tree sees features drawn from 17 measurements of native color, contrast, edges and surrounding context.

For inference the planner receives only a native image sequence and the trained model. A 32-pixel grid keeps the 16-pixel blocks intact. One arm can use up to three rectangles, the other optimizes one. Both target at most 15% of the image before adding context. Prediction costs about 85–88 ms per 1080p frame. All selections within each arm are written before scoring. The validator rebuilds the model and every decision, checks image hashes and recomputes the scores from pixels.

The first test uses the other 88 frames of that shot. The second transfers the frozen model to a different subject, Satsuma, using the same 88 frame numbers. The shots were already used in earlier renderer development. The camera views are correlated within a shot. Neither is a sealed test. The single-rectangle comparison was added after the three-rectangle timing failure.

| Subject | Max rectangles | Failing blocks | Captured | Recall | Precision |
|---|---:|---:|---:|---:|---:|
| Nightshift | 3 | 68,538 | 41,120 | 60.0% | 38.6% |
| Nightshift | 1 | 68,538 | 38,699 | 56.5% | 36.5% |
| Satsuma | 3 | 12,035 | 5,663 | 47.1% | 5.35% |
| Satsuma | 1 | 12,035 | 4,889 | 40.6% | 4.65% |

The denominator for each test is 718,080 blocks. Every frame still contains a miss outside the selected area. Even perfect replacement of all the selected pixels would yield **zero passing frames** under this local floor. This upper bound assumes a fixed exterior.

## Actual Cycles repairs

Frames 6, 24, 48, 72 and 96 of both subjects were rerendered using uncached Blender workers, persistent data inside each batch, the same projects and the same Cycles 8, seed 37, adaptive .05, GPU denoising and AgX settings as the reference. The renderer receives rectangles with 32 pixels of clipped padding. Only their original interiors are copied into a new output. Earlier images and project files stay intact. Area including context sums submitted pixels, even when padding overlaps. The comparison is to a full Cycles image at the same seed. It can reward matching sampling noise.

| Subject | Max rectangles | Interior | With context | Failed before | Fixed | New | Worst block after |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nightshift | 3 | 14.88% | 21.21% | 3,677 | 2,257 | 0 | .238 |
| Nightshift | 1 | 14.74% | 17.80% | 3,677 | 2,083 | 0 | .215 |
| Satsuma | 3 | 14.84% | 21.42% | 706 | 317 | 0 | .572 |
| Satsuma | 1 | 14.75% | 18.42% | 706 | 267 | 0 | .572 |

Each row covers 40,800 blocks. The minimum scores before repair were .092 and .480. No entire probe passed. The probes are nonconsecutive and cannot establish temporal quality or the visibility of seams during playback.

## Cost in seconds per five-frame batch

| Subject | Max rectangles | Native | Plan | Crop worker | Paste and verify | Component sum | Full Cycles |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nightshift | 3 | 2.81 | .43 | 12.55 | .38 | 16.18 | 10.94 |
| Nightshift | 1 | 2.81 | .43 | 6.03 | .38 | 9.65 | 10.94 |
| Satsuma | 3 | 4.29 | .42 | 13.28 | .37 | 18.35 | 9.88 |
| Satsuma | 1 | 4.29 | .43 | 5.45 | .36 | 10.52 | 9.88 |

The native and full-frame columns use fresh five-frame jobs on the same M3 Pro. All ten new native PNGs matched the exact bytes of the original native frames used in the repair. The crop worker includes launch and shutdown. The planning column sums the five relevant per-frame predictions from the larger run. Pasting includes reading crops and source, writing and checking the new file. Component sums use unrounded durations from separately measured phases. Training, earlier scene preparation, comparisons, video production and research overhead are excluded. Timing is a single observation under varying background load and power. The only lower component sum came from a configuration that failed the quality test. There is **no qualified speedup**. The extra render launches are expensive even with a small pixel budget.

## Replay

Use [Finish replay](../40-finish/README.md) first on Apple Silicon, retain the BLENDER and OIDN settings and use the same native Python 3.11 environment. Run from the repository root with a fresh second directory.

```sh
python3 -m pytest -q tests/test_rescue*.py
PYTHON=python3 bash experiments/rescue_replay.sh /tmp/finish-replay /tmp/rescue-replay
```

For a saved run, rerun `python3 -m experiments.rescue_record /tmp/rescue-replay /tmp/finish-replay "$OIDN" /tmp/rechecked.json` with a fresh destination. The two repair directories contain all crops and repaired images, including failures. The JSON includes only hashes, timings, model weights, coordinates and measures. Revert the squash commit to remove these experiments. No production route changed.
