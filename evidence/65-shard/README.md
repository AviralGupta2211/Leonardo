# Shard · Is it faster to split the archive across encoders?

[Selective iris trials](iris.json) · [Full-frame close-up trials](hero.json) · [Parallel verifier](../58-duet/README.md)

**Keep one streaming encoder with parallel verification.** Splitting 96 staged frames across multiple libx264rgb processes increased median process time on both films. More encoders also cost more CPU. All 36 resulting movies retained the input RGB sequence, presentation timestamps, color and frame count. The independent starting frames and stream-copy join changed MP4 size.

| Input | Encoders | Encode incl. join s | Verify s | Process s | CPU s | Peak MiB | Archive MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Iris | 1 | 0.492 | 0.578 | 1.124 | 7.45 | 454 | 78.397 |
| Iris | 2 | 0.579 | 0.577 | 1.210 | 7.90 | 436 | 78.493 |
| Iris | 4 | 0.525 | 0.584 | 1.158 | 8.48 | 400 | 78.684 |
| Close-up | 1 | 0.609 | 0.884 | 1.553 | 13.04 | 507 | 169.470 |
| Close-up | 2 | 0.770 | 0.893 | 1.703 | 13.71 | 476 | 169.585 |
| Close-up | 4 | 0.807 | 0.886 | 1.748 | 14.23 | 454 | 169.791 |

Each entry is a median over six observations. All six permutations of 1, 2 and 4 encoders ran once per input on the M3 Pro. Each trial used a fresh Python process and the entire predecoded 1920 × 1080 take. Worker wait4 clock includes imports, raw file reads, hashing, encoding, remux where required, verification and receipt creation. Peak memory is the process-tree high-water value reported by wait4 and cannot represent the simultaneous summed memory of all encoders. Power state and background activity were uncontrolled.

The two inputs are the original Aster four-span delivery and the edited Dispatch Cycles8 control. Staging took 0.925 and 1.351 seconds separately and consumed 597,196,800 bytes of raw frames per take. The timing comparison assumes those files already exist. Live rendering and staging, subsequent independent Stream verification, selection and review are outside the clock. Each trial still verifies the movie with Duet before publication. Temporary parts never replace an existing archive. Running multiple complete encoders adds work and competes with each encoder's own threads. The experiment cannot isolate either effect. There is no speed credit.

An earlier pilot yielded 1.227, 1.270 and 1.334 seconds on the iris and 1.642, 1.854 and 1.912 seconds on the close-up in the same encoder order. The table and both receipts use the fresh guarded rerun. The 30-minute watchdog covers a complete study or replay. Forced termination may leave scratch files or orphan processes. Check them before retrying in a new directory.

## Replay

Use the same arm64 Python and FFmpeg installation as [Aster](../60-iris/README.md) and [Dispatch](../50-dispatch/README.md). Preserve the original movie folders. Set D to the delivery directory. Use fresh output paths with space for both raw takes and all 36 movies. Remove `--run` and change the report names to verify all retained archives again.

```sh
set -e
export PYTHONPATH=src
"$Y" -m experiments.shard_record "$D/iris1/original/film-interval" "$D/shard3" "$D/shard3.json" --run
"$Y" -m experiments.shard_record "$D/fresh/cycles8-edit/movie" "$D/shard4" "$D/shard4.json" --run
python -m pytest -q tests/test_shard*.py
```

Nothing changes the default streaming pipeline. The optional implementation can be removed by reverting this experiment.
