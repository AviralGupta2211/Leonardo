# Witness • when the references disagree

[Measurements and frame hashes](study.json) · [Forge shots](../44-forge/README.md) · [Relay previews](../45-relay/README.md)

**Every one of six 1080p views failed the .92 worst-block test when we compared Cycles with itself at a different seed.** That makes a single reference a noisy guide to where to repair an image. We retain the test and report a separate diagnostic.

## Controls

Two editable layouts, frames 1, 48 and 96 each. Eight new persistent Cycles Metal batches, covering both shots at adaptive caps 64 (.02) and 8 (.05), seeds 101 and 211. Same lighting, project, box filter, camera and AgX display as the existing 15 candidate batches per layout, all seed 37. Durations for the 24 new frames sum to about 75 seconds of rendering including worker startup, output and hashes. No manual changes between frames. These are three correlated views of each development shot, with no sealed evaluation or temporal claim.

Each layout has 24,480 luma blocks including a partial bottom row. With cap 64, Cycles disagreed with itself on 362 blocks in the original and 559 in the edit. With cap 8, disagreements rose to 1,132 and 1,878. Even at cap 64, frame 96 alone contributed 204 and 323.

## Distinguishing noise from repeatable errors

For a candidate x and references a and b, take the mean of (x − a)(x − b) across RGB components and pixels. Algebraically this is half the sum of both candidate squared errors minus half the reference-pair squared error. Compute the cancellation on integer sums before scaling RGB to 0–1. Preserve negative estimates. If a and b are independent draws from the same process and independent of x, the conditional expectation equals squared distance to that process's mean. No assumption of independent pixels is required. Different seeds encourage independence but cannot prove it. Denoising, nonlinear display and adaptive sampling may bias the mean. Candidate noise remains.

The table uses the two cap-64 references. **Agreement failures** count blocks where the two references pass against each other but the candidate fails against each. Inspect these areas before attributing the discrepancy to a modeling mistake. Signed MSE is in millionths. Each column pair lists original then edit.

| Candidate | Signed MSE | Fails both | Agreement failures |
|---|---:|---:|---:|
| Cycles 64, separate seed | 53 / 54 | 277 / 436 | 42 / 58 |
| Cycles 8 | 215 / 225 | 1,259 / 2,019 | 923 / 1,488 |
| Cycles 4 | 349 / 373 | 1,942 / 2,900 | 1,590 / 2,354 |
| Alloy 8, color-only | 308 / 311 | 1,348 / 1,991 | 1,013 / 1,469 |
| Alloy 8, signed detail | 306 / 300 | 1,083 / 1,384 | 783 / 905 |
| Alloy 16, signed detail | 266 / 274 | 867 / 1,187 | 626 / 761 |
| Relay Quality 8 | 607 / 621 | 2,500 / 2,984 | 2,172 / 2,458 |
| Relay Rapid 2 | 1,462 / 1,571 | 5,484 / 6,643 | 5,124 / 6,085 |

Both reference noise estimates, 52.4 and 53.6 millionths, are close to the squared error of the separate Cycles 64 run. The signed-detail split reduces the counts against the color-only control on both shots at eight samples. Against Cycles 8, Alloy 16 has fewer agreement failures and greater squared error on both layouts. Metric choice changes the ranking. Preserve the original numerical and creative gates. Use this diagnostic to prioritize inspection. **No equivalence or delivery credit is inferred.**

## Replay

Start with the [Relay replay](../45-relay/README.md). Preserve its output directories. Set the same PYTHON, BLENDER and OIDN environment. Use the names below with fresh controls.

```sh
export PYTHONPATH="$PWD/src"
"$PYTHON" -m experiments.witness_record output/forge-replay output/alloy-replay "$OIDN" output/forge-replay/witness.json --render "$BLENDER"
"$PYTHON" -m pytest -q tests/test_witness*.py
```

The verifier requires in-place controls with their original job paths and creation sequence. It rechecks settings, measured-project hashes, files, frame order and timestamps before scoring. For an offline recheck omit the render option and give a new result destination. Revert the scoped commit to undo the diagnostic. The original scores and thresholds remain unchanged.
