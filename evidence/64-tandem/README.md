# Tandem · From constraints to an edited mechanism and verified movie

[Reversed-order measurements](pairs.json) · [Studio controls](../59-studio/README.md) · [Projected mesh support](../61-prism/README.md) · [Parallel verification](../58-duet/README.md)

**A fresh solve, editable project and four-second 1080p movie took 39.13–39.68 seconds on the original and 35.83–36.00 seconds on the reverse-drive edit.** All four new deliveries cleared the numerical thresholds. They beat the previous four-span method in both orders. These development clocks stop before independent scoring, review and selection. No tenfold qualification.

## Clocks on Apple M3 Pro

| Shot | Full frame | Fixed crop | Studio first | Tandem first measurement | Tandem repeat | Studio repeat |
|---|---:|---:|---:|---:|---:|---:|
| Original | 89.78 | 58.38 | 43.73 | 39.68 | 39.13 | 41.35 |
| Edit | 87.78 | 58.93 | 40.46 | 36.00 | 35.83 | 38.74 |

These are seconds for independently constructed projects using the same solved requests, camera animation, metal materials, moving lights and eight-sample Cycles settings. The first four-span Studio clocks predate the first Tandem runs. For the second comparison we started with Tandem and ran Studio immediately afterwards on each layout. Full-frame and fixed-crop runs are single earlier observations. Their ratios to the first Tandem measurements are 2.26× and 2.44× for native, 1.47× and 1.64× for fixed. Against four-span Studio the two observed reductions were 9.3% and 5.4% on the original, 11.0% and 7.5% on the edit. Neither the fastest accepted conventional production workflow nor human review has been measured. Small samples, background CPU activity and variable swap preclude precision claims.

## What the faster path does

Solve and build both mechanisms independently. Preserve the original save. Audit the train and generate the finite studio derivative. Project evaluated mesh hulls for every pose. Trace every supported surface at the original sampling settings while the rest of the film is known uniform sky. Optimize two image sizes for the shot. Stream guarded RGB frames to a lossless encoder while rendering, then run MP4 hashing, frame timestamp checks and RGB readback in parallel. Check the delivered products before child exit. The parent clock includes process startup, preparation, rendering, encoding, verification, file writes and exit. No hand editing. There is no frame reuse.

The original submits 30.59% of the film and the edit 27.58%. Verification alone took .49–.56 s. Parallel verification cannot explain most of the savings. These tests combine multiple changes. The full-frame tabletop close-up has no equivalent known exterior.

| Shot | Run | Minimum 16 × 16 SSIM | Worst temporal MAE | Peak code error | CPU s |
|---|---|---:|---:|---:|---:|
| Original | First | .98458 | .00342 | 18 | 28.22 |
| Original | Repeat | .98458 | .00342 | 18 | 28.02 |
| Edit | First | .98683 | .00281 | 16 | 25.28 |
| Edit | Repeat | .98683 | .00281 | 16 | 25.15 |

Each of the 384 Tandem exposures was compared with the corresponding full-frame Studio control. The four sets of 95 temporal transitions all passed. Lossless means the supplied RGB timeline survives archive decoding exactly. Pixel differences from the native rerender remain. Offline rechecks independently open each project in Blender, compare all observed wheel, camera and light transforms and projected boxes to the original control, reproject mesh support, replay the schedule, decode again with the older Stream verifier and assess the complete images. All deliveries carry unique project and build receipt identities. The saved stages use the same finite calibrated world. This does not establish convergence or visual acceptance.

## Reproduce

Use the [Studio instructions](../59-studio/README.md) for the eight initial runs and their audits in `$D/studio1` and `$D/studio1-audits`. Use Blender 4.5.18 LTS and arm64 Python 3.11 with Pillow on Apple Silicon. Set D to a new delivery directory, B to Blender and Y to Python. Run sequentially from the repository root. Keep all originals. Restore the four-span path by choosing Studio interval or use native for full film.

```sh
set -e
export PYTHONPATH=src
for s in original edit
do
  "$Y" -m experiments.tandem_run "$s" "$B" "$D/tandem1/tandem-$s"
done
for s in edit original
do
  "$Y" -m experiments.tandem_run "$s" "$B" "$D/tandem2/tandem-$s"
  "$Y" -m experiments.studio_run "$s" interval "$B" "$D/studio2/interval-$s"
done
"$Y" -m experiments.studio_audit "$D/studio2" "$D/studio2-audits" --blender "$B" --routes interval
for n in 1 2
do
  for s in original edit
  do
    arm="$D/tandem$n/tandem-$s"
    out="$D/tandem$n-audits/tandem-$s"
    mkdir -p "$out"
    "$B" -b --factory-startup --disable-autoexec "$arm/stage/interval.blend" \
      --python-exit-code 1 -P experiments/tandem_reopen.py -- "$arm" "$out/report.json" "$out/support.json"
  done
done
"$Y" -m experiments.tandem_repeat "$D/studio1" "$D/tandem1" "$D/studio2" "$D/tandem2" "$D/pairs.json"
python -m pytest -q tests/test_tandem.py
```

For the first comparison alone use `experiments.tandem_record` with Studio, Tandem and a new output path. Repeats receive no cached geometry or images. Verification uses each new build's own digests.
