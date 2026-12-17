# Motion cases for #29

[The fixture and scorer](../experiments/motion_cases.py) run locally with Python 3.11 and Pillow. They use no Leonardo implementation, candidate code, Blender, external assets or network services.

## Run a development check

Run from the checkout root. Set `OUT` to a fresh path in the local run area and `PREDICTIONS` to a local JSON file outside `inputs/`. The example seed is for development only.

```sh
python3.11 -B experiments/motion_cases.py generate "$OUT" --seed 123
python3.11 -B experiments/motion_cases.py score "$OUT" "$PREDICTIONS"
python3.11 -B -m unittest discover -s tests -p test_motion_cases.py -v
```

The Python entry points are `generate(out: Path, seed: int) -> None` and `score(out: Path, predictions: dict) -> dict` in `experiments.motion_cases`. Generation refuses to reuse an existing `inputs/` or `truth.json`. Scoring reads the private key and prediction data only. The CLI prints the report as JSON to stdout.

**Expose only the contents of `OUT/inputs/` to the system under test.** Keep the seed, parent directory, `OUT/truth.json` and reports private. File separation alone cannot isolate processes running as the same user. The key holds a version and a `cases` mapping from ID to the affected `frames`, seven `intended` offsets and seven original `observed` offsets in frame order. Scoring still works if the public copy has been moved or changed.

## Trials

Each seed yields 12 shuffled trials. The generator uses separate deterministic random streams for opaque IDs, visual design and motion. Repeating a seed in the same Python, Pillow and PNG compression environment reproduces file contents.

| Trials | Camera disturbance |
| ---: | --- |
| 4 | Single-frame horizontal jumps, including locked-camera positive controls at ±48 px |
| 2 | Vertical jumps in opposite directions, one single and one double |
| 2 | Two-frame horizontal jumps in opposite directions |
| 4 | Clean locked shot, slow horizontal pan, diagonal pan and locked camera with a moving subject |

Each intended camera holds or pans at constant velocity. A disturbance adds one fixed displacement along one axis on one or two consecutive frames within 2–6. Both adjacent keys retain their intended values. Magnitudes span 48–76 px horizontally and 26–43 px vertically.

Each `inputs/<id>/` contains seven 384×216 RGB images named `frame_0001.png` through `frame_0007.png` and a `track.json` list in the same order. Every row contains just three fields.

| Field | Meaning |
| --- | --- |
| `frame` | Integer from 1 through 7 |
| `bbox` | Projected subject bounds `[left, top, right, bottom]` normalized by width and height. Right and bottom are exclusive. |
| `camera` | Observed absolute image translation `[x, y]` in pixels, positive right and down |

A fixed oversized landscape supplies the background. A cropped sailboat or balloon supplies the foreground. A camera change translates both together. Independent subject motion translates only the foreground and its box. Bounds come from the rendered cutout's alpha extent on every trial.

## Predictions and scoring

Use an object keyed by trial ID. An example row with two flags and one replacement is

```json
{"frames": [2, 3], "repair": {"2": [-8, 4]}}
```

The replacement sets frame 2's absolute offset to `[-8, 4]` px. Frame 3 keeps its observed offset. Flags and edits are independent. Use `{"frames": [], "repair": {}}` for an explicit no-op. Omitted IDs behave as no-ops, so check `submitted_cases` for coverage. Unknown IDs, extra or missing row fields, repeated flags, invalid frame numbers, noncanonical string keys and invalid or nonfinite coordinate pairs raise `ValueError`. The CLI also rejects duplicate JSON keys.

The report has a `cases` mapping and an `aggregate` object.

- **Localization** requires equality of the flagged and affected frame sets. Each case lists misses and false positives. `exact_localizations` counts all 12 trials and `exact_bad_localizations` covers the eight disturbed trials. Clean false positives are counted by trial and by frame.
- **Collateral edits** count any numerical change to an originally correct key, even by a fraction of a pixel. Repeating the original value is harmless. `clean_cases_edited` counts clean trials with at least one change.
- **Error** is Euclidean pixel distance from the intended offset after applying replacements. Each case reports `error_px` by frame. The aggregate gives the initial and final means and final maximum across 11 affected keys, plus `mean_error_px` across all 84 keys. Each key has equal weight.
- **Successful repairs** count disturbed trials where every affected key ends within 1 px inclusive and no correct key changes. Clean cases have `repair_success: null`. Correct flags alone confer no repair credit. A successful edit can still have incorrect flags.

## Scope

These are short, stylized 2D translations with exact tracks and no parallax, camera rotation, occlusion, exposure changes or tracking noise. The tracks alone can reveal deviations from linear motion. Scores measure localization and camera-key repair in this setting. They cannot establish visual reasoning, physical camera recovery or performance on real footage.
