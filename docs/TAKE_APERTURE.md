# Learning a compact optical filter from five views

The goal is to reuse a dense Cycles exposure for a static set when the sensor moves behind a fixed perspective lens. A single capture has 1,499,136 pixels instead of tracing 22,118,400 across the movie. This is a 14.75× change in pixel count at equal samples per pixel. Compute, verification and elapsed time must be measured separately. All 96 camera states remain editable in Blender. Changing geometry, aperture, lighting, lens, camera pose or time-dependent shading invalidates reuse. Only the compiler's restricted static products are eligible. The animation checks do not certify arbitrary Blender scenes, drivers or plugin shaders.

## What was learned

For phase p and tap j, define z = j − p, x = z² / 16. A generated program evaluates

    response(x) = (1 − x)^k / (1 + a x + b x²)

inside support, with zero response outside. Only bounded arithmetic expressions run in the [Capsule](../experiments/capsule.py) worker. The controller supplies 256 equally spaced x values including both endpoints. It withholds pictures and targets. The host linearly interpolates these responses at the eight squared distances for each of 256 phases. Normalizing these weights reproduces a constant. It does not generally reproduce a linear ramp.

To preserve the projected center of each ray bundle, give each tap a factor exp(λ z). Renormalize. Newton updates on the mean signed displacement use its derivative, the variance. Six steps give a near-zero first moment. Reject any table that fails positivity, symmetry, centroid, continuity or normalization checks. Exponential reweighting is the minimum relative entropy adjustment of a positive prior under an exact mean constraint. The search grammar, moment correction and scoring rule are engineered. Leonardo selects a response and nonlinear parameters within those bounds. We make no priority claim for these mathematical components.

The training set is the [public dark bottle](../evidence/21-atelier/plate). Five frames at 1, 24, 48, 72 and 96 each supply ten 16 × 16 interior blocks with large bilinear errors and ten other blocks drawn with a fixed seed. Compute the loss on continuous display codes over each central crop with a one-pixel halo for diffusion. Add RGB and luma mean absolute errors, 60 times mean normalized residual variance and 22 times its worst decile mean. Normalize by the sum of luma variances plus (0.03 × 255)². This is only a fitting surrogate. Use the existing pixel protocol to evaluate actual delivered frames.

The controller scores 75 response shapes, five values for highlight expansion and four diffusion rates. A second run adds synthetic correlated and uncorrelated perturbations of equal sign across channels. The noise distribution stresses the model, without claiming to reproduce the Cycles noise distribution. Both searches chose k = 11, a = 1, b = 0 and highlight bend 0.96. The first chose rate 1/16 and the stress run chose 3/16. These values apply to 8-bit display codes passed through a reversible rational expansion, per-channel separable filtering, its inverse and symmetric bounded diffusion. The transform only approximates linear mixing of illumination.

## Development decisions

We tested on the retired study 1 procedural kettle with a different shape, material and luminance distribution. One block missed the 0.92 floor at frame 29 for both automatic searches. We then screened [40 directional variations](../evidence/22-foundry/stress.json) on nine kettle frames, including weak blocks. For one-axis motion the selected version uses rate 3/16 along motion and 1/16 across with difference scale 20. It preserves a lower average luma error than the strongest minimum-score variant. This explicit engineering choice used the retired kettle. Two-axis moves use the mean rate on both axes throughout so the frequency response stays fixed at the corner. The solver can reuse the projection along a constant axis of each segment.

| 96 frames of the retired kettle | Mean luma MAE | Mean SSIM | Weakest block |
| --- | ---: | ---: | ---: |
| Initial pipeline with linear weights | .00204228 | .99456611 | .889002 |
| First fit | .00182039 | .99521679 | .918710 |
| Noise-stressed fit | .00184235 | .99525485 | .919263 |
| Directional with linear weights | .00201208 | .99467008 | .892785 |
| Directional with learned weights | .00182748 | .99526230 | .921006 |

The change from .919263 to .921006 depends on tuning the diffusion. A precise 0.9210 floor is too close to the boundary for a general guarantee. No development view contributes to the independent score.

## Replay

Run on the validated Mac from the project root in the pinned Python environment. Capsule uses its own deny-default sandbox and checks read, write, network, process and resource protections. OUT must be a fresh existing directory.

```sh
P=evidence/21-atelier/plate
python -m experiments.take_aperture_fit "$P" "$OUT/aperture.json"
python -m experiments.take_aperture_fit "$P" "$OUT/robust.json" --robust
python -m experiments.take_aperture_dev "$OLD_OPTICS" "$OUT/validation" --full
python -m unittest discover -s tests -p test_take_aperture.py
```

Set OLD_OPTICS to the original optical output folder. Use the [study 1](../evidence/20-studio/README.md) procedural G learned capture and scene/gate.json offsets, with its original G direct frames as targets. Do not substitute the recomposed kettle. The `dev-*.json` files under [the study directory](../evidence/22-foundry) contain all frame metrics. `aperture.json` and `robust.json` include all candidate scores, worker protection checks and the winning program. The deployment file `directional.json` extends the latter with the two selected constants.

For a new shot, run `experiments.take_pair --aperture` on independently generated direct, bilinear and aperture takes. It checks hashes, matched plans, camera travel, lens, subject stability and rendered sequences. It reconstructs all 96 candidate PNGs again from the plate and checks exact output hashes. This requires the same Pillow, NumPy and PNG environment. It also evaluates the previous adaptive method and the identical new pipeline with only the learned weights disabled. The latter is the attribution control. Inspect every metric, the creative votes and elapsed time together.
