# Shard · Is it faster to split the archive across encoders?

[Selective iris trials](iris.json) · [Full-frame close-up trials](hero.json) · [Parallel verifier](../58-duet/README.md)

**Keep one streaming encoder with parallel verification.** Splitting 96 staged frames across multiple libx264rgb processes increased median process time on both films. More encoders also cost more CPU. All 36 resulting movies retained the input RGB sequence, presentation timestamps, color and frame count. The independent starting frames and stream-copy join changed MP4 size.

| Input | Encoders | Encode incl. join s | Verify s | Process s | CPU s | Peak MiB | Archive MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Iris | 1 | .540 | .630 | 1.227 | 7.49 | 433 | 78.397 |
| Iris | 2 | .576 | .640 | 1.270 | 8.06 | 437 | 78.493 |
| Iris | 4 | .629 | .646 | 1.334 | 8.75 | 406 | 78.684 |
| Close-up | 1 | .645 | .941 | 1.642 | 13.17 | 520 | 169.470 |
| Close-up | 2 | .819 | .965 | 1.854 | 13.93 | 486 | 169.585 |
| Close-up | 4 | .882 | .973 | 1.912 | 14.42 | 451 | 169.791 |

Each entry is a median over six observations. All six permutations of 1, 2 and 4 encoders ran once per input on the M3 Pro. Each trial used a fresh Python process and the entire predecoded 1920 × 1080 take. Worker wait4 clock includes imports, raw file reads, hashing, encoding, remux where required, verification and receipt creation. Peak memory is the process-tree high-water value reported by wait4 and cannot represent the simultaneous summed memory of all encoders. Power state and background activity were uncontrolled.

The two inputs are the original Aster four-span delivery and the edited Dispatch Cycles8 control. Staging took 1.008 and 1.441 seconds separately and consumed 597,196,800 bytes of raw frames per take. The timing comparison assumes those files already exist. Live rendering and staging, subsequent independent Stream verification, selection and review are outside the clock. Each trial still verifies the movie with Duet before publication. Temporary parts never replace an existing archive. Running multiple complete encoders adds work and competes with each encoder's own threads. The experiment cannot isolate either effect. There is no speed credit.

## Replay

Use the same arm64 Python and FFmpeg installation as [Aster](../60-iris/README.md) and [Dispatch](../50-dispatch/README.md). Preserve the original movie folders. Set D to the delivery directory. Use fresh output paths with space for both raw takes and all 36 movies. Remove `--run` and change the report names to verify all retained archives again.

```sh
set -e
export PYTHONPATH=src
"$Y" -m experiments.shard_record "$D/iris1/original/film-interval" "$D/shard1" "$D/shard1.json" --run
"$Y" -m experiments.shard_record "$D/fresh/cycles8-edit/movie" "$D/shard2" "$D/shard2.json" --run
python -m pytest -q tests/test_shard*.py
```

Nothing changes the default streaming pipeline. The optional implementation can be removed by reverting this experiment.
