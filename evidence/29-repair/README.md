# The risk of fixing only the frames we know about

The [three-frame test](../26-shadows/README.md) suggested 192 samples could stabilize the moving Meridian dial. On the complete 96-frame take the two independent Cycles renders disagreed below the local floor at frame 20. The initial problem frames 37 and 62 both passed. We kept the original 0.92 floor throughout.

## Sequential experiment

Each number counts **complete seed pairs** that pass all spatial and temporal limits. The four seeds are repeated estimates of one 360p shot. This table has no unfamiliar-subject scores.

| Selection | Frames rerendered per affected seed | Full pairs passing | Worst local SSIM |
| --- | --- | ---: | ---: |
| 192 samples, seeds 37 and 193 | None | 0/1 | 0.90970 |
| Flagged frame ±1 at 768 samples | 19–21 | 1/1 | 0.93518 |
| Add independent 192-sample seed 811 | Keep first repair | 1/3 | 0.79487 |
| Expand to the failures of the original three pairs, plus neighbors | 19–21, 36–38, 87–89 | 3/3 on those seeds | 0.92162 |
| Add independent seed 1229 at 192 samples | Keep the nine selected times on the first three | 5/6 | 0.91629 |
| Apply the frozen nine-frame policy to 1229 too | Same nine for all | 5/6 | 0.91629 |
| Refit all four observed seeds | Also 90–91 | 6/6 on observed seeds | 0.92162 |

**Both prospective checks failed.** The third seed revealed frames 37 and 88. The fourth exposed frame 90, one frame outside the selected set. The last row is a diagnostic fit to known failures. It earns no held-out acceptance. A fifth seed would be a new test. Agreement cannot establish accurate light transport, absence of shared bias, perceptual quality or a speedup.

[First decisions and timings](first-cost.json) · [First complete comparisons](first.json) · [Expansion timings](union-cost.json) · [Frozen test](union.json) · [Final diagnostic](refit.json) · [Registration and progress](https://github.com/AviralGupta2211/Leonardo/issues/50)

## What the controller did

1. Compare two complete original sequences. Select every time with a failing local block and include both neighbors within the 96-frame range. Rerender the affected full images, once per seed, using four times the original samples. A patch contains new pixels only for its own seed.
2. Verify the original projects and frame hashes. Reconstruct each timeline from the original and its patch while decoding. Check all transitions, including transitions into and out of patches. Recompute the selection independently. Preserve seed 811 as the first unseen check.
3. After that miss, take the union of failures on all original pairs from the first three seeds, again adding one neighbor either way. Keep matching patches from stage one. Freeze the decision before evaluating seed 1229. Compare with and without those patches on the new seed.
4. After the second miss, allow one more pass using all four sequences. Expand only into unpatched positions, capped at eight additional times per seed. Test all six pairs again. This step is deliberately outside the held-out check.

## Costs

One M3 Pro with 18-core Metal GPU, Blender 4.5.18 LTS, same moving camera, rotating hand, moving softbox and saved project as [the pilot](../25-meridian/README.md). Full renders requested GPU denoising and disabled adaptive sampling. AC power was detected and battery charge rose from 26% at launch to 41% after the frozen expansion. CPU-side development and some test compilation continued during this quality study. Treat wall times as costs. No controlled performance comparison was attempted.

- The initial two full sequences took 220.93 s. Selection and the first six extra renders took 28.42 s including verification by the controller. The first separate audit took 4.17 s. Recomputing with the final receipt schema took 4.50 s. Each frame metric was identical.
- The frozen expansion added 30 new renders after reuse. Its controller took 132.84 s including 128.65 s in Blender. Including four full originals and the prior six patches, cumulative Blender wall time was 595.07 s. The four-seed audit took 15.27 s.
- The final diagnostic added eight renders in 39.99 s and took 51.51 s including checks. The cumulative Blender cost was **635.05 seconds across 428 rendered frames**. These counts exclude the earlier pilot, the old three-frame study, software development and human assessment. The model requested no human repair decisions. The coordinator set the policy between iterations.

## Reproduce on a Metal Mac

Use Python 3.11+ with Pillow and Blender 4.5. Set B to the executable, P to the unchanged pilot dolly project and R to an unused folder. This uses `meridian_run` for the full takes and the same Blender worker as the convergence check for selected frames. The controller reads no fourth-seed files to select times. Comparing a regenerated project to the recorded SHA requires the actual original file. A fresh build gets a new hash.

```sh
set -e
export PYTHONPATH="$PWD/src"
B="/Applications/Blender.app/Contents/MacOS/Blender"
P="$HOME/Leonardo-pilot/dolly/shot.blend"
R="$HOME/Leonardo-repair"
mkdir "$R"
for s in 37 193 811
do
  python -m experiments.meridian_run "$P" "$R/s$s" --blender "$B" --samples 192 --seed "$s" --gpu-denoise
done
python -m experiments.dial_patch "$R" "$P" --blender "$B"
python -m experiments.dial_union first "$R" "$P"
python -m experiments.meridian_run "$P" "$R/s1229" --blender "$B" --samples 192 --seed 1229 --gpu-denoise
python -m experiments.dial_union run "$R" "$P" --blender "$B"
python -m experiments.dial_union audit "$R" "$P"
# Only for a remaining defect with eligible unpatched neighbors
python -m experiments.dial_union refit "$R" "$P" --blender "$B"
python -m pytest -q tests/test_dial_score.py tests/test_dial_union.py
```

A hardware or software change may alter which frames fail. The expansion refuses a zero or excessive target count. Inspect all outcomes, including negative ones. The experiment never replaces the source renders. Revert the combined squash commit to remove the controller and receipts.
