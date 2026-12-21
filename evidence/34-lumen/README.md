# Lumen · tracking the denoiser as well as the subject

[Measured runs](study.json) · [Rebuild check](replica.json) · [Offline observers](advisors.json)

![Lumen, frame 48](lumen.png)

A 50 mm prime turns its focus ring through 73 degrees while the front cell extends by 0.109 scene units. A camera moves both laterally and vertically under a travelling silk and four additional studio lights. The original contains 68 editable meshes and 145,511 triangles. Its materials include rough metals, fine bump, enamel and a transparent angle-dependent coating with a colored reflective component. This is a product visualization. It does not trace an optically calibrated refractive lens. There is no physical floor or shadow receiver. The background is a separate display-space studio gradient in **every** arm.

## What changed

For each frame, project evaluated mesh vertices through the camera, conservatively expand the bounds and route the subrectangle to Cycles. Keep the whole scene for those rays, including indirect paths. Composite the resulting straight RGBA film over a bicubically reconstructed 160 × 90 analytic backdrop. Bounds use bottom-left coordinates, PNG rows run top to bottom. Unsupported projections fall back to the complete frame. Any alpha touching a synthetic cut stops the run. That check alone cannot detect a disconnected omitted part, so the projection assumptions in [lumen_bounds.py](../../experiments/lumen_bounds.py) matter. Restrict this driver to generated Lumen shots.

Cropping naively changes what the denoiser sees. Our hypothesis was that removing a multiple of 32 pixels at **each** edge would approximately preserve the network's spatial alignment. Round outward only. The first three 1080p test frames had worst 16 × 16 block similarity 0.96892 with tight dynamic windows and 0.99753 with alignment. Both had zero background and seam error. This is empirical. No guarantee about a denoiser's internal stride follows.

## Full 1080p comparison

| Render method | Film touched | Render seconds | Export seconds | Worst block SSIM | Meets matched PNG limits |
| --- | ---: | ---: | ---: | ---: | --- |
| Full Cycles | 100% | 146.43 | 4.11 | Reference | Reference |
| Fixed union | 37.99% | 96.48 | 3.88 | 0.88953 | No, frame 10 |
| Aligned each frame | 37.71% | 98.76 | 4.08 | 0.99669 | Yes |
| Aligned fixed union | 41.14% | 92.27 | 3.76 | 0.99681 | Yes |

The aligned fixed union was fastest here. It rendered 1.59× faster than uncropped Cycles. Tracking every frame was 7% slower than that stronger fixed control. Preserve the fixed aligned window when a compact object stays near the center. Both aligned comparisons covered all 95 transitions without a local or temporal failure. Full comparison to the existing PNG reference cost another 10.22 seconds for tracking and 10.06 for the fixed aligned window. This excludes generating the reference.

The aligned dynamic arm ran first, followed by the full control and fixed union. We added the aligned fixed arm after seeing the fixed failure. The study records 438 frame writes, 535.97 summed render seconds, 15.84 export seconds and 34.97 comparison seconds. This excludes builds, research overhead, model inference, debugging and replica checks. Machine-wide swap used at the four render boundaries was about 5.1–6.1 GiB.

The runs were sequential on an 18 GB M3 Pro, 18-core GPU on AC, Blender 4.5.18, Metal requested, 24 samples, seed 37, OpenImageDenoise, eight maximum bounces and AgX. All use the same saved pilot. The fixed control pays for projection over all frames to establish its window. A known hand crop might avoid that cost. Adaptive sampling at threshold 0.03 was also tried on three frames. It did not improve the observed full-frame pilot time. Timings include Blender startup, window planning where applicable, rendering, compositing, PNGs and hashes. Export includes hashing and decoding the stills, checking adjacent changes, H.264 encoding and probing the decoded stream. PNG scores do not measure compression. Process RSS excludes GPU allocation. Timings are single observations under changing machine load. No error bars are implied.

## What failed

- At 360p, 4, 12 and 32 sample pilots against a separate 96-sample seed failed the local threshold. The sample predictor abstained. Its 20% reserve and fourfold forecast horizon are heuristics. Even two 96-sample seeds had a worst block of 0.78705. At 1080p the two 24-sample seeds reached just 0.60254. The full run tests faithful reproduction of one chosen noisy workflow. It earns no final quality, fastest accepted workflow or verified delivery credit.
- The RGB critic flags some large bidirectional errors as suspicious displacement. It can mistake noise for motion or frozen detail. The flag counts are triage, not defect labels.
- Local DeepSeek (measurements) and Kimi (paired crops) each got 6 of 12 decisions right. Each missed three faults and falsely flagged three controls. A simple difference threshold got 12 of 12. These are related synthetic variations of three frames. No model output controlled a render. The combined local exercise took 25.14 seconds.

## Edit and reproduction

![Brass collar, frame 41](brass.png)

The second design has a scalloped brass collar, changed stud geometry, an inner meniscus and a revised pupil seat. On frames 9, 41 and 83, the aligned route reached 0.99767 worst-block similarity to its own same-seed control. This is a prepared structural edit. The six evaluation briefs remain sealed.

The generator evolved while the pilot was rendering. The first rebuild differed, so the measured single-coating design is now an explicit `pilot` preset. A fresh build matched the original mesh fingerprint and all 96 sampled transform fingerprints. Independent rerenders of frames 1, 48 and 96 exceeded 0.99927 worst-block similarity. The fingerprint covers geometry, slots and motion. Material graphs and Blender binary identity are outside that guarantee. The pilot output, new builds and brass edit were kept separate.

Run from the repository root with Python 3.11+, Pillow, Blender 4.5.18 on Apple Silicon Metal, FFmpeg and ffprobe. Supply a fresh directory under a preexisting parent. Use the pinned offline model setup only for the optional last command.

```bash
mkdir -p output
export PYTHONPATH="$PWD/src"
export BLENDER="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
export PYTHON="$PWD/.venv/bin/python"
"$PYTHON" -m pytest -q tests/test_lumen*.py
bash experiments/lumen_replay.sh output/lumen-replay
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$MODEL_PARENT/Kimi/.venv/bin/python" -B -m experiments.lumen_advice \
  output/lumen-replay/take-aligned output/lumen-replay/observers --models "$MODEL_PARENT"
```

The replica gate compares hashes with the checked-in pilot. Floating-point differences across builds may stop this strict replay. A completed experiment can record a failed comparison. Inspect the full-take verdicts and confidence labels in the study. Revert the Lumen squash commit to remove this experiment. Existing engine defaults are unchanged.
