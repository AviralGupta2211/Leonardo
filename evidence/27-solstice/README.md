# Solstice · from direct light to a moving image

[Watch the 360p development movie](solstice.360/series.mp4) · [Edit the five plates](../../experiments/paper/solstice.json) · [Add a moving sixth plate](../../experiments/paper/crossing.json)

![Sun printing and nested movable plates](solstice.360/series.png)

An original kinetic paper study tests the [parallel-surface integral](../26-shadows/README.md) through a full RGB path. A rectangular emitter travels left to right and changes shape. Five printed cards slide at unequal depths above a matte ground. A pinhole camera translates and pushes in. Every frame computes the new shadows and the new view from geometry. There is no history or training.

## What survived

Median wall time over three pairs on one M3 Pro CPU thread for rendering. Each sequence has 96 frames. Both methods read the same scene samples, project, light and paint every planar surface including covered regions, composite from back to front, then write raw RGB. Only the irradiance calculation changes. The exact arm uses angular integrals over visible rectangles. The series arm uses truncated separable moments. Both use the same ramp and pixel convention. FFmpeg uses its normal multithreading.

| Scene and receipts | Exact render | Series render | Ratio | Exact with encode | Series with encode | Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [360p](solstice.360/report.json) | 1.383 s | 0.279 s | 4.96× | 1.699 s | 0.621 s | 2.74× |
| [720p](solstice.720/report.json) | 5.752 s | 0.918 s | 6.27× | 6.596 s | 1.783 s | 3.70× |
| [1080p](solstice.1080/report.json) | 12.359 s | 2.003 s | 6.17× | 14.188 s | 3.595 s | 3.95× |
| [Six plates, 360p](crossing.360/report.json) | 1.574 s | 0.303 s | 5.20× | 1.909 s | 0.678 s | 2.81× |

The 1080p median light step fell from 11.424 to 1.096 seconds. Painting alone took 0.827 seconds on the series arm. Median setup inside the process took 0.003 seconds and writes took 0.070 seconds. The complete driver, including six separate renders and encodes, took 62.93 seconds. Peak child renderer memory was 28.9 MiB on the series arm and 23.7 MiB on the exact arm. Medians need not add. Order alternates between pairs, series first. The laptop was charging. An earlier unarchived 360p development build measured 5.44× render and 2.28× with encode, illustrating variability.

**The render target was missed even against the in-house control.** Encoding alone on this 1080p series run took 1.632 seconds at the median, above a tenth of the control's combined time. Faster lighting by itself cannot bridge that gap. This comparison excludes authoring, compilation, scene preparation, audits, review, repairs and verification. It provides no verified delivery ratio and no comparison against Cycles or the fastest conventional workflow.

## Checks

- Each arm reproduced its raw frames across the three repetitions. All four paired sequences passed the existing spatial and temporal checks on raw RGB. The lowest local 16-pixel block SSIM exceeded 0.99986. Comparison and still export for 1080p took 4.902 seconds. Each movie was decoded for format, count and average frame rate checks. The lossy movie has no perceptual approval.
- An independent program projects test rays onto visible ground and integrates the source using quadrature. It uses separate interpolation and visibility code. It compares against a second control that freezes visibility at frame 1 but updates unblocked lighting. See [360p](solstice.360/witness.json), [720p](solstice.720/witness.json), [1080p](solstice.1080/witness.json) and [the edit](crossing.360/witness.json). At 1080p, 1,983 discriminating samples over 87 frames differed from the moving prediction by at most one code value. The simulated frozen control missed tolerance at 2,266 of 8,663 sampled positions. This 0.482-second test includes hashing. It covers the ground only.
- The [edit](../../experiments/paper/crossing.json) adds a striped moving foreground part. Tests require identical old layers, illumination and camera. Continuous projected area checks at each of 96 frames leave over 10% of every plate visible. The edit was authored in advance. It is a development revision, outside the surprise-edit score.

![Sixth plate crosses the sun and casts its own shadow](crossing.360/series.png)

## Reproduce or edit

Use Python 3.11+, Pillow, C++17 and FFmpeg with libx264 and ffprobe. The measured system used Apple Clang 15, Python 3.11, Pillow 12.2 and FFmpeg 9.1. Use a fresh external directory with room for at least 2.5 GB of raw files. The driver refuses to reuse output directories. A completed measurement may report a failed quality check. Inspect the metrics, audit and witness in every directory.

```sh
export R="$HOME/Leonardo-paper-replay"
mkdir "$R"
c++ -std=c++17 -Wall -Wextra -Werror -O3 experiments/paper.cpp -o "$R/paper"
for def in solstice.360 crossing.360 solstice.720 solstice.1080
do
  scene="experiments/paper/${def%.*}.json"
  height=${def#*.}
  python -m experiments.paper_series "$R/paper" "$scene" "$R/$def" --height "$height" --save-raw
  python -m experiments.paper_witness "$scene" "$R/$def/series.rgb" \
    --width $((height*16/9)) --height "$height" --out "$R/$def/witness.json"
done
python -m pytest -q tests/test_paper*.py
```

Each camera key gives x, y and height. Each light key adds width, depth and radiance. Each plate key gives x, y, height, width and depth. A common smoothstep interpolates the two poses. The camera faces down with screen y increasing downwards. The view width at each plate is 0.8 times its distance from the camera. The cards have no thickness. The light is invisible to the camera. The fill is a constant 0.34 added to direct irradiance times radiance divided by π. The display path uses sRGB, a gain table quantized at 1/4096 with a cap of 2, procedural ink patterns, approximate edge coverage and display-space edge blending. There is no bounce, blur, refraction, oblique camera or arbitrary mesh support. Within the six-layer limit, ascending depths, framing and the light projection bound are mandatory.

After timing, review added roundoff tolerance at the light projection boundary and the display gain cap to the independent witness. Neither was active in these measured scenes. The measured binary predates the boundary fix.

The renderer, inputs and receipts are isolated experiments. Revert this integration commit to remove them. Earlier evidence and engine defaults are unchanged.
