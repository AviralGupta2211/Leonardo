# Priority sampling at a fixed primary budget

**The 6/2 allocation reduced repeatable local failures by 8.55% across six development poses.** At six additional positions the reduction against a single reference was 2.87%. Both comparisons had a worse minimum local score and longer batch wall time than uniform sampling. Keep the method experimental. No temporal or delivery qualification.

## Seven complete trials on Apple M3 Pro

The two layouts use 49,766,400 primary paths over six poses per arm. The original 10/2 proposal concentrated too much work. It repaired 919 blocks and introduced 1,334 failures. After that result we evaluated six more splits on these same development poses, without changing the detector or quality gates. The comparison is exploratory. Uniform had 4,795 recurrent failures in every trial, with worst local SSIM −.28132.

| High/low | Priority failures | Inverted failures | Resolved | Introduced | Signed MSE change | Worst SSIM | Uniform wall s | Priority wall s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [10/2](./study.json) | 5,210 | 7,060 | 919 | 1,334 | -3.42% | -0.2777 | 2.008 | 2.251 |
| [7/3](./priority-7-3.json) | 4,763 | 5,697 | 625 | 593 | -4.86% | -0.2841 | 1.907 | 1.968 |
| [5/3](./priority-5-3.json) | 4,605 | 5,663 | 430 | 240 | -4.02% | -0.2824 | 1.724 | 1.901 |
| [6/2](./priority-6-2.json) | 4,385 | 6,960 | 730 | 320 | -8.39% | -0.2851 | 1.664 | 1.901 |
| [8/3](./priority-8-3.json) | 4,818 | 5,696 | 679 | 702 | -3.83% | -0.2815 | 1.698 | 1.930 |
| [5/2](./priority-5-2.json) | 4,589 | 6,285 | 438 | 232 | -4.45% | -0.2802 | 1.893 | 1.956 |
| [6/3](./priority-6-3.json) | 4,646 | 5,695 | 597 | 448 | -5.64% | -0.2829 | 1.813 | 1.927 |

For 6/2 each half of the image received six or two samples per pixel. This reduced failures by 67, 66 and 81 blocks on original frames 1, 48 and 96 and by 71, 97 and 28 on the edit. Minimum local similarity deteriorated on two poses. Total intersection queries rose from 320,859,939 to 324,713,868. GPU time went from 1.318 to 1.343 seconds. The 1.901-second beauty pass additionally needed a shared 2.007-second planning step, including 44.68 ms of ranking and detection, and .001 seconds of staging. These diagnostics use existing Rapid previews. Creating those entire movies previously cost 12.29 and 10.71 seconds. The preview cost cannot be ignored on a fresh delivery. AC and battery power changed. Background tasks, ordering and shader caches limit timing comparisons.

## Further positions

The [additional replay](extra.json) takes the chosen split to frames 19, 53 and 82 in both layouts. These positions were outside the allocation sweep. Both layouts and preview sequences have been seen in earlier development. We used the [Direct](../66-direct/README.md) eight-sample movie as a single reference at these positions. The counts include all blocks failing its .92 luma floor. They cannot be pooled with recurrent failures from paired 64-sample controls.

| Allocation | Failed blocks of 48,960 | Mean RGB error | Worst block SSIM | Render wall s |
|---|---:|---:|---:|---:|
| Uniform | 7,145 | .014231 | −.19019 | 1.923 |
| Priority | 6,940 | .013950 | −.19810 | 2.044 |
| Inverted | 8,579 | .015499 | −.20595 | 1.774 |

The chosen intervention repaired 560 failures and introduced 355. It reduced the count in five positions, but edit frame 82 rose from 1,655 to 1,668. The extra replay spent 2.025 seconds on shared planning, in addition to the archived preview. Its primary budget follows from the generated masks. No separate instrumentation pass ran for these additional positions.

## Replay

Run in a checkout containing the [frozen selector](https://github.com/AviralGupta2211/Leonardo/pull/147). Set N to native arm64 Python with Pillow, P to the test interpreter, R to Ruff and OUT to the existing output tree containing delivery, forge, alloy and finish. Use Clang, FFmpeg and the prebuilt shared Fusion worker. Choose a new scratch directory RUN. Only the capture commands run Metal.

```sh
set -e
export PYTHONPATH=src
A=experiments/duel_a.cpp
mkdir "$RUN"
"$P" -m pytest -q tests/test_priority*.py
"$R" check experiments/priority*.py tests/test_priority*.py
for split in 10/2 7/3 5/3 6/2 8/3 5/2 6/3
do
  dest="$RUN/$(echo "$split" | tr / -)"
  "$N" -m experiments.priority "$OUT" "$dest" --detector "$A" --split "$split" --check
  "$N" -m experiments.priority "$OUT" "$dest" --detector "$A" --split "$split" --capture
  "$N" -m experiments.priority "$OUT" "$dest" --detector "$A" --split "$split" --score "$dest.json"
done
"$N" -m experiments.priority_extra "$OUT" "$RUN/extra" --detector "$A" --capture
"$N" -m experiments.priority_extra "$OUT" "$RUN/extra" --detector "$A" --score "$RUN/extra.json"
```

Capture writes the plan, six Metal sources, twelve three-frame batches and their receipts. Scoring rebuilds the masks and shaders, checks the capture against them and verifies the PNGs, worker, device and independent controls. Keep the capture for rescoring. Use a new report filename on each replay.

## Fixed comparison

Both layouts use frames 1, 48 and 96 at 1920 × 1080 with moving parts, camera and area lighting. The Rapid movie and selected decoded RGB24 hashes must match the pinned Dispatch receipts. Exported geometry, transforms, cameras, sky and lights must match Forge. The C++17 source must hash to `b8a5dcf2b559abc587cb2fe083709ace5c66a0902a51a76e5c7725ffe80c0e2f`. The detector receives only current RGB and a null previous pointer. Preview and replay share seed 37, so selection may correlate with sampling noise.

| Arm | Primary samples per pixel |
|---|---|
| Uniform | 4 everywhere, byte-identical Fusion shader |
| Priority | Higher count on the highest-risk fraction, lower count elsewhere |
| Inverted | Higher count on the lowest-risk fraction, lower count elsewhere |

One descending stable order per area class breaks ties by raster order. Select from opposite ends of 8,040 full tiles and 120 bottom 16 × 8 tiles. For high H and low L, boost the exact fraction (4 − L)/(H − L) in each class. The two selections overlap when more than half the tiles get the higher count. All arms trace 8,294,400 primary paths per frame. Each weighted shader uses six packed masks keyed by unique float32 camera X bits from the actual shot buffer. An unknown pose fails the finite check. The sample index starts at zero with Fusion's original key and dimensions. Smooth color, signed detail and sampled guides divide by local spp. Mode 1, guided OIDN profile 2 and AgX stay fixed.

Separate raw diagnostic replays count primary iterations, primary hits, closest calls and shadow calls. The blue and green low six bits hold primary and closest counts respectively. Their high bits hold the upper and lower two bits of primary hits. Red holds shadow calls. Scoring checks every pixel against the intended mask and depth limits. Total calls equal closest plus shadow, including misses and blockers. Equal primary budgets allow different total work.

## Reading the report

* Compare `summary` and each pose in `results`. A recurrent tile has luma SSIM below 0.92 against both denoised Cycles controls while the controls agree at or above 0.92. Seeds 101 and 211 use a 64-sample cap and 0.02 adaptive threshold. Recurrence refers to both controls at one pose. The controls can share bias.
* Resolved, retained and introduced counts compare tile identities to uniform. Deltas subtract the named baseline. Lower minimum block SSIM or higher peak RGB8 and maximum tile-channel MAE indicate worse extremes. Each reference retains its own worst boxes. Signed MSE uses the two-reference cross product in normalized display RGB.
* Charge `planning.shared_plan_wall_s` and `stage_files_s` once for the capture. The shared time includes input checks, software decode, detector build/load, cold estimation, ranking and source generation. Subtimes overlap that total. Both mask arms require preview work. `inputs.previews` lists historical selected frame worker and GPU spans, worker setup and the complete 96-frame archive wall separately. These are nested observations from existing movies. Preview generation is outside the four-sample replay budget.
* Beauty and counter timings stay separate. Batch wall includes driver setup, worker startup, pipeline compilation or cache reuse, pose updates and PNG output. Worker setup is counted once per batch. GPU spans include queue gaps. Single batches in reversed layout order cannot establish delivery performance.
