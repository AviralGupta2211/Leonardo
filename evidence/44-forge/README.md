# Forge • a moving transmission under studio lights

[Metal frame 48](hero.png) · [Cycles 64 frame 48](reference.png) · [30 batches and six deliveries](study.json)

![Moving exposed gear train](hero.png)

## From the earlier critique to new geometry

The Alloy critique called out mounting, metallic sparkle and what looked like filled spokes. Forge builds a second assembly directly from the two public gear plans. Cut-through webs, concentric machined faces, chamfered teeth, shoulders, shafts, recesses, bearings, retainer hardware and the blue-black case are editable geometry. The original has 241,970 triangles across 24 instances. Rebuilding without the idler gives 169,662 across 18. The camera moves through a 59 mm perspective dolly. A rectangular key moves and changes energy alongside three fixed softboxes.

A separate Blender process checks the reopened mesh, shaft and bore dimensions, tooth positions and motion for 96 poses, then exports a measured plan. Independent planar profile checks and continuous separation bounds pass for both layouts. These are limited to the modeled tooth section. Bearing rotation is illustrative. This does not certify load-bearing performance, mechanical contact, every internal clearance or manufacturing tolerances.

[An early audit](early-audit.json) rejected the driver. The evaluated bevel expanded the shaft from .065 to .0650403 scene units. The new check keeps the nominal raw mesh test and compares the finished envelope against bore flats. It found .0003432 units of clearance there. Four early Metal preview batches (two sizes and two plans) were pointed at the previous assembly and discarded when project identities disagreed. The measured shots below come from new timed builds with linked hashes from source plan through project, audit, export and each batch.

**Framing finding.** The driver extends beyond the image on 18 original frames and two edited frames. Movement toward the output was planned. The crop is a limitation for an overview shot. Screen bounds are separate from the geometry check. No camera correction is included in these timings.

## Matched comparison

Apple M3 Pro, Blender 4.5.18 Metal, AgX Medium High Contrast, 1920 × 1080, 96 frames at 24 fps. Same projects, box filter and seed number 37. Different sampling laws. The persistent Cycles control uses adaptive sampling up to eight and GPU denoising. The two alternatives use the calibrated [Alloy](../43-alloy/README.md) signed detail method with OIDN and two or one secondary surfaces respectively.

| Shot | Render s | Sum s | Raw render / sum ratios | Mean frame SSIM | Worst 16 px block |
|---|---:|---:|---:|---:|---:|
| Original Cycles 8 | 113.76 | 124.45 | 1 / 1 | — | — |
| Movie 8 | 43.86 | 57.83 | 2.59 / 2.15 | .9753 | .110 |
| Sprint 4 | 26.40 | 40.22 | 4.31 / 3.09 | .9600 | −.626 |
| Edit Cycles 8 | 115.73 | 125.63 | 1 / 1 | — | — |
| Movie 8 | 44.79 | 57.39 | 2.58 / 2.19 | .9688 | −.141 |
| Sprint 4 | 26.79 | 39.65 | 4.32 / 3.17 | .9461 | −.435 |

**No qualified acceleration.** Against Cycles 8 the two Movie takes failed only the local .92 floor. Their maximum tile errors were .1255 and .1451 against .15. Sprint also failed that tile gate. All 384 alternative frames had at least one failing block. Temporal residual changes stayed below .020. The higher-sample probes use frames 1, 48 and 96. Even Cycles 4 and 8 fail local fidelity against the adaptive 64-sample controls. A fastest passing conventional pipeline remains unidentified.

Render time includes the driver through final PNG writes and hashes. The sum starts from a supplied plan. It adds timed construction, reopening, audit and lossless movie encoding, decoding and verification. Only the alternative pays for the triangle export and the full prior Alloy material calibration and shader generation per layout. Compilation, display setup assets, search, comparisons, creative review and viewing copies are excluded. Single observations, summed components, no end-to-end qualification. No manual modeling or frame touch-up during replay.

## Two blind tests

Two fresh AI judges saw only four shuffled panels each, with half-size full views and native center crops for frames 1 and 96. In the [renderer comparison](renderer.json) both selected R R L R. Cycles adaptive 64 won six of eight choices. Alloy 8 won on the last frame of the original. Judges preferred clear shaft transitions, continuous machining and crisp bevels. Both flagged overly dark cavities.

We raised sky radiance and reduced studio lamp powers while keeping the camera, geometry, animation and lamp poses fixed. The [measured levels](levels.json) on six Cycles 64 frames show pixels below luma 20 falling from 16.92% to 16.46% on average. Pixels above 244 fell from .72% to .47%. In a separate [lighting comparison](lighting.json) the two new judges selected R L L R and R R L R. The initial lighting won seven of eight choices. **Keep the initial lighting** and save the revision for research. The four pairs per test and correlated AI judgments cannot establish human preferences or motion quality.

## Repeat or undo

Follow [Alloy's prerequisites](../43-alloy/README.md) and run its replay first. From the repository root with PYTHON, BLENDER and OIDN set and fresh destinations, run

```sh
export PYTHONPATH="$PWD/src"
bash experiments/forge_replay.sh output/alloy-replay output/forge-replay
"$PYTHON" -m pytest -q tests/test_forge*.py
```

The second argument names a new folder. A sibling with suffix -lighting holds the relight panels. Replays create their own hashes and timings. The projects are fresh derivatives of two known plans. Neither is a surprise edit or an unfamiliar test. Revert this experimental squash to roll back. The Alloy renderer and earlier projects are unchanged.
