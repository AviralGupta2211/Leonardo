# Catalog evaluation and transfer to a glazed vase

**The procedural vase passed at 2.998× after review and verification.** The same compact aperture that passed on the [horizontal mug](../22-foundry/) now passes a vertical shot on a different product. Count these as two distinct shots across studies. No single two-shot panel has had two successes. Both use the same highly constrained camera model. The hybrid vase failed one threshold and the mouse failed the creative brief. Neither 10× nor 100× was demonstrated.

[Procedural vase · direct](h-procedural-direct.mp4) · [candidate](h-procedural-aperture.mp4)

[Hybrid vase · direct](h-hybrid-direct.mp4) · [candidate](h-hybrid-aperture.mp4)

[Procedural mouse · direct](g-procedural-direct.mp4) · [candidate](g-procedural-aperture.mp4)

## Scope and commitments

The [protocol and inventory](../../docs/TAKE_STUDY_5.md) were [frozen](https://github.com/AviralGupta2211/Leonardo/tree/4c4c76317b61042ede3861472feeec1fea2ad793) before two independent Codex authors received separate catalog and format instructions. The exact [general](general.json) and [optical](optics.json) panels were [sealed](https://github.com/AviralGupta2211/Leonardo/tree/eb6ddd813095441fd552854195b1af670ceed074) before scoring. The authors independently chose a vase. The general commission asks for a rotating striped teal vase. Optics asks for a stationary, undecorated mustard vase. Keep this overlap explicit. No motion, look or solution was transferred from the general request. The optics panel ran first.

The catalog limits what subjects a client can request. These results cannot replace the [open-ended study](../23-field/) or establish arbitrary scene generation. New geometry was engineered by Codex agents after disclosure of the previous study. It includes reusable cross-section meshes for luggage and footwear, shaped cutlery, a drifting volume, a detaching drop and contact motion for a ring and a magnet. The [development movies and costs](development/) include the eight previous failures rebuilt separately. They receive no blind credit. No human revisions, model advice or outside engineering changes were applied to scored takes.

## Optical findings

Across [12 runs](optics-runs.json), eight independent blind Codex reviewers worked in pairs. Each inspected all 96 frames on sheets and five full-size frames for each of three shuffled, unlabeled variants. [All votes](optics-review.json) include the rejected mouse. Reviewers accepted the vase across all three methods and both asset paths. They found comparable quality. Minor angular contours remained visible. Both mouse variants had a black and silver scroll wheel despite the requested matching blue, a raised center seam and obvious faceting. A technically close reconstruction of the wrong object earns no transfer or speed credit.

The [unchanged method](../../docs/TAKE_APERTURE.md) reuses one dense exposure of a static scene under a pure view shift. The comparison uses 128 samples per pixel for every arm. All four reconstructions improved both mean error and similarity over independent bilinear, identical-source bilinear and linear weights inside the same pipeline. Only the vase earns transfer credit. The previous adaptive interpolator beat the new filter on both averages for both vase variants and lost both averages on both mouse variants. No universal advantage was found.

The hybrid vase's weakest block at frame 15 scored 0.86949 against a 0.92 floor. Its high mean similarity and the visual votes do not override this. The procedural vase reached 0.97015 in its weakest block. Pixel comparisons use source frames before video encoding. An editable Blender project by itself does not reapply the optimized reconstruction.

| Group | Method | Luma MAE | Mean SSIM | Lowest block SSIM | All thresholds |
| --- | --- | ---: | ---: | ---: | --- |
| [g-hybrid](g-hybrid-comparison.json) | Compact aperture | 0.0017635 | 0.9956036 | 0.971418 | Pass |
| [g-hybrid](g-hybrid-comparison.json) | Independent bilinear | 0.0021736 | 0.9944812 | 0.904235 | Miss |
| [g-hybrid](g-hybrid-comparison.json) | Same-capture bilinear | 0.0021736 | 0.9944811 | 0.904235 | Miss |
| [g-hybrid](g-hybrid-comparison.json) | Linear weights, same processing | 0.0019314 | 0.9951475 | 0.913564 | Miss |
| [g-hybrid](g-hybrid-comparison.json) | Prior adaptive | 0.0018122 | 0.9955324 | 0.946175 | Pass |
| [g-procedural](g-procedural-comparison.json) | Compact aperture | 0.0016372 | 0.9957044 | 0.983166 | Pass |
| [g-procedural](g-procedural-comparison.json) | Independent bilinear | 0.0020000 | 0.9946694 | 0.909344 | Miss |
| [g-procedural](g-procedural-comparison.json) | Same-capture bilinear | 0.0020000 | 0.9946692 | 0.909344 | Miss |
| [g-procedural](g-procedural-comparison.json) | Linear weights, same processing | 0.0017737 | 0.9952972 | 0.923385 | Pass |
| [g-procedural](g-procedural-comparison.json) | Prior adaptive | 0.0016600 | 0.9956705 | 0.949476 | Pass |
| [h-hybrid](h-hybrid-comparison.json) | Compact aperture | 0.0014123 | 0.9947936 | 0.869488 | Miss |
| [h-hybrid](h-hybrid-comparison.json) | Independent bilinear | 0.0016211 | 0.9939427 | 0.870726 | Miss |
| [h-hybrid](h-hybrid-comparison.json) | Same-capture bilinear | 0.0016211 | 0.9939427 | 0.870726 | Miss |
| [h-hybrid](h-hybrid-comparison.json) | Linear weights, same processing | 0.0014675 | 0.9945515 | 0.863126 | Miss |
| [h-hybrid](h-hybrid-comparison.json) | Prior adaptive | 0.0013997 | 0.9948561 | 0.893746 | Miss |
| [h-procedural](h-procedural-comparison.json) | Compact aperture | 0.0014507 | 0.9949206 | 0.970149 | Pass |
| [h-procedural](h-procedural-comparison.json) | Independent bilinear | 0.0016551 | 0.9941540 | 0.943601 | Pass |
| [h-procedural](h-procedural-comparison.json) | Same-capture bilinear | 0.0016551 | 0.9941540 | 0.943601 | Pass |
| [h-procedural](h-procedural-comparison.json) | Linear weights, same processing | 0.0015053 | 0.9947175 | 0.960683 | Pass |
| [h-procedural](h-procedural-comparison.json) | Prior adaptive | 0.0014388 | 0.9949826 | 0.962448 | Pass |

## General findings

**One of six** passed in the new engine under both policies and in the previous engine. The target of four briefs and three categories was missed. All 12 on and off pairs shared identical plans within this revision. The comparison provides no evidence of incremental benefit from the discovery toggle. The [previous](previous-runs.json) and [current](general-runs.json) versions each did their own physical work. See [previous decisions](previous-review.json) and [current decisions](general-review.json).

| Request | Outcome in both versions |
| --- | --- |
| [A · lipstick](a-procedural-off.mp4) | No visible slanted tip at the start. |
| B · rotating vase | Missing stripe. The frame checker rejected the apparently stationary result before review. |
| [C · poppy](c-hybrid-on.mp4) | The stem moves correctly. The meadow is too sharp and the camera moves closer. |
| [D · sunrise](d-procedural-on.mp4) | The disk rises all the way clear of the ridge. The ridge is too high. |
| [E · puck](e-procedural-off.mp4) | Missing rail, no rebound. |
| F · cube and foam, [procedural](f-procedural-on.mp4) and [hybrid](f-hybrid-off.mp4) | Both passed. The foam stays compressed under the resting cube. |

The new construction methods are most directly tested by the [retired requests](development/README.md) and [geometry tests](../../tests/test_take_forms.py). For instance, the previous compiler could not build the suitcase or rain boot. Both now have editable geometry, support multiple colors and orientations or poses, and produced full films. No independent acceptance is claimed for them.

## Recorded costs

| Batch | Attempts + aliases | Verified frames | Procedural s | Hybrid s | Controller s | Review upper bound s | Receipt upper bound s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| previous | 12 + 0 | 1152 | 513.21 | 512.03 | 1025.27 | 354 | 2 |
| general | 12 + 12 | 1152 | 525.18 | 536.68 | 1061.96 | 193 | 2 |
| optics | 12 + 0 | 1152 | 426.55 | 545.12 | 971.74 | 150 | 1 |

The controller times include planning, startup, materials, builds, any retries, checks, encoding and failed attempts. The additional review intervals include preparation, dispatch and both reviewers. Review groups may overlap rendering. Receipt playback includes rereading all hashes and checking the Blender audit rows.

| Group | Shared review s | Pair checks upper bound s | Charged direct s | Charged candidate s | Matched ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| g-hybrid | 38 | 10 | 276.06 | 72.66 | unqualified |
| g-procedural | 38 | 7 | 216.46 | 65.17 | unqualified |
| h-hybrid | 33 | 6 | 252.64 | 60.35 | unqualified |
| h-procedural | 41 | 7 | 210.23 | 70.12 | 2.998× |

The same entire review interval is charged to each compared arm. The candidate additionally pays all controller overhead for the optical batch, complete receipt playback and the entire external paired verification process including interpreter startup, temporary controls and serialization. Extra checks are rounded up with slack in [costs.json](costs.json). The bilinear ablation is an independent experiment whose cost is in the physical totals. The time difference mainly reflects reusing a single dense exposure. It cannot be attributed in full to the learned filter.

The three controllers together ran for 3058.97 s. A single procedural vase use saves 140.11 s under this accounting, enough to cover the [11.54 s discovery estimate](../22-foundry/README.md) in one use. The discovery estimate includes a timed replay of the original screening step. Neither this estimate nor the separate development work is charged to individual uses. Energy, external reviewer hardware time and total engineering effort are unknown. There was no paid inference or human intervention on the scored shots.

## Retrospective inspection experiment

For the hybrid vase, the compact method fell below the local similarity floor on one frame. The earlier adaptive method fell below it on three, linear weights on nine, and each bilinear control on thirteen. Could disagreement between two cheap reconstructions identify that frame without a reference?

The separate [diagnostic](../../experiments/take_disagreement.py) compares aperture with bilinear using only the candidate and its own dense capture. It ranks the frames by their lowest local SSIM and suggests five per movie, with earlier frames first for ties. It uses no direct frame to make this list. This experiment was designed after seeing the failure. No scored decisions, methods or timings were changed.

The [six diagnostic records](diagnostic/) cover both asset modes of the mug, mouse and vase. Of 576 frames, the direct comparisons showed just one violation of that threshold by the aperture method. Frame 15 of the hybrid vase, with its worst block at x = 320, y = 32, ranked **27th** by disagreement. All 30 suggestions missed that defect. This diagnostic is unsuitable as a replacement for full verification. The six recorded `wall_s` values sum to 15.242 s. They include candidate verification and reconstruction comparison. They exclude interpreter startup and writing the records.

## Reproduction

Use the [committed procedure](../../docs/TAKE_STUDY_5.md) and commands it references on an 18 GB Apple M3 Pro, Blender 4.5.18 LTS, arm64 CPython 3.11.14, NumPy 2.2.6 and Pillow 12.2.0. Use a fresh working directory for each renderer run. The same Mac produced every scored take using one GPU job at a time. The held reference engine is [e54ab2b](https://github.com/AviralGupta2211/Leonardo/tree/e54ab2b971bac5cefce0d44e4fe8ccb2853fe08e). Full projects, raw frames and neutral review folders remain local. Filenames in this directory match physical run identifiers. The 12 aliases have no second movie.

Reproduce the aggregate [ledger](ledger.json) and audit the post-study rankings with the final revision from the repository root. Use the recorded times and judgments. New GPU runs and reviewers can yield different decisions and costs.

```sh
E=evidence/24-range
python -m experiments.take_ledger "$E" | diff - "$E/ledger.json"
python - <<'PY'
import json
from pathlib import Path
from experiments.take_disagreement import prioritize
def read(p):
    return json.loads(p.read_text())
for path in sorted(Path("evidence/24-range/diagnostic").glob("*.json")):
    stage,name,letter,asset=path.stem.split("-")
    root=Path("evidence")/f"{stage}-{name}"
    stem=f"{letter}-{asset}"
    candidate=read(root/"optics-runs.json")["results"][stem+"-aperture"]
    data=read(path)
    assert all(data[k]==candidate[k] for k in ("movie","capture"))
    order=sorted(data["rows"],key=lambda r:r["min_block_ssim"])
    ranks={r["frame"]:i for i,r in enumerate(order,1)}
    assert prioritize(data["rows"])==data["inspect"]
    scores=read(root/(stem+"-comparison.json"))["aperture"]
    failed=[r["frame"] for r in scores["frame_metrics"] if r["min_block_ssim"]<0.92]
    print(path.stem,data["inspect"],failed,[ranks[n] for n in failed],round(data["wall_s"],4))
PY
```

To repeat the diagnostic on a newly rendered candidate, use its run directory.

```sh
python -m experiments.take_disagreement "$OUT/optics/h-hybrid-aperture"
```
