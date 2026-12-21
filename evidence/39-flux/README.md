# Flux · resolving a moving specular highlight

[Watch Mobile at 1080p](Mobile.mp4) · [Mathematical derivation](math.md) · [Scalar results](scalar.json) · [Material settings](material.json) · [Original Metal](original.json) · [Corrected Metal](focus.json) · [Full timeline](timeline.json)

![Twenty moving beads lit by a travelling luminous sphere](mobile.png)

A spherical light covers most of a hemisphere in case `tune-scatter-23`. The planar approximation gives .00523 where the angular control gives .94627. Across 240 open stress directions the largest absolute error in this approximation is **.941** on a unit radiance scale. The revised eight-point Metal integration reduces the worst measured error on those directions to **.000344 or less**.

The Metal study is restricted to radius-to-distance ratios up to .99. Beyond that, two distinct near-hemisphere inputs can lose their distinction in 32-bit arithmetic. Independent review identified ratios .99999998 and .99999999999999 that both round to 1. With view height .01, view azimuth π, a horizontal emitter at azimuth π/2 and roughness .1 the reference responses differ by about .194. The Python stress driver rejects such inputs before packing. Low-level shader callers must enforce the bound themselves. No uniform error guarantee follows even inside the measured domain.

The scope is the direct specular response of an isotropic GGX surface to an unblocked spherical emitter with unit Fresnel and separable Smith masking. Its inputs are the local view and light directions, the sine of the light's angular radius, and perceptual roughness. The model omits occlusion by other surfaces, diffuse reflection, varying Fresnel, correlated masking and subsequent path segments. The complete product renderer needs those terms.

## Three ways to integrate the same lobe

1. Under reflection, map the spherical cap and the horizon clip to the plane of microfacet slopes. A [boundary integral](math.md) gives the slope probability inside the resulting curve. The probability alone omits the projected weighting and masking. We derived this implementation for the study. No claim of mathematical priority is implied.
2. At a fixed light elevation, integrate the GGX azimuthal terms analytically using the half-angle tangent. The scalar solver estimates a conditional mean from two such integrals, then multiplies by the boundary mass. A separate [angular control](../../experiments/flux_reference.py) integrates the original response in incoming solid angle. The native double-precision reference uses adaptive elevation panels and an analytic azimuth. It agrees with the angular control to within 1.9 × 10⁻¹⁵ on the 240 directions tested.
3. The Metal implementation integrates the weighted response directly. It uses analytic azimuth and paired nodes in elevation designed for the square-root behavior at tangency. It splits near the reflection peak and the intersections of the rim with the mirror meridian. Order counts nodes per interval. Intervals can split, so an order of 8 can entail more than eight evaluations. The GPU code uses 32-bit floats and disables fast math.

Each scalar group has 30 glint, 30 grazing, 30 horizon and 30 general cases. The second group has different draws and distributions. Both groups and their outcomes were available during development. Times are medians of five timed repetitions after one unmeasured evaluation. This comparison uses single-process Python on the local M3 Pro.

| Scalar path | Initial mean absolute error | Transfer mean absolute error | Initial ms / 120 | Transfer ms / 120 |
|---|---:|---:|---:|---:|
| Plane | .077360 | .063710 | .036 | .036 |
| Slope mass only | .032961 | .042358 | 1.253 | 1.257 |
| Conditional mean, order 8 | .00000229 | .00000097 | 4.782 | 4.675 |
| Angular control | — | — | 77.875 | 69.247 |

The corrected order-8 scalar calculation took about 1/16 and 1/15 of the angular control time. It was considerably slower than the inaccurate plane. Retesting 120 transfer directions at each of 11 nominal Nightshift and 9 Satsuma roughness values gave maximum corrected errors of .000135 and .000159 respectively. Only roughness was reused. Textured product surfaces, motion and color do not enter that comparison.

## The failure missed by the stress set

Mobile has 20 spheres on two moving spirals, a perspective camera, three finishes and a moving emitter with changing angular extent. Each visible pixel uses one center ray. The RGB display adds a .006 fill before multiplying by the finish color. It uses a simple compression curve, gamma and a decorative background. Numeric comparisons use the unmodified scalar response on foreground hits.

The first shader missed an intersection when the cap covered the pole and its horizontal component pointed away from the mirror meridian. At pixel (342, 240) of frame 48 the eight-point rule missed by .01333. Even the sixteen-point rule had a large error on this frame. The revised shader solves the crossing with the signed projection, resolves its flank, and rescales distances near the pole. It uses the same maximum panel count. The additional views were evaluated after diagnosing the original three. These remain development views.

| GPU path | Max error on 240 directions | Worst at 360p frames 1, 48, 96 | Worst at 360p frames 17, 37, 68 | Worst sampled at 1080p | 1080p dispatch ms |
|---|---:|---:|---:|---:|---:|
| Plane, corrected build | .94104 | .08185 | .08618 | .08422 | .931 |
| Original 8 | .000419 | .013327 | .011853 | .001492 | 2.281 |
| Original 16 | .0000244 | .002428 | .001772 | .000950 | 3.881 |
| Corrected 2 | .10198 | .05195 | .05305 | .05003 | 1.589 |
| Corrected 4 | .007239 | .007355 | .005315 | .004147 | 1.878 |
| Corrected 8 | .000343 | .000131 | .000125 | .0000515 | 2.666 |
| Corrected 16 | .0000244 | .00000390 | .00000392 | .00000390 | 3.935 |
| Corrected adaptive | .001317 | .000580 | .000657 | .000550 | 1.731 |

The adaptive mode uses order 8 for grazing views, caps reaching the horizon or low roughness, and 4 elsewhere. Its speed comes with higher peak error. In these six 360p frames the corrected order-8 displays differed from the native double displays by at most one 8-bit code. All 484,692 foreground pixels at 360p were checked per build. At 1080p the native control evaluated every 257th pixel in raster order, giving 16,971 foreground comparisons per build. This deterministic sampling pattern could miss small highlights. The order-16 comparison in the receipts is another GPU estimate, with some shared errors.

The final column is the median across six frame medians. Each mode had a warm-up and five timed dispatches including submission and synchronization. Repeated outputs had to be bit-identical within the worker. The driver uses fixed mode order and shares inputs, so caches, thermal state and other load matter. Only the light calculation is timed here. In the corrected build, CPU ray generation and input preparation alone took a median 96.27 ms at 1080p.

## Whole animation

All 96 frames at 1920 × 1080 and 24 fps used corrected order 8. Across 272,796 sampled foreground points the worst error was .00012503 at frame 53. One point exceeded .0001 and none exceeded .001. The six repeated probe PNG hashes match. The stress run took 44.19 seconds including all six GPU arms, their repeats, launching a worker per frame, CPU controls, image conversion and writing. A separate lossless encode and pixel verification took 3.66 s. The attached movie is a lossy viewing copy. It cannot be used to reproduce the error analysis. This study earns no production speedup or sealed benchmark credit.

## Repeat

Use native Python 3.11, Pillow, NumPy (tested with 2.2.6), pytest, Apple Silicon Metal, Command Line Tools, FFmpeg and ffprobe. NumPy is an optional dependency of these image comparisons. The portable shader tests compile scalar C++ with Clang vector extensions. Run from the checkout using a fresh output directory.

```sh
python3 -m pytest -q tests/test_flux*.py
PYTHON=python3 bash experiments/flux_replay.sh /tmp/flux-replay
```

Reverting this study's squash commit removes the isolated experiment. No production shader or original scene was changed.
