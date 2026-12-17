# Adaptive fixed-pupil reconstruction

This optional experiment remains a candidate. All five bottle development frames and all 16 synthetic image comparisons improved in luma MAE, mean SSIM and minimum block SSIM. These are spatial measurements on one real scene and constructed fields. The weakest synthetic highlight block still scores 0.91779, below the study floor of 0.92. No adjacent reference pairs, independent real scenes or vertical reference frames were evaluated.

## Rule

Use `experiments.take_adaptive.develop(source, dest, offsets, weights)` with a 1536 × 976 RGB PNG, an existing output directory, 96 pairs of shifts and the frozen 256 × 8 nonnegative unit-mass table. It writes 640 × 360 RGB PNGs with exclusive creation. Passing `None` retains the unlearned bilinear control. The single-frame API is `reconstruct(pixels, offsets, weights)`.

1. Expand each 8-bit channel with `u = c / (1 - b*c)`, where `b = 2/(3*255)`. This modest inverse tone curve maps white to 765. It is a proxy for missing scene light. Clipped radiance cannot be recovered.
2. Diffuse once in the expanded domain with scale 32 and strength 1. For each existing axial neighbour add `(strength/4) * d / (1 + (d/scale)**2)` to the center using the original difference `d = neighbour - center`. The opposite endpoint receives the negative flux. Each neighbour has weight at most 1/4, so constants and channel sums are preserved by the step, and it cannot overshoot the local range.
3. Apply the unchanged phase table along both axes with the lattice center `128.5 + 2*shift`, 1/256 source-pixel phase rounding and ±58 shift limits. Cache the fixed axis first for either direction. Mixed motion reuses the vertical pass when its quantized position repeats. Accumulate both passes in float64 to limit order-dependent rounding.
4. Invert with `c = u / (1 + b*u)`. Diffuse once in display codes at scale 4 and strength 0.75. Round and clip once. The inference path reads only the plate, offsets and table.

The search compared fixed NumPy implementations of power curves, rational curves, bounded Laplacian updates and pairwise diffusion on development data. Simple RMS filtering reduced average error but dropped the frame 1 block minimum from 0.94747 to 0.92216. Strong smoothing attenuated narrow bright texture. The chosen settings balance those effects. No neural model, generated expression search or reference-dependent inference is involved.

## Glass01 development results

Each pair shows frozen lattice → adaptive. The evaluator calls `take_metrics._measure` on 8-bit images, including the partial bottom blocks. The last row reports means except for the minimum over all blocks.

| Frame | Luma MAE ↓ | Mean SSIM ↑ | Worst block ↑ |
| --- | --- | --- | --- |
| 1 | 0.00208029 → 0.00190131 | 0.99335707 → 0.99408070 | 0.94746928 → 0.95399630 |
| 24 | 0.00213068 → 0.00190096 | 0.99306838 → 0.99402125 | 0.92943116 → 0.93225303 |
| 48 | 0.00215574 → 0.00191873 | 0.99304406 → 0.99403308 | 0.92308276 → 0.93499629 |
| 72 | 0.00215206 → 0.00190766 | 0.99311776 → 0.99413570 | 0.93948235 → 0.94165877 |
| 96 | 0.00211063 → 0.00192729 | 0.99331911 → 0.99404725 | 0.94025709 → 0.95221089 |
| **Five frames** | **0.00212588 → 0.00191119** | **0.99318128 → 0.99406360** | **0.92308276 → 0.93225303** |

Mean RGB MAE fell from 0.00214169 to 0.00192854. The largest single tile error fell from 0.03529412 to 0.02745098. The five views share a plate and informed parameter selection.

## Synthetic checks

The original held-out profile generator uses seed 803209, 16 profiles per group and regime, 48 integration nodes and all 256 phases. Two translated source grids supply the neighbours required by diffusion while keeping the targets identical. In pre-rounding code units the original objective `MAE + 0.25*RMSE` fell from 8.32846 to 5.86424. MAE fell from 5.28377 to 3.67949 and RMSE from 12.17878 to 8.73898.

Independent 2D checks integrate each field separately at both pitches using 64 Blackman–Harris nodes per axis before applying a display response. Four shift pairs per field include the support limits and off-grid phases.

| Field | Held-out 1D MAE | Lowest 2D block SSIM over four shifts |
| --- | --- | --- |
| Edges | 5.27134 → 3.74170 | 0.98731 → 0.99178 |
| Ramps | 3.89503 → 2.71276 | 0.99687 → 0.99793 |
| Texture | 1.74780 → 1.09191 | 0.98045 → 0.98988 |
| Highlights | 10.22091 → 7.17160 | 0.89680 → 0.91779 |

## Reproduction and timings

Run at the repository root. Set OPENBLAS_NUM_THREADS, OMP_NUM_THREADS, VECLIB_MAXIMUM_THREADS and MKL_NUM_THREADS to 1 before starting Python. The versioned calibration plate and five direct reference stills are metadata-free RGB copies. All decoded values were checked against the original development captures.

`python -B -m experiments.take_adaptive_check evidence/20-studio/filter.json evidence/21-atelier/plate --timing both --repeat 2`

Omit `--timing` for in-memory measurements alone. Use `--timing horizontal`, `--timing vertical` or `--timing both` with `--timing-only` to skip all reference and synthetic checks. The evaluator restricts reference reads to the five named glass01 frames. It exits unsuccessfully on a failure to improve any of the three spatial scores per image or any reported profile error. This relative guard does not certify the full 96-frame protocol.

For each method the timer includes decoding, preprocessing, sampling and 96 PNG writes to a fresh temporary directory. Cleanup and scoring are excluded. Method order alternates. The vertical control swaps the supplied offset components on the same plate.

Local median seconds over two runs per direction and method with Python 3.12, NumPy 2.3.5 and Pillow 13.0.0 on one CPU core.

| Motion | Lattice CPU | Adaptive CPU | Lattice wall | Adaptive wall |
| --- | ---: | ---: | ---: | ---: |
| Horizontal | 4.171 | 2.488 | 4.419 | 2.836 |
| Vertical | 3.737 | 1.978 | 3.948 | 2.054 |

Run the synthetic unit tests with `python -B -m unittest discover -s tests -p test_take_adaptive.py`. They skip if NumPy is unavailable. The offline evaluator imports the original synthetic generator and its Capsule dependency without launching a worker.
