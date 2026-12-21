# Aster · A moving optical diaphragm

![Aster, frame 48, RGB decoded from the selective movie](aster.png)

[Full measurements](film.json) · [Three-frame pilots](pilot.json) · [Selective rendering method](../56-window/README.md)

The four-span crop translated from the transmission to an independently modeled diaphragm. Both 96-frame shots passed the existing image and temporal gates. For the nine-leaf project the fastest control was the whole frame. For the twelve-leaf edit it was a single fixed crop. **The observed savings against those controls were 34.37 s and 29.79 s** per four-second film at 1920 × 1080 and 24 fps.

| Project | Native s | Fixed s | Four spans s | Ratio vs faster control | Lowest local SSIM | Peak temporal MAE | Peak channel error / 255 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nine leaves | 92.258 | 92.435 | 57.887 | 1.59× | .98664 | .00293 | 32 |
| Twelve leaves | 92.064 | 88.438 | 58.651 | 1.51× | .98736 | .00295 | 22 |

The last three columns compare the four-span result to its full native take. The fixed crop submitted 95.42% of film pixels. Four size runs with 20 border runs submitted 52.95%. There are six verified lossless RGB archives and 576 rendered frames. Each movie contains 96 distinct RGB hashes. Each archive decodes exactly to its submitted frames. The crop changes denoising context and reconstructed sky. There are pixel differences against native, including interior outliers. No frame was interpolated or carried over. The quantitative match to this sampled control cannot establish perceptual parity.

## Scope

This development scene has 132 radial grip ribs across 144 nominal positions, shingled leaves, pivots and a rotating slotted cam. Changing the recipe rebuilds the mechanism from 37 to 43 meshes. The iris opens through the shot while the housing turns, the perspective camera shifts and tilts, and the key changes position and power. The rear optic is an opaque coated surface. It does not model refractive transport. This is a procedural visual mechanism with an evaluated pose audit. Manufacturing clearance and lens design are outside the test. The [original](original-journals.json) and [edit](edit-journals.json) also passed a separate read-only check of all 2,016 journal origins on the preserved stages. The stage uses a finite receiver and uniform world. The reference includes the same stage. No object, light, shadow or reflection was dropped inside the support.

Each film clock begins with the saved stage and includes planning, Cycles rendering, RGB reconstruction, lossless encoding and decoded verification. Separate generation and Blender reopen clocks were 1.015 s and .970 s. These clocks cannot be combined into a continuous delivery measurement. Quality analysis and optional review were offline. One observation per cell on Apple M3 Pro, AC power, background CPU activity. No generalization, sealed test or tenfold claim.

## Replay

Set B to Blender 4.5.18 LTS with Metal, Y to arm64 Python 3.11 with Pillow. Install FFmpeg and ffprobe with libx264rgb. Run at the repository root in a new directory. Preserve the saved stages. For rollback choose native throughout.

```sh
set -e
export PYTHONPATH=src BLENDER="$B"
R=output/iris1
mkdir -p "$R"
for s in original edit
do
  "$Y" -m experiments.iris_run "$s" "$R/$s/stage"
done
for s in original edit
do
  for m in native interval
  do
    "$Y" -m experiments.window_run "$R/$s/stage" "$R/$s/pilot-$m" "$m" --transport tga
  done
done
"$Y" -m experiments.iris_record "$R" "$R-pilot.json"
for arm in original-native original-interval edit-interval edit-native original-fixed edit-fixed
do
  s=${arm%-*}
  m=${arm#*-}
  "$Y" -m experiments.window_run "$R/$s/stage" "$R/$s/film-$m" "$m" --transport tga --frames full
done
"$Y" -m experiments.iris_record "$R" "$R-film.json" --full
for s in original edit
do
  "$B" -b --factory-startup --disable-autoexec "$R/$s/stage/interval.blend" \
    --python-exit-code 1 -P experiments/iris_journals.py -- "$s" "$R/$s/journals.json"
done
python -m pytest -q tests/test_iris*.py
```

Full comparison exits with an error after writing evidence if any numerical check fails. Builds produce different file hashes. Verify each bundle against its own receipts. The controlled settings here use eight samples, seed 37, adaptive .05, high-quality guided OIDN, AgX and an undithered box filter.
