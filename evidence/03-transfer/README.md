# 03 · Reuse validated controls on a changed shot

![Initial take](before.png)
![After grouping controls](after.png)

Local runs on the M3 Pro, 640 × 360 at 24 fps, 24 frames, EEVEE with eight samples. The training shot uses the studio geometry with the curved stage. The test changes camera position, lens, exposure and height. These are variations of the same robot. No cross-object generalization is established.

## Correction after independent review

The original `serial` switch disabled the initial grouped proposal only. In [trial 05](05-transfer-serial.json) the controller also changed the backdrop during the exposure retry. The cold runs allowed the same fallback. The table describes that earlier policy. Use commit `e3e205b` to replay it. Current `--serial` disables companion edits too and can leave conflicts unresolved. Train a fresh ledger for the v3 checks.

The [v3 strict rerun](strict-serial.json) used `leonardo improve --case transfer --serial --cold --width 640 --frames 24 --samples 8 --out output/strict`. It took 26.16 s and 120 frames. Both exposure attempts revealed a seam. The controller rejected them, retained take 02 and exited with status 3 for unresolved exposure. No companion changes occurred. This isolates the serial restriction with recall disabled.

## Reproduce

Use Blender 4.5.18 LTS and a clean output directory. To reconstruct the stage 1 winner for this test, use the included scene plan. The two inputs to the training ledger are an isolated backdrop repair and three single-control repairs. The old SQLite database from stage 1 is never imported.

```sh
leonardo improve --plan evidence/03-transfer/seed-plan.json --out output/seam --memory output/validated.sqlite3
leonardo improve --case train --out output/train --memory output/validated.sqlite3
python experiments/repair_trials.py --out output/trials --memory output/validated.sqlite3
```

The memory contains scalar parameters attached to versioned executable policies in the repository. The actual formulas are authored. All four useful parameters matched the starting rules here. Prior successes permit the controller to attempt combined changes and to anticipate the horizon revealed by a wider lens. The benchmark tests this scheduling choice. It does not show that learning a better numeric coefficient accounts for the speedup.

## Results

See [all trials](trials.json), [training](train.json) and the individual numbered audit files. The experiment alternates methods in ABBA order for the primary example and includes a memory control with initial grouping disabled. The training database was hashed before and after each run. Timing includes failures, retries, Blender, encoding, both checks and hashing. No manual scene changes were made within the controller. Development, visual review, and time spent writing new checks are outside these numbers.

| Camera and mode | Runs | Mean wall time | Frames per run | Result |
|---|---:|---:|---:|---|
| Transfer, cold | 2 | 25.08 s | 120 | Passed |
| Transfer, memory grouped | 2 | 10.34 s | 48 | Passed |
| Transfer, memory without initial grouping | 1 | 24.97 s | 120 | Passed |
| Overexposed, cold | 1 | 25.03 s | 120 | Passed |
| Overexposed, memory grouped | 1 | 30.59 s | 144 | Passed after fallback |
| Uneven feet, memory grouped | 1 | 4.97 s | 24 | Correctly unresolved |

The first pair saved about 14.73 s per run after setup. The [backdrop training](../02-seam/report.json) and [three-control training](train.json) together took 31.93 s. At this one measured saving, the third similar job would repay that cost. This excludes research and implementation. On the reverse case the coupled edit left median p95 above the limit and required a full fallback, costing an extra 5.56 s. This is a small device-specific pilot, not a general speed estimate.

With initial grouping disabled, final margin was 9.50% and median p95 was 0.649 on the transfer case. Grouped fixes finished with a 9.67% margin and 0.643 median p95. Both satisfied the same preset criteria. A passing image may still need art direction.
