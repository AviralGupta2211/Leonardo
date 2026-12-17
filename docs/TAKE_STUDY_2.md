# Second independent shot study

The previous [public study](../evidence/20-studio/README.md) failed its three goals. Keep all eight previous cases, all variants and related development shots outside the new scores. This experiment evaluates whether improvements extend to fresh directions. Freeze this document, evaluator, compiler, optical method and discovery artifacts before asking independent authors.

## Inputs and claims

Two new authors working separately, with no code, examples, subject list or prior requests, supply original public English requests suitable for short CGI. Use simple single-action briefs, a visible look or environment and a camera instruction. Avoid complex numerical choreography. Save each original and its author criteria before execution. No replacements or manual completion. Share the subjects only after the freeze.

1. General coverage uses six short directions, two products, two natural subjects or environments and two physical interactions. Count an enabled brief once if either asset path passes independent technical and creative checks. Target four, with all categories represented. Compare the previous frozen compiler at `d2b16c3da2cc51d91761d838e88754898c8e7f5c` in enabled mode, then this version with discovery off and on. Run all paths at 16 samples per pixel. Only alias exactly equal plans within a revision. No automatic comparison credit from identical plans.
2. The two new optical subjects must be distinct everyday studio products. A smooth horizontal or vertical field shift is the only movement. Keep a fixed center and a static set, as in [the first study](TAKE_STUDY.md). Each brief specifies one dominant material or finish and a studio setting. The harness supplies a 90-pixel horizontal or 58-pixel vertical move. Increase Cycles samples per pixel to 128 equally in all arms to control noise near glossy boundaries. This is a different workload from study 1, so absolute times across studies cannot be attributed to the new algorithm.
3. Within each asset mode compare full Cycles against one denser capture with ordinary bilinear reconstruction and a separately rendered capture with the [adaptive reconstruction](TAKE_ADAPTIVE.md). The latter includes the frozen learned table. Retain direct, disabled and enabled movies. The [experimental four-exposure method](TAKE_PHASE.md) lost on development data and is excluded from this comparison. No per-shot choice of method.

The [same gates and cost rules](TAKE_STUDY.md) apply, including 96 rendered frames, 640 × 360 at 24 fps, a 900-second attempt ceiling, both asset modes, fresh processes, no network and no concurrent GPU work. A repeated frame, missed requirement, incomplete observation, technical defect or inconclusive review disqualifies a shot. Use two independent blinded AI reviewers per group of takes. Each must inspect every frame via the six sheets and five full-resolution stills. Record individual criteria, realism, technical judgment and pairwise quality. The external models run in separate experiments. They have no acceptance authority and do not see these requests before the scores are sealed.

## Transfer and cost

Use `experiments.take_pair --adaptive` and report all nonpassing pixels. Require direct and adaptive acceptance by both judges plus lower mean luma MAE and higher mean SSIM on the full timeline against ordinary bilinear both on an independently captured plate and on the same capture. Count this as transfer of the combined technique. For specific attribution to the automatically discovered table also require both improvements over the **identical** adaptive pipeline using linear weights. Compare separately with the earlier learned method on that same plate to measure the benefit of the extra processing. Report all component losses. Run the [plate-only variant](TAKE_CONSENSUS.md) on the same pixels as an additional diagnostic. Its results cannot substitute for the primary candidate. Count at most two distinct shots.

A speed claim requires both direct and adaptive deliveries to be accepted, comparable by both judges and within every previous [pixel limit](TAKE_METRICS.md). Count ≥2×, ≥10× and ≥100× only on distinct qualifying directions. Include all runs in the cost ledger. Charge the full blinded preparation and elapsed review upper bound to each arm. Additionally charge all common setup, paired numerical verification and receipt playback to the candidate. Measure wall time with subprocess startup. Provide machine times even on failure and report unmeasured engineering, energy and remote judge compute separately. No claims for the bilinear control, partial deliveries or interim previews.

## Commands

Use the pinned environment described in study 1. BASE is an unmodified source export of the previous sealed revision, including its corresponding src, experiments and evidence files. OUT, BLENDER and BASE must be absolute paths. Run these steps from the new checkout with fresh destinations and a Python executable on PATH.

```sh
E="$PWD/evidence/21-atelier"
offline() {
  sandbox-exec -p '(version 1)(allow default)(deny network*)' env PYTHONPATH="$PWD/src" python "$@"
}
(
  cd "$BASE" || exit 1
  offline -m experiments.take_run "$E/general.json" "$OUT/previous" --blender "$BLENDER" --modes on
)
offline -m experiments.take_run "$E/general.json" "$OUT/general" --blender "$BLENDER" --modes off on
offline -m experiments.take_run "$E/optics.json" "$OUT/optics" --blender "$BLENDER" --modes direct bilinear adaptive --sensor-samples 128
```

The three batches may be ordered differently. For a complete triple use `python -m experiments.take_pair "$ROOT-direct" "$ROOT-bilinear" "$ROOT-adaptive" --adaptive` where ROOT ends with the brief ID and asset mode. Collect receipts with `python -m experiments.take_record STUDY_DIR PANEL_JSON NEW_RECEIPT`. Inspect the separate [blind review protocol](TAKE_BLIND.md).
