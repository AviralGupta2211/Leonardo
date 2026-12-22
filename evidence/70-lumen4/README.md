# Lumen4 · Selective direct lighting on glossy surfaces

**The eight-sample lattice treatment used 51.1% fewer shadow queries and 10.1% less measured GPU time than guided Fusion across six probes.** Recurrent local failures dropped from 1,557 to 1,378. Every frame still failed the local quality floor. Keep uniform Fusion as the experimental fallback and leave conventional Cycles in charge of delivery.

[Full measurements and image identities](study.json) · [Prior shadow policies](../57-kernel/README.md) · [Uniform reconstruction](../54-fusion/README.md)

| Samples | Arm | Shadow calls | All ray calls | GPU s | Wall s | Recurrent failures | Lowest block SSIM |
|---|---|---:|---:|---:|---:|---:|---:|
| 2 | Identity | 104,091,893 | 160,430,291 | 1.039 | 1.466 | 7,080 | −.28017 |
| 2 | Net | 55,110,960 | 111,449,358 | .923 | 1.750 | 6,849 | −.27786 |
| 2 | Focus | 59,203,903 | 115,542,301 | .952 | 1.527 | 6,412 | −.27811 |
| 8 | Identity | 460,949,387 | 703,184,607 | 2.384 | 2.735 | 1,557 | .41662 |
| 8 | Net | 225,499,077 | 467,734,297 | 2.144 | 2.521 | 1,378 | .40855 |
| 8 | Focus | 241,873,944 | 484,109,164 | 2.445 | 2.771 | 1,318 | .40817 |

Totals cover both layouts and three poses each on Apple M3 Pro. The eight-sample Net wall reduction was 7.8%. Both new two-sample strategies took longer on the wall clock. Extra glossy refinement at eight samples gave the fewest recurrent failures and cost 2.5% more GPU time. The worst eight-sample block deteriorated on both new routes. Neither meets the 0.92 floor. Counts measure actual intersector calls on separate replays. Timing has one observation per layout and setting, with uncontrolled background activity, shader caching and power on battery. No full movie, creative approval or end-to-end speed claim.

## What changes

The [Metal loop](../../experiments/lumen4_light.metal) runs after the actual surface intersection, material evaluation and pose transform. The worker keeps the original camera samples, BSDF paths, light-hit weights, guide planes, signed detail and display. The experiment uses both Forge layouts at frames 1, 48 and 96 with seed 37, 1920 × 1080, guided OIDN profile 2 and the same two path budgets as [Kernel3](../57-kernel/README.md).

| Arm | Primary lamp proposals | Shadow queries |
|---|---|---|
| identity | Original Fusion, checked byte for byte | Every eligible point |
| net | Randomly shifted rank-one lattice per pixel and lamp | Energy-weighted visibility correction |
| focus | Same lattice plus an interleaved point for selected glossy reflections | Same correction for each point |

At N = 2 or 8 samples, the lattice step is (1, 3)/2 or (1, 5)/8. The second point uses half a step. For consistent selection across the pixel, each coordinate visits every one of 2N equal strata. Selection uses the current primary hit and lamp geometry before inspecting either point. A lamp qualifies when roughness is below .36, its center projects forward on the mirror ray, and its squared half-diagonal exceeds the estimated squared lobe radius 4 × roughness⁴ × distance². The squared transverse distance must also be below the sum of these two squared radii. This heuristic can miss grazing highlights or oversample long thin emitters.

Each refined point has half weight, including when its partner falls below the surface. Each estimates the original area-sampling term with its original MIS weight. A rotating 16-bit phase samples visibility for both HDR planes together. The bound covers the raw contribution, smooth component and four times the unfiltered signed detail. Query probability is the bound times 64 on primary hits or 32 on later hits, clamped to [1/16, 1] and rounded up to a whole ticket. The gain is ½ + I × (V − ½)/p for query bit I and visibility V. Expectation requires a uniform phase conditional on the proposals. Fixed hashes, negative residuals and nonlinear reconstruction can affect real images.

## Replay

Set ROOT to the original output archive and Y to Python 3.11 with Pillow. The inputs are forge/hero, alloy, finish and delivery/fusion1/build. Use a fresh run directory and a new report file. The library must match the frozen build. Supply `--oidn` if its location differs from the default. Add `--budget fine` or `--budget rapid` to every command for a single budget.

```sh
set -e
export PYTHONPATH=src
"$Y" -m experiments.lumen4_record "$ROOT" output/lumen4 --check
"$Y" -m experiments.lumen4_record "$ROOT" output/lumen4 --capture
"$Y" -m experiments.lumen4_record "$ROOT" output/lumen4 --score output/lumen4.json
```

Only capture invokes Metal. The default schedule alternates treatment order between layouts and budgets, first for 12 beauty runs and then 12 counter runs. Each run has three poses. Keep failed runs for inspection. Repeat scoring offline with a new JSON path. The scorer verifies the build, programs, receipts, pose inputs and PNG hashes.

## Reading the report

* Timings cover uninstrumented beauty only. GPU seconds span trace through display, including denoising and queue gaps. Worker and wall seconds also reflect startup and output costs. Single timings are noisy.
* A separate profile-zero replay counts logical intersector calls, including misses and blocked rays. Total equals closest plus shadow. Primary is included in closest. Refinement shadow counts only issued second-point queries and is included in shadow. Primary hits count occupied camera samples. Closest and primary hit counts must match identity per frame.
* The two independent 64-sample Cycles controls use seeds 101 and 211. Recurrent counts cover 16 × 16 blocks rejected by both controls where they agree at the .92 SSIM floor. The report also keeps unmasked spatial failures against each control, signed MSE, worst blocks and the paired sensitivity interval. Increases are recorded relative to identity even when another metric improves. No temporal check is possible on these sparse probes.
