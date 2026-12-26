# Local reconstruction and light transport

**Deferred until the owner resumes after the weekly reset.** No timer or worker starts from
this plan. Check live capacity before resuming. Stop early enough to review and save results
within the owner's 90% total weekly Codex ceiling. The shared pilot has a lower admission
threshold. A project ceiling gives no permission to override a worker's limits.

## What should change?

At 16 samples, a brightness adjustment lowered mean squared error by 1.24 over the measured
pixels while raising it by 0.47 in the most persistent group. Within-block variation accounted
for 30.50 of its 37.86 squared code values of estimated repeatable error. The
[paired residual analysis](../evidence/189-residual/README.md) motivates two questions.
Which detail was present in the samples but lost during reconstruction? Which detail did
light transport fail to capture in the first place?

The [allocation experiment](../evidence/185-allocation/README.md) identifies **541 recurring
16 × 16 locations** in six 1080p views of one mechanical project. At each location, seeds
37 and 271 both miss the local luma SSIM floor of 0.92 at 4, 8 and 16 primary samples,
against both fixed 2,048-sample controls. A location can cover a partial row. Multiple
locations can describe a single visible problem. These are observations selected using the
answers, so they can diagnose a failure but cannot validate generalization.

## First controlled experiment

1. **Freeze the evaluator.** Reopen the original and edit at frames 1, 48 and 96. Preserve
   their hashes, 36 candidates, the 12 original controls, [block records](../evidence/185-allocation/blocks.json)
   and the exact display transform. Reproduce 541 of 48,956 eligible locations, keeping the
   four disputed blocks visible. Freeze a separate sensitivity report on the
   [4,096 pair](../evidence/186-uniform/README.md) over all 48,960 blocks. Do not redefine
   the 541 after changing controls. A disagreement changes confidence, never eligibility.
2. **Separate reconstruction from sampling.** Capture linear per-sample contributions, direct
   and indirect light, depth, normals, albedo, material and surface IDs, motion and visibility.
   Save identical paths for all reconstruction variants. Verify a replay through the original
   filter before comparing raw, current denoised, guide-disabled and edge-aware reconstructions.
   If original paths are unavailable, establish and disclose a fresh matched baseline.
3. **Test an edge-aware fit.** Reconstruct a local plane in linear radiance using nearby
   samples that agree in surface, depth and normal. Compare with a constant fit, a uniform
   blur and the current filter. At thin edges, separate coverage from surface brightness.
   Reject a poorly conditioned fit or insufficient support and use the original estimate.
   Include glossy recesses, gear teeth, dark contacts and both sides of a moving silhouette.
   Check texture loss and new halos even if the mean improves.
4. **Change transport alone.** Keep the filter fixed. Pair the fresh-only control with the
   [light proposal mixture](LEONARDO_IV_MATH.md) using an independent fresh component with
   full support. Recompute visibility and the full current density at the new shutter time.
   Invalidate on occlusion, identity, light, material, topology or camera discontinuity.
   Test a light switching off behind a blocker, a newly visible surface, a moving highlight
   and a constant emitter. Check linear bias against analytic or independently seeded controls.
5. **Combine only after separate tests.** Cross reconstruction, transport reuse and pilot-guided
   sampling in all eight configurations. Use the same sample budgets, then equal elapsed time.
   Keep the pilot cost and its fixed estimator weight. Predict refinement using only data
   available at render time. Never give the renderer the 541 coordinates or reference pixels.
   Count fixes, regressions, unchanged failures, uncertain comparisons and fallback costs.

For each variant report both seeds and each sample count, worst patch coordinates, the
persistent subset, its complement and the full frame. A fix clears the floor against both
controls on both seeds at the stated sample count. Show a separate count of locations that
clear all three counts. The goal is to clear every tracked location without adding failures.
Keep failures even if a later configuration succeeds. A control with invalid evidence earns
no pass.

## When a result can count

- **Evaluator and implementation stay separate.** Freeze a new development subject, fresh
  seeds, independent reference confirmation and a moving-light edit before tuning. Refit
  nothing on held-out results. Keep the six final unfamiliar briefs sealed.
- **Test the whole delivery.** Follow the [six quality checks](LEONARDO_IV_EVIDENCE.md#protect-the-quality-claim)
  over all 96 frames and 95 transitions at 1080p. Cover three moving and three fixed cameras,
  moving geometry, changing lighting, blind review and a surprise structural edit on each
  unfamiliar subject. Include tracking, editability and the actual brief in acceptance.
- **Time matched successes.** Use one machine and one timed job. Alternate order for at least
  three paired repeats, reporting cold and warm times, median, range, peak memory and human
  intervention. Count preparation, guide generation, tracing, transfers, denoising, retries,
  validation, encoding and review where they occur. Do not sum overlapping stages.
- **Require two separate ratios on each original.** Compare matched conventional rendering
  with candidate rendering and the fastest successful conventional delivery with candidate
  delivery. Each must reach 10× with the same quality gates. If conventional render time is
  R, conventional delivery is E and candidate non-render critical time is H, the render
  budget is at most `min(R/10, E/10 − H)` when those times add. A nonpositive budget sends
  work back to the rest of delivery. An unverified baseline or failed gate earns no ratio.
  Report edit time separately under the [original scoring rules](LEONARDO_III.md#scoring).

Use one issue per experiment with revision, switches, costs, raw evidence hashes, replay
steps, independent verdict and rollback. Keep originals immutable and make every new method
optional. Disable a failing method and reproduce the previous result before promotion. Record
only techniques that transfer to a withheld variation. Preserve failed attempts and leave
private media and sealed inputs outside GitHub.
