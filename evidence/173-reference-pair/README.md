# How stable are two renders of the same view?

The [declared test](https://github.com/AviralGupta2211/Leonardo/issues/173) failed at
2,048 fixed samples per pixel. The prespecified follow-up cleared all three selected
views at 4,096. The other three views are outside that follow-up. Neither test selects
a production reference or qualifies a candidate.

## Results

All six poses use the Hero camera at 1920 × 1080. Each pair compares two seeds.
Within each pose the table shows the lowest 16 × 16 luma SSIM among 8,160 blocks.
The floor is 0.92. A block on the final row has 128 pixels. Indices start at zero.

| View | Frame | Minimum at 2,048 | Failed indices | Minimum at 4,096 |
|---|---:|---:|---|---:|
| Original | 1 | 0.897212 | 5599 | 0.943178 |
| Original | 48 | 0.919950 | 2784 | 0.959936 |
| Original | 96 | 0.969530 | None | Outside subset |
| Edit | 1 | 0.934294 | None | Outside subset |
| Edit | 48 | 0.953344 | None | Outside subset |
| Edit | 96 | 0.913326 | 4244, 4364 | 0.931952 |

Of the 175 failing locations at fixed 256, 171 cleared at 2,048. Four remained
across 48,960 blocks. No new locations failed. The near miss at original frame 48
fails at full precision. Adjacent edit failures occupy x = [704, 720), y = [560, 592).
No other spatial gate failed. The [earlier study](../169-reference/README.md)
records 921 disagreements for the adaptive cap of 64.

The 2,048 panel took 1,683.55 seconds of total batch wall time for 12 images.
The conditional 4,096 panel took 1,607.96 seconds for six images and had zero
disagreements among 24,480 blocks. Each figure sums four sequential jobs with startup.
Some CPU analysis ran concurrently. The runs were for reference quality alone.

### Between settings

Each cross comparison uses both runs from each setting, giving four combinations.
The two lower settings have different coverage. The final column counts locations
where all four comparisons fail even though both settings agree internally.

| Samples | Matched views | Failed comparisons / blocks tested | All four fail | Both agree internally |
|---|---:|---:|---:|---:|
| 256 → 2,048 | 6 | 173 / 195,840 | 28 | 0 |
| 1,024 → 2,048 | 2 | 10 / 65,280 | 2 | 0 |
| 256 → 4,096 | 3 | 100 / 97,920 | 15 | 0 |
| 1,024 → 4,096 | 1 | 9 / 32,640 | 2 | 0 |
| 2,048 → 4,096 | 3 | 6 / 97,920 | 1 | 0 |

Selecting views on prior failures can bias apparent improvement. Cross pairs share
images, and nearby blocks share reconstruction context. Seed agreement cannot exclude
shared bias in geometry, light, denoising or display transform. Distinct RGB values
alone cannot prove independence. Sparse stills leave motion untested. The separate
[extension](https://github.com/AviralGupta2211/Leonardo/issues/186) covers the missing views.

## Offline verification

[panel.json](panel.json) contains the two distinct panels, six unchanged limits, project,
scene, measurement, receipt and image identities, times, disputed indices and cross pairs.
The [nine grids](grids) link each high-sample PNG pair by hash and store integer luma sums
in raster order. Each row gives pixel count, sum of each channel of the pair, their two
sums of squares and the sum of products. The replay computes population covariance in
integers before the ratios. It checks all 73,440 scores against the reported failing sets,
minima, minimum locations and means. It reapplies the spatial limits to the stored
measurements and derives the escalation schedule. These moments alone cannot verify RGB, camera setup or the raw capture.

Run with Python 3.11 and the test dependencies from the repository root.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_reference_pair.py tests/test_reference_grid.py \
  tests/test_reference_iv.py tests/test_reference_witness.py
```

## Capture replay

The capture code is unchanged from `ce06cd91e76a66db2c73869c5cefbae6044192df`.
Start with the retained Forge and Witness inputs and follow the
[earlier native replay](../169-reference/README.md#native-replay) through fixed 1,024,
with `OUT`, `D`, `BLENDER` and `capture_pair` defined in that same shell. The design and
scene hashes must match the archive. Use Blender 4.5 on Metal with the original
Cycles settings, Open Image Denoise, box filter, AgX Medium High Contrast and zero dither.
Adaptive sampling is disabled. Use an empty destination for each new job.

```sh
capture_pair 2048 12011 1,48,96 original edit
capture_pair 2048 14009 1,48,96 edit original
python -m experiments.reference_pair "$D" "$OUT" "$D/primary.json"
python -c 'import json,sys
d=json.load(open(sys.argv[1]))
if d["required_4096"] != {"original":[1,48],"edit":[96]}:
    sys.exit("Different failure set")' "$D/primary.json" || exit 1

for shot in edit original
do
  frames=96
  if [ "$shot" = original ]
  then
    frames=1,48
  fi
  for seed in 16001 18013
  do
    python -m experiments.alloy_control "$OUT/forge/hero/design" "$shot" \
      "$D/4096-$seed-$shot" "$BLENDER" --height 1080 --frames "$frames" \
      --samples 4096 --seed "$seed" --adaptive 0 || exit 1
  done
done
python -m experiments.reference_pair "$D" "$OUT" "$D/panel.json" --escalation
python -m experiments.reference_grid "$D" "$D/panel.json" "$D/grids"
```

If the failure set differs, preserve that result and follow its own `required_4096`
schedule. Replaying retained batches yielded byte-identical reports. New renders can
change times, metadata and pixels. Keep local Blender files and raw logs private.
Revert this study to remove the analysis and evidence. Renderer defaults remain intact.
