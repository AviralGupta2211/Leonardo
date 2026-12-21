# Alloy • moving gear train

[Original at frame 48](original.png) · [Reconfigured drive at frame 1](edit.png) · [All 76 runs](study.json) · [Blind key](key.json)

![Original at frame 48](original.png)

## What worked

One evaluated mesh per rigid object survives a moving perspective camera, gear rotation, an animated key and three fixed rectangular lights. The original uses 41 instances and 54,180 triangles. Removing the idler reverses output direction with 35 instances and 39,544 triangles. Both saved Blender projects reopened with matching plan, measured geometry and 96-frame motion checks. The clearance certificate covers the toothed profiles under its listed assumptions. Two scripted layouts do not count toward unfamiliar subjects or surprise edits.

A script maps supported Blender materials and evaluated bevel geometry into packed triangles with per-corner normals. It extracts 96 transforms per object. Metal builds bottom-level acceleration structures once and updates the top level per frame. Visible-normal GGX sampling and four area proposals use power weights. A constant sky contributes on misses. This is an approximate material model with finite paths, no transmissive materials, no deforming topology and no general Blender shader conversion.

For turned metal, Blender measures 16,384 radial material samples, repeated in reverse. The transfer table replaces a hash-based texture approximation. At the primary hit, evaluate the same visible proposals twice, once at the varying roughness and once at its nominal value. Keep proposals and weights fixed. With signed difference D and total sampled radiance L the displayed input is OIDN(L − D) + D. Only the first direct-light response is split. The linear sum before denoising preserves the sampled signal in exact arithmetic. The nonlinear filter can still introduce bias or leave noise.

| 1080p, frames 1, 48 and 96 vs Cycles adaptive cap 64 | Original mean RGB error | Edit mean RGB error |
|---|---:|---:|
| Hashed finish, guided, 8 samples | .007481 | .008854 |
| Calibrated finish, guided, 8 | .006575 | .007586 |
| Calibrated finish, color-only, 8 | .006456 | .007428 |
| Same color filter with signed detail, 8 | .006418 | .007365 |
| Calibrated finish, guided, 64 | .005564 | .006543 |
| Cycles adaptive cap 8 | .005298 | .005851 |

Calibration explains most of the gain. The signed term adds a small improvement against the matched color-only control. Probe labels in the record are largeguide, largeengrave, largeplate, largepair, largefine and quick. All comparisons use seed 37 with different sampling implementations. These are development frames.

## Delivery measurements

Apple M3 Pro, Blender 4.5.18, persistent Cycles Metal, AgX Medium High Contrast, box filter. 1920 × 1080, 96 frames at 24 fps, one batch per row. Cycles uses adaptive cap 8, threshold .05, OIDN and three maximum bounces. Movie and Sprint use signed detail with two and one secondary surfaces respectively. The comparison changes sampling, transport and filters. No fastest successful conventional workflow has been established.

| Layout and method | Render wall s | Component sum s | Raw ratios render / sum | Mean frame SSIM vs Cycles 8 | Worst block |
|---|---:|---:|---:|---:|---:|
| Original Cycles 8 | 108.73 | 117.09 | 1 / 1 | — | — |
| Original Movie 8 | 37.37 | 47.69 | 2.91 / 2.45 | .9798 | −.662 |
| Original Sprint 4 | 24.81 | 35.15 | 4.38 / 3.33 | .9761 | −.647 |
| Edit Cycles 8 | 109.11 | 116.97 | 1 / 1 | — | — |
| Edit Movie 8 | 38.03 | 48.10 | 2.87 / 2.43 | .9758 | −.786 |
| Edit Sprint 4 | 25.17 | 35.50 | 4.34 / 3.29 | .9713 | −.782 |

**Zero qualified deliveries.** All 384 alternative frames miss the minimum .92 local SSIM criterion. All four takes also exceed the .15 worst-tile limit. Worst temporal error is approximately .0134 against a .020 limit. Even Cycles 8 vs 64 misses the local floor on the probes. Keep both the fidelity and preference results.

The render timer covers the driver, worker, filtering, PNGs and hashes inside each run. Filtering can overlap tracing. GPU time alone omits pose updates and other work. Both sums add per-layout planning, build, reopen, inspection, separation, lossless encoding, decoding and verification. Charge Alloy the repeated byte-checked export, calibration and both shader generation times on each layout. The material table is learned once on the original. These are component sums from separate invocations, excluding compilation, common display preparation, research probes, comparison scoring, viewing copies and review. They are not continuous prompt-to-delivery measurements. No manual mesh or frame adjustments during replay. The design, experiments and evaluation were directed by agents.

Both Alloy layouts use nominal roughness from .19 to .42. Do not use this kernel on zero or near-zero roughness, which can create a singular GGX denominator. Extraction checks mesh identity at endpoints and at intervening frames on modified animated objects. It assumes remaining geometry is rigid throughout the shot.

## Blind observations

Two fresh AI reviewers each saw only four side-by-side panels with half-size views and native center crops. Both independently chose R, L, L, R. Decoding after the selections gives **8 of 8 choices for Alloy** over Cycles adaptive cap 64 on the two layouts at frames 1 and 48. They preferred the smoother highlights, more continuous machining and less sparkle. Both flagged overly regular grooves and overly bright brass. The same four panels and potentially correlated judges give very limited evidence. Smoothing may hide detail. No human or blind motion assessment, no claim of equivalence.

## Replay and rollback

From the repository root on an Apple Silicon Mac with hardware ray tracing, Xcode tools, FFmpeg, Blender 4.5 and a native Python 3.11 with Pillow and NumPy, point BLENDER, PYTHON and OIDN at the executables and Blender's libOpenImageDenoise.dylib. Use a new destination.

```sh
export PYTHONPATH="$PWD/src"
bash experiments/alloy_replay.sh output/alloy-replay
"$PYTHON" -m pytest -q tests/test_alloy*.py
```

The scripts produce editable .blend files, calibrated shaders, all probes, six verified lossless movies, viewing copies, hashes, timings and blind panels. Replays should validate their own receipts. Blender saves, timings, GPU outputs and encodes can vary. To reverse, revert this experimental PR or use the parent checkout. The baseline, sealed cases and original projects remain untouched.
