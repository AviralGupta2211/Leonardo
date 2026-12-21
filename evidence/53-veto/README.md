# Veto · Spend fewer rays on weak shadow contributions

[Beauty and counter receipts](study.json) · [Estimator](../../experiments/veto_shader.py) · [GPU implementation](../../experiments/veto_shadow.metal)

The aggressive policy skipped **49.7% of eligible shadow queries** and **32.6% of all ray calls** at eight samples. GPU time fell by 16.0% across six 1080p probes. It also introduced 30 additional repeatable local failures in aggregate. We rejected this as a quality-preserving replacement. The exact policy preserved all images and skipped only 5 of 104,091,893 eligible calls at two samples and 187 of 460,949,387 at eight. Both savings round to 0.0%.

## Experiment

Use the same two Forge layouts, three poses per layout, 64-sample control pair and scoring as [Signal](../52-signal/README.md). Keep the original Relay reconstruction. For each proposed direct-light sample, estimate the largest channel magnitude across the affected terms. Use it to choose a probability p of making the shadow query. With unoccluded contribution C, visibility V, query indicator I and predictor m, return C × (m + I × (V − m) / p). Zero-energy cases can be discarded. A common rotating phase couples the four decisions to control how many rays are issued.

The expectation argument requires the phase to be uniform conditional on the proposed samples. Our deterministic hash and fixed seed cannot certify that assumption. Even an unbiased linear estimate can acquire bias during filtering, clipping and display. The midpoint predictor can create negative residuals. Exact skips a proposal only if the unblocked float updates would change neither accumulator. Uniform retains about three quarters of eligible queries. Selective and strong reach probability one at magnitudes of 1/256 and 1/64. Indirect applies the strong rule only beyond the first hit. Midpoint uses the strong probabilities with m = 1/2.

## Measured results

Times are summed GPU seconds for the six rendered images. The counts are rejected 16 × 16 blocks where both independent Cycles controls agree and both reject the candidate. The percentages use sums over the six images before division. The first percentage covers eligible shadow calls. The second includes closest-hit calls, including misses. Each budget has its own identity control.

| Policy | 2 spp · shadow / all saved | GPU s | Failures | 8 spp · shadow / all saved | GPU s | Failures |
|---|---:|---:|---:|---:|---:|---:|
| Identity | 0 / 0% | .3975 | 11,209 | 0 / 0% | 1.9827 | 4,630 |
| Exact | 0 / 0% | .4201 | 11,209 | 0 / 0% | 1.9267 | 4,630 |
| Uniform | 25.0 / 16.2% | .4079 | 12,286 | 25.0 / 16.4% | 2.0193 | 5,691 |
| Selective | 17.9 / 11.6% | .4034 | 11,206 | 23.1 / 15.1% | 1.7881 | 4,631 |
| Strong | 45.9 / 29.8% | .3769 | 11,277 | 49.7 / 32.6% | 1.6657 | 4,660 |
| Indirect | 11.6 / 7.5% | .3942 | 11,230 | 18.7 / 12.3% | 1.8073 | 4,638 |
| Midpoint | 45.9 / 29.8% | .3678 | 11,245 | 49.7 / 32.6% | 1.6942 | 4,659 |

Instrumentation runs separately and writes three counters into the RGB channels. We verify matching eligible calls and closest-hit totals against identity. Timings cover the uninstrumented shader. Use the diagnostic fields for actual counts. Generic ray bounds in the beauty records describe the unchanged path budget. Only exact matched every input frame hash. All arms fail the local floor. This small single-order experiment does not measure flicker, hardware traversal cost per ray or end-to-end performance. Differences of a few milliseconds may reflect normal variation.

## Replay

Follow the Signal setup on the same hardware. Supply a fresh destination and JSON path. Remove `--render` to repeat the receipt and pixel checks on the same folder with a new report path.

```sh
export PYTHONPATH=src
"$Y" -m experiments.veto_record output/forge/hero output/alloy output/finish \
  output/veto1 output/veto1.json --render
"$Y" -m pytest -q tests/test_veto_shader.py tests/test_veto_record.py
```
