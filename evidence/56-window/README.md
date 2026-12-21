# Window · Follow the entire moving product through the film

[960 rendered and decoded frames](film.json) · [30 pilot exposures](pilot.json) · [Rules and failure conditions](../../experiments/window.md) · [Earlier failed linear reconstruction](../51-interval/README.md)

**All eight cropped takes passed the existing local, frame and temporal thresholds against the corresponding full-frame Cycles take.** Limiting changes in film dimensions to four runs was fastest in both shots. Relative to one fixed crop, this saved 22.7% and 30.8% of the saved-scene delivery time. Relative to the entire film, the observed ratios were 1.97× and 2.53×. These are single measurements on the M3 Pro. The fastest conventional delivery and creative acceptance remain open.

## Results

Each row covers the same 96 poses of an editable finite studio project at 1920 × 1080, 24 fps. All shots move the camera, lights and mechanism. The edit changes the transmission. All exposures are newly traced, and each movie contains 96 distinct frames. The clock starts at input verification and ends after rendering, assembly, lossless encoding, timestamp checks, RGB readback and scratch cleanup. Build, interpreter startup, final JSON write, post-run scoring and creative review are outside the clock.

| Layout | Film policy | Area | Seconds | Lowest local SSIM | Maximum temporal MAE |
|---|---|---:|---:|---:|---:|
| Original | Native | 100% | 85.88 | reference | reference |
| Original | Fixed | 56.4% | 56.50 | .98682 | .00456 |
| Original | Moving | 37.9% | 44.97 | .98435 | .00360 |
| Original | Four runs | 33.4% | 43.70 | .98382 | .00317 |
| Original | Tight | 32.6% | 51.33 | .98439 | .00317 |
| Edit | Native | 100% | 99.28 | reference | reference |
| Edit | Fixed | 57.3% | 56.63 | .98552 | .00323 |
| Edit | Moving | 37.1% | 44.83 | .98503 | .00308 |
| Edit | Four runs | 31.0% | 39.20 | .98665 | .00324 |
| Edit | Tight | 30.2% | 51.35 | .98665 | .00326 |

Area is the submitted fraction of the entire film. The worst temporal errors at border changes in the four-run takes were .00299 and .00324. That check includes all 19 changes in each take. The minimum local threshold is .92 and the maximum temporal threshold is .02. There is no masking. Every decoded RGB byte matched the corresponding assembled frame. Compared with the native control **pixels differed by up to 16 codes**. The native OIDN filter sees a different context at the crop, and the uniform fill cannot reproduce every edge fluctuation. No pixel identity or blind perceptual approval is claimed.

Across independent executions, only one of the 30 pilot RGB hashes matched its corresponding exposure in the full take. Even the six full-frame native probes differed. Reproduction means repeating this controlled comparison. Byte equality applies within each movie's encode and decode cycle, and does not extend to rendering again.

## Why this worked here

Keep native GPU denoising and the display transform inside Cycles. Cover every animated mesh, including the plinth and other receivers. Project evaluated geometry at every pose, keep the existing safety margin, add 32 pixels, then round all removed borders down to multiples of 32. For any span of frames a fixed-size moving rectangle needs only the maximum width and maximum height across that span. A dynamic program partitions the take into up to four spans to minimize submitted area. Within each span hold the origin until the intersection of legal origins becomes empty. Trimming eight sky pixels at synthetic cuts and checking edge strips precede copying the interior into the full RGB frame. A contaminated perimeter stops the run.

The tight policy has the least submitted area but changes dimensions 35 and 40 times. Allocation and denoiser overhead are possible explanations for its longer clock. No profiler attribution is implied. The result depends on the [finite studio derivative](../../experiments/interval.md), its calibrated uniform world, bounded geometry, disabled camera visibility of area emitters, box filter, no motion blur or depth of field, and fixed color transform. The closer Forge layout has a full-frame receiver and provides no such exterior. We did not change the framing of that benchmark or substitute these times for it. The matched 8-sample reference measures agreement with this rendering configuration. It cannot certify convergence.

## Replay

Build both stages as in Interval. Set S to the directory with `original/stage` and `edit/stage`. Set BLENDER to the executable, Y to the Pillow Python and G to the audited Forge hero. Use new pilot and full roots. The three sparse probes do not have temporal scores. In the full run the first pair of modes is reversed on the edit. Light CPU work, including some offline scoring and development, overlapped these experiments. No other render was scheduled concurrently. Thermal state and background load were uncontrolled.

```sh
export BLENDER PYTHONPATH=src
P=output/window1
F=output/window2
for shot in original edit
do
  for mode in native fixed moving interval tight
  do
    "$Y" -m experiments.window_run "$S/$shot/stage" "$P/$shot-$mode" "$mode" --transport tga
  done
done
for arm in original-native original-moving edit-moving edit-native original-fixed edit-fixed \
  original-interval edit-interval edit-tight original-tight
do
  "$Y" -m experiments.window_run "$S/${arm%-*}/stage" "$F/$arm" "${arm#*-}" --transport tga --frames full
done
"$Y" -m experiments.window_record "$G/design" "$S" "$P" output/windowpilot.json
"$Y" -m experiments.window_record "$G/design" "$S" "$F" output/windowfull.json --full
"$Y" -m pytest -q tests/test_window*.py
```
