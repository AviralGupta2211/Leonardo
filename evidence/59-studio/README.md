# Studio · Continuous delivery from mechanical constraints to a verified movie

[All eight clocks and comparisons](study.json) · [Saved-scene experiment](../56-window/README.md) · [Full-frame product close-up](../50-dispatch/README.md)

The four-span moving border produced a checked 1080p movie and editable project in **43.73 s** for the original and **40.46 s** for the direction edit. The two corresponding full-frame clocks were 89.78 and 87.78 seconds. A stronger fixed-border control took 58.38 and 58.93 seconds, so the observed advantage over that control is **1.33× and 1.46×**. These are known development requests measured before creative selection. This result earns no tenfold or unfamiliar-subject credit.

| Request | Policy | Build + stage, s | Render and archive, s | Parent wall, s | CPU s | Lowest local SSIM | Worst temporal MAE |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | Native | 3.12 | 86.57 | 89.78 | 41.72 | reference | reference |
| Original | Fixed | 3.17 | 55.12 | 58.38 | 32.93 | .98682 | .00456 |
| Original | Moving | 3.14 | 41.81 | 45.03 | 29.14 | .98440 | .00360 |
| Original | Four runs | 3.55 | 40.08 | 43.73 | 30.05 | .98389 | .00317 |
| Edit | Native | 2.62 | 85.07 | 87.78 | 39.37 | reference | reference |
| Edit | Fixed | 3.01 | 55.83 | 58.93 | 31.63 | .98552 | .00323 |
| Edit | Moving | 2.63 | 40.77 | 43.49 | 26.42 | .98503 | .00308 |
| Edit | Four runs | 2.63 | 37.75 | 40.46 | 26.96 | .98665 | .00324 |

## What is timed

One parent clock per cell starts before a new process launches. The child solves the request, builds and saves a fresh Blender project, independently reopens it, checks measured geometry and continuous clearance, makes an editable finite studio derivative, and renders all 96 frames. It assembles guarded RGB frames while rendering, sends them to libx264rgb, verifies timestamps, redecodes the movie and checks the saved products again. The parent clock includes startup, solve, receipt writes and process exit. The two middle time columns describe parts of that one clock. CPU accounting excludes GPU time. Solver time was under .01 seconds per request. The original and derivative are preserved separately. There were zero manual edits to the images or projects during these runs.

The design constraints for the [transmission](../../experiments/transmission/requests.json) and stage recipe were already authored. Every policy received the same scene design, camera path, light changes and rendering settings. The only comparison differences allowed in project identities are unique file hashes and the audit hashes that include them. The separate verifier checks the normalized receipts, generated source fingerprints, all 96 poses, numerical quality against each native movie, and distinct decoded images. Both edited requests use fresh construction. They receive no credit from previous renders.

All six cropped takes passed the local .92 and temporal .02 thresholds, along with all other numerical gates. All RGB archives matched their submitted frames. The cropped results differ from native by up to 16 channel codes. That is consistent with the earlier calibrated uniform-world experiment. This interior is entirely rendered, including reflections, shadows and contact. Full-frame close-ups with an unbounded receiver need a different solution. A matched seed and eight samples establish control agreement only. Human preference and the fastest complete accepted conventional workflow are unmeasured. Scoring and reviews follow the clocks. Background CPU work and variable swap were present. One observation per cell gives no statistical confidence interval.

After delivery we reopened all eight saved stage files in Blender once more. The independent audit checked the solved wheel identities, teeth, profiles, centers, phase and motion against the measured train. It checked camera aim and shift, light pose and power, each wheel transform and projected support over 768 evaluated exposures. All eight deliveries passed. The report binds each audit to its original delivery. Its separate CPU, RSS and elapsed values are outside the delivery clock. CPU and memory figures reflect process accounting on macOS, including overlapping processes. They do not measure total system memory or energy.

## Replay

Use Blender 4.5.18 LTS on Apple Silicon and arm64 Python 3.11.14 with Pillow. Set B and Y to those executables. Other architectures can change floating-point plan hashes and require fresh matching inputs. Use a fresh path and keep all inputs available during verification. For a rollback, run the native policy or revert this isolated experiment.

```sh
export PYTHONPATH=src
R=output/studio1
mkdir "$R"
for arm in native-original interval-original interval-edit native-edit fixed-edit \
  moving-edit moving-original fixed-original
do
  "$Y" -m experiments.studio_run "${arm#*-}" "${arm%-*}" "$B" "$R/$arm" || exit 1
done
"$Y" -m experiments.studio_audit "$R" "$R-audits" --blender "$B"
"$Y" -m experiments.studio_record "$R" "$R-reviewed.json" --audits "$R-audits"
python -m pytest -q tests/test_studio_run.py
```
