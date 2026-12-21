# Fusion · Guided denoising inside the Metal worker

[Probe ledger](study.json) · [Complete decoded movie comparisons](film.json) · [Build guide](../../experiments/fusion.md)

Guided reconstruction cut repeatable local failures from 4,630 to 1,557 at eight primary samples. **All 192 full-take frames still missed the worst-block floor.** The improvement in averages survives motion. The remaining defects block promotion.

## Method

Keep Relay's camera rays, sampled lighting and paired estimate of high-frequency material relief. Use Open Image Denoise on the smoother HDR component, then add back the signed detail and apply the original display transform. The private native worker shares buffers with the Metal filter on this machine. This removes the intermediate Python handoff. Compare color alone, albedo alone as a guide, albedo with normals, a separate four-ray guide footprint and the same footprint with the clean-input option. Grid variants pay for four extra closest-hit queries per pixel. They can still alias at thin edges.

| Filter | 2 samples | 4 samples | 8 samples |
|---|---:|---:|---:|
| Relay | 11,209 / .412 | 9,117 / .747 | 4,630 / 1.921 |
| Color | 7,530 / 1.020 | 4,974 / 1.257 | 1,688 / 2.442 |
| Albedo | 7,588 / 1.064 | 5,061 / 1.295 | 1,725 / 2.435 |
| Guided | 7,080 / 1.039 | 4,795 / 1.326 | 1,557 / 2.422 |
| Grid | 7,021 / 1.035 | 4,791 / 1.363 | 1,565 / 2.574 |
| Grid with clean inputs | 6,699 / 1.673 | 4,609 / 2.028 | 1,475 / 3.207 |

Each cell gives rejected blocks common to both agreeing independent Cycles controls and GPU seconds across the six 1080p exposures. The M3 Pro ran a single alternating order. The reported GPU interval includes worker synchronization and display. It cannot isolate kernel throughput. These counts are diagnostics. A lower count does not establish acceptance.

## Complete guided takes

We chose the sampled albedo and normal guides for a complete run because they retained most of the benefit of the grid without extra intersections. Both shots use eight samples, mode 2 and a fresh 96-frame trace. The reference for the full take is the frozen Cycles 8 render. Its own noise differs from the independent Cycles 64 diagnostic pair. Each movie was decoded and scored again outside its clock.

| Layout | Export to verified movie | Mean SSIM | Lowest block SSIM | Worst frame | Maximum temporal MAE | Failed frames |
|---|---:|---:|---:|---:|---:|---:|
| Original | 41.56 s | .9760 | .0106 | 53 | .01107 | 96 |
| Edit | 41.30 s | .9696 | −.2070 | 54 | .01200 | 96 |

The mean temporal residual is below .02 on every transition. The worst 16 × 16 areas are far below .92. The clocks include rendering from audited exports, reconstruction, lossless encoding and readback. They exclude compilation, scene construction, auditing, post-run scoring and review. For comparison, the [Dispatch](../50-dispatch/README.md) eight-sample Relay run averaged .9617 and .9525 with a different timing boundary. Do not divide those clocks to estimate acceleration.

## Replay

Use the same inputs as Signal and the installed Blender OIDN library. Choose a new destination. Keep the private build and saved inputs available. The probe recorder can recheck the same folder without `--render` using a new report path.

```sh
export PYTHONPATH=src
G=output/forge/hero
A=output/alloy
F=output/finish
D=output/fusion1
OIDN="$HOME/Applications/Blender.app/Contents/Resources/lib/libOpenImageDenoise.dylib"
"$Y" -m experiments.fusion_record "$G" "$A" "$F" "$OIDN" "$D" "$D.json" --render
for shot in original edit
do
  "$Y" -m experiments.stream_relay "$D/build" "$F" "$D/build/kernels/fusion.metal" \
    "$D/film-$shot" "$shot" --samples 8 --mode 2 --iterations 2
done
"$Y" -m experiments.fusion_film "$G" "$A" "$F" "$OIDN" "$D" "$D-film.json"
"$Y" -m pytest -q tests/test_fusion.py
```
