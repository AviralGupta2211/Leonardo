# Editable shot compiler, blind study 2

**1/6 accepted general briefs. No qualifying optical transfers or matched 2×, 10× or 100× results.** The red ball falling and rebounding off concrete passed in both asset modes. It earns one point. All four adaptive optical deliveries passed the numerical thresholds, but both product requests had a movement the compiler could not perform. We keep them as unsuccessful, out-of-protocol cases.

[Watch the accepted bounce](e-bounce.mp4) · [General panel](general.json) · [Previous engine](previous-runs.json) · [New engine](general-runs.json) · [Review decisions](general-review.json) · [Previous decisions](previous-review.json) · [Accounting](ledger.json)

## Independence and attribution

Freeze [ac54763](https://github.com/AviralGupta2211/Leonardo/commit/ac5476336ee33fdbf3d8bb233535c095fb2ff965) includes the [protocol](../../docs/TAKE_STUDY_2.md), discovery artifacts, compiler and evaluator. Two independent authors supplied fresh requests after that commit was public. They had no code, earlier prompts or engine vocabulary. The [sealed revision](https://github.com/AviralGupta2211/Leonardo/commit/549da0940952cb374ea447a853bd1857b7d82d7d) added only the two panels. All new-engine attempts used that implementation. The earlier baseline used a separate source export of [study 1](https://github.com/AviralGupta2211/Leonardo/tree/d2b16c3da2cc51d91761d838e88754898c8e7f5c). The eight development requests from the first panel earned no credit.

Two independent Codex reviewers per eligible group examined anonymously shuffled IDs, all 96 frames on six sheets and five full-resolution frames per take, with the original request and ordered criteria. Each reviewer had to accept technical execution, realism and every criterion. No human viewed in real time as a required step or edited a scored attempt. Measurement uses the frame sheets and stills. The preparation tool also verifies the movie. Subjective votes are not independent human opinions. DeepSeek and Kimi ran on the retired panel only. See the [additional model study](development/README.md) for the wrong-medium error and counterexamples.

The new general compiler ran both policies in both asset modes. All 12 policy pairs generated identical plans and shared the corresponding physical attempt once. Both policies pay that attempt's cost if considered individually. The automatically fitted foam recovery was never selected. No general improvement can be attributed to that discovery. The optical trials apply a different discovery, with explicit weight and processing controls.

## General results

| Brief | Frozen new compiler | Previous compiler |
| --- | --- | --- |
| A · lamp | The reopened scene had no evaluated change. Local switching was unhandled. | No supported subject. |
| B · mug | The green glaze and elevated view worked. The handle started in view. | The mug read as charcoal blue with the handle visible throughout. |
| C · daisy | The planner selected a meadow and flagged the missing individual flower. | Same missing variety plus an unresolved duration. |
| D · shoreline | The engine stopped after previews with foam and shoreline detail unresolved. | Same omissions plus an unresolved duration. |
| E · bounce | Both asset modes passed. Reviewers saw compression and one rebound. | Both passed, with an earlier first impact and a longer rest. |
| F · dominoes | Convincing collapse. The camera stayed still, and the wood was too dark. | Tracking worked. Both rejected the hybrid wood and split on the procedural wood, so neither passed. |

**Found during independent code review.** The new interaction matcher no longer recognized imperative forms such as “track alongside” or “follow a ball.” This regressed F relative to the earlier planner. The separate [post-run fix](https://github.com/AviralGupta2211/Leonardo/commit/a66da1f979976086e98fe8cb9dde87824d7254f9) restores those forms and covers explicit camera-lock precedence. The score and evidence above use the unchanged frozen matcher. Use the sealed revision to reproduce them.

## Optical results

The instructions to the second author described a horizontal move and then a vertical move without stating clearly enough that the moves belonged to different shots. Both [original briefs](optics.json) ask for **two consecutive moves**. Both also supply a horizontal sensor field. The frozen one-axis engine followed the field only. We kept every request, criterion, render and rejection. There is no valid single-axis transfer or matched-cost result from this panel.

In both asset modes all reviewers saw smooth travel and convincing materials. The mug moved left as the view shifted right. The dispenser moved right as the view shifted left. Neither view completed its second leg. Both reviewers also found a chrome pump in place of a matching one. Every direct versus adaptive pair was comparable. None of these films passed the complete brief. See the [votes](optics-review.json) and [run receipts](optics-runs.json).

| Subject and assets | Direct s | Bilinear s | Adaptive s | Luma MAE, bilinear → adaptive | Mean SSIM, bilinear → adaptive | Worst block, bilinear → adaptive |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Mug, procedural](g-procedural-comparison.json) | 275.70 | 25.26 | 23.69 | .001822 → .001598 | .993376 → .994347 | .95026 → .95163 |
| [Mug, hybrid](g-hybrid-comparison.json) | 336.05 | 27.56 | 32.97 | .001876 → .001651 | .993248 → .994240 | .95545 → .96329 |
| [Dispenser, procedural](h-procedural-comparison.json) | 291.53 | 27.75 | 27.74 | .001841 → .001560 | .993975 → .995005 | .92368 → .96329 |
| [Dispenser, hybrid](h-hybrid-comparison.json) | 376.66 | 31.85 | 30.94 | .001883 → .001608 | .993823 → .994898 | .91671 → .94730 |

Machine seconds include attempt startup. All 96 frames were compared before encoding losses. The adaptive method passed every pixel threshold in every row. All four rows also improved mean luma error and mean SSIM over bilinear from the identical capture, over the older learned table without adaptive treatment and over the same treatment with the learned weights replaced by linear ones. This last difference isolates a small contribution from the automatically selected weights. It does not establish how a viewer would value that difference.

| Subject and assets | Linear weights in adaptive pipeline, MAE / mean SSIM / floor | Separate plate-only diagnostic, MAE / mean SSIM / floor |
| --- | --- | --- |
| Mug, procedural | .001610 / .994284 / .95208 | .001632 / .994203 / .95297 |
| Mug, hybrid | .001663 / .994173 / .96292 | .001686 / .994080 / .96293 |
| Dispenser, procedural | .001603 / .994876 / .93041 | .001512 / .994983 / .97091 |
| Dispenser, hybrid | .001647 / .994769 / .91380 | .001564 / .994874 / .95121 |

The procedural mug's weakest block got slightly worse with learned weights than with the linear ablation. Its floor also trails the older learned method. Ordinary bilinear missed the 0.92 floor on two frames of the hybrid dispenser, including on the candidate capture. The linear ablation missed one. The alternative plate-only diagnostic lowered mean error on both dispensers and increased it on both mugs. It did not replace any take. The full tables include every frame's worst block and coordinates.

[Mug direct](g-procedural-direct.mp4) · [Mug adaptive](g-procedural-adaptive.mp4) · [Dispenser direct](h-hybrid-direct.mp4) · [Dispenser adaptive](h-hybrid-adaptive.mp4)

## Recorded costs

| Batch | Attempts + aliases | Verified frames | Procedural s | Hybrid s | Controller s | Review upper bound s | Receipt upper bound s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| previous | 12 + 0 | 576 | 239.86 | 250.14 | 490.01 | 99 | 1 |
| general | 12 + 12 | 576 | 241.45 | 270.76 | 512.26 | 96 | 1 |
| optics | 12 + 0 | 1152 | 671.67 | 836.03 | 1507.77 | 171 | 1 |

The controller times include planning, startup, materials, builds, any retries, checks, encoding and failed attempts. The additional review intervals include preparation, dispatch and both reviewers. Review groups may overlap rendering. Receipt playback includes rereading all hashes and checking the Blender audit rows.

| Group | Shared review s | Pair checks upper bound s | Charged direct s | Charged candidate s | Matched ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| g-hybrid | 41 | 18 | 377.05 | 93.04 | unqualified |
| g-procedural | 48 | 23 | 323.70 | 95.76 | unqualified |
| h-hybrid | 35 | 16 | 411.66 | 83.01 | unqualified |
| h-procedural | 47 | 17 | 338.53 | 92.81 | unqualified |

The same entire review interval is charged to each compared arm. The candidate additionally pays all controller overhead for the optical batch, complete receipt playback and the entire external paired verification process including interpreter startup, temporary controls and serialization. Extra checks are rounded up with slack in [costs.json](costs.json). The bilinear ablation is an independent experiment whose cost is in the physical totals. The time difference mainly reflects reusing a single dense exposure. It cannot be attributed in full to the learned filter.

All 36 physical attempts are accounted for across 48 policy runs. Twenty-four encoded movies supplied 2,304 verified frames. Machine time totaled 2,510.04 s across three controllers. The older fitted kernel took 1.825 s to discover. No shot qualified for a savings or break-even calculation. The large development budget and model jobs in [development](development/README.md) are separate from the scored runs.

## Scope and replay

One machine, one attempt per physical arm, Apple M3 Pro with 18 GPU cores, Blender 4.5.18 LTS using Metal, Python 3.11.14 arm64, NumPy 2.2.6, Pillow 12.2.0. All deliveries are four seconds at 24 fps and 640 × 360. The new general and previous control panels used 16 samples per pixel. The optical panel used 128 in all arms. Study 1 used 64. Absolute time and error differences between panels cannot isolate the algorithm change. No simultaneous GPU jobs. CPU-only work, engineering tests and independent reviews could overlap. Machine load varied. Warm caches, unmeasured energy, reviewer compute, engineering time and nonrepeatable denoiser noise limit interpretation.

Run the [generation commands](../../docs/TAKE_STUDY_2.md) from the sealed revision on a Mac with the pinned dependencies. Keep the two panels and the prior export unchanged. Use this PR's post-run ledger for a reproducible accounting check. Run `python -m experiments.take_record "$OUT/previous" "$E/general.json" "$OUT/previous-runs.json"` for the baseline and use the corresponding panel for each of the other two batches. Use the three take directories per complete optical group with `experiments.take_pair --adaptive`. The archived comparisons retain the original times. Each digest identifies a recorded output. Metadata, sampling noise, elapsed time and judges may differ on a repeat.

Reproduce the aggregate decisions and cost comparisons from the published observations without Blender using the repository root and Python 3.11 or later.

```sh
python -m experiments.take_ledger evidence/21-atelier > "$OUT/replayed.json"
diff -u evidence/21-atelier/ledger.json "$OUT/replayed.json"
```

The runner preserves each initial project before an exposure retry. Five original movies are included here as samples. Two further development movies, the fitting data and the [complete list of missed development blocks](development/missed-blocks.json) are available separately. The other editable projects and full local proof data remain on the workstation. These opt-in experiments do not replace the production engine.
