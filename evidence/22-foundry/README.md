# Editable shot compiler, blind study 3

**Two of six general requests passed. One of two optical requests passed transfer and matched 2×.** The successful shot featured a familiar mug. Transfer to a new subject class remains open. Its fully charged speed ratios were 3.57× procedural and 4.63× hybrid. Both variants count as one shot. Neither 10× nor 100× was achieved. There is no speed claim for moving subjects, parallax, lighting changes, deforming geometry or arbitrary Blender scenes.

[Turning mug](a-turn.mp4) · [Rubber ball on pale wood](e-impact.mp4) · [Direct mug](g-hybrid-direct.mp4) · [Optimized mug](g-hybrid-aperture.mp4) · [All receipts](ledger.json)

## Protocol and independence

The [frozen version](https://github.com/AviralGupta2211/Leonardo/commit/7a18cfd5b23362078cc3a4fbd64de6d25afd32e4) includes the [protocol](../../docs/TAKE_STUDY_3.md), search recipe, planner and evaluators. Two independent Codex authors then supplied the [general](general.json) and [optical](optics.json) panels. They had no implementation details, examples or prior requests. The [sealed revision](https://github.com/AviralGupta2211/Leonardo/commit/4ef24f2e44186b08b9b1ca5ffe624a2a40526573) added those files only. Both asset modes ran on every request. The previous general baseline used a separate export of [study 2](https://github.com/AviralGupta2211/Leonardo/tree/549da0940952cb374ea447a853bd1857b7d82d7d). No person or outside agent assisted a scored attempt.

The directions are new, but several subjects resemble earlier ones. In particular the yellow mug has the same finish and background as the second study, now with one horizontal shift. It is evidence of a different completed shot within a familiar setup. It does **not** prove generalization to an unfamiliar product class. The turning mug, desk lamp, bounce, grain and toppling sequence also revisit earlier motifs. No requests were replaced.

Two Codex reviewers per group independently examined randomized anonymous media. Each received six chronological sheets covering all 96 frames, five full-resolution stills, the request and its ordered criteria. A missed requirement or an inconclusive verdict by either reviewer vetoed acceptance. Technical review included the reopened scene, the 96-frame audit and the encoded movie. Human real-time viewing was not a gate. Reviewers share a model family. Their opinions may be correlated. DeepSeek and Kimi only advised on [retired material](development/README.md).

## What the camera method contributed

The compiler fixes a perspective viewpoint and moves the view across a static scene. One dense Cycles capture supplies the 96 exposures. A program search fitted a compact nonnegative spatial filter. Moment correction and edge-aware processing aim to keep edges centered and suppress errors. See the [algorithm and domain](../../docs/TAKE_APERTURE.md) and [independent search replay](../../docs/TAKE_APERTURE_CHECK.md).

Every mug candidate improved both mean measures over independent bilinear, same-source bilinear and linear weights with the same processing. All candidates replayed with identical PNG hashes. The maximum error in measured film displacement was below 0.00005 pixels. Each reviewer accepted every version and found comparable quality. **The prior adaptive method still won on both mean measures and the worst block in both variants.** Linear weights also had slightly better worst blocks than the compact filter. All controls met all pixel limits. The fitted weights show a small measured average gain over linear weights. There is no proven perceptual gain or general superiority. Each candidate has a distinct capture from its independent bilinear control.

The aluminum tin failed at planning in every arm. That includes conventional Cycles using the same scene generator. It did not produce a comparison.

[Watch direct](g-hybrid-direct.mp4) · [Watch optimized](g-hybrid-aperture.mp4) · [Procedural direct](g-procedural-direct.mp4) · [Procedural optimized](g-procedural-aperture.mp4) · [Votes and parity](optics-review.json)

| Group | Method | Luma MAE | Mean SSIM | Lowest block SSIM | All thresholds |
| --- | --- | ---: | ---: | ---: | --- |
| [g-hybrid](g-hybrid-comparison.json) | Compact aperture | 0.0015967 | 0.9942773 | 0.942378 | Pass |
| [g-hybrid](g-hybrid-comparison.json) | Independent bilinear | 0.0018110 | 0.9933272 | 0.927436 | Pass |
| [g-hybrid](g-hybrid-comparison.json) | Same-capture bilinear | 0.0018110 | 0.9933271 | 0.927436 | Pass |
| [g-hybrid](g-hybrid-comparison.json) | Linear weights, same processing | 0.0016562 | 0.9940065 | 0.945729 | Pass |
| [g-hybrid](g-hybrid-comparison.json) | Prior adaptive | 0.0015817 | 0.9943439 | 0.944210 | Pass |
| [g-procedural](g-procedural-comparison.json) | Compact aperture | 0.0015631 | 0.9943857 | 0.932455 | Pass |
| [g-procedural](g-procedural-comparison.json) | Independent bilinear | 0.0017768 | 0.9934655 | 0.931714 | Pass |
| [g-procedural](g-procedural-comparison.json) | Same-capture bilinear | 0.0017768 | 0.9934654 | 0.931714 | Pass |
| [g-procedural](g-procedural-comparison.json) | Linear weights, same processing | 0.0016215 | 0.9941227 | 0.935114 | Pass |
| [g-procedural](g-procedural-comparison.json) | Prior adaptive | 0.0015469 | 0.9944592 | 0.933872 | Pass |

## Six general requests

| Brief | New compiler | Previous compiler |
| --- | --- | --- |
| A · plum mug | Both passed. The handle starts hidden and emerges on the right around frame 42. Level, fixed camera. | Handle already visible and viewpoint too high. |
| B · desk lamp | Pool of light and camera move worked. [Shade appeared silver](b-missed-shade.mp4) despite yellow arms and base. | Stopped with missing behavior after previews. |
| C · wheat | Believable direction of bend and return. The golden foliage and oversized background shapes failed the green meadow and realism checks. | Blue-gray background, thin seed head and artificial leaves. |
| D · sunset | Unsupported at planning. | Unsupported at planning. |
| E · rubber ball | Both passed. The ball visibly compresses at frames 23–24 and recovers over pale wood. | Correct motion but darker brown wood. |
| F · three blocks | [Cubes slid](f-slide.mp4) across the table. The request required tall blocks to topple. | Same failure. |

The [new engine](general-runs.json) had two accepted briefs in both policies, compared with zero for the [previous engine](previous-runs.json). See [new votes](general-review.json) and [previous votes](previous-review.json). All 12 corresponding on and off plans were identical and only ran once each. No request activated the fitted recovery law. The two improvements reflect engineering shared by both policies. The exposure controller retained the initial projects when retrying. The [optical records](optics-runs.json) have no aliases.

## Recorded costs

| Batch | Attempts + aliases | Verified frames | Procedural s | Hybrid s | Controller s | Review upper bound s | Receipt upper bound s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| previous | 12 + 0 | 768 | 279.35 | 278.68 | 558.04 | 118 | 1 |
| general | 12 + 12 | 960 | 401.63 | 409.64 | 811.40 | 147 | 2 |
| optics | 12 + 0 | 576 | 305.30 | 419.39 | 724.73 | 71 | 1 |

The controller times include planning, startup, materials, builds, any retries, checks, encoding and failed attempts. The additional review intervals include preparation, dispatch and both reviewers. Review groups may overlap rendering. Receipt playback includes rereading all hashes and checking the Blender audit rows.

| Group | Shared review s | Pair checks upper bound s | Charged direct s | Charged candidate s | Matched ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| g-hybrid | 36 | 16 | 392.65 | 84.76 | 4.63× |
| g-procedural | 35 | 22 | 291.73 | 81.75 | 3.57× |
| h-hybrid | — | — | — | — | incomplete |
| h-procedural | — | — | — | — | incomplete |

The same entire review interval is charged to each compared arm. The candidate additionally pays all controller overhead for the optical batch, complete receipt playback and the entire external paired verification process including interpreter startup, temporary controls and serialization. Extra checks are rounded up with slack in [costs.json](costs.json). The bilinear ablation is an independent experiment whose cost is in the physical totals. The time difference mainly reflects reusing a single dense exposure. It cannot be attributed in full to the learned filter.

The three controllers used 2094.18 s for 36 physical attempts covering 48 policies. Twenty-four movies supplied 2,304 verified frames and 48 blind decisions. Search is charged separately at 11.54 s for the two 1,500-program fits and a timed replay of the directional screen. Dividing that amount by the observed end-to-end saving and rounding up gives one qualifying use in either mode. This estimate covers search alone compared with full Cycles. The time saving primarily comes from reusing the capture. It does not show payback relative to bilinear or the prior filter. Independent search verification, engineering and exploratory runs were additional work. The directional constants were selected during engineering. There is no claim of a fully autonomous research process.

## Discovery time receipts

The [first fit](aperture.json) used 3.945697792 s and [robust fit](robust.json) used 3.437778750 s. The [directional replay](stress-replay.json) used 4.156101417 s. The original screen did not retain timing. Its 40 rows, frame list and field order are identical to the timed replay. The total of 11.539577959 s rounds up to the recorded 11.54 s. The last component estimates the original screening time using this repeat. The speed comparison above uses actual per-shot timings independently of that estimate.

From the repository root, verify this calculation with

```sh
python - <<'PY'
import json, math
from pathlib import Path
root = Path("evidence/22-foundry")
def read(name):
    return json.loads((root / (name + ".json")).read_text())
replay = read("stress-replay")
screen_s = replay.pop("elapsed_s")
assert replay == read("stress") and len(replay["rows"]) == 40
seconds = read("aperture")["elapsed_s"] + read("robust")["elapsed_s"] + screen_s
assert math.ceil(100 * seconds) / 100 == read("costs")["search_s"]
PY
```

## Replay and limitations

One Mac with an M3 Pro and 18 GPU cores, Blender 4.5.18 LTS with Metal, arm64 Python 3.11.14, NumPy 2.2.6 and Pillow 12.2.0. All shots use 640 × 360, 24 fps and 96 frames. The general controllers use 16 samples per pixel. The optical controller uses 128. One physical trial per arm. GPU rendering is sequential. CPU work, revisions in a disposable export and reviews could overlap. Caches, background load and denoiser variation affect these times. Energy, engineering hours, additional supervisory work and the external reviewers' hardware time are unknown.

Execute the [protocol](../../docs/TAKE_STUDY_3.md) at the sealed revision. The direct project remains editable. Editing the subject or camera requires a fresh compatible capture or a conventional render. The optimized movie is reconstructed outside Blender. Digests identify the original local deliveries. Sampling, metadata, votes and wall time can differ on repetition. Only selected, checked movies are versioned here. All available projects and output films are in the local package.

To recompute every aggregate decision and cost from the records in this directory, run from the repository root with a fresh output location.

```sh
python -m experiments.take_ledger evidence/22-foundry > "$OUT/replayed.json"
diff -u evidence/22-foundry/ledger.json "$OUT/replayed.json"
```
