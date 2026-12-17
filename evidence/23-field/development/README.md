# Development before the fourth study

All examples come from the [third panel](../../22-foundry/README.md) after its measurements. They contributed no new blind scores. These development runs are separate from the costs of the fourth study.

## Can verification run faster without changing scores?

Each check started a new Python interpreter and performed all original input, audit, comparison and candidate replay checks. Callers run the independent controls on a bounded three-thread pool while the main thread reconstructs the delivered PNGs. The verifier waits for every result and propagates exceptions. Control images never share output folders. Process CPU counters inside overlapping checks are not additive.

| Retired mug | Mean serial | Mean concurrent | Ratio |
| --- | ---: | ---: | ---: |
| [Procedural](g-procedural.json) | 15.505 s | 6.545 s | 2.37× |
| [Hybrid](g-hybrid.json) | 13.438 s | 6.527 s | 2.06× |

Run order was serial, concurrent, concurrent, serial. Each non-timing field, including every frame metric, matched the original. The two original file hashes match [procedural](../../22-foundry/g-procedural-comparison.json) and [hybrid](../../22-foundry/g-hybrid-comparison.json). Background work including rendering of other shots could overlap these CPU repetitions. This times the verifier alone. The third study retained the cost of the original one. For reproduction use [the fourth protocol](../../../docs/TAKE_STUDY_4.md) with local raw takes. If rendering new frames, create a corresponding reference receipt with the previous revision first.

## Direction-specific repairs

- Preserve a painted shell when a client describes a lamp with a metal shade. Named materials and explicit shade colors override the inherited body color. A Blender material test checks the color and metallic inputs together.
- Build a field behind the grain with a rising surface and approximately 12,500 individual blades. The foreground and meadow have separate color controls. The earlier oversized amber forms were copies of a generic foliage background using foreground materials.
- Use the terrain profile to move the sun relative to the visible horizon. An explicit initial tangent instruction places the bottom of the disc at first contact on a stationary view. The sampled skyline and occlusion are approximate. The color of the entire sky has no calibrated acceptance test.
- Parse rows named after their members and resolve definite references to individual blocks. The retired three-block request now creates successive rotations instead of slider collisions.
- Build formed metal shells with rolled rims and a separate lid. A first pass made the tin too tall. The [revised proportions](h-tin.mp4) distinguish a low container from a low camera. The new experimental product models also include lenses and rings.

| Work | Original development pass | Final development pass |
| --- | ---: | ---: |
| Six sets of three general previews | [34.67 s](general.json) | [34.09 s](general-final.json) |
| Two complete procedural aperture movies | [34.53 s](optics.json) | [32.58 s](optics-final.json) |

The intermediate implementation was a scratch build and is not separately versioned. The final revision changes the sun's initial placement and color and the tin's proportions. Use the [study 3 environment](../../../docs/TAKE_STUDY_3.md), fresh paths, and a shell with the pinned Python. The procedural probes use reduced preview settings. These optical development movies use 64 samples per pixel. The scored comparison uses 128.

```sh
E="$PWD/evidence/22-foundry"
offline -m experiments.take_run "$E/general.json" "$OUT/recheck-general" --blender "$BLENDER" --assets procedural --modes probe
offline -m experiments.take_run "$E/optics.json" "$OUT/recheck-optics" --blender "$BLENDER" --assets procedural --modes aperture
python -m experiments.take_record "$OUT/recheck-general" "$E/general.json" "$OUT/general-final.json"
python -m experiments.take_record "$OUT/recheck-optics" "$E/optics.json" "$OUT/optics-final.json"
```

## Two local models judging specific observable properties

Codex supplied five [pairs of property descriptions](descriptions.json) from earlier reviews. DeepSeek selects the requested property from the brief. Separately, Kimi sees only each image and the two descriptions. The controller matches their choices. Each gets both orders. A consistent answer must flip labels. Otherwise the controller abstains. A second policy asks about each property separately with Yes and No options. If those answers differ they can resolve an order-sensitive image decision. A contradiction to an already stable result forces abstention. Two identical yes/no answers carry no tie-breaking information. Text disagreements still veto a decision. Both models run locally under the [same provenance checks](../../18-models), sequentially on Metal.

| Pass | Correct | Wrong | Abstain | DeepSeek | Kimi |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Both orders](attributes.json) | 8 | 0 | 2 | 9.80 s | 12.36 s |
| [Add separate yes/no questions to the same image model](cross.json) | 10 | 0 | 0 | 10.19 s | 14.43 s |
| [Repeat with a second rendering of the revisions](repeat.json) | 10 | 0 | 0 | 8.96 s | 14.28 s |

The controller should flag only the three original failures B (silver shade), C (amber background) and F (blocks standing). Cases A and E, and all five revisions, meet the selected static properties. A constant “match” achieves 7/10. The first pass abstained on E original and F revised. The additional policy was designed after seeing those abstentions. All ten images were checked against their descriptions by the builder. This is a retrospective, narrow diagnostic with manually prepared alternatives. A correct property does not establish a correct shot or identify the mechanism that caused an error. The two Kimi queries are correlated. There is no claim on an independent unseen sample, full motion, or model-authored repairs.

Use the verified local model parent directory as MODELS. Set ORIGINAL to the third study's original general output and use the revised output above. The measurements include model verification through response processing, excluding final result serialization and outer interpreter startup. PNG metadata or rendering noise may change the input digests. Keep local paths private.

```sh
D="$PWD/evidence/23-field/development"
offline -m experiments.take_attributes "$MODELS" "$E/general.json" "$D/descriptions.json" "$ORIGINAL" "$OUT/recheck-general" "$OUT/orders.json"
offline -m experiments.take_attributes "$MODELS" "$E/general.json" "$D/descriptions.json" "$ORIGINAL" "$OUT/recheck-general" "$OUT/cross.json" --cross-check
```
