# Editable shot compiler, fourth blind study

**Zero of six general requests passed in either engine. Neither of the two optical requests produced a render.** No transfer, matched speed ratio or search payback can be claimed. Choosing different subjects exposed a limitation of the available scene vocabulary. The earlier [matched mug result](../22-foundry/README.md) is specific to a narrow production setting.

[General requests](general.json) · [Optical requests](optics.json) · [Full accounting](ledger.json) · [Unsuccessful summit movie](d-summit.mp4) · [Development experiments](development/README.md)

## What happened

| Direction | Both current and previous general engines |
| --- | --- |
| A · suitcase | No plan for a telescoping handle on wheeled luggage. |
| B · sneaker | No plan for canvas footwear with laces and a rotating toe. |
| C · icicle | Both modes produced editable projects but mapped the request to ripples, treating growth as plant growth. The unresolved direction stopped both after previews. |
| D · mountain | A full snow scene rendered. The shot was wide, the summit was off-center and no moving cloud hid the peak. Reviewers also found the snow and terrain artificial. |
| E · magnet | No supported interaction for attraction of a paper clip. |
| F · ring and peg | No plan for a thick wooden ring falling onto a stand. |

The [general](general-runs.json) and [previous](previous-runs.json) records include 24 physical attempts. The two general policies produced exactly the same plans, sharing 12 physical runs. Neither policy selected the recovery law. The [current judges](general-review.json) and [previous judges](previous-review.json) rejected all four mountain films. Each group used two independent Codex reviewers, different randomized media folders, six sheets spanning every frame and five full-size stills per take. They saw only anonymous media and the original directions and criteria. Their opinions may be correlated. There were no human edits to a scored take.

G asked for a rain boot in profile and H a fork viewed from above. Neither was supported. The [12 optical attempts](optics-runs.json) include all combinations of these two directions, both asset paths and three rendering methods. Every attempt stopped during planning, before capture. There are no comparison files or [optical votes](optics-review.json). The [verifier experiment](development/README.md) used retired shots only. Its speed measurements apply to verification alone. The compact filter remains unchanged.

## Independence

The [freeze](https://github.com/AviralGupta2211/Leonardo/commit/c9856398ac1fadb85c94819a90c131c9fd159cd4) includes the [protocol and exclusion list](../../docs/TAKE_STUDY_4.md). Two independent authors working separately without file access, examples or implementation hints supplied the new requests. Their instructions excluded earlier main subjects. The [sealed version](https://github.com/AviralGupta2211/Leonardo/commit/e54ab2b971bac5cefce0d44e4fe8ccb2853fe08e) added only those panels. No substitutions. The boot and sneaker are both footwear, but distinct products. The previous general engine was a clean export of [study 3](https://github.com/AviralGupta2211/Leonardo/tree/4ef24f2e44186b08b9b1ca5ffe624a2a40526573). DeepSeek and Kimi worked on [earlier cases](development/README.md) and had no role in scoring or repairing these attempts.

## Recorded costs

| Batch | Attempts + aliases | Verified frames | Procedural s | Hybrid s | Controller s | Review upper bound s | Receipt upper bound s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| previous | 12 + 0 | 192 | 118.01 | 120.14 | 238.16 | 37 | 1 |
| general | 12 + 12 | 192 | 122.53 | 123.73 | 246.31 | 36 | 1 |
| optics | 12 + 0 | 0 | 0.51 | 0.46 | 1.03 | 0 | 1 |

The controller times include planning, startup, materials, builds, any retries, checks, encoding and failed attempts. The additional review intervals include preparation, dispatch and both reviewers. Review groups may overlap rendering. Receipt playback includes rereading all hashes and checking the Blender audit rows.

| Group | Shared review s | Pair checks upper bound s | Charged direct s | Charged candidate s | Matched ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| g-hybrid | — | — | — | — | incomplete |
| g-procedural | — | — | — | — | incomplete |
| h-hybrid | — | — | — | — | incomplete |
| h-procedural | — | — | — | — | incomplete |

No eligible pair incurred a comparison charge. The [cost file](costs.json) retains the inherited 11.54 s search estimate from [study 3](../22-foundry/README.md). There was no new fitting. The three controllers took 485.51 s for 36 physical attempts covering 48 policy results. Only four movies completed, with 384 verified frames and eight blind decisions. Eight projects were built, four of them preview only. CPU tests and engineering could overlap single-GPU rendering. Hardware energy, development labor and reviewer compute are unknown. The extra receipt times are conservative rounded charges.

## Correction after scoring

Independent review identified a product recognition regression. A direction such as “Use a 50mm lens” could make the planner replace the intended subject with the lens itself. The follow-up change excludes capture instructions from subject identification and tests standalone lens products, cameras and five affected product types. This does not implement arbitrary focal length instructions. The frozen trial and its scores are unchanged. Use the sealed revision for the original measurements.

## Replay

Use the [fourth protocol](../../docs/TAKE_STUDY_4.md) from the sealed version. Inputs are the two JSON panels here. Apple M3 Pro with 18 GPU cores, Blender 4.5.18 LTS on Metal, Python 3.11.14 arm64, NumPy 2.2.6 and Pillow 12.2.0. Both general controllers requested 16 samples per pixel. Optics requested 128. Target 640 × 360 at 24 fps for four seconds. The local package includes all editable projects, previews where available and complete films. Output digests, wall times and reviewer decisions can vary on repetition. From the repository root, replay the aggregate results without rendering.

```sh
python -m experiments.take_ledger evidence/23-field > "$OUT/replay.json"
diff -u evidence/23-field/ledger.json "$OUT/replay.json"
```
