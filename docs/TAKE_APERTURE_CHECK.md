# Independent aperture replay

Both public calibrations reproduce. All 3,000 scores agree within an absolute
tolerance of `5e-6`. Both minima select zero-based index 54, the shape
`(k, a, b) = (11, 1, 0)`, and bend `0.96`.

| Calibration | Rate | Stored minimum | Replayed minimum | Largest absolute error | Lead over second place |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 0.0625 | 3.941698074 | 3.941698109 | 1.67817e-6 | 0.00733965 |
| Robust | 0.1875 | 4.329643250 | 4.329643445 | 1.58140e-6 | 0.00896370 |

**The directional objective belongs to the robust search.** The author manually
chose the final diffusion on retired data. The directional record equals the
robust record with `scale = 20` and `transverse = 0.0625` added. Its along-motion
rate stays at `0.1875`. Both searches used equal axis rates and scale 16. The
manual settings satisfy the rate limits and the four-neighbour coefficient
bound `2 × (0.1875 + 0.0625) = 0.5 ≤ 1`. This replay establishes their provenance
in the records and numerical admissibility. It cannot establish their optimality
or performance on other data.

## Reproduce

Run at the repository root using the study environment with NumPy and Pillow.

```sh
env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  VECLIB_MAXIMUM_THREADS=1 PYTHONPATH="$PWD/src" \
  python -B experiments/take_aperture_check.py
```

The CPU-only module prints a JSON summary on success and exits nonzero on a
failed check. The saved summary is [replay.json](../evidence/22-foundry/replay.json).
Inputs are the capture, gate and five direct references in
`evidence/21-atelier/plate`, plus `aperture.json`, `robust.json` and
`directional.json` in `evidence/22-foundry`. It imports no project modules,
runs no worker and produces no frames. It checks numerical agreement, without
certifying the original worker or its sandbox.

## Independent calculation

1. Evaluate `(1 − t)^k / (1 + a t + b t²)` on the 256 nodes `t = j/255`.
   Linearly interpolate at squared tap distance divided by 16. For a phase
   `p/256`, let `z` be each tap from −3 through 4 minus that phase. Solve
   `sum(z × prior × exp(s z)) = 0` by 52 bisections on a checked bracket
   `[−1, 1]`, then normalize once. The derivative is a positive weighted sum
   of squares. Stored programs are checked structurally after both searches.
2. For frames 1, 24, 48, 72 and 96, rank the interior 16 × 16 blocks by
   absolute RGB error against an integer bilinear baseline with half-up
   rounding. Reverse a stable ascending sort, retain the highest ten, then
   draw ten more without replacement from the rest using PCG64 seed 42305.
   All 100 patches have a one-output-pixel halo for diffusion. The robust run
   uses the same patches with achromatic noise from PCG64 seed 8515, including
   a separable three-sample circular sum divided by √3 per axis.
3. Search 75 shapes, five bends and four rates. Contract sliding windows
   horizontally first in binary64. Use simultaneous neighbour differences on
   continuous display values. For each tile, centre the reference and candidate
   luma arrays separately to obtain `u` and `v`. Compute
   `r = sum((u − v)²) / (sum(u² + v²) + 256 × 7.65²)`. Add RGB and luma mean
   absolute errors, `60 × mean(r)` and `22 × mean(largest ten r)`. Partition
   the ratios to select the tail.
4. Compare every trial's parameters in order and its score. Check that the
   receipt names its own minimum and that the independent winner agrees.
   The calibration uses binary32 for image arithmetic and reductions. At a
   score of 4 to 7, `5e-6` allows about ten binary32 steps for changed operation
   order and precision. This empirical budget is well below the smaller lead.
   Require a margin greater than twice the budget so opposite score errors
   cannot change the winner.

## Sampling and weights

The two image midpoints imply a first source centre of `128.5 + 2 × offset`
on each axis, then a stride of two. Round the entire first coordinate to the
nearest 1/256 source pixel, with ties to even. The gate and all grid points
over offsets from −58 to 58 pass the half-step bound of 1/512 source pixel.
The largest observed centre error is 0.00195122 pixel. Opposite offsets
reflect about the plate midpoint exactly. This is an independent reconstruction
of the sampling convention from public geometry and scores. The five training
frames do not uniquely determine the implementation's rounding at ties.

All 75 regenerated tables and the stored kernels pass finite, nonnegative
support, unit mass, centroid, mirrored phase and phase-zero join checks. The
last tap at phase zero must vanish exactly. The binary64 tolerance of `1e-12`
allows interpolation and summation roundoff while staying below the production
limit of `1e-9`. The largest selected weight difference is below `1.7e-16`.
Casting the stored taps to binary32 changes the mass or first moment by at most
`3.77e-8`, within one binary32 epsilon. Synthetic coordinate ramps check the
five-pixel crop origin and both strides. Reversing both axes and complementing
nonzero phases preserves the sampled probes within `3e-14`.
