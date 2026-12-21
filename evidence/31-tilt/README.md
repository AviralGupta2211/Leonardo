# When an analytic prediction helps, and when it hurts

[Derivation and replay](derivation.md) · [Uniform sources](uniform.json) · [Textures](textured.json)

The previous direct-light method needed parallel planes. This experiment handles a tilted light, tilted receiver, overlapping moving parallelograms and a horizon cutting through the source. We evaluated three trajectories on a single M3 Pro CPU thread. The controls are irradiance estimates at points. No rendering or delivery score follows from them.

## Uniform light

The largest absolute discrepancy between clipped angular integration and an independent 512 × 512 midpoint ray grid was **0.00002019 or less** over 288 poses. The grid has finite resolution. Angular integration took 48, 73 and 34 microseconds per 96-pose trajectory at the median of five rotated method orders, including repeated clipping at each pose. The corresponding ordinary 32-ray times were 60, 88 and 50 microseconds.

| Trajectory | Ordinary 32 rays | Ordinary 64 rays | Fixed correction | Adaptive correction |
| --- | ---: | ---: | ---: | ---: |
| Development | 0.004768 | 0.002851 | 0.010450 | 0.009811 |
| Four rolling blockers | 0.002120 | 0.001180 | 0.004575 | 0.003806 |
| Grazing | 0.001818 | 0.001048 | 0.003638 | 0.002491 |

Numbers are median RMSE against the angular result. Both corrections cost about 32 rays including the pilot. Adaptive sampling improved on fixed correction on all three tracks but lost to ordinary 32-ray sampling on every track. Its development p99 absolute error was 0.0382 against 0.0159 for ordinary sampling, with a median maximum of 0.1460. Occasional negative estimates survived. Do not deploy the whole-estimate gate.

## Integrating a smooth directional approximation

We next fit a UV light texture from five samples, integrate a quadratic approximation in direction over the visible domain and sample only the signed residual. For the smooth bilinear texture, 16 correction rays beat even 256 ordinary rays on all three tracks, including the cost of the angular fit. One texture across three paths is a narrow result.

| Trajectory | Ordinary 64 | Ordinary 256 | Quadratic + 16 | Quadratic + 64 |
| --- | ---: | ---: | ---: | ---: |
| Development | 1979 / 1020 | 711 / 3420 | 181 / 1036 | 53 / 1969 |
| Four rolling blockers | 762 / 1626 | 275 / 4968 | 118 / 1452 | 33 / 2666 |
| Grazing | 737 / 759 | 246 / 2717 | 72 / 807 | 21 / 1496 |

Each entry gives **RMSE × 10⁶ / nanoseconds per estimate**. Errors use an independently coded 384 × 384 midpoint reference. Fixed method order, one machine and short durations limit conclusions. Changing the midpoint resolution from 192 to 384 shifted at least one smooth reference by 0.0000918. Use within-pose variation in the receipt when the grid error is comparable to the measured error. The 64-ray quadratic estimate had 23–38 times smaller within-pose standard deviation than 64 ordinary rays on this smooth field, with higher execution cost.

**Stripes reversed the result.** At 16 correction rays the three RMSEs were 0.03328, 0.01893 and 0.01356. Ordinary 64-ray values were 0.01020, 0.00640 and 0.00433. Out of 4096 estimates per trajectory the correction went negative 672, 711 and 640 times. Adding more rays reduced the loss without beating ordinary 64-ray sampling. For a constant texture the residual vanished and all remaining discrepancy was against the numerical reference. Use deterministic integration for known uniform emission. Restrict the new fit to further tests with smooth fields. No automatic selection policy has qualified.

The complete recorded batch took 4.42 seconds for uniform sources and 1.21 seconds for textures. Child CPU time was 5.00 seconds and peak child RSS was 2.48 MiB. These costs include the numerical controls. Earlier development probes, builds, tests and code review are separate. The coordinator chose the hypotheses, data budget and follow-up texture experiments. No human edited estimates. No paid compute was used.
