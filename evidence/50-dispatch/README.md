# Continuous time from a mechanical request to an editable project and verified movie

[Eight delivery receipts and decoded scores](study.json) · [Transport controls](../48-stream/README.md) · [Scoring contract](../../docs/LEONARDO_III.md)

**No quality-qualified speedup.** The fastest previews took 12.29 and 10.71 seconds on the M3 Pro. All 192 preview frames had a local failure. The four-sample conventional control also missed the local threshold on every frame. The eight-sample control passed the matched numerical test against an earlier eight-sample run. This test measures repeatability of the control, with the same seed. It cannot certify convergence or independent creative acceptance.

| Request | Route | Build, s | Clock, s | Mean SSIM | Worst 16 × 16 SSIM | Failed frames | Repeatable defects on three probes |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | Cycles 8 | 2.54 | 129.45 | .9999 | .9984 | 0 | 921 |
| Original | Cycles 4 | 3.01 | 104.04 | .9805 | .0103 | 96 | 1,590 |
| Original | Relay 8 | 3.20 | 36.51 | .9617 | −.0121 | 96 | 2,172 |
| Original | Relay 2 | 2.86 | 12.29 | .9306 | −.5737 | 96 | 5,124 |
| Edit | Cycles 8 | 2.77 | 134.91 | .9999 | .9985 | 0 | 1,491 |
| Edit | Cycles 4 | 2.28 | 104.00 | .9740 | −.2821 | 96 | 2,354 |
| Edit | Relay 8 | 2.25 | 35.87 | .9525 | −.2323 | 96 | 2,458 |
| Edit | Relay 2 | 2.20 | 10.71 | .9125 | −.4969 | 96 | 6,085 |

Each run starts from the same [ratio and packaging requirements](../../experiments/transmission/requests.json). The second request reverses the output direction while retaining the ratio. Both were known development requests. Each route builds independently. The project contains moving gears, an animated perspective camera, moving lights and an energy change. The original has 241,970 triangles and the revision has 169,662. No manual mesh or frame edits were needed.

## Timing and quality

A parent starts a new process for each delivery. One continuous wall clock charges interpreter startup, solving, two Blender launches for Relay or three for Cycles, project save, independent reopen, all 96 geometry checks, clearance certification, rendering, encoding, decoded RGB and PTS validation, receipt output and process exit. The worker checks solved geometry while Blender exports triangles in bulk for Relay. Cycles skips export, uses persistent Metal rendering, adaptive sampling, OIDN and sends each completed PNG to the same encoder while it renders the next frame. Relay uses the direct RGB handoff. The build column is included in the clock. CPU and peak resident memory are process accounting figures, excluding a separate measure of GPU memory. System swap varied. There is one run per cell without thermal control or a confidence interval.

Source generation, native compilation, the reusable radial material calibration and display table are installed prerequisites. Relay regenerates its shader using the existing calibration. The post-run comparisons, selection and creative reviews are outside these clocks. The benchmark still needs independently accepted deliveries including those activities, the Leonardo II comparison and unseen subjects. The raw Cycles 8 to Relay 2 time ratios of 10.53× and 12.60× fall to 8.46× and 9.71× using the faster Cycles 4 controls. None qualifies as the target.

The external verifier checks each fresh project, plan and measurement receipt against the frozen inputs. It also checks all exported poses, triangles and light data for the custom renderer. The movie is probed again, decoded, hashed and scored against the complete earlier Forge Cycles 8 sequence. The independent [Witness](../46-witness/README.md) controls at 64 samples test the three correlated frames 1, 48 and 96. The last column counts blocks where both controls agree and each rejects the candidate. These diagnostics do not replace any quality gate. The fast edit exceeded the temporal and mean frame thresholds too.

## Replay

Complete Witness first. Set the native Python, Blender, deployed Forge and Alloy paths as for that study. The third asset path is the AgX table directory. Keep the same paths for verification. Each output must be fresh.

```sh
export PYTHONPATH="$PWD/src"
H=output/forge-replay/hero
A=output/alloy-replay
D=output/dispatch-replay
mkdir "$D"
for route in rapid cycles8 cycles4 quality
do
    order="original edit"
    if test "$route" = cycles4; then order="edit original"; fi
    for shot in $order
    do
        "$PYTHON" -m experiments.dispatch_run "$shot" "$route" "$BLENDER" "$H" "$A" "$A" "$D/$route-$shot" || exit 1
    done
done
"$PYTHON" -m experiments.dispatch_record "$H" "$A" "$A" "$D" "$D/study.json" rapid cycles8 cycles4 quality
"$PYTHON" -m pytest -q tests/test_dispatch.py tests/test_rapidbuild*.py
```

For offline rechecking run the record command with a fresh result path. During development we moved final input validation just ahead of publication in the streaming sink. The earliest Rapid and Cycles 8 runs performed the same validation immediately after publication. All eight passed the final independent readback. A failed or interrupted run has no valid delivery receipt. Revert this squash commit to remove the harness. All source scenes and controls are preserved.
