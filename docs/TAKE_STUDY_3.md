# Third independent shot study

## Fixed commitments

Retire all earlier panels, pilots, prototypes and disclosed development directions. Keep the [second protocol](TAKE_STUDY_2.md) with the changes below. Freeze this file, recipes, code, settings and evaluator before commissioning two new authors. The authors work independently with no access to the implementation, prior prompts or examples. Use their original words and all criteria. Require short single-action realistic 4-second requests at 640 × 360, 24 fps, without brands, people, text or copyrighted characters. Publish both authored panels before running them. No substitutions. Preserve incomplete results, bad inputs and all variants.

1. One author supplies six briefs, two each for products, natural scenes and physical interactions. Require a visible action, a defining look or setting and an explicit camera instruction. A blind reviewer can veto a take for any missed direction, even if the planner reports a complete plan. A passing enabled take from either asset source earns one point for that brief. Target four of six with all three groups represented.
2. The other author supplies two distinct, ordinary studio products on plain backgrounds. Each needs one material or color requirement and exactly **one** axis of view shift over the entire shot, G horizontal by 90 px and H vertical by 58 px. The author chooses the sign of each. The motion field denotes the direction of the view, so the subject moves oppositely. The viewpoint, illumination, focus and product are stationary. Ask for no precise landmarks. Compound travel is tested separately on retired inputs and excluded from the single-axis claims.
3. On general briefs compare the [previous frozen engine](https://github.com/AviralGupta2211/Leonardo/tree/549da0940952cb374ea447a853bd1857b7d82d7d) with discoveries on, then the new one with discoveries off and on. Preserve the existing equality test for aliases. Aliases earn no credit for incremental benefit. General discovery toggles only the eligible recovery function. New geometry, motion and material engineering is shared. All general attempts use 16 samples per pixel.
4. On the optical briefs render the same planned scene independently in direct, bilinear and [compact aperture](TAKE_APERTURE.md) modes at 128 samples per pixel. Keep the prior method as an additional same-capture control. Correct projection alone cannot rescue a rejected creative result. For combined transfer require both deliveries accepted, lower mean luma MAE and higher mean SSIM against both independent and identical-capture bilinear. For attribution to the discovered filter require both improvements also against linear weights in the identical nonlinear pipeline. Report gains and losses against the previous adaptive method separately.
5. Keep every [pixel threshold](TAKE_METRICS.md), the 900-second ceiling, both asset modes, fresh processes, offline operation, same Mac and no concurrent GPU jobs. No live model hints, outside changes or human corrections on scored attempts. The optional local model relay runs in a separate development experiment. Require successful technical checks, complete observation and two independent blind acceptances for all positive claims. Each reviewer gets randomly numbered media only, six sheets covering all 96 frames and five full-resolution frames from each take. Frame inspection is the prescribed review modality. A real-time human viewing is optional. For speed both judges must additionally confirm comparable quality.
6. Charge the outer wall time including any retry, input handling, building, rendering, audit, encoding and output. Charge the elapsed preparation and full shared review interval to both sides. The candidate also pays all controller overhead, numerical verification, reconstruction replay and receipt collection. Round additional verification charges upwards. Count distinct accepted shots at 2×, 10× and 100× using those inclusive times. Record physical totals and failure costs even on misses. Keep engineering, discovery, model experiments and unmeasured costs separate. Report the ratio of measured search time to savings per accepted use rounded up to a whole use, where defined.

## Execution

Use the environment and offline helper in [study 2](TAKE_STUDY_2.md). Set BASE to a clean export of the previous frozen source including its evidence dependencies. The three batches may run in any order on a single GPU. Use absolute paths and fresh outputs.

```sh
E="$PWD/evidence/22-foundry"
offline -m experiments.take_run "$E/optics.json" "$OUT/optics" --blender "$BLENDER" --modes direct bilinear aperture --sensor-samples 128
offline -m experiments.take_run "$E/general.json" "$OUT/general" --blender "$BLENDER" --modes off on
(
  cd "$BASE" || exit 1
  offline -m experiments.take_run "$E/general.json" "$OUT/previous" --blender "$BLENDER" --modes on
)
for group in general optics previous
do
  panel="$group"
  if test "$group" = previous
  then
    panel=general
  fi
  python -m experiments.take_record "$OUT/$group" "$E/$panel.json" "$OUT/$group-runs.json"
done
```

For each complete triple use `python -m experiments.take_pair "$ROOT-direct" "$ROOT-bilinear" "$ROOT-aperture" --aperture`, where ROOT ends in the brief and asset mode. Keep missing data explicit. Use [neutral review kits](TAKE_BLIND.md). Run `python -m experiments.take_ledger "$E"` to reproduce the public aggregate accounting from the recorded decisions and timings.
