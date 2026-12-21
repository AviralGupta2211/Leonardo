# Signal · Separate glossy highlights from uncertain visibility

[Measurements](study.json) · [Source](../../experiments/signal_shader.py) · [Controls](../49-quota/README.md)

The trial uses the same moving cameras, gears, receivers, lights and three 1080p poses per layout as Quota. At four primary samples, the number of local blocks rejected by both agreeing Cycles controls fell by 37.7%. GPU time more than doubled. Every treatment missed the local quality threshold. This is a probe study, with no full-take temporal test or delivery claim.

## What changes

Consider the direct component of a highlight. Filtering the whole value across a neighbourhood can flatten a reflection even with perfect visibility. Signal integrates an **unoccluded prediction** P independently at every first hit. It places a warped 4 by 4 Gauss–Legendre rule on the lamp rectangle, with density concentrated near the mirror direction according to GGX roughness and foreshortening. Each node evaluates the surface response and the solid-angle conversion. The tracer also accumulates visible contributions D and their blocked counterparts B using the same proposals and multiple importance weights. These extra statistics reuse the visibility calls.

Reconstruct direct light as P times the local weighted sum of D divided by the corresponding sum of D+B. This ratio of sums gives bright proposals more influence, even when blocked. Filter the remaining paths separately. Ratios, half-precision storage, finite quadrature and pooling across samples or lamps can all bias output. In particular the visibility estimate can bleed over thin blockers, and a finite rule can miss sharp peaks at grazing incidence. The numerical tests cover a limited set of configurations.

## Measurements

Each entry is **repeatable rejected blocks / summed GPU seconds** across six exposures. All use seed 37. Identity uses the stock Relay joint filter at two and four samples and tangent at eight. The other arms use Signal's filter structure. Comparisons with identity include this filter change.

| Arm | 2 samples | 4 samples | 8 samples |
|---|---:|---:|---:|
| Identity | 11,209 / .402 | 9,117 / .774 | 4,630 / 1.953 |
| Separate direct and remainder | 10,934 / .429 | 7,833 / .784 | 6,104 / 1.900 |
| Predict P, filter D against P | 10,809 / .842 | 6,348 / 1.588 | 4,552 / 3.694 |
| Use D/(D+B) without sharing | 20,397 / .796 | 10,984 / 1.561 | 7,663 / 3.660 |
| Signal | 9,300 / .858 | 5,682 / 1.613 | 3,762 / 3.628 |

A block counts if both 64-sample seeds agree with each other at the .92 local SSIM floor and both reject the treatment. Count reductions can hide other failures. The unmasked floors, GPU time, worker wall time, hashes and reference identities are in the ledger. A single alternating order on one M3 Pro gives no confidence intervals. Rendering used no reference pixels. Scoring followed generation.

## Replay

Use the audited Forge hero with Relay, Witness and Quota inputs. Set Y to the Python interpreter with Pillow. Use a fresh destination for generation. Omit `--render` to recheck the same files offline with a new report path.

```sh
export PYTHONPATH=src
"$Y" -m experiments.signal_record output/forge/hero output/alloy output/finish \
  output/light1 output/light1.json --render
"$Y" -m pytest -q tests/test_signal_shader.py
```
