# #32 · Fractional sensor sampling at 2× resolution

`experiments.take_kernel.learn()` returns a JSON-compatible dictionary. The saved result in [`evidence/20-studio/filter.json`](../evidence/20-studio/filter.json) includes the full table, selected programs, family scores, local Capsule proof, timings and held-out metrics. The selected law is a degree-five, six-tap polynomial blended with a tent. It was fitted to synthetic one-dimensional profiles. There were no scene reads, renders, model runs or image transformations.

## Sampling contract

Use source sample centers as integer coordinates. For a continuous source index s, take n = floor(s), f = s − n. Row j represents f = j/256, for j = 0,…,255. In order, the eight weights multiply source samples at n + (−3, −2, −1, 0, 1, 2, 3, 4). The winning table has zeros in the first and last columns. At f = 0 the center is exactly on sample n. The filter still averages neighboring samples. At f = 1/2 the center lies between n and n+1. Negative indices use floor too.

For off-grid coordinates the suggested nearest-row rule is m = floor(256s + 0.5), then (n, j) = divmod(m, 256). This carries the base index when rounding across a pixel. Maximum location quantization is 1/512 source pixel. No off-grid interpolation was scored.

With coincident outer pixel boundaries, output index p, and no padding or translation, s = 2(p + 0.5) − 0.5 = 2p + 0.5. Add any left or top overscan in **source** pixels. A displacement of the sampled location by δ **output** pixels adds 2δ to s. Positive δ looks toward larger source indices and moves apparent content the opposite way. Determine sign from the camera convention independently on each axis, especially vertical. No Blender shift unit or sign is assumed.

For separable use, apply the two rows independently to the display-coded channels and keep floating-point intermediates through both passes. Quantize once at the end. Keep enough overscan for all accessed taps. Border extension, transparent pixels and changes to pose, geometry, illumination, focus or visibility are outside the experiment.

## Synthetic optics and assumptions

* Both signals integrate the same underlying, Gaussian-blurred continuous line. One source pixel spans half an output pixel. The common optical σ is drawn uniformly from 0.12 to 0.95 **source** pixels. No physical σ or scene calibration was supplied. This is a sensitivity range. The physical blur is applied only once per signal.
* The width 1.5 Blackman–Harris setting is modeled as support **radius** 1.5 in each film's own pixels. In source coordinates the two radii are 1.5 and 3. For normalized offset t in [−1,1] the window is 0.35875 + 0.48829 cos(πt) + 0.14128 cos(2πt) + 0.01168 cos(3πt), zero outside. Normalize midpoint quadrature weights separately. This width interpretation and continuous response are assumptions, unverified against the installed Cycles implementation.
* Each case includes a step and finite ramp with varying polarity, slope, projected optical width and position, a sinusoid at 0.055–0.72 cycles per source pixel, and a narrow Gaussian highlight. The step uses a Gaussian CDF and the ramp its integrated CDF. Sinusoids and spots use analytic Gaussian convolution. Source centers relative to the target are i − f. Direct integration is centered at zero. No reference is derived from the eight source samples.
* Pair moderate exposures and high-dynamic-range stress exposures on each geometry. Each side separately integrates linear light L, then applies (L / (L + k))^g with log-uniform k in [0.25, 1] and uniform g in [0.42, 0.92], and rounds to 8-bit codes. This approximates noncommutation of filtering and display encoding. It is a scalar proxy for AgX PNGs. Actual AgX color processing, Monte Carlo noise, two-dimensional oblique detail and temporal errors remain untested. The scores cannot establish scene fidelity.

## Search and replay

DEV uses seed 32071, 256 phases, 10 draws per phase, four groups, two exposures and 32 quadrature nodes. The objective in code values is mean absolute error + 0.25 × root mean square error. Predictions are floating point without clipping. Selection uses DEV exclusively. An exploratory stress-only comparison motivated including a tent blend and moderate exposures. Its preliminary check seed 95263 is retired. Only after selection and Capsule exit does the final run generate fresh profiles from seed 803209, with 16 draws per phase and 48 nodes. This gives 32,768 scalar comparisons. The paired exposures and groups share some parameters, so these are not 32,768 independent scenes.

A Bernstein control row k at degree d has sum 1 and centroid k/d. The left endpoint is symmetric around sample zero and the next control changes its weights antisymmetrically. The quintic has a third control whose central two weights satisfy the two moments. Reflect the controls in both phase and tap order to get the right half. Nonnegative controls give convex weights. Smooth families join with continuous first derivative. The optional degree-elevated linear tent permits a derivative change at integer coordinates while keeping continuity. Small outer weights retain compact support. The search starts from cardinal splines and narrower controls, retains the best four per family and perturbs them at eight decreasing scales with seed 324.

The controller converts controls to polynomial coefficients by finite differences and emits eight Horner RPN lists per candidate. Only the checkout's `experiments.capsule.Capsule` executes those lists. Each batch uses at most 32 candidates × 8 programs, at most 21 tokens each, on 129 inputs. Only numeric literals, x and arithmetic tokens enter the worker. The controller rejects invalid output, removes tiny negative roundoff, divides each row by its sum and checks centroids. Rows 129…255 reverse the taps of rows 127…1 respectively. To replay `programs`, call `box.run(programs, [j/256 for j in range(129)])`, transpose, normalize and mirror as above. Worker errors propagate. The fixed analytic baselines, synthetic data and all scoring stay in the controller.

| Family | DEV candidates | DEV objective |
|---|---:|---:|
| Cubic 6 | 250 | 8.21975 |
| Cubic 8 | 251 | 8.22815 |
| Quintic 6 | 251 | 8.21021 |
| Quintic 8 | 252 | 8.21553 |
| Quintic + tent 6 | 260 | 8.20922 |
| Quintic + tent 8 | 260 | 8.21383 |

## Held-out results

| Method | Objective | MAE | RMSE | P99 absolute error | Selected objective reduction |
|---|---:|---:|---:|---:|---:|
| Selected | 8.32846 | 5.284 | 12.179 | 57.300 | — |
| Bilinear | 8.76520 | 5.626 | 12.557 | 58.911 | 4.98% |
| Area box | 8.53351 | 5.448 | 12.344 | 58.526 | 2.40% |
| Lanczos-2 at 2× | 8.39118 | 5.397 | 11.979 | 57.094 | 0.75% |
| Lanczos-4 interpolation | 9.89597 | 6.534 | 13.448 | 61.452 | 15.84% |

For distance d = |i − f| the baselines use a unit tent, box overlap clip(1.5 − d, 0, 1), sinc(d/2)sinc(d/4) and sinc(d)sinc(d/4), respectively. Sinc uses π scaling. All rows are normalized. Relative gain is 1 − selected objective / baseline objective.

Selected MAE was 5.271 for edges, 3.895 for ramps, 1.748 for textures and 10.221 for highlights. The area box did better on texture alone. Downsampling Lanczos had lower RMSE and P99 but up to 0.102 negative weight mass. Bilinear had lower stress-only MAE (7.564 vs 7.818). The small aggregate margin over downsampling Lanczos is descriptive for this split. The selected table has zero negative mass, so it cannot overshoot the input range. Its maximum absolute row-sum and centroid errors were both 2.22e−16. Its central second moment ranged from 0.314 to 0.336 source pixels squared. Positive weights cannot recover clipped highlights or eliminate aliasing.

## Reproduce locally

From the repository root, use a Python environment with the project’s development dependencies. NumPy is optional for test collection. The quadrature and failure propagation tests need NumPy. Discovery and native replay also require macOS, Apple clang and permission to launch `sandbox-exec`. Pytest reports the reasons for skipped tests with `-rs`.

```sh
python -m pytest -q -rs tests/test_take_kernel.py
```

To reproduce the filter on a supported Mac, run `python -m experiments.take_kernel` with NumPy installed. The command writes JSON to standard output. Compare the non-timing fields with `evidence/20-studio/filter.json`.

On an arm64 Mac with Python 3.11.14 and NumPy 2.2.6 the saved run measured 1.495 s through DEV selection and worker cleanup, including 0.277 s for build and Capsule entry and 0.533 s summed over 54 candidate calls to `box.run`. Total including held-out evaluation was 1.825 s. Timings use perf_counter inside learn and exclude Python startup, imports, JSON serialization and file output. Three further calls returned identical non-timing fields and took 1.876–1.924 s each. These are local search costs only. Seven tests passed, including native replay, a full step sweep, independent score recomputation, quadrature convergence and failure propagation.
