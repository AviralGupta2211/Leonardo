# Why did grouped sampling hurt FAST?

[Question and controls](https://github.com/AviralGupta2211/Leonardo/issues/184) ·
[Metal draws](device.json) · [Measurements](screen.json)

The large FAST penalty moves with the fine arrangement of samples. Keeping every
quarter assignment of the grouped sampler while replacing its low bits reduced
recurring failures from 9,344 to 5,773. All six views improved. The worst
recurring block was still 0.1602 against a floor of 0.92. Keep the original HIGH
control. These images provide no evidence about proprietary filter internals.

## What changed

Four samples per pixel. Fixed original Fusion trace, material, lighting, three
shaded surfaces, guide construction, native OIDN HIGH or FAST and 1080p output.
Both camera and subsequent two-dimensional draws use the selected policy.

- **Original** uses the unchanged shader.
- **Joint** assigns four adjacent pixels a shared set of sixteen stratified draws
  as in [the previous study](../177-strata/README.md).
- **Separated** moves the four lanes two pixels apart inside a 4 × 4 footprint.
  Grouping remains exact in the new arrangement.
- **Pixel** makes the group identifier unique per pixel, with a hashed lane.
- **Quarter** retains Joint's lane and quarter assignments. It replaces the
  two fine lane bits and 20 jitter bits by 22 jitter bits per coordinate.

The [probe](../../experiments/phase_probe.py) verified 273,920 pairs per policy
against pinned CPU streams, including odd extents, across two four-policy batches.
All 16,256 complete adjacent Joint groups cover the 4 × 4 lattice and each marginal
sixteenth. Quarter keeps the 4 × 4 coverage but zero of these groups cover both
marginals at sixteenth resolution. All 15,360 complete Separated groups cover the
same five partitions as Joint at stride two. This concerns proposed draws before
path termination. It does not demonstrate statistical independence.

## Paired study

Each row covers two seeds, three scene variants and nine frames per seed and variant.
The six Hero views at frames 1, 48 and 96 have two cap-64 references. They contribute
12 seed-view comparisons. A recurring block fails against both controls where those
controls agree locally. Both counts locations recurring at both path seeds. Min is the
worst recurring block. Counts need the companion minimum and disputed-block report.

| Sampling | Filter | Recurring | Both | Min | Trace ms | Reconstruction ms | Batch ms/frame |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | HIGH | 5,681 | 2,221 | .3932 | 161.5 | 88.2 | 297.5 |
| Original | FAST | 6,104 | 2,391 | .2701 | 161.6 | 48.0 | 250.9 |
| Joint | HIGH | 5,294 | 2,064 | .2983 | 176.4 | 88.1 | 307.6 |
| Joint | FAST | 9,344 | 3,919 | .1177 | 176.3 | 48.1 | 265.8 |
| Separated | HIGH | 5,415 | 2,087 | .2727 | 174.1 | 88.2 | 308.6 |
| Separated | FAST | 5,875 | 2,280 | .2271 | 174.1 | 48.1 | 263.8 |
| Pixel | HIGH | 5,542 | 2,148 | .2792 | 172.9 | 88.3 | 309.0 |
| Pixel | FAST | 5,905 | 2,295 | .3227 | 172.9 | 48.0 | 262.1 |
| Quarter | HIGH | 5,340 | 2,052 | .2355 | 171.5 | 88.1 | 306.4 |
| Quarter | FAST | 5,773 | 2,215 | .1602 | 171.5 | 48.0 | 260.8 |

| View | Original FAST | Joint FAST | Separated FAST | Pixel FAST | Quarter FAST |
|---|---:|---:|---:|---:|---:|
| Original 1 | 789 | 1,480 | 791 | 777 | 755 |
| Original 48 | 978 | 1,253 | 931 | 958 | 937 |
| Original 96 | 1,030 | 1,389 | 986 | 987 | 992 |
| Edit 1 | 949 | 1,871 | 923 | 916 | 895 |
| Edit 48 | 1,088 | 1,896 | 1,029 | 1,049 | 1,019 |
| Edit 96 | 1,270 | 1,455 | 1,215 | 1,218 | 1,175 |

The FAST minus HIGH gap was 4,050 for Joint, 423 for Original, 460 for Separated,
363 for Pixel and 433 for Quarter. The latter three variants change some realized
draws too. These data cannot uniquely distinguish correlation, spectrum, local
noise amplitude or filter response. Quarter FAST is worse at its weakest patch than
Original FAST, while Pixel FAST improves that minimum and has a higher total count
than Quarter FAST. Even the fewest violations are far above zero.

### Timing and limits

Trace and reconstruction average frames 2–9 per batch. Batch wall includes all nine,
setup, checking inputs, packing, runtime Metal compilation, pipeline creation and PNG
writing. The separate executable build, raw scene creation and export, device probe,
analysis and movie delivery are excluded. The second seed reverses batch order. One
batch per condition, source and seed, on a shared M3 Pro. CPU work overlapped some
jobs. No isolated wall-time advantage or confidence interval is established.

Four controls matched all 216 earlier PNGs. All 540 images have comparisons against
Original HIGH of the same seed, including Fill with altered lighting. The transition
probes at 47–48, 48–49, 58–59 and 68–69 had no mean temporal failures. All nine
alternatives failed minimum local similarity on all 54 stills against that noisy
proxy. This is a diagnostic. It grants no temporal qualification, delivery or speed credit.

## Reproduction

For the offline checks use Python 3.11 and the test dependencies. For capture use
[the retained matching build and inputs](../170-reconstruction/README.md#reproduce)
and new destination folders. Cross-device or version changes can require new controls.
The matcher checks device, program and condition against the archived settings.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_phase_*.py tests/test_strata*.py tests/test_recon_iv*.py
OUT="$PWD/output"
BUILD="$OUT/reconstruction-replay/build"
python -m experiments.phase_probe "$BUILD/fusion.metal" "$OUT/phase-probe"
python -m experiments.phase_sampler_run "$BUILD" "$OUT/finish" "$OUT/phase"
python -m experiments.phase_sampler_report "$OUT/phase" "$OUT" "$OUT/phase/screen.json"
python -m experiments.phase_sampler_report "$OUT/phase" "$OUT" "$OUT/phase/again.json"
cmp "$OUT/phase/screen.json" "$OUT/phase/again.json"
```

Three analyses on the retained batches produced identical files. Raw inputs remain
local. The experiment adds isolated programs and checks. Revert the squash to remove it.
