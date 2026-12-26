# Four samples per pixel with shared tile coverage

**Keep the original sampler.** Joint camera and path stratification reduced recurrent
failures on all six development views with high-quality reconstruction, from 5,681 to
5,294 in total. It also slowed the nine-frame batches by 5.3% and made the weakest
recurrent block worse. Changing just the denoiser to FAST produced 9,344 failures.

[Device probe](device.json) · [All 432 frame records and scores](screen.json) ·
[Reconstruction control](../170-reconstruction/README.md)

## The experiment

Trace four paths per pixel. In each dimension give one pixel one point in each quadrant,
one in each x quarter and one in each y quarter. Across a complete 2 × 2 pixel tile, each
of the 16 joint quarter cells gets one point. The projections also cover each of the 16
equal intervals on both axes. This constrains a *proposed* draw. Paths can terminate before
using a particular dimension. The construction is a research candidate and has no priority
or statistical independence claim.

The [Metal implementation](../../experiments/strata_sampler.metal) permutes the four sample
indices within a pixel by an invertible two-bit affine map. Call the resulting bits a and b.
For pixel parity (i,j), the quarter coordinates are

```text
rx = 2a + (b XOR i XOR sx)
ry = 2b + (a XOR j XOR sy)
```

The high bits recover (a,b). Given the tile shifts (sx,sy), the low bits recover (i,j).
Within a pixel, each axis contains both bits of the permuted index, in opposite order.
The next two interval bits encode the lane with an additional tile shift. Transposing
lane bits on y also covers the 8 × 2 and 2 × 8 partitions. Twenty low jitter bits complete
a 24-bit integer numerator, divided by 2²⁴. A binary32 coordinate cannot round to 1 here.

The diagnostic checked 273,920 pairs per policy over four grid shapes, four seeds and 32
dimensions on Apple M3 Pro. It exercised 16,256 complete tiles and 1,792 clipped tiles per
policy. All joint coordinates matched the independent CPU reference exactly. The changes
are confined to the selected dimensions. These are sampler coordinates. Adding the pixel origin in float32 can
round a coordinate to its neighbor's boundary. The partition check ends before that addition.
Camera means dimension zero. The code label
`light` means all later dimensions, including continuation and lobe choice.

## Spatial and timing evidence

Full 1920 × 1080. All arms use the same three-surface depth, shared Metal worker,
full-resolution guides, signed detail and AgX pipeline. All 108 control PNGs match #170
byte for byte. Each arm has 54 frames over Hero original, Hero edit and Fill edit, seeds
37 and 271. The second seed reverses the batch order. Modes HIGH and FAST refer to OIDN.

| Sampling | OIDN | Recurrent | Both seeds | Repaired / new | Weakest recurrent SSIM | Trace ms | Reconstruction ms | Batch ms/frame |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | HIGH | 5,681 | 2,221 | 0 / 0 | .3932 | 161.5 | 88.2 | 295.0 |
| Original | FAST | 6,104 | 2,391 | 368 / 791 | .2701 | 161.6 | 48.2 | 251.7 |
| Camera | HIGH | 5,585 | 2,160 | 909 / 813 | .3688 | 165.5 | 88.2 | 299.7 |
| Camera | FAST | 6,060 | 2,363 | 864 / 1,243 | .2633 | 165.5 | 48.0 | 255.6 |
| Later draws | HIGH | 5,396 | 2,118 | 1,306 / 1,021 | .2807 | 173.7 | 88.1 | 307.8 |
| Later draws | FAST | 9,465 | 3,950 | 1,188 / 4,972 | .1162 | 173.4 | 48.2 | 263.5 |
| Joint | HIGH | 5,294 | 2,064 | 1,450 / 1,063 | .2983 | 176.3 | 88.1 | 310.8 |
| Joint | FAST | 9,344 | 3,919 | 1,309 / 4,972 | .1177 | 176.4 | 48.0 | 267.5 |

Recurrent means failing the 0.92 luma SSIM floor against **both** independent cap-64
Cycles references where those controls agree. Each method has 97,920 observations over
six Hero stills and two path seeds before excluding 921 disputed locations per seed.
A location can be counted on both path seeds. Repaired and new compare each seed with
original HIGH. The worst recurrent block for joint HIGH is at (368,336) in Hero edit
frame 1, seed 271. The absolute minimum, including disputed blocks, is .2713.

| Hero view | Original HIGH | Joint HIGH | Joint FAST |
| --- | ---: | ---: | ---: |
| Original 1 | 756 | 710 | 1,480 |
| Original 48 | 900 | 843 | 1,253 |
| Original 96 | 943 | 865 | 1,389 |
| Edit 1 | 898 | 864 | 1,871 |
| Edit 48 | 1,034 | 931 | 1,896 |
| Edit 96 | 1,150 | 1,081 | 1,455 |

All six views share assets and procedures. This does not establish generalization. The
location counts and the weakest patch disagree about the benefit. FAST is particularly
sensitive to changes in the later draws. These data alone cannot explain why.

Trace and reconstruction exclude the first frame of each nine-frame batch. Batch wall
time includes those first frames, input checks, packing, worker setup, runtime Metal compilation, pipeline creation and PNG output.
It excludes the separate executable build, earlier scene construction and export, replay, scoring, movie
delivery and the device probe. Only one timed batch per condition and seed. The adjacent
comparisons use (47,48), (48,49), (58,59) and (68,69) against the noisy original HIGH
result. Temporal mean error passed on those 24 transitions per arm. Every alternative
failed local similarity on all 54 frames against that proxy. No reference motion test,
delivery pass or speed credit.

## Reproduce

Use Python 3.11 and the [native build and original inputs](../170-reconstruction/README.md#reproduce)
on the matching Mac. Keep the build available. The parent contains a link to the build and
its own four shader files. Probe and capture destinations must be new. The screen checks
the original PNGs exactly, so a different build or device can require a new control study.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_strata*.py tests/test_recon_iv*.py
OUT="$PWD/output"
BUILD="$OUT/reconstruction-replay/build"
python -m experiments.strata_probe "$BUILD/fusion.metal" "$OUT/strata-probe"
python -m experiments.strata_run "$BUILD" "$OUT/finish" "$OUT/strata"
python -m experiments.strata_screen "$OUT/strata" "$OUT" "$OUT/strata/screen.json"
python -m experiments.strata_screen "$OUT/strata" "$OUT" "$OUT/strata/replay.json"
cmp "$OUT/strata/screen.json" "$OUT/strata/replay.json"
```

The local replay was byte-identical. Rerendering changes clocks. CPU-only tests check
the construction, receipt validation, public evidence and control identities. Raw scene
inputs stay local. Revert this study to remove the optional sampler and its worker hook.
The default rendering path and Blender files are unchanged.
