# Caliper · Forge tracing and reconstruction costs

**Development only. All routes remain rejected for delivery.** Only baseline and fixed eight samples cleared every spatial comparison. This experiment has no consecutive frame pairs, full delivery clock or creative review. Never scale these timings to a film or count a clean probe as acceptance.

## Result on the M3 Pro

Each time is seconds per frame across three nonconsecutive poses. The [first run](study.json) overlapped offline CPU analysis. The [repeat](repeat.json) followed its completion with no other scheduled render or scoring workload. Power alternated between AC and battery and desktop activity was uncontrolled. We kept both runs. The last columns use both repetitions and both layouts against the eight-sample Direct RGB. Repeated poses are correlated.

| Route | First original | First edit | Repeat original | Repeat edit | Worst block SSIM | Failing probes |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 1.4524 | 1.9794 | 1.2302 | 1.3209 | 0.99882 | 0 / 12 |
| raw8 | 0.7552 | 0.6688 | 0.5628 | 0.5554 | 0.02209 | 12 / 12 |
| exact8 | 1.9370 | 1.8589 | 1.3959 | 1.2656 | 0.99855 | 0 / 12 |
| fast | 0.8391 | 0.8258 | 0.7604 | 0.7271 | 0.46482 | 12 / 12 |
| balanced | 1.0918 | 1.7414 | 0.9634 | 0.9636 | 0.43885 | 12 / 12 |
| raw1 | 0.1772 | 0.2609 | 0.1529 | 0.1578 | -0.08397 | 12 / 12 |

In the repeat, removing denoising and its associated guide work saved .667 and .765 seconds per frame. Taking the sample cap from eight down to one with the denoiser off saved .410 and .398 seconds more. Yet one raw sample still cost .153 and .158 seconds. The 10× development budgets allow .121 and .122 seconds per exposure **including** project generation and archive verification. These observed timings constrain this pipeline only.

The cheaper filter settings each lost the local floor on all twelve comparisons. Fixed eight samples preserved the tested quality, but its repeat was .166 seconds slower per original frame and .055 seconds faster per edited frame. The full-pair total would not improve on these six observations. Keep the conventional adaptive path. Validate any accelerated reconstruction against precise local comparisons and time it together with guide generation.

Hardware reported 18 GPU cores, full kernel optimization, support for hardware tracing and OIDN, and MetalRT on AUTO. No explicit MetalRT log entry was captured. Support and automatic selection cannot prove actual traversal mode.

## Replay

Run from the dedicated worktree on the Direct machine. Only `--capture` launches Blender. Use a fresh run directory and report path for each repeat. Keep failed runs and the original logs. The 38 raw stills take about 237 MB under the ignored `output/` directory.

```sh
set -e
# Set Y to native Python 3.11, V to the test environment bin directory,
# B to Blender 4.5.18 and D to the archived delivery directory.
export PYTHONPATH=src
E=evidence/75-caliper
R="$E/output/replay1"
"$V/ruff" check experiments/caliper*.py tests/test_caliper.py
"$V/python" -m pytest -q -p no:cacheprovider tests/test_caliper.py
"$Y" -m experiments.caliper "$D/direct3" "$R" --check
"$Y" -m experiments.caliper "$D/direct3" "$R" --capture "$B"
"$Y" -m experiments.caliper "$D/direct3" "$R" --score "$R-replay.json"
```

Repeat just the last line with a new filename for offline scoring. Successful scoring means the report was written, including failed comparisons. Invalid captures raise an error. The scorer checks the [Direct study](../66-direct/study.json), both audited design inputs, movie receipts, MP4s and decoded frame hashes. It also checks worker and log hashes, route order, settings, pose, timing bounds and each complete raw TGA. No rebuild, stage, crop, movie render or edits to the designs.

## Matched observations

Each design opens once in a fresh Blender 4.5.18 LTS process with factory preferences and persistent Cycles data. A baseline warmup on frame 48 precedes each shot and stays separate. Each route runs frames 1, 48, 96 in that order. Original follows the table, edit reverses the routes. The 36 measured exposures use the animated camera, key light and driver from the saved designs.

| Route | Sample cap | Adaptive | Scene denoise | OIDN prefilter | OIDN quality |
|---|---:|---|---|---|---|
| baseline | 8 | on | on | ACCURATE | HIGH |
| raw8 | 8 | on | off | inactive | inactive |
| exact8 | 8 | off | on | ACCURATE | HIGH |
| fast | 8 | on | on | FAST | HIGH |
| balanced | 8 | on | on | ACCURATE | BALANCED |
| raw1 | 1 | on | off | inactive | inactive |

All routes use 1920 × 1080 at 100%, fixed seed 37, automatic sampling pattern, BOX, Direct bounces, AgX Medium High Contrast and raw RGB8 TGA. Adaptive threshold .05 with automatic minimum stays configured when inactive. Layer denoising stays enabled. Scene denoising controls whether guided GPU OIDN runs with RGB, albedo and normals. Each row records Blender readback. Check `hardware`, `metalrt_log` and `cycles_progress` for preferences, capabilities and observed kernel messages. AUTO and hardware support alone cannot establish active MetalRT. Sample progress does not measure adaptive rays per pixel.

## Reading the measurements

- `seconds` spans frame change through synchronous render and save. `render_write_s` isolates the render call including save. File hashing, scoring and setting changes are outside both. Worker wall time includes startup, warmup and exit. These are wall clocks. Power, kernel caching and one observation per pose limit precision.
- `differences` subtracts matched frame times in the named order. Positive values mean the second route took less time. Compare `baseline_minus_raw8` (net reconstruction and guide overhead) with `raw8_minus_raw1` (additional tracing budget) and raw1's observed time including scene work and output. These differences cannot isolate a GPU kernel or prove a fixed reconstruction floor at other sample counts.
- Compare exact8, fast and balanced with both `vs_direct` and `vs_current`. Check fresh baseline drift first. Review all six poses, including the worst block coordinates. Keep every failure even if mean error improves. A same-seed comparison measures fidelity to Direct, without establishing convergence.
- The [existing gates](../../experiments/take_metrics.py) apply over every pixel. Maximum luma, RGB and tile MAE are .025, .035 and .15. Mean and every local block SSIM must reach .92. Temporal MAE remains capped at .020 and is unmeasured here. Roll back to the unchanged Direct setup.
