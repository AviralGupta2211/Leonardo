# Quarter-phase consensus on the retired procedural kettle

**Fusion passed the full numeric check with a minimum block SSIM of 0.922360.**
The revised 2× reconstruction alone reached 0.920525 with approximately half
the development CPU time. The bank alone moved from 0.836852 to 0.900458
and still missed seven blocks. Both passes have narrow margins. This is a
development result on one horizontal take. The same retired sequence informed
method selection. Generalization and independent visual review remain open.

## Full results

Each row covers 96 RGB frames at 640 × 360, 95 transitions and 88,320 luma
blocks, including the last 16 × 8 row in every frame. MAE values are normalized
sequence means. The location gives the one-based frame and zero-based top-left
pixel of the weakest 16 × 16 cell. Miss counts use unrounded scores below 0.92.
Only minimum block SSIM failed in any of these runs. The [block ledger](../evidence/21-atelier/development/missed-blocks.json) lists every subthreshold score, including its frame and rectangle. The development pass retained all 920 individual scores per frame before aggregation for this check. In this set no failing frame contained more than one failing block.

| Method | Luma MAE | RGB MAE | Mean SSIM | Worst block | Frame (x, y) | Misses |
|---|---:|---:|---:|---:|---|---:|
| Bank linear | .00217512 | .00223954 | .99380330 | .83685215 | 66 (304, 96) | 16 |
| Bank learned six-tap | .00218547 | .00225121 | .99377610 | .83530867 | 66 (304, 96) | 18 |
| Original adaptive 2× | .00188118 | .00196038 | .99512330 | .90276070 | 29 (352, 96) | 9 |
| Initial bank | .00213866 | .00221083 | .99396015 | .89536978 | 29 (352, 96) | 6 |
| Initial plate | .00188240 | .00195035 | .99508036 | .91731725 | 17 (464, 96) | 1 |
| Initial fusion | .00186872 | .00193597 | .99511666 | .91969528 | 17 (464, 96) | 1 |
| Final bank | .00210838 | .00218720 | .99419023 | .90045762 | 29 (352, 96) | 7 |
| Plate without final diffusion | .00184417 | .00190874 | .99512675 | .91717929 | 29 (352, 96) | 1 |
| Fusion without final diffusion | .00183898 | .00190304 | .99514081 | .91880851 | 29 (352, 96) | 1 |
| Equal blend with diffusion | .00180627 | .00187182 | .99524628 | .91786702 | 29 (352, 96) | 2 |
| **Final plate** | .00183459 | .00190397 | .99520912 | **.92052488** | 29 (352, 96) | **0** |
| **Final fusion** | .00183012 | .00189909 | .99522162 | **.92235974** | 29 (352, 96) | **0** |

The final bank missed frames 13, 14, 15, 17, 29, 65 and 66. The initial bank
avoided the frame 17 miss but had a lower floor. Equal mixing yielded the best
mean SSIM, yet failed on 29 and 65. For final fusion the lowest frame mean was
0.99512611. Maximum luma, RGB, temporal and tile MAE were respectively
0.00185039, 0.00191800, 0.00194126 and 0.01568627.

## Reconstruction

The largest residuals in the old worst cells were concentrated in narrow bright
features, sometimes along only one edge of a nearly uniform block. A phase
sample can be noisy even at exact alignment. A positive kernel pools neighboring
measurements and gives up exact reproduction of individual captures.

1. Use the axis in the bank metadata as the moving axis. Expand each display
   code with `L = c / (1 - 0.95 c / 255)` and invert with
   `c = L / (1 + 0.95 L / 255)`. This finite proxy gives bright contributors
   more influence before averaging. It cannot recover clipped radiance.
2. For the bank use a normalized ten-tap Gaussian centered at `4 * shift`,
   σ = 1.2 quarter pixels (0.30 output pixels). For each integer site use
   `step, phase = divmod(site, 4)`. Read that phase at the output pixel plus
   64 plus step. The fixed coordinate has only the 64-pixel margin.
3. In display codes, add a bounded difference from each existing fixed-axis
   neighbor. For difference d use `rate * d / (1 + (d / scale)^2)` with scale
   16 and rates 1/4 at distance one and −1/8 at distance two. Compute both
   from the same input and clip to [0, 255]. The near term attenuates isolated
   fluctuations and the wider signed term restores some contrast. Overshoot
   before clipping is possible.
4. For the 2× branch use normalized separable eight-tap Gaussians with
   σ = 0.8 capture pixels (0.40 output pixels) centered at
   `128.5 + 2 * (pixel + shift)`. Cache the zero-shift fixed pass. Compress
   after both passes. Both Gaussian rules start at floor(center) − radius + 1.
5. For fusion let D be bank minus plate in display RGB and E the mean of its
   three squared components. Return `plate + D * 0.5 * E / (E + 16²)`.
   One weight serves all channels. The denser plate dominates for small
   differences. Large disagreements move the result toward the midpoint,
   hedging against the plate's different pixel footprint. E measures
   disagreement and does not identify which input is correct.
6. On plate and fusion outputs apply one simultaneous moving-axis neighbor
   step using scale 24 and rate 1/8 at distance one. This limits fine variation
   along fractional travel. Boundary flux is zero. Round once to 8-bit RGB.

Initial trials used a bank bend of 0.8 without fixed-axis filtering, a 0.45
output-pixel plate σ and per-channel disagreement with no final diffusion.
Offline screening used control minima and weak blocks to compare Gaussian
widths, tone responses, mixing and diffusion. The official table uses complete
PNG sequences scored with unchanged `take_metrics.compare`. All three rerun
controls matched the original per-frame records exactly. Inference uses no
reference, coordinates of defects, frame-specific corrections or scene mask.

## Timing and evidence

Single sequential runs in seconds, wall / CPU. Development includes source
decode, filtering and 96 exclusive PNG writes at compression level 1. It excludes
metadata loading, capture and scoring. Scoring includes pair verification and
decode. Timings vary with machine load. The extra captures for fusion are
already on disk and their production cost is unknown here.

| Run key | Develop | Full scoring |
|---|---:|---:|
| linear | 1.021 / .881 | 1.334 / 1.162 |
| phase | 1.062 / 1.031 | 1.205 / 1.170 |
| adaptive | 2.563 / 2.401 | 1.148 / 1.124 |
| initial/consensus | 1.120 / 1.099 | 1.290 / 1.125 |
| initial/plate | 1.513 / 1.424 | 1.310 / 1.241 |
| initial/fusion | 3.070 / 2.884 | 1.207 / 1.183 |
| consensus | 1.373 / 1.369 | 1.030 / .990 |
| ablations/rawplate | .957 / .953 | 1.241 / 1.090 |
| ablations/rawfusion | 3.566 / 2.719 | 1.336 / 1.158 |
| ablations/equal | 2.112 / 2.098 | 1.044 / 1.043 |
| plate | 1.148 / 1.144 | 1.050 / 1.049 |
| fusion | 2.263 / 2.258 | 1.035 / 1.034 |

## Replay

Use a Python environment with NumPy and Pillow. Generate the original capture and reference by following the [retired study](../evidence/20-studio/README.md). Copy the procedural G direct project to a fresh directory. Use Blender to open that copy in background with factory startup and automatic execution disabled, then run `experiments/take_render.py` with a JSON job containing `mode` set to `bank` and `dest` set to the absolute copy directory. It produces four phase images and `bank.json`.

The API is `experiments.take_consensus.develop(bank_dir, dest, meta, plate=None, *, plate_only=False)`.
Supply the parsed bank metadata and a fresh existing destination. Omit the plate for bank-only output. Supply the aligned 2× PNG for fusion or additionally set `plate_only=True` to skip bank image reads. Check that the plate and bank offsets match before combining. Use `experiments.take_metrics.compare` against the procedural G direct frames. Exact per-frame scores vary with Blender noise.

The plate-only path is an additional spatial and temporal diagnostic in the next study. It has no acceptance or speed authority. The measurements above excluded capture costs and informed the parameters. Only synthetic ramps checked vertical travel during development.
