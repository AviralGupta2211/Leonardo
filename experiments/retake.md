# Retake · four exposures of Aster

This experiment times a **lighting revision** of the original nine-leaf iris.
The starting point is an immutable, audited Aster project with three verified
Window movies. The output of each run is an editable copy and a lossless
1920 × 1080, 24 fps, 96-frame movie. Original construction, rendering the
first movies, independent scoring and visual review are outside this clock.
No original-delivery speed claim follows from this experiment.

## Run from the repository root

Use the existing Python environment with Pillow, Blender 4.5 Metal, FFmpeg
with libx264rgb and ffprobe. Set `BLENDER` if `blender` is outside PATH.
Use a fresh output directory outside the original tree. Run one timed arm
at a time on a reserved machine. Keep failed runs and count retries separately.

```sh
export PYTHONPATH=src
S=output/delivery/iris1/original
D=output/delivery/retake1
python -m experiments.retake_run "$S" "$D" full
python -m experiments.retake_run "$S" "$D" native
python -m experiments.retake_run "$S" "$D" fixed
python -m experiments.retake_run "$S" "$D" interval
python -m experiments.retake_record "$S" "$D" "$D/comparison.json"
```

Each command is independent until the offline recorder. The four runs may
be reordered. Use the same original and software versions throughout.
Keep the generated `stage/` including `interval.blend`, recipe and audit
files and the matching `film-native/`, `film-fixed/`, `film-interval/`
including their Window receipts, plans, jobs, worker files and movies.
Original films must use Window defaults with `--frames full --transport tga`
(8 samples, adaptive .05, seed 37, grid and margin 32, four runs, no PNGs).
The recorder needs all four runs and a fresh report filename.

| Arm | Fresh work after reopening | Source of other frames |
| --- | --- | --- |
| full | All 96 uncropped native frames | None |
| native | Four uncropped native frames | film-native |
| fixed | Four fixed union crops | film-fixed |
| interval | Four Window interval crops | film-interval |

## What changes

Each arm starts over from the same checked blend. The only animated values
written are the Key area light's energy ordinates at frames 47–50. The
chosen offsets are +80, +240, +240, +80 W, rounded to Blender floats after
addition. The original file is never saved over. Use the original and its
movies for rollback. Keep the retake folders as evidence.

The project has a key at every integer frame, rigid geometry with static
finishes, no motion blur, no retiming and no temporal compositing. Camera,
mechanism and light animation are independent of lamp power. The edit targets
the lamp data slot, leaving the object motion channels alone. Updating the
curve can change interpolation between samples. Only integer exposures are
covered. A separate Blender process opens `glint.blend`, checks the actual
key points and evaluated light against the recipe plus the cue, and checks
all 96 frames against the original witnesses before rendering. These include
the transforms of all objects, lens and shifts, other lamp powers, light
shapes and colors, iris assembly, and Window poses. This argument relies on
the known generator and immutable inputs. It is insufficient for arbitrary
blend edits, simulations, shared light data, temporal filters or subframes.

Window renders the entire affected exposure within its normal film bounds,
including changed indirect light and reflections. The bordered modes replan
all 96 poses and must reproduce the prior plan and pass the normal TGA
assembly and sky guards. All 96 old RGB frames are decoded and checked by
index in partial runs. Only the matching 92 unchanged frames pass through.
The stream sink re-encodes the entire movie, probes timing and decodes all
frames for lossless verification. Matching the assembled pixels does not
establish equivalence to full native rendering.

## Read the evidence

Each arm contains `glint.blend`, `movie.mp4`, `result.json`, input and
worker JSON, before and reopened witnesses, the Window plan and process logs.
Only `result.json` marks a completed run. Its `writes` cover fresh renders
only. The ordered `rgb_sha256` covers all 96 delivered frames.

* Compare `wall_s` from input checks through edit, save, independent reopen,
  rendering, assembly, archive verification, input rechecks and scratch cleanup.
  Python startup, imports and final receipt serialization are excluded.
  Worker time overlaps encoding and prior decoding. Avoid summing phases.
  CPU and process peak RSS are logged. Monitor system load, swap and GPU
  allocations separately.
* The offline recorder revalidates bindings, replays actual decoded bytes
  against the matching original, and compares every partial movie against the
  edited full native movie. It retains all frame metrics including tile error,
  minimum block SSIM and all 95 signed-residual temporal changes. Inspect
  frames 47 and 51 for the two splice boundaries. The native report also
  lists exact original matches from the fresh full control. Rendering again
  can introduce numerical differences. The byte replay requirement applies
  to the 92 reused exposures in each mode.
* Metric failures are saved, suppress that arm's wall ratio and give exit
  status 1. Invalid inputs or failed integrity checks abort without a score.
  A passing `full_over_partial_wall` is a measured technical revision ratio,
  possibly below one. Inspect complete playback and the cue independently.
  Neither a speedup nor visual acceptance is presumed. Offline checks cannot
  reconstruct discarded TGA rims or reevaluate a blend without Blender.
