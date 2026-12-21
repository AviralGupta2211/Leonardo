# Interval · a moving Forge demonstration

This development experiment asks whether a moving render border can preserve the entire linear film and whether keeping a crop size for several frames saves time. It makes a **new shot** from either audited Forge hero. The former tabletop spans every view. The new slate, copper and enamel plinth is finite and receives real shadows, reflections and indirect illumination. The whole assembly, all four lights, changing key energy and wheel animation remain. A new keyed perspective arc, push-in and horizontal lens shift carry the product across a uniform studio field. The lens stays at 59 mm. The world color changes slightly to three exact binary fractions.

## What can be reused

Outside the union of projected geometry, primary rays see the same constant world. Area lights are invisible to primary rays. No ray that misses every surface can acquire a moving reflection or shadow in this volume-free scene. This covers the **exterior only**. Every frame retraces the entire assembly and plinth, including their static parts, against the complete scene. Every frame also pays for full-resolution denoising and AgX. No previous foreground, loop or held frame is substituted.

For each exposure project the eight corners of every evaluated local bounding box. When clip w is positive on the box, the projection of a convex combination is a convex combination of the projected corners, with weights proportional to w. Round outward and add eight pixels for the box filter, floating-point projection and local sampling context. The geometric argument applies in exact arithmetic. The extra pad does not prove adaptive sampling or GPU reproducibility. A missing box, problematic depth or bounds reaching the gate forces a full render. Unsupported scene features stop the cropped route. The code targets these freshly generated projects only. It cannot certify arbitrary edited Blender files.

Each pass takes one actual miss sample from the first submitted frame. The worker checks every later perimeter against that sample byte for byte. The guard catches a contaminated edge, but cannot detect an omitted disconnected object. That is why every receiver enters the geometric bound and full-control comparison is required. All film rectangles are top-down, half-open pixel coordinates. Only the Blender border setter converts them to bottom-up coordinates.

## Controls and candidate

| Mode | Cycles work | Finish |
| --- | --- | --- |
| `native` | Entire film | Standard Forge integrated GPU OIDN and AgX, no extra EXR round trip |
| `full` | Entire film | Common full-frame post below |
| `fixed` | One stationary union of the selected poses | Common post |
| `track` | Tight padded window per pose | Common post |
| `slide` | Moving origin, single maximum width and height | Common post |
| `interval` | Moving origin, dimensions optimized over consecutive ranges | Common post |

All arms use persistent Cycles on Metal with the same project, seed, sample limit, adaptive threshold, bounces and filter. Common post uses Blender's multilayer 32-bit float EXR, OpenImageIO, the existing guided Metal OIDN bridge and Blender's actual AgX transform. Restoring RGB, albedo and normal **before** denoising avoids relying on Lumen's empirical stride alignment. No clipping or rounding is applied to the restored float planes. The bridge uses OIDN's RT defaults for guide processing. Stock Blender may prefilter guides differently. Always include the integrated control to expose that difference and the cost of transferring film.

For frames i through j, the smallest feasible constant allocation has the maximum width and maximum height over those frames. Score the interval by its area times frame count plus a fixed penalty. Dynamic programming minimizes the sum in quadratic time with linear memory. The default penalty is one quarter of a full frame in pixels. It is a hypothesis about reallocations. Moving the border may incur other costs. Use `--penalty 0` for the minimum-area ablation. Counts of size runs are descriptive, not measured GPU allocations.

## Running one comparison

Use fresh output directories. The host needs the normal project dependencies. Blender 4.5 on this Mac includes NumPy, OpenImageIO and the OIDN library. Set `OIDN` explicitly if using another compatible library. The example uses the supplied Forge design and the default three probes at 360p, 64 adaptive samples, threshold .02 and seed 37. Each render invocation is independent.

```sh
export PYTHONPATH=src
export BLENDER="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
Y=${PYTHON:-python3}
R=output/interval-original
"$Y" -m experiments.interval_run build output/forge/hero/design original "$R/stage"
for mode in native full fixed track slide interval
do
  "$Y" -m experiments.interval_run render "$R/stage" "$R/$mode" "$mode" || break
done
"$Y" -m experiments.interval_run compare "$R/full" "$R/native" "$R/fixed" "$R/track" "$R/slide" "$R/interval"
```

Use `edit` with a fresh build for the two-wheel change. For a full take pass `--frames full --height 1080` to every render. For an 8-sample comparison pass `--samples 8 --adaptive 0.05` consistently. If hashing fails, repeat the full arm first to test same-seed reproducibility, then try a separate matched `--adaptive 0` experiment. Retain failures and charge any retries. A lossless archive and decoded-frame audit are available separately via `"$Y" -m experiments.cards_movie "$R/interval" "$R/interval-lossless" --height 1080` for a complete take.

## Interpretation

* `result.json` records preparation and worker timings, process CPU and child peak RSS, film area, size changes, poses, hashes and duplicate links. Render wall time starts at the saved derivative, includes startup, planning, rendering, scratch I/O, filtering, PNG output, decoding and hashing. Construction, comparison, movies, swap monitoring, GPU memory and review are separate. Temporary EXRs are discarded. Rechecking can hash the PNGs and replay the plan from recorded bounds. Reproducing linear receipts requires rendering again.
* `matched_linear_and_rgb` requires identical hashes of full float32 Combined RGB, albedo, normal, filtered RGB and decoded RGB8 for every requested exposure against `full`. Opaque alpha is checked at input. The `different` lists identify failing frames. A completed comparison may report failure.
* `native_rgb_match` separately compares decoded pixels against **every** included native run. Null means unavailable or inapplicable. Claim native image equality only if this is true. A PNG byte-stream difference alone is immaterial. Neither check establishes perceptual acceptance or convergence.
* `distinct_96` excludes both partial takes and repeated decoded frames. Report duplicate coverage separately. Compare elapsed time with the fastest accepted conventional arm, including integrated Cycles and simple crops, before attributing a gain to interval planning. The constant sky is cheap. Its skipped pixel fraction is a poor predictor of time. This setup offers no reuse guarantee for the original floor, environment maps, volumes, motion blur, depth of field, or effects after a cropped denoise. No speed or delivery qualification is implied.
