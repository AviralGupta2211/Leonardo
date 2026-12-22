# Mend · Candidate-only refresh on a full-frame sequence

This is an offline experiment on two 96-frame, 1920 × 1080 Forge development takes. The edited layout is held out from policy design. Both layouts use the same fixed rule without fitting, calibration frames or cross-shot history. They are known development subjects. No sealed subjects participate.

## Result on Apple M3 Pro, 18 GB

**Only full replacement passed all numerical gates.** Every frame where the guarded route tried to save work still had at least one failing block. The strongest recall came from the four-sample Cycles preview. Even 97.96% recall on the edit left 1,608 missed blocks in 57 frames. Keep this detector for prioritizing inspections. It cannot certify the remainder of a frame.

| Guarded trial | Full frames | Refreshed area | Recall | Misses | Worst block SSIM | Planning s | Offline s |
|---|---:|---:|---:|---:|---:|---:|---:|
| [rapid](mend-rapid.json) original | 1 | 43.53% | 87.99% | 22,678 | -0.1237 | 2.21 | 33.34 |
| [rapid](mend-rapid.json) edit | 34 | 64.03% | 89.61% | 23,823 | -0.3295 | 2.26 | 33.90 |
| [cycles4](mend-cycles4.json) original | 1 | 43.15% | 97.05% | 1,493 | 0.2544 | 2.20 | 34.25 |
| [cycles4](mend-cycles4.json) edit | 39 | 66.86% | 97.96% | 1,608 | 0.3261 | 2.18 | 33.24 |
| [quality](mend-quality.json) original | 1 | 44.57% | 95.45% | 4,970 | 0.3206 | 2.23 | 34.13 |
| [quality](mend-quality.json) edit | 46 | 71.48% | 96.82% | 4,510 | 0.5108 | 2.66 | 39.62 |

The planner used 2.18–2.66 seconds for a 96-frame film. Each offline total includes planning and all comparisons for that layout. Other analysis and some rendering overlapped. The measured area is the fraction of pixels replaced in the composite. No source frames were skipped or rendered faster by this test. Separate live crops must also pay for margins, startup, denoising and recovery. The receipts include all narrower masks, full controls and per-frame outcomes.

## Inputs and replay

[Dispatch](../50-dispatch/README.md) supplies the candidate and the fresh Cycles8 replacement. [Direct](../66-direct/README.md) supplies the separately rendered Direct3 reference for **every** route. These eight-sample deliveries share a seed. They measure repeatability and cannot certify convergence or visual acceptance. The replay pins both studies, binds requests and distinct projects, checks receipts and archive hashes, then probes and verifies every decoded RGB frame. It checks all six full-replacement extrema against the published reverse comparison.

Use Python 3.11 with Pillow, FFmpeg and ffprobe. Set `Y` to Python and `D` to the read-only delivery root containing `fresh` and `direct3`. Run from the worktree root with new report names. Three simultaneous decoded streams need about 1.8 GB of temporary space. Each command processes both layouts.

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
mkdir -p output/mend-scratch
export TMPDIR="$PWD/output/mend-scratch"
"$Y" -m experiments.mend_record "$D" output/mend-rapid.json --candidate rapid
"$Y" -m experiments.mend_record "$D" output/mend-cycles4.json --candidate cycles4
"$Y" -m experiments.mend_record "$D" output/mend-quality.json --candidate quality
```

A separate Relay 8 preview is available with `--candidate quality` and a fresh report name. Numerical failures remain in the JSON. Successful execution means the comparison completed. Check `routes.<name>.quality.passed` for each layout. The report always leaves delivery qualification and live acceleration false.

## Frozen decisions

[The planner](../../experiments/mend.py) receives only the current and preceding candidate. On the existing 16 × 16 luma grid it compares the current frame with a two-pixel box blur and with the previous frame at the same coordinates. A block is flagged when the lower SSIM falls below .92. Priority is the shortfall, with ties in raster order. The score measures sensitivity. Legitimate motion can trigger it and stable bias can escape it.

| Route | Action per frame |
|---|---|
| candidate | Keep every pixel |
| focus | Replace the highest-priority alerts up to one eighth of the blocks |
| expand | Extend that selection up to half the blocks |
| guarded | Choose the smallest of those budgets covering every alert. Use the full replacement on the first frame or on overflow |
| rectangles | Rank disjoint 384 × 272 windows by summed shortfall. Copy up to four positive windows |
| full_fresh | Use the entire separately rendered replacement |

Decisions precede copying and scoring. Guarded chooses a single mask before requesting work. It never retries based on the reference. The last eight scanlines count at their actual area. Each mask hash covers raster-order block bytes, 0 for keep and 255 for replace.

## What to read

[The scorer](../../experiments/mend_record.py) runs [the original gates](../../experiments/take_metrics.py) on each complete sequence. Each route carries its own signed residual through changes of mask and fallback. Look at all six extrema, defects, worst frames and frame metrics. Detection precision and recall concern only the local SSIM floor. A null ratio has a zero denominator. `random_expected_hits` sums the expected hits from uniform sampling of the same number of blocks per frame.

* `missed_blocks` counts failing candidate blocks left outside the mask. `residual_blocks` also includes failures inside the copied region. `unflagged_failures` counts blind spots before any budget cap.
* **Offline upper bound.** With the exterior fixed, at most `96 - frames_with_misses` frames can clear the local floor even with perfect selected pixels. Other gates can still fail. No reference-derived mask is applied.
* `fallback_frames` counts cold starts and overflow. `refreshed_fraction` includes every fallback pixel. `rectangle_submitted_fraction` additionally charges clipped 32-pixel context on each crop, including repeated work where margins overlap.
* Per-shot `timing` separates planning, each copy, evaluation and the enclosing offline replay. The total includes archive checks and decoding. Child CPU is separate from process CPU. Planning computes all proposals once. Evaluation includes scoring and RGB hashing. Historical delivery clocks describe complete source renders. No GPU time or live speedup can be inferred from area or composite timing.

For a later live trial, use `plans[].crops` in order on the matched project and pose. Coordinates are half-open pixels from the top left. Render each `submit` border, retain only `copy`, and remeasure the entire assembled take against Direct. Charge preview, planning, border setup, rendering, denoising, readback, composition, archive and verification. Full-frame donor pixels may have different denoising context from real crops.
