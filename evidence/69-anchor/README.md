# Anchor • Astra 6.3 CPU surface correspondence

**Rejected for final color.** Across 190 transitions the visibility test found plausible history for about 81% of pixels in both takes. Even with perfect fresh color supplied everywhere else, no reuse arm cleared the unchanged local quality tests. Use motion as a prior for selecting work. Keep fresh shading for delivery.

## Measured on Apple M3 Pro, 18 GB

The [summary](summary.json) pins [original](original.json) and [edit](edit.json) frame data. This C++17 implementation was developed with a GPT-6.3 Astra agent. These are measurements of its output, with no controlled comparison of authoring agents.

| Layout and policy | Matched pixels | Whole tiles | Moving pixels matched | Matched RGB MAE | Worst block SSIM |
|---|---:|---:|---:|---:|---:|
| original, hold visible | 80.68% | 52.82% | 64.34% | 0.028146 | -0.7044 |
| original, visible | 80.68% | 52.82% | 64.34% | 0.006928 | -0.3308 |
| original, quiet | 73.17% | 51.11% | 41.00% | 0.005685 | -0.3308 |
| original, feedback | 80.68% | 52.82% | 64.34% | 0.071678 | -0.8511 |
| edit, hold visible | 80.51% | 49.87% | 71.05% | 0.034561 | -0.7634 |
| edit, visible | 80.51% | 49.87% | 71.05% | 0.009248 | -0.4970 |
| edit, quiet | 69.73% | 45.12% | 44.20% | 0.007618 | -0.4970 |
| edit, feedback | 80.51% | 49.87% | 71.05% | 0.086787 | -0.7490 |

At equal coverage, reprojection reduced mean absolute error on accepted pixels by 75.4% and 73.2% relative to holding the same screen pixels. Feeding the result back raised the error more than ninefold relative to a single hop. The contrast and reflection test reduced average errors but left the worst block in both shots. All visible and quiet runs failed both tile error and local similarity. The exact fresh arm passed by construction.

Raster and prediction alone cost 33.737 and 28.081 seconds per take on CPU. Each exceeds the roughly 11.6-second budget for the entire 10× delivery. The full offline process took 172.29 seconds for both takes and all arms, plus about 0.42 seconds to compile. CPU analysis and parts of other local rendering runs overlapped. Review found that the original native buffers could move uninitialized camera data on first use. The published measurements use a fresh build and a complete rerun after explicit initialization. All per-arm quality summaries were unchanged. The superseded run is excluded from the cost of one replay. This single timing is a feasibility check. Next test a short history of lighting samples with renewed visibility on the GPU. Measure disocclusions and highlights before allowing any recursive color.

## Replay

Run from the isolated worktree root. Set `PY` to the native Python with Pillow and `TEST_PY` to the interpreter with pytest. Set HERO to the existing Forge hero output directory with both untouched layouts. Use the same architecture for the shared library and `PY`. The tests build a separate small library with the test interpreter's compiler. A little-endian C++17 host is required.

```sh
export PYTHONPATH=src
mkdir -p output
clang++ -std=c++17 -O3 -Wall -Wextra -Wpedantic -fPIC -shared experiments/anchor_motion.cpp -o output/anchor_motion.so
"$TEST_PY" -m pytest -q tests/test_anchor_motion.py tests/test_anchor.py
"$PY" -m experiments.anchor_motion ../../forge/hero output/anchor_motion.so output/anchor-full
```

For a three-frame check use a fresh destination and append `--start 47 --stop 49`. Bounds are inclusive. The first frame seeds the history. A subset measures only its own transitions. Use a new destination for each run.

The full command evaluates frames 1–96 at 1920 × 1080 on each of the two public [Forge hero](../44-forge/README.md) layouts. It reads the design receipts, original rigid exports and independently rendered Cycles 8 RGB PNGs for the same project. It checks project, plan, export and image hashes, render settings and frame order. No re-render, retiming, rescaling or cross-layout reuse occurs. The edited train has no idler and gets its own cold start.

## What the pass knows

[Native rasterizer](../../experiments/anchor_motion.cpp) · [Evaluator](../../experiments/anchor_motion.py) · [Tests](../../tests/test_anchor_motion.py)

1. Rasterize both sides of each triangle with the exported column-major rigid poses and the frame's eye, forward, right, up and horizontal field of view. Clip at camera depth 0.001 before division. Keep the nearest center hit with perspective-correct local position and corner normal. Cache the last buffer.
2. Move the same local surface point into the previous world pose and project through the previous camera. Gather four prior RGB taps. Reject uncovered or off-screen samples. Require the same instance and all six material fields. Allow adjacent coplanar triangles to match.
3. Test prior visibility against **all four** nearest hits. Use separation from the current triangle plane in local space to account for depth slope. The tolerance is 0.15 pixel pitches at projected depth, with an eight-pitch cap on local displacement. Require geometric and smooth normal dots of at least .98 and .995. Apply the same checks to each center's eight neighbors in both buffers. Reject grazing views below .2 absolute face cosine, side changes and world shading normal dots below .995.
4. The optional `quiet` mask also rejects a per-channel prior tap range above 24 codes or a reflected unit direction change above `0.01 + 0.06 × roughness²`. These fixed heuristics have no guarantee under moving illumination. Reasons count the first failed test. A visibility reject can include true disocclusion, shading discontinuities or conservative over-rejection.

Predictions and masks are frozen before decoding the current reference. At scoring time every rejected pixel receives the exact current RGB. This estimates residuals with ideal fresh shading. Reusing denoised display RGB can mix different surfaces and cannot reproduce re-shading, denoiser neighborhoods or the cost of a real sparse render.

| Arm | Previous color source | Reuse domain |
|---|---|---|
| fresh | None | Exact current reference everywhere |
| hold | Prior reference, same pixel | Full frame |
| raw | Prior reference, reprojection | Every in-bounds footprint, including hidden surfaces |
| hold_visible | Prior reference, same pixel | Identical mask to visible |
| visible | Prior reference, reprojection | Geometry and visibility checks |
| quiet | Prior reference, reprojection | Visible plus contrast and reflection checks |
| feedback | Prior composite, reprojection | Identical mask to visible, recursive after the seed |

## Reading the results

`summary.json` contains source and input hashes, per-layout costs, classifications, residuals and worst pixel examples with source coordinates. `original.json` and `edit.json` hold per-frame timings, counts and metrics. Coordinates are zero-based, from the top left. The source coordinates use pixel centers at integer locations.

- Compare `visible` with `hold_visible` to isolate motion compensation at equal coverage. Compare `feedback` with `visible` for accumulated error. The two `excluded_rgb_mae` values isolate raw RGB error on the pixels removed at each filtering step.
- `transition_coverage` excludes the seed. `sequence_coverage` includes it. `whole_tile_fraction` counts completely reusable 16 × 16 tiles including clipped boundary tiles. Inspect moving-part coverage and conditional RGB error separately. Moving means the instance transform changed, so camera motion alone does not count. Undefined conditional means are null.
- `reused_rgb_mae` averages only reused RGB. Frame errors include the exact fallback. [Existing take metrics](../../experiments/take_metrics.py) provide the rounded worst 16-pixel tile per RGB channel, local SSIM and change of signed luma residual at fixed screen positions. Include the seed-to-first-prediction transition. The reported thresholds and defects are diagnostic. All original gates and review requirements remain in force.
- `raster_predict_wall_s` sums one raster per pose and one history lookup per transition, including buffer preparation, copies and masks. Per-phase wall and CPU costs separate setup, raster, prediction, extra recursive lookup, reference verification and scoring. The archived Cycles render wall time covers all 96 frames even on a subset. No fresh shading, mask dispatch, delivery or encode is timed by the pass. Pixel coverage is an upper bound on work candidates. Test fully accepted tile counts and the actual cost of shading the remainder before budgeting a speedup.

## Counterexamples and limits

These are 32 × 32 fixtures in the tests. They carry no weight as Forge measurements.

- A foreground stripe uncovers a translating ramp. Raw reprojection reuses 93.85% with .12448 conditional RGB error. Visibility keeps 522 of 1024 pixels with zero error. Holding the same 522 pixels at screen coordinates costs 8/255 per channel. The stricter reflection rule discards the entire useful region.
- A motionless uniform plate changes from RGB 100 to 255 and stays there. Even the quiet mask accepts 841 of 1024 pixels. Worst tile error reaches .53333 and temporal error .49921. One-step history recovers at frame three. Recursive history retains the old tone in the interior.

Use rejection as a request for fresh shading. Treat accepted correspondences as candidates for shade reuse. Subpixel occluders can fall between center samples. Coincident geometry with identical material and normals can alias. Secondary visibility, moving shadows, highlights, procedural finish, sampling noise and filtering can change despite a correct primary hit. The Cycles 8 reference includes its own noise and denoising error. The test covers two known rigid shots only.
