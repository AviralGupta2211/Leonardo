# Relay • keep the intermediate films on the GPU

[All measurements](study.json) · [Two samples](rapid.png) · [Eight samples](quality.png) · [Conventional reference](../44-forge/reference.png)

![Eight-sample Relay preview at frame 48](quality.png)

## Raw throughput and failed qualification

Both [Forge](../44-forge/README.md) layouts run for 96 frames at 1920 × 1080 and 24 fps on the same M3 Pro. The ratios use the persistent Blender 4.5.18 Cycles Metal adaptive cap 8 runs from Forge. They include the whole render driver through PNGs and hashes. Preparation and verified lossless movies are in the second pair of columns.

| Shot | Render s | Raw ratio | Sum s | Raw ratio | Mean frame SSIM | Minimum block |
|---|---:|---:|---:|---:|---:|---:|
| Original Cycles 8 | 113.76 | 1 | 124.45 | 1 | — | — |
| Rapid 2 | 6.66 | 17.07 | 20.67 | 6.02 | .9306 | −.574 |
| Quality 8 | 30.43 | 3.74 | 44.15 | 2.82 | .9617 | −.012 |
| Edit Cycles 8 | 115.73 | 1 | 125.63 | 1 | — | — |
| Rapid 2 | 6.77 | 17.10 | 19.43 | 6.47 | .9125 | −.497 |
| Quality 8 | 31.21 | 3.71 | 43.72 | 2.87 | .9525 | −.232 |

**These are preview ratios. No quality-qualified speedup.** The .92 minimum block criterion failed on every one of 384 candidate frames. Rapid lost small reflections, showed sparkle and softened shadows. Both Rapid shots exceeded the .15 tile error limit. The edit also failed the mean-frame floor on at least one frame and reached .020088 temporal residual change against the .020 limit. Quality failed the tile test on the edit. No conventional pipeline was established as fastest passing. No change to production settings.

## Method and controls

Reuse the calibrated [Alloy](../43-alloy/README.md) path sampler, with a signed roughness difference. Four RGB float planes hold smooth radiance, signed detail, mean normal and a guide with forward depth, nominal roughness and a base-color brightness. Reconstruct a view-space point using the fixed 59 mm camera. Weight neighboring pixels by both distances to the local tangent planes, normal agreement, material similarity and a square-root color distance. This is an approximation at silhouettes. Use increasing spacings and two alternating buffers. Recombine signed detail and evaluate the same 65³ AgX table on the GPU. Only three bytes per pixel cross the output pipe. Previously three RGB float planes used 36 bytes per pixel. This reduces process traffic, with **more** GPU buffer storage. Two PNG writer threads overlap tracing.

The zero-filter diagnostic reconstructs four samples and compares display bytes against the unfiltered calibrated host conversion. A maximum of one code difference in 34–48 channels per frame occurred over six probes, out of 6,220,800 channels each. This check is limited to those views.

Rapid uses two samples, one secondary surface, four passes with spacings 1, 1, 2 and 4 and a biased magnitude cap on the signed term at half strength. Quality uses eight samples, two secondary surfaces, three passes with spacings 1, 2 and 4 and full signed detail. In the existing OIDN pipeline with eight samples, render times were 43.86 and 44.79 s with mean SSIM .9753 and .9688. Faster reconstruction costs visible detail. The raw 17× ratio also changes sample count, shading, path length and filter relative to Cycles.

### Filter selection

We evaluated 23 configurations plus the unfiltered host check per layout on frames 1, 48 and 96. The second round bounded residual spikes and widened the spatial filter. Mean SSIM versus adaptive 64 Cycles rose from .9248 / .9034 for the original two-sample tangent variant to .9340 / .9186 for four joint passes. A fifth joint pass reduced those means to .9216 / .9102. The full runs reuse these development frames. The planar-distance term alone was mixed across shots, so no claim of superiority for that term. All measurements are single batches with seed number 37. The two engines have different sampling sequences.

The component sum charges the same per-layout build, inspection, extraction and material preparation as Forge plus render and verified archive encoding and decoding. It excludes compiler, kernel generation, common display asset generation, selection, comparison, creative review and separate viewing copies. Offline verification reruns both the recorded Cycles and OIDN archive checks. No manual pixel edits or additional paid compute.

## Replay

Run Forge first using its documented prerequisites. Use the same PYTHON and OIDN environment and fresh destinations. The Relay script adds new folders under the replayed Forge hero directory.

```sh
export PYTHONPATH="$PWD/src"
bash experiments/relay_replay.sh output/alloy-replay output/forge-replay
"$PYTHON" -m pytest -q tests/test_relay*.py
```

Revert this scoped experiment to roll back. Existing Blender projects and the earlier executable stay intact.
