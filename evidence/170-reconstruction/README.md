# How much can reconstruction save on this shot?

[Task #170](https://github.com/AviralGupta2211/Leonardo/issues/170) · [Native build](build.json) · [Raw checks](controlled.json) · [Paired screen](screen.json)

**Keep full-resolution default reconstruction.** Fast OIDN saved 40.3 ms in the warm
reconstruction interval, but introduced 791 recurrent failures while clearing only 368.
The best reduced-resolution method by recurrence removed another 23.6 ms and more than
doubled the default failure count. The detail-restoring variant improved the mean squared
error over guide weighting alone while damaging thousands of additional local blocks. This
disagreement changes the engineering decision. None earns speed or delivery credit.

## Measured cost and still quality

| Method | OIDN input | Trace ms | Reconstruct ms | Batch ms/frame | Recurrent | Both seeds | Worst block | Worst tile |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 1920 × 1080 | 162.0 | 88.5 | 292.9 | 5,681 | 2,221 | .272 | .102 |
| High | 1920 × 1080 | 162.2 | 88.3 | 293.1 | 5,681 | 2,221 | .272 | .102 |
| Balanced | 1920 × 1080 | 162.2 | 88.3 | 294.4 | 5,681 | 2,221 | .272 | .102 |
| Fast | 1920 × 1080 | 162.4 | 48.2 | 254.2 | 6,104 | 2,391 | .102 | .102 |
| Bilinear | 960 × 540 | 162.0 | 24.5 | 227.8 | 19,240 | 8,668 | .028 | .180 |
| Guided | 960 × 540 | 162.3 | 24.6 | 228.8 | 12,095 | 5,099 | .053 | .149 |
| Detail | 960 × 540 | 162.2 | 24.7 | 229.6 | 17,485 | 7,433 | .109 | .129 |

Apple M3 Pro, 18 GB unified memory. Each row comprises six nine-frame jobs with rigid
motion, moving camera and evolving lighting. Seed 37 runs forward and seed 271 in reverse
job order. Trace and reconstruction means omit the first frame of each job. Reconstruction
spans from the end of tracing to the start of display, including GPU reduction, OIDN,
synchronization, resolve and idle time. The two extra kernels take about 1.0 and 0.9–1.1 ms
within this span. Batch times include all 54 frames, startup, PNG writing and hashing.
The highest recorded worker RSS is 135,708,672 bytes. RSS excludes parts of the device and
driver working set. Each condition ran once per seed and layout. No thermal or repeatability
bound is established.

All images retain full 1920 × 1080 tracing and output. The Hero original and edit have
[the same six paired development controls as #160](../160-transport/README.md). A
recurrent block falls below 0.92 luma SSIM against both controls while those controls agree
locally. Both seeds counts the intersection across candidate seeds. The worst block and
worst RGB tile include disputed locations. All seven methods fail local structure. Bilinear
also exceeds the tile ceiling of 0.15. [Reference uncertainty](https://github.com/AviralGupta2211/Leonardo/issues/169)
limits interpretation of these absolute comparisons.

The default, explicit high and balanced settings produced identical PNG hashes across all
54 frames per setting on this build. The 36 common Hero default outputs match #160.
Reading back a [requested OIDN quality](https://github.com/RenderKit/oidn/blob/v2.3.3/include/OpenImageDenoise/oidn.h#L341-L344)
does not establish which internal kernels executed. The measured behavior concerns this
device and these library hashes. No preference for balanced follows from a rounding-sized
time difference.

## Motion and lighting

Frames 1, 47, 48, 49, 58, 59, 68, 69 and 96 cover the Hero pair and relit Fill edit.
Compute a temporal residual only on 47→48, 48→49, 58→59 and 68→69. This yields 24
transitions per method. Compare with the same noisy default rendering on the same seed.
The statistic is the mean absolute change in the signed luma difference, divided by 255.

| Method | Largest temporal residual | Frames failing the local floor against default |
|---|---:|---:|
| High or balanced | .00000 | 0 / 54 each |
| Fast | .00462 | 54 / 54 |
| Bilinear | .01535 | 54 / 54 |
| Guided | .01099 | 54 / 54 |
| Detail | .01167 | 54 / 54 |

All averages stayed below .02 even when spatial detail failed on every frame. This only
measures change relative to another low-sample method. There are no independent adjacent
reference pairs here. Full temporal quality, film editing, encoding and the 10× target
remain open.

## Buffers and reconstruction

The [instrumented worker](../../experiments/recon_iv_native.py) derives a separate native
build from the pinned #160 worker. It uses the shared Metal queue, three shading surfaces,
four camera samples, profile 2 normal and albedo guides, linear HDR and the original AgX LUT.
The high, balanced and fast settings use quality values 6, 5 and 4. Default leaves the
property untouched. All reduced methods use high. The [kernels](../../experiments/recon_iv_filter.metal)
average each 2 × 2 cell of smooth radiance and guides. They never downsample the signed
detail used by display. Guided resolve downweights incompatible normals and materials.
Detail recovery estimates a color from same-surface neighbors, limits isolated highlights
and blends local contrast back when the coarse raw and denoised estimates both disagree
with the local signal.

Twenty-eight separate diagnostic captures cover Hero original at 640 × 360 frames 1 and 48
and Fill edit at 1920 × 1080 frames 58 and 69. All four full input planes agree bitwise
across methods per pose. All three half-resolution inputs and OIDN outputs match each
other. The checker scanned 535,680,000 finite scalar values. An independent scalar oracle
compared 26,928 channels at each of reduction and resolve on a sparse grid including edges.
The maximum absolute errors were 4.17 × 10⁻⁷ and 1.10 × 10⁻⁶. Maximum errors divided by
(1 + absolute oracle value) were 8.21 × 10⁻⁸ and 1.95 × 10⁻⁷. These are below four and 64
float32 epsilons respectively. The oracle uses the measured low-resolution OIDN output
and makes no prediction about OIDN itself.

## Reproduce

From a Python 3.11 checkout, use the project test dependencies and NumPy. The offline tests
rebuild timing summaries and compare published hashes and scores. For native replay use
the same [private Forge assets, OIDN library and display table](../160-transport/README.md#reproduce)
on Apple silicon. Set `OIDN` to the matching library path. Capture requires a new folder.
Keep raw arrays private.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_recon_iv_*.py
OUT="$PWD/output"
D="$OUT/reconstruction-replay"
mkdir "$D"
python -m experiments.recon_iv_native "$OUT" "$D/build" --oidn "$OIDN"
python -m experiments.recon_iv_plan "$D" "$OUT/finish"
python -m experiments.recon_iv_control "$D" "$OUT/finish" "$D/controlled.json"
python -m experiments.recon_iv_screen "$D" "$OUT" "$D/screen.json"
```

Replay the last two commands with fresh report names to rescore the retained assets.
Both reports reproduced byte for byte locally. Rerendering changes timings. Revert this
isolated study to remove the experiment. The baseline worker and production scene are intact.
