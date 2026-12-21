# Can neighboring pixels lend each other samples?

[All 24 trials, shader and image hashes](study.json) · [Dual reference method](../46-witness/README.md)

**Keep uniform sampling for the two-sample preview.** Moving primary samples from locally calm areas to risky ones made more 16 × 16 blocks fail at both two and four samples. At eight samples more aggressive routing removed 25 of 4,630 persistent failures across six views, while increasing total GPU time by about 5% relative to unmodified Relay. Every view still missed the .92 block floor. The technique stays experimental.

## Rule

A fixed packet of roughly one quarter of a pixel's samples can move to a partner in the same SIMD group. Both lanes keep tracing. Only the target coordinate, random sequence index and final accumulation change. Neighboring pilots supply a proxy for variance using normal coherence, depth range, lighting contrast and gloss. The two partners' own pilots are excluded from their allocation decision. This avoids using a lucky sample as evidence that its own pixel needs no further work. Pseudorandom shifts, nonlinear denoising and the proxy itself prevent any claim of unbiased final output.

For independent estimators with variances H/n and L/n at equal counts n, transferring k from the low to high variance pixel helps when H/(n+k) + L/(n−k) < (H+L)/n, or H(n−k) > L(n+k). The selective rule applies this inequality to the proxies. The strong rule lowers the right side to Ln. The uniform control exchanges both packets on a disparity, retaining both counts. Identity uses unmodified Relay. A two-sample frame always traces 4,147,200 primary rays, including pilot work. Later intersections depend on the paths. The JSON gives bounds on those counts.

## Matched 1080p results

Each row covers original and edited Forge, frames 1, 48 and 96. Failures count blocks where both Cycles 64 references agree and the candidate fails against both. There are 48,960 total blocks including the partial bottom rows. The signed squared error estimate in millionths includes every pixel. GPU seconds sum the six frame dispatches. The JSON also records elapsed driver time including setup, shader compilation, writing and hashing PNGs. There is one batch per configuration and layout on the M3 Pro, with opposite route order between layouts. Small timing differences may be noise.

| Mean samples | Allocation | Failures | Signed error × 10⁶ | GPU s |
|---|---|---:|---:|---:|
| 2 | Identity | 11,209 | 1516.50 | 0.404 |
| 2 | Uniform | 11,209 | 1516.50 | 0.419 |
| 2 | Selective | 11,288 | 1514.40 | 0.422 |
| 2 | Strong | 11,303 | 1518.21 | 0.416 |
| 4 | Identity | 9,117 | 1334.74 | 0.759 |
| 4 | Uniform | 9,117 | 1334.74 | 0.787 |
| 4 | Selective | 9,146 | 1338.51 | 0.802 |
| 4 | Strong | 9,159 | 1338.35 | 0.793 |
| 8 | Identity | 4,630 | 613.71 | 1.921 |
| 8 | Uniform | 4,630 | 613.71 | 2.030 |
| 8 | Selective | 4,611 | 610.24 | 1.978 |
| 8 | Strong | 4,605 | 610.72 | 2.017 |

Only compare allocation within each budget. Eight samples also changes the path length and the filter. These correlated development probes cannot establish flicker, speed on a whole delivery or transfer to another subject. No reference data enters the renderer.

## Replay

Run [Witness](../46-witness/README.md) and keep its original paths. Set the third argument to the directory containing the AgX table. From the repository root run the following with a fresh destination.

```sh
export PYTHONPATH="$PWD/src"
"$PYTHON" -m experiments.quota_record output/forge-replay/hero output/alloy-replay output/alloy-replay output/quota-replay output/quota.json --render
"$PYTHON" -m pytest -q tests/test_quota*.py
```

For offline validation omit `--render` and supply a fresh JSON path. The validator rebuilds the shader sources, rechecks the references, inputs, worker timings and frame hashes and recomputes the scores. Revert the scoped commit to remove the experiment. No renderer defaults changed.
