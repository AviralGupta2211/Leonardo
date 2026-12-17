# #34 · Interpolation between quarter-pixel samples

Use `weights` from [the native receipt](../evidence/21-atelier/phase.json). Each of 256 rows contains
six signed binary64 weights in order `[-2, -1, 0, 1, 2, 3]`. Row zero is exactly
`[0, 0, 1, 0, 0, 0]`. The row at phase 128 is approximately
`[0.004691, -0.078327, 0.573636, 0.573636, -0.078327, 0.004691]`.
Use the full precision values in the receipt.

## Lookup

For an output coordinate `p` and signed displacement `offset` in output pixels,
the requested dense coordinate is `4 * (p + 64 + offset)`. The lookup below
rounds the residual phase to the nearest row. Ties round toward positive infinity.

```python
base, phase = divmod(math.floor(1024 * offset + 0.5), 256)
origin = 4 * (p + 64) + base
row = weights[phase]
```

For each tap `k`, use `pixel, n = divmod(origin + k, 4)`. Read capture `n` at
`pixel` on the moving axis and the other output coordinate plus 64 on the fixed axis.
Apply the same row independently to each RGB channel. Capture `n` samples
`pixel + n/4`. There is no additional half-pixel shift or orthogonal filtering.

The base is `floor(4 * offset)` except when the nearest row would be 256.
Then advance one dense site and use row zero. For example, −0.125 px gives
base −1 and row 128. The maximum addressing error is 1/2048 px. All taps
fit in the 768 × 488 captures for 640 × 360 output and offsets in [−45, 45].

## Frozen synthetic check

Held-out seed 349183 supplied 18,432 independent 11-pixel windows, or 202,752
luma samples. Each window has a uniform sub-bin displacement around its assigned
phase. Linear uses the exact continuous fraction, including the left interval for
negative residuals around zero. The table pays its own phase rounding error.

| Residual RGB σ | Linear MAE | Six-tap MAE | MAE reduction | Linear SSIM | Six-tap SSIM |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 | 0.00064880 | 0.00006014 | 90.73% | 0.99981059 | 0.99999643 |
| 0.0008 | 0.00094405 | 0.00054788 | 41.96% | 0.99978220 | 0.99995012 |
| 0.002 | 0.00153089 | 0.00133794 | 12.60% | 0.99957942 | 0.99970263 |
| Equal mix | 0.00104125 | 0.00064865 | **37.70%** | 0.99972407 | **0.99988306** |

The mean paired MAE decrease was 0.00039259 and the SSIM increase was 0.00015899.
Approximate standard errors across paired windows were 0.00000455 and 0.00000444.
MAE fell by 20.2% on edges, 30.2% on bands, 47.5% on glints and 44.7% on textures.
The 99th percentile absolute error fell from 0.006544 to 0.003713.

Luma uses coefficients (0.2126, 0.7152, 0.0722) on normalized floating RGB.
This projection commutes with the weighted sum before any output clipping.
Each window contributes one 1D SSIM with Gaussian weights (σ = 1.5 px),
population moments, range 1 and constants 0.01² and 0.03². MAE counts
all eleven positions equally. These are synthetic line metrics only.

## How Leonardo chose the rows

Each field uses Gaussian optical blur followed by a unit-width box aperture at
both source and target centers. Edge and band integrals use a tabulated normal
CDF primitive. Glints use Gaussian mass and textures use attenuated sinusoids.
Each window has randomized RGB background and gain, then a common compressive
shoulder and exponent between 0.45 and 1 applied per channel after integration.
Only sources receive residual noise. The model combines shared and channel-specific
Gaussian terms, smoothed with `[1, 2, 1] / sqrt(6)` at stride four within each
capture. Adjacent output neighborhoods reuse their overlapping dense samples.

Development seed 341027 supplied 6,144 windows balanced by phase, field and noise.
Five free parameters determine six degree-five Bernstein polynomials. Reflection,
exact sample reproduction, unit DC, the correct first moment and matching first
derivatives at dense sites constrain their controls. Ten batches of coordinate
and joint perturbations with seed 3405 produced 301 candidates. The search
scored 297 after excluding rows with total negative mass above 0.18.
The development objective was `MAE + 0.2 * RMSE + 0.25 * (1 - mean SSIM)`.
The winning loss was 0.0008997463. The worker closed and the table was frozen
before constructing the independent check set. No check score entered selection.

The existing Capsule evaluated all candidate expressions. Each selected tap
has a 21-token reverse Polish program in `programs`. Replay at `j/256` for
`j = 0..128`, transpose, then append rows 127 down to 1 with tap order reversed.
No normalization or DC repair is applied. The strict absolute tolerance is
1e-14 for both row sums and first moments. Observed maxima were 4.44e-16
and 3.33e-16. The version 1 deny-default sandbox receipt confirms arithmetic
and resource checks, denied canary reads and writes, and network and fork
policy denials. An independent native replay reproduced the rows exactly.

## Cost and limits

The recorded local run took 2.65 s through selection and 3.29 s including
evaluation. Capsule entry took 1.54 s and candidate batches took 0.28 s.
The binary64 table occupies 12 KiB. Each output needs six RGB reads,
18 scalar multiplies and 15 additions before any clipping. The interpreter
is only needed for discovery and replay.

Signed shoulders correct curvature that linear interpolation flattens.
The peak negative mass of 0.15665 permits overshoot near abrupt transitions.
On a flat signal with independent equal-variance noise, the average sum of
squared weights is 0.8232 versus about 0.6667 for linear. This predicts
roughly 11% more noise RMS in that special case. The advantage shrinks as
residual noise rises. Different aperture shapes, denoising correlations,
tone curves, quantization or clipping can change the result.

## Reproduction

Use NumPy and Python 3.11+ on macOS with clang, sandbox-exec and the matching
`experiments/capsule.c` beside `capsule.py`. From a complete module tree run
`python -B -m experiments.take_phase` for JSON on stdout. Run `python -B -m unittest discover -s tests -p test_take_phase.py` for tests.
Native tests skip if the worker prerequisites are absent. NumPy-dependent
tests skip without NumPy. Discovery itself fails closed if Capsule is unavailable.
