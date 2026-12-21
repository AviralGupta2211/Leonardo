# Balance · paying for the unknown part of a reflection

[Estimator and cancellation proof](estimator.md) · [Signed measurements and timings](study.json) · [Light integral](../39-flux/README.md) · [Open product shots](../40-finish/README.md)

Adding an approximate highlight directly to a running path tracer would count some of the light twice. Instead we add an integrated approximation, then subtract an estimate of the same quantity along the sampled rays. The correction is applied only at the first opaque surface. Both the light sample and the shared BSDF sample must contribute to the subtraction, including when the ray is blocked. Partial occlusion, indirect paths, varying Fresnel and the difference between the two masking functions remain in the transport estimate.

The correction would have zero mean with exact integration, the assumed sampling law and an unchanged coefficient for both subtractions. The GPU integral has numerical error. A visibility gate tests the direction to the center of the light independently of the sampled rays. The same decision gates both the integral and both subtractions. Conditioning only a subtraction on the sampled visibility breaks cancellation. [Synthetic tests](../../tests/test_balance_identity.py) demonstrate this error.

## Does it buy more than extra samples?

Frames 1, 48 and 96 at 1920 × 1080. Each target is the average of two independent-seed 128-sample renders from the unmodified path tracer on the same revised scene. Mean squared error is measured in **signed scene-linear RGB** over all three frames, before display clipping. Times in seconds cover all three frames. GPU time is the sum of dispatch timings. Wall time includes shader preparation, launching a new worker, reading and writing raw buffers, PNG conversion and hashes through the last frame. The validation runner additionally writes the three full linear planes to disk. There is no denoising.

| Scene | Method | MSE | GPU | Wall |
|---|---|---:|---:|---:|
| Nightshift | Original 8 | .005954 | 1.050 | 1.400 |
| | All eligible 8 | .004088 | 1.660 | 2.006 |
| | Center visible 8 | **.003028** | 1.789 | 2.133 |
| | Selective 8 | .003392 | 1.218 | 1.569 |
| | Original 10 | .004425 | 1.290 | 1.637 |
| Satsuma | Original 8 | .005421 | 1.998 | 2.359 |
| | All eligible 8 | .004132 | 2.501 | 2.868 |
| | Center visible 8 | **.003562** | 2.648 | 3.005 |
| | Selective 8 | .003897 | 2.185 | 2.546 |
| | Original 10 | .004190 | 2.454 | 2.816 |

**Selective 8** beat Original 10 on signed error and elapsed time in these two batches. It uses the center visibility test only where the view cosine reaches .35, the center cosine reaches .2 and estimated specular strength reaches .01. The planar approximation ranks likely highlights. The corrected integral uses order 8. Original 8 still has the lowest time in both scenes. These are single observations at seed 37 on an Apple M3 Pro. No confidence interval is implied. The 128-sample targets themselves differ by MSE .000569 and .000518. They are noisy controls from the same transport implementation.

## Repeatability at 640 × 360

Eight seeds per method, each reused across the three views and paired between methods. Targets use separate seeds at 192 samples. Values below average the signed MSE against the two-control mean. Variance averages the unbiased sample variance at every channel location across the eight renders. Reusing the same camera views limits generalization.

| Method at 8 samples | Nightshift MSE | Variance | Mean GPU s | Satsuma MSE | Variance | Mean GPU s |
|---|---:|---:|---:|---:|---:|---:|
| Original | .006864 | .006780 | .148 | .006045 | .005955 | .280 |
| All eligible | .004957 | .004867 | .225 | .004583 | .004518 | .343 |
| Center visible | .003744 | .003665 | .245 | .003923 | .003851 | .365 |
| Selective | .004122 | .004042 | .173 | .004278 | .004214 | .309 |

The lowest MSE times mean GPU duration went to Selective in both scenes. The product fell 30% and 22% relative to Original 8. It is a cost diagnostic. In one center-visible repeat at seed 37, changing the quadrature order from 4 to 16 moved signed MSE by less than .000002 on either subject. The pilot shader with the correction compiled out reproduced the original linear film bit for bit. Eight early receipts carried a different shader hash during implementation. We set them aside and reran those batches. Only final-source receipts appear in this report.

## Remaining failure

Corrections can drive individual channels below zero. Selective 8 at 1080p had 10,192 such values on Nightshift and 210 on Satsuma. We retained them for the primary measurement. The study records a second MSE after flooring at zero. Clipping can introduce bias. The nominal color transform clips for display. Against the denoised 64-sample Cycles controls the selective displays had worst-block SSIM .044 and .060. Even the ten-sample displays did better on this local criterion. Neither satisfied .92. There is no demonstrated delivery speedup and no deployment change.

The maximum radius-to-distance ratios bounded using the world-space part boxes and an extra .001 margin were .372 and .845 or lower. Replay rejects shots outside the .99 domain. This bound is for first hits in the tested geometry. The coefficient is frozen at the material's normal-incidence reflectance. Approximation error and floating-point behavior remain sources of bias. This study concerns 90 batches of three views. It does not measure continuity over a complete movie.

## Repeat

Run [Finish](../40-finish/README.md) first. Use native Python 3.11 with Pillow and NumPy 2.2.6, the same Apple Silicon setup and a fresh run directory with at least 6 GB available. No paid inference or external render service is used.

```sh
python3 -m pytest -q tests/test_balance*.py
python3 -m experiments.balance_record /tmp/balance-replay /tmp/finish-replay /tmp/balance.json --render
```

Omit `--render` and choose a fresh report file to recheck the signed RGB and PNG hashes and recompute all measurements. Timings include first-use costs and vary with cache state and driver load. Revert this study's squash commit for rollback. The experiment assembles its shaders in a private temporary folder, leaving the original renderer and all design files untouched.
