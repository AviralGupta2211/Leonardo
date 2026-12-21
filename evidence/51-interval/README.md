# Rebuild the linear film around a moving render border

[All 54 frames, rectangles, timings, hashes and comparisons](study.json) · [Method and constraints](../../experiments/interval.md)

Native Cycles was fastest in both 1080p probe sets. Tracking the projected assembly submitted about a quarter of the pixels, yet moving three full linear planes through EXR, reassembly, guided denoising and display erased the advantage. **No exact equality or production gain was established.**

The new editable shots have a finite shadow-receiving slate and copper plinth, a moving perspective camera, animated studio lights, rotating metal parts and a constant background. Only rays guaranteed to miss all geometry under this closed scene model are candidates for reuse. Each frame retraces all foreground transport. The renderer stops if any crop perimeter contradicts the constant-world assumption.

| Arm | Submitted area, original / edit | Seconds, original / edit | Lowest block similarity vs matching full film |
|---|---|---|---|
| Native Cycles | 100% / 100% | 4.63 / 4.21 | .85080 / .83361 |
| Full with external finish | 100% / 100% | 6.85 / 5.60 | Self |
| Fixed union | 46.2% / 45.9% | 5.92 / 5.34 | .99842 / .99796 |
| Tight tracking | 25.9% / 23.8% | 5.24 / 5.03 | .99842 / .99797 |
| Constant size slide | 30.4% / 28.2% | 5.25 / 5.02 | .99835 / .99797 |
| Interval plan | 30.4% / 28.2% | 5.30 / 5.02 | .99835 / .99797 |
| Full repeat | 100% / 100% | 5.85 / 5.72 | .99887 / .99797 |
| Uniform samples, full | 100% / 100% | 6.85 / 5.81 | Self |
| Uniform samples, tracking | 25.9% / 23.8% | 5.36 / 5.06 | .99842 / .99848 |

The full comparison uses the same external finish and sampling settings as each crop. Native uses its built-in denoising. Its lower scores show that changing finishing alone can break the .92 floor. Even the same-seed full repeat missed bit identity. The dynamic program chose a single size, identical in area to the simple sliding approach. This small sample gives no reason to prefer the more complex planner.

Times include startup, planning, rendering, disk transfer, processing and driver validation on the M3 Pro. Each arm covers only frames 1, 48 and 96 at eight samples, seed 37 and adaptive threshold .05 except for the uniform controls. Construction, selection, encoding and cross-checking are separate. A 360p pilot initially stopped cropped arms on Blender's empty sequencer container. The guard accepts an absent or empty sequence editor and rejects strips. The corrected pilot finished before this experiment. Each pose is distinct. These tests give no temporal or complete-delivery credit.

## Reproduce

Start from the [Forge scene replay](../44-forge/README.md). Set `PYTHON`, `BLENDER` and `OIDN` to native tools. Use a new output directory.

```sh
export PYTHONPATH="$PWD/src"
bash experiments/interval_replay.sh output/forge-replay/hero/design output/interval-replay
"$PYTHON" -m experiments.interval_record output/forge-replay/hero/design output/interval-replay "$OIDN" output/interval-recheck.json
"$PYTHON" -m pytest -q tests/test_interval*.py
```

Offline replay checks the saved images, worker records, project and settings. Linear hashes require a new render to reproduce because EXRs are temporary. Revert the scoped commit to remove this research path. Existing Forge projects remain intact.
