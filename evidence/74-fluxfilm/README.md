# Fluxfilm · Full-frame Net replay (#137)

This development run uses the [Lumen4 Net](../70-lumen4/README.md) beauty shader with the Rapid budget of two samples, mode 1, seed 37 and guided Fusion profile 2. It renders original then edit, each at 1920 × 1080 for frames 1–96 at 24 fps. [Full results and every frame](study.json)

**Reject for final delivery.** All 192 frames failed the local similarity floor. The two takes also breached the maximum tile error. In aggregate, 40.494 seconds versus 232.875 seconds gives a 5.75× elapsed ratio at unequal quality. There is no qualified acceleration.

| 1080p layout | New project through exit s | Direct s | Time ratio | Mean SSIM | Worst block SSIM | Maximum tile MAE | Worst temporal MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 20.783 | 116.069 | 5.58× | .95268 | −.61227 | .54902 | .01460 |
| Edit | 19.711 | 116.806 | 5.93× | .93743 | −.44972 | .55294 | .01567 |

The worst original block begins at (1536,752) on frame 58. On the edit it begins at (1344,736) on frame 69. Both fall between the earlier three diagnostic poses. Whole-film scoring found problems that sparse probes cannot bound.

The two GPU intervals alone took 14.15 and 14.43 seconds each, above each complete 10× delivery budget. Fresh project builds cost 3.52 and 2.80 seconds. Archive verification cost 1.37 and 1.25 seconds. There were no retries. One run per shot on M3 Pro, 18 GB, on battery with concurrent CPU analysis, and historical controls. The worker was prebuilt. Shader creation is timed. These runs have different sample counts and path budgets from the eight-sample Lumen4 diagnostic. They do not measure the causal effect of Net alone.

## Replay from this worktree

Use the original archive, native Python, the installed Blender 4.5.18 LTS and its OIDN libraries, FFmpeg and ffprobe. A different Python architecture can change the exact solver output. Choose a fresh capture directory and report. Only capture and retry launch Blender and Metal.

```sh
export PYTHONPATH=src
# Set Y to native Python 3.11 and O to the existing Leonardo output root.
F="$O/fullframe/fluxfilm1"
"$Y" -m experiments.fluxfilm_run "$O" "$F" --check &&
"$Y" -m experiments.fluxfilm_run "$O" "$F" --capture &&
"$Y" -m experiments.fluxfilm_record "$O" "$F" "$F.json"
```

If a child exits unsuccessfully, inspect `$F/SHOT/ATTEMPT/delivery.log`. Keep the folder and run `"$Y" -m experiments.fluxfilm_run "$O" "$F" --retry`, then repeat the record command. Completed layouts are skipped. A missing attempt clock invalidates the series. A quality failure is a result, never a reason to select another take.

## Reading the report

* Each parent clock spans child launch through exit. It includes solving, fresh Blender creation and independent reopen, geometry and clearance checks, export, shader generation and validation, worker copy and setup, rendering, lossless RGB encoding, Duet verification and final readback. Fusion's installed worker, calibration table and display LUT are fixed inputs. Net is generated inside every attempt and checked against the published shader digest.
* `end_to_end_s` sums every attempt, including failures. `retry_cost_s` is the failed portion. `pair` sums the sequential layout costs. Preflight, time between launches, external scoring and human review are excluded. Successful-attempt diagnostics overlap. Encoding includes the renderer, worker time includes setup and GPU time, and the GPU span includes OIDN and queue gaps. Never add these to the parent clock.
* The audit compares the fresh geometry and trajectory to Forge and reopens the pinned [Direct](../66-direct/README.md) movies in `delivery/direct3`. Both archives undergo independent probing, full RGB decoding and per-frame hash checks. The Direct scorer retains 96 frame rows and 95 temporal transitions per layout. Limits remain .025 luma MAE, .035 RGB MAE, .15 tile MAE, .020 temporal MAE and .92 minimum SSIM for frame means and every block.
* The audit writes a new report and exits 0 for numerical pass or 1 for a numerical failure. Invalid evidence raises an error before publication. `direct_over_net` compares historical Direct wall time to charged Net time. The ratio alone cannot establish a quality-matched speedup or creative acceptance.

Run CPU tests with `PYTHONPATH=src python -m pytest -q tests/test_fluxfilm.py`.
