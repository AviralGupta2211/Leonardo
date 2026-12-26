# Can two independent references agree?

[Protocol before capture](https://github.com/AviralGupta2211/Leonardo/issues/169#issuecomment-8087684991) · [Measurements and source hashes](paired.json) · [Block statistics](moments.json)

**The reference is still unqualified.** Two independently seeded 1,024-sample images of
the original at frame 96 agreed on all 8,160 local blocks and passed all five spatial gates.
The edit failed on three adjacent blocks even with a frame SSIM of 0.99701. None of these
measurements replace the earlier references. No candidate or temporal score enters this
decision.

## Results in the original 16-pixel grid

Each entry counts locations below SSIM 0.92. The left column is the archived adaptive
cap of 64 samples per pixel. New runs disabled adaptive termination. The highest setting
was declared only for frame 96, conditional on any block failing at 256.

| Layout | Frame | Cap 64 | Fixed 256 | Fixed 1,024 |
|---|---:|---:|---:|---:|
| Original | 1 | 61 | 10 | unmeasured |
| Original | 48 | 97 | 17 | unmeasured |
| Original | 96 | 204 | 51 | 0 |
| Edit | 1 | 135 | 15 | unmeasured |
| Edit | 48 | 101 | 21 | unmeasured |
| Edit | 96 | 323 | 61 | 3 |

At 256, 762 old failures cleared and 16 new ones appeared. The count fell from 921 to 175
in 48,960 comparisons. On the two frame-96 poses alone, 112 at 256 fell to 3 at 1,024.
All three had failed at 256. On the edited frame they occupy x=704 through 719 and y=544
through 591. Their scores from top to bottom are 0.906544, 0.854183 and 0.871446.
No RGB tile exceeded the 0.15 limit in these within-setting pairs. Neither higher resolution
in samples nor a favorable average certifies the remaining locations.

**Why seed agreement alone is insufficient.** On frame 96 the 64 and 1,024 settings each
agree internally at 47 locations where *all four* cross-setting comparisons fail. A common
bias in both seeds can escape a within-setting test. Hypotheses include the denoiser and
sample-dependent reconstruction. These data cannot isolate a cause. For two independent
seeds per setting, half their displayed RGB MSE estimates within-setting variance. The mean
of four cross-setting MSEs minus both variances estimates squared separation of the means.
Keep negative estimates. The four cross pairs share the same images, so these are
descriptive results without an independence or confidence claim.

## Cost and boundaries

| Setting | Images | Sum of recorded batch times | Mean pair SSIM | Minimum block |
|---|---:|---:|---:|---:|
| Adaptive cap 64 | 12 | 56.73 s | .99105 | .62926 |
| Fixed 256 | 12 | 208.61 s | .99539 | .72551 |
| Fixed 1,024 | 4 | 260.66 s | .99728 | .85418 |

The fixed levels used Cycles on Apple M3 Pro Metal, 1920 × 1080, AgX Medium High Contrast,
box filtering, GPU Open Image Denoise and zero dither. Batches include setup. The two views
sampled at 1,024 are harder than the mean view. Old settings also differ in adaptivity.
These sums are costs of obtaining controls. No rendering or end-to-end speed credit.

## Independent offline replay

Run from a Python 3.11 checkout with project test dependencies.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_reference_iv.py tests/test_reference_witness.py
```

For edit 96 at 1,024 the [statistics file](moments.json) contains one row per block in
raster order. The bottom row has 128 pixels per block. Each record stores the sample
count, sums of the two 8-bit luma codes, sums of their squares and sum of their products.
[The replay](../../experiments/reference_witness.py) uses integer population covariance.
This reproduces all 8,160 SSIM values, the failing locations and the mean without the original
PNGs. The primary metric derives covariance through squared differences. The public moments
cannot independently recover RGB, validate the capture or rule out shared bias.

## Native replay

Use the retained [Forge](../44-forge/README.md) Hero and [Witness](../46-witness/README.md)
controls, matching Blender 4.5 and the stored design and scene hashes. Set `BLENDER` to
the executable. Use an empty new directory. Seed 4021 ran original then edit. Seed 6043 ran
edit then original. The escalation used the same order reversal. All new jobs were serial.

```sh
export PYTHONPATH=src
OUT="$PWD/output"
D="$OUT/reference-replay"
mkdir "$D"
capture_pair() {
  for shot in "$4" "$5"; do
    python -m experiments.alloy_control "$OUT/forge/hero/design" "$shot" "$D/$1-$2-$shot" \
      "$BLENDER" --height 1080 --frames "$3" --samples "$1" --seed "$2" --adaptive 0 || return 1
  done
}
capture_pair 256 4021 1,48,96 original edit
capture_pair 256 6043 1,48,96 edit original
python -m experiments.reference_iv "$D" "$OUT" "$D/first.json"
# Conditional on a failure in the first panel, as observed here
capture_pair 1024 8069 96 original edit
capture_pair 1024 10037 96 edit original
python -m experiments.reference_iv "$D" "$OUT" "$D/paired.json" --escalation
python -m experiments.reference_witness "$D" "$D/paired.json" "$D/moments.json"
```

Replaying both reports from the retained batches reproduced identical bytes. Rerendering
changes timings and can change PNG metadata. Keep raw images with local metadata private.
The [next prespecified panel](https://github.com/AviralGupta2211/Leonardo/issues/173)
uses a common 2,048 samples on all six views. Revert this isolated study to roll back.
