# Two ways to integrate changing light

A moving blocker changes the lighting on a stationary plane. We tested two ways to compute that change directly from geometry. Both recompute the field each frame. Neither reuses RGB pixels, trains on a take or needs previous frame history.

**These are CPU component measurements.** The first problem asks what fraction of an area light is visible. The second asks how much direct light reaches each point, accounting for angle and distance. The second can give a much larger ratio because the conventional integral is more expensive. Neither ratio measures an image, an editable project or total delivery.

## Measurements

Both experiments use the same [scene generator](../../experiments/shadow_scene.h). A horizontal rectangular light moves over a horizontal receiver. Two opaque bars move independently at different heights in track 0. Track 1 adds two blockers, vertical motion, a reversal and light resizing. The sampling window translates across the plane. This simpler motion cannot qualify as one of the six final shots.

Median of three runs on one M3 Pro CPU thread with Apple Clang 15 and C++17. Each kernel includes its field construction and all per-frame tables. Method order rotates across frames, resolution order reverses on the second repetition. Each arm reuses only its own output allocation. Verification, compilation, previews and process setup are excluded from the kernel times. The machine reported low battery while detecting AC power. The first 360p irradiance pair varied substantially. These ratios need replication in a stable power state and on other hardware.

### Visible fraction

[All area runs, errors and cost](series.json). Each cell covers all 96 frames at that resolution. We compared with an independent clipped rectangle union sweep. For two blockers we also used a faster closed form specialized for the pair, sharing vertical intervals along rows. The table divides the faster available control median by the candidate median.

| Blockers | 360p | 720p | 1080p |
| --- | ---: | ---: | ---: |
| Two | 2.80× | 2.85× | 3.01× |
| Four | 9.53× | 9.90× | 6.41× |

Maximum absolute disagreement with the analytic controls was below 6 × 10⁻¹⁶. A separate midpoint ray check samples 28 screen locations per frame with 128 × 128 source points each. It approximates the continuous solution. No ray timing appears in the speed denominator.

### Direct irradiance

[All irradiance runs, errors and cost](physical.json). The reference uses the divergence theorem to integrate the open gaps of the same aperture exactly in real arithmetic. The candidate uses bounded series truncation and separable interval integrals. We check all computed pixels in linear units and use direct rays at 28 positions per frame as a second check.

| Blockers | Resolution | Frames per run | Edge integral | Separable | Ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| Two | 640 × 360 | 96 | 3.1751 s | 0.1172 s | 27.10× |
| Four | 640 × 360 | 96 | 3.2123 s | 0.1590 s | 20.20× |
| Two | 1280 × 720 | 12 | 0.9260 s | 0.0341 s | 27.17× |
| Four | 1280 × 720 | 12 | 1.0202 s | 0.0476 s | 21.42× |
| Two | 1920 × 1080 | 6 | 0.8878 s | 0.0373 s | 23.80× |
| Four | 1920 × 1080 | 6 | 0.8412 s | 0.0403 s | 20.87× |

The HD measurements are sparse probes at evenly spaced phases. Peak absolute difference from the edge integral stayed below 1.19 × 10⁻⁷. The largest difference from finite ray quadrature was below 0.00058. The independent oracle prioritizes numerical clarity. Faster analytic controls may narrow this gap. The two process series including verification took 48.28 and 43.36 seconds wall time. Peak child resident memory was 49.1 and 35.7 MiB, respectively.

## Why it works

Project each blocker onto the light from a receiver sample. Each projected rectangle clips to a horizontal interval and a vertical interval. Any intersection of these apertures has the same property. Summing their areas with alternating signs gives the union. The horizontal calculation depends only on receiver x, the vertical one only on receiver y. Evaluate each interval along one axis, then multiply the resulting arrays across the screen. Skip subsets with empty intersections. Subset count grows exponentially, so the implementation rejects more than six blockers.

For unit radiance, let x and y be the horizontal offsets between source and receiver divided by light height H. [Radiometry and surface integration](https://www.pbr-book.org/4ed/Radiometry%2C_Spectra%2C_and_Color/Working_with_Radiometric_Integrals) give a cosine from each parallel surface and an inverse squared distance. After the change of variables the irradiance kernel is K = 1/(1+x²+y²)². No reflectance or material factor is included.

**An exact reference.** The vector field (x,y)/(2(1+x²+y²)) has divergence K. Integrate its outward flux around each visible rectangle. The implementation sums angular edge terms after sorting the occlusion events. It does not use the candidate recurrence.

**A separated approximation.** Write D(t) = t² + 3/2, r(t) = 1 − 2/D(t) and z = r(x)r(y). Then 1 − z = 2(1+x²+y²)/(D(x)D(y)). Expand the reciprocal square to get

```text
K = 4 Σ (n+1) r(x)^n r(y)^n / (D(x)^2 D(y)^2), n = 0,1,...
```

Each term separates. Evaluate the moment Mₙ = ∫ r(t)ⁿ/D(t)² dt between the clipped endpoints. Use a closed form for the first moment M₀. Differentiating t r(t)ⁿ/D(t)² and integrating gives

```text
(3 + 1.5n) M[n+1] = 0.5n M[n-1] + n M[n] − [t r(t)^n / D(t)^2] at the endpoints.
```

The final bracket is the upper value minus the lower. For n = 0 the prior moment drops out. This recurrence avoids repeated two-dimensional angular integrals.

**Error budget.** Compute a common bound q on |z| across the whole light and receiver. After N terms the exact pointwise relative remainder is zᴺ(N+1−Nz). Pick N so qᴺ(N+1+Nq) ≤ 10⁻⁵. The same truncated kernel applies to every subset, so inclusion-exclusion integrates it over the visible set. Integrating the absolute error bound over this set preserves the relative bound in exact arithmetic. Distances above two light heights on either axis are outside the implementation domain.

Rounding is a separate risk. Narrow gaps and almost complete occlusion can lose relative precision. The numerical acceptance check is |candidate − oracle| ≤ 10⁻⁵ × oracle + 2 × 10⁻¹². The absolute allowance matters near zero. Neither algorithm is a general light transport solution. The derivation is a research hypothesis tested in this project. Establishing priority would require a separate literature search.

## Reproduce

Use an empty external directory for R and an installed Python 3.11+ environment. Both binaries have small numerical tests. The scripts invoke them before measuring. The original measurements used the same two scene tracks. Small changes to ray arithmetic for extreme unit scales do not affect the timed kernels.

```sh
export R="$HOME/Leonardo-light-replay"
mkdir "$R"
c++ -std=c++17 -O3 experiments/shadow_bench.cpp -o "$R/shadow"
c++ -std=c++17 -O3 experiments/irradiance_bench.cpp -o "$R/irr"
python -m experiments.shadow_series "$R/shadow" "$R/area"
python -m experiments.irradiance_series "$R/irr" "$R/physical"
python -m pytest -q tests/test_shadow_series.py tests/test_meridian_convergence.py
```

## Independent Cycles check

The [12-sample development comparison](../25-meridian/report.json) failed on 90 of 96 frames with seeds 37 and 193. We revisited frames 37 and 62 plus control 80 using [the saved images](seed-control.json). The first two missed the 0.92 local floor. The control passed.

The [new Metal sweep](convergence.json) used that exact project, fresh renders with the same two seeds and a GPU denoising request. The six Blender processes took 24.22 seconds including startup. Each cell gives the lowest local SSIM anywhere on that frame.

| Samples | Frame 37 | Frame 62 | Frame 80 | Passed |
| --- | ---: | ---: | ---: | ---: |
| 12 | 0.4401 | 0.9168 | 0.9305 | 1/3 |
| 48 | 0.9375 | 0.9452 | 0.9119 | 2/3 |
| 192 | 0.9613 | 0.9808 | 0.9738 | 3/3 |

At 48 samples both problem frames pass but the control fails. A repair that retests only failed locations would miss the regression. Keep the 12-sample reference unqualified. Agreement at 192 samples justifies a larger test. Three nonadjacent frames cannot verify temporal stability, reference accuracy or a full sequence.

After the [Meridian replay](../25-meridian/README.md), use a new output path and set B to the Blender executable. The following runs the independent sweep on Metal, again with a GPU denoising request. It keeps the two old failure locations even if the new worst region moves.

```sh
python -m experiments.meridian_convergence "$R/dolly/shot.blend" "$R/convergence" --blender "$B" --samples 12 48 192
```

These are standalone experiments. Rolling back the integration commit removes them without changing production rendering or earlier evidence.
