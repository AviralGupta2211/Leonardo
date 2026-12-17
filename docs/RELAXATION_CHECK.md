# Single-release indentation check, v1

Frozen on 2026-12-17 before candidate evaluation. The law, grids, frame schedule,
scoring rules and thresholds below define v1. Changes require a new version.

The original independent source had SHA-256
`f9300b014f57e8893c84bdd89ed5ba99b6f099fb396944c8d84b090ff4710c9a`. The integrated `experiments/relaxation_check.py` has SHA-256 `7dc551481ecd4e4c44eed9fae86b8d7f311f2204e9a4df1ea98c4cb94ae4d880`. Before the first search, import sorting, a type alias, pairwise iteration and wrapping changed the bytes. Grids, calibration and scoring thresholds are identical.

## Synthetic law

Depth is the remaining indentation divided by its value at full compression.
Zero denotes the undeformed surface. The last fully compressed frame defines
dimensionless time x = 0. Assume a single release, six independent linear
relaxations, constant weights and no further forcing or permanent deformation.
The parameters are synthetic choices for this benchmark. They have no measured
material interpretation and imply no recovery time for a particular foam.

For x ≥ 0, use **R(x) = Σᵢ (pᵢ / 100) exp(−x / τᵢ)**.

| Mode | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---:|---:|---:|---:|---:|---:|
| Weight pᵢ (%) | 8 | 15 | 24 | 25 | 18 | 10 |
| Time τᵢ | 0.16 | 0.36 | 0.8 | 1.6 | 3.2 | 6.4 |

The weights sum to 100%, giving R(0) = 1. Every term has a strictly negative
derivative and a positive value at finite x. Thus R decreases strictly toward
zero, with R(4) ≈ 0.1272376050. This last value is a finite-time residual.

## Controller protocol

Only the trusted controller calls the module. During development, expose only
the public pairs from `calibration() -> tuple[list[float], list[float]]`.
The two lists contain xᵢ = i²/256 for i = 0…32 and the corresponding R(xᵢ).
The smaller early intervals resolve the faster initial change.

Finalize selection and freeze the candidate before requesting `validation_x()`
or running either audit. Keep this note, evaluator, tests and audit results out
of training and selection. Do not tune or reselect using validation feedback.
The controller enforces this separation.

`validation_x() -> list[float]` returns 162 increasing positions. Each adjacent
calibration interval contributes its five equal-subinterval midpoints at
fractions 0.1, 0.3, 0.5, 0.7 and 0.9. Only the outer endpoints 0 and 4 repeat
calibration positions. Pass the predictions in that order to `audit(ys)`.

## Acceptance rules

Both audits return JSON-compatible dictionaries with `passed`, `rmse` and
`max_error`. Require both audits to pass. Supply ordered finite real depths in
[0, 1] with exactly the requested length. Invalid inputs fail with an `error`
and two 2.0 sentinel scores outside the range of possible normalized errors.
There is no clipping, sorting or interpolation.

For `audit`, score all 162 depths. Require strict descent at every step, absolute
initial error ≤ 0.000001, absolute terminal error ≤ 0.006, maximum absolute
error ≤ 0.015 and RMSE ≤ 0.006. RMSE is the square root of the equally weighted
mean of squared differences from R at the specified positions.

`audit_path(depths)` checks 96 consecutive frames at 24 fps independently of
the grid audit. The first input corresponds to frame 1.

| Frames f inclusive | Required normalized depth |
|---|---|
| 1–12 | 0 |
| 13–28 | u²(3 − 2u), where u = (f − 12)/16 |
| 29–36 | 1 |
| 37–96 | R((f − 36)/15) |

Require absolute error ≤ 0.000001 on each of frames 1–36, reported separately
as `prefix_max_error` for the worst frame. Require strict descent from frame 36
through 96. Apply the same terminal, maximum and RMSE limits to the 60 release
frames alone so the prescribed lead-in cannot dilute release errors. One x unit
spans 15 frame intervals, or 0.625 s on this playback schedule.

## Component verification

Run from the local Leonardo-II run directory with bytecode writes disabled.

```sh
/Users/aviral/Documents/Codex/Leonardo/.venv/bin/python -I -B Stage3/tests/test_relaxation_check.py -v
```
