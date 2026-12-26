# Which reflected paths are worth tracing?

[Issue #160](https://github.com/AviralGupta2211/Leonardo/issues/160) · [Raw check](raw.json) · [Timings](timing.json) · [Spatial scores](quality.json) · [Depth and sample counts](ladder.json) · [Build](build.json)

**Keep the three-surface control for the next experiment.** At four camera samples per pixel,
a third shading event reduced recurrent block failures by 40.7% relative to two. Six samples
with only two shading events ran more slowly and left 49.2% more failures than three events at
four samples. None of the selective policies improved both timing and quality.
No film, temporal, end-to-end or 10× credit is awarded.

## Inspect the pixels

Edited transmission, frame 1 of 96, path seed 271. These are unmodified native 1920 × 1080
PNG files. Look at reflected highlights around the hub, small gaps in the wheel and the
dark strip below each rim. Open at original resolution for local detail.

| [4 samples](full4.png) | [16 samples](full16.png) |
|---|---|
| ![Three shading events with four camera samples](full4.png) | ![Same shot with sixteen camera samples](full16.png) |

On this frame the four-sample rendering's weakest recurrent block starts at x=480, y=256.
Across the six poses the weakest recurrent block for sixteen samples moved to x=1584, y=800
in the same edit at seed 37. Both have visible residual error. Separate full-frame averages
from the weakest local result.

## Development screen

Apple M3 Pro, 18 GB, arm64 Objective-C++ worker, shared Metal queue, guided Open Image
Denoise (OIDN) profile 2, AgX. Each of the six methods got 36 frames, across original and
edited [Forge](../44-forge/README.md) scenes and path seeds 37 and 271. Frames 1, 47, 48,
49, 58, 59, 68, 69 and 96 include moving parts, camera and lighting. Each nine-frame job
starts a worker. The second seed reverses the full run order. Coin seeds 3719924109 and
1520873211 are distinct from the path seeds. This is a fixed diagnostic sample.

| Method | Camera samples | Trace ms¹ | Reconstruction ms¹ | Batch ms/frame² | Recurrent³ | Both seeds⁴ | Wins / losses⁵ |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2 surfaces | 4 | 123.0 | 88.1 | 264.7 | 9,573 | 4,127 | 333 / 4,225 |
| 3 surfaces, full | 4 | 160.8 | 88.1 | 290.6 | 5,681 | 2,221 | — |
| Uniform ½ | 4 | 161.9 | 88.1 | 307.0 | 5,891 | 2,276 | 222 / 432 |
| Adaptive | 4 | 157.7 | 88.1 | 305.7 | 5,895 | 2,287 | 177 / 391 |
| Adaptive quarters | 4 | 163.0 | 88.0 | 298.7 | 5,786 | 2,239 | 181 / 286 |
| 2 surfaces | 6 | 183.2 | 88.0 | 313.7 | 8,475 | 3,657 | 1,283 / 4,077 |

1. Mean per frame after dropping the first frame of every job. The reconstruction interval
   includes synchronization, queue gaps and OIDN. Display cost about 1.0 ms more. The
   [timing file](timing.json) also retains first frames, pose preparation and all worker rows.
2. Total elapsed inside each run divided by all nine frames. Includes input checks, packing,
   worker setup, shader handling, tracing, reconstruction, display, readback, overlapped
   PNG creation and hashing. Excludes the compiler build, prior Blender design/export, final
   receipt validation, scoring, movie encoding, delivery and human inspection. PNG worker
   durations overlap. Summing them into the batch clock would double count time. Machine load
   and caches can vary. There is only one batch per condition, shot and seed.
3. [Witness](../46-witness/README.md) has independently seeded Cycles cap-64 controls at
   frames 1, 48 and 96 for both takes. Count a 16 × 16 block (16 × 8 at the bottom) when the
   candidate falls below 0.92 SSIM against both references and they meet the floor against
   each other. Sum over 97,920 candidate block observations, across 12 images. Exclude the
   921 disputed control blocks at six poses from this diagnostic on each seed. They remain
   in the actual quality gates. Repeated positions and adjacent pixels are correlated.
4. Intersection over the two candidate seeds, per shot and frame. There are 48,960 distinct
   pose-block positions. This highlights reproducible errors, including any systematic
   disagreement with the reference pipeline.
5. For the same pose and seed, count recurrent blocks repaired or newly introduced relative
   to the three-surface control. This measure never cancels gains against new failures.

The local threshold still fails everywhere at the method level. Both two-surface controls
also fail maximum tile error. Every method meets the spatial mean luma, RGB and global SSIM
gates over these probes. Both reference seeds also disagree on local detail. Temporal error
is unknown, even though the GPU rendered several adjacent frames. The limit remains 0.02.
The other limits are 0.025 luma MAE, 0.035 RGB MAE, 0.15 maximum tile MAE and 0.92 minimum
global and local SSIM. No gate was relaxed or dropped from the report.

## Estimator and direct check

The [shader](../../experiments/continuation_shader.py) starts from the calibrated Fusion
program and changes only the decision to shade a third hit. Let B include all earlier
radiance plus the accepted emitter terms on arrival. Escapes already returned the sky.
Let S denote the remaining contribution, including the next lamp and sky terms. Keep all
light and BSDF sample dimensions, visibility and multiple importance weights. At a third
surface return B on rejection, or B + S/p on acceptance. Only future throughput receives
the inverse probability. The signed primary detail layer and primary guides are untouched.

A uniform policy uses p=½. Adaptive sampling finishes the first camera path unconditionally
and measures its absolute suffix per channel, or zero if there is no third hit. For the
remaining paths use a floor of ¼. Add a fraction of the remaining probability equal to the
largest channel of the pilot magnitude plus the current absolute throughput, clipped to
[0,1]. Round the floor and increase upward in 1/65,536 units. The quarter version rounds
up again to a multiple of ¼. Nonfinite risk requests all tickets.

For fixed path draws and a separately uniform 32-bit coin seed, the event-key XOR and
integer permutation make the high 16 bits uniform. An event with K tickets then has
p=K/65,536. Conditioning on the complete trajectory and pilot, E[B + I S/p] = B + S.
This reasoning concerns raw linear radiance. It makes no claim of independent pixels, an
unbiased denoised image or equivalence to Cycles.

For the quarter policy, XOR the coin's top two bits with each of 0, 1, 2 and 3 in four
separate passes over identical paths. Each event then receives exactly 4p acceptances.
Its mean must recover the full estimator in exact arithmetic. The audit bypasses OIDN for
measurement by reading the pre-filter film buffer separately. These 48 diagnostic frames
receive no timing credit. Tolerance is 16 float32 epsilons on |error|/(1+|control|).

| Capture | Poses | Maximum absolute error | Maximum scaled error | Signed detail |
|---|---:|---:|---:|---|
| Hero original 640 × 360 | 1, 48, 96 | 9.24 × 10⁻⁷ | 1.94 × 10⁻⁷ | exact |
| Fill edit 1920 × 1080 | 1, 48, 58, 69, 96 | 9.54 × 10⁻⁷ | 1.60 × 10⁻⁷ | exact |

The probability-one branch uses the same shader bytes as the full control. Its raw and PNG
digests matched on all eight poses. Each stratum actually changed some color channels. The
quartet checks the weights and conditioning. A single noisy pass still has to earn its place.

## More samples or more shading events?

After the first screen, 60 additional frames tested five conditions, both seeds and all six
reference poses. Compare just those poses to the 12 matching three-surface control frames
from the first screen. These are exploratory follow-ups. They reuse the same development
poses and are unsuitable as independent confirmation. GPU times include the first pose.
The new three-frame jobs and old nine-frame jobs have different startup costs.

| Surfaces | Samples | Trace ms | Recurrent | Both seeds | Worst local SSIM | Worst tile MAE |
|---|---:|---:|---:|---:|---:|---:|
| 3 | 4 | 155.5 | 5,681 | 2,221 | .272 | .102 |
| 4 | 4 | 185.0 | 6,339 | 2,489 | .256 | .122 |
| 3 | 8 | 307.9 | 3,160 | 1,175 | .403 | .102 |
| 4 | 8 | 365.0 | 3,840 | 1,452 | .411 | .118 |
| 3 | 16 | 612.7 | 2,003 | 742 | .523 | .086 |
| 4 | 16 | 724.0 | 2,628 | 1,015 | .395 | .106 |

Sixteen samples at three surfaces repair 3,794 recurrent cases while introducing 116.
Fewer failures on all twelve images still leave 742 locations that fail on both seeds.
The fourth unrestricted shading event increases recurrence at every primary budget, although
at eight samples it slightly improves the worst local SSIM. The original Cycles setup limits
[diffuse and glossy paths separately](../../experiments/forge_stage.py). [Issue #167](https://github.com/AviralGupta2211/Leonardo/issues/167)
tests that distinction. These measurements do not establish the cause.

## Reproduce

Use a separate trusted checkout on Apple silicon with Xcode command-line tools, Python 3.11
with the project's dev and film dependencies, and a Metal-capable Blender 4.5 installation
including the shared-buffer OIDN API. Use a new study path. Native capture needs the original
[Forge inputs](../44-forge/README.md), [Alloy calibration](../43-alloy/README.md),
[AgX LUT](../40-finish/README.md) and [two Witness controls](../46-witness/README.md).
Large Blender and probe files are kept outside Git. Regenerated exports can have different
hashes and require a separately versioned study. The validator checks the retained archive.
Tests using synthetic fixtures run without those large files. The two PNGs in this folder
and JSON reports support inspection directly from a clone.

```sh
export PYTHONPATH=src
export LEONARDO_RETAINED_OUTPUT="$PWD/output"
OUT="$LEONARDO_RETAINED_OUTPUT"
D="$OUT/continuation-replay"
mkdir "$D"
python -m pytest -q tests/test_continuation_*.py
python -m experiments.continuation_native "$OUT" "$D/build" --oidn "$OIDN"
python -m experiments.continuation_verify "$D" "$OUT/finish" "$D/verified.json" --capture
python -m experiments.continuation_bench "$D" "$OUT/finish" "$D/timing.json"
python -m experiments.continuation_score "$D" "$OUT" "$D/quality.json"
python -m experiments.continuation_ladder "$D" "$OUT" "$D/ladder.json" --capture
python -m experiments.continuation_view "$D" "$OUT"
```

Set `OIDN` to the absolute path to `libOpenImageDenoise.dylib`, or omit the final option
and its argument if Blender is under `~/Applications`. Allow several GB for images and raw
buffers. To replay the validators on retained outputs, omit `--capture`, add `--verify-only`
to the bench and use fresh output filenames. The viewer reads the standard names. Replaying
raw, timing and both quality reports from the retained inputs produced byte-identical
reports using the final schemas. Fresh GPU times, binary hashes and receipts may differ.

All changes are isolated experiments. Revert the integration commit to withdraw them.
The baseline worker, editable Blender files, acceptance protocol and lighting remain unchanged.
