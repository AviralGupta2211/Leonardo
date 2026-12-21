# Glint · Selective integration over glossy surfaces

[Measurements](study.json) · [Signal reference](../52-signal/README.md) · [Implementation](../../experiments/glint_shader.py)

**The combined approximation cut Signal's eight-sample GPU time by 32.8% and increased repeatable local failures from 3,762 to 3,786.** It still costs more than stock Relay. All 90 probes fail the .92 local SSIM floor. There is no quality-qualified acceleration here.

Glint allocates four, six or nine quadrature nodes per lamp according to the apparent rectangle and highlight width. It uses an algebraic warp. Within a pixel, it also groups compatible hits before estimating the unoccluded prediction. Layer, object, material, normal, view and roughness constraints limit grouping. The result is weighted by group population. All visibility queries remain. The adaptive and shared arms isolate each change. Only the unoccluded estimate is changed relative to Signal.

Both techniques introduce bias. Grazing reflections and thin occluders can expose integration error, partial coverage can mix dissimilar hits and group membership can jump during motion. Signal's ratio also needs valid visibility support throughout filtering. Unsupported neighborhoods can darken. For clarity, the separate transfer ablation in the Signal study used P + .004 as the denominator. The Signal control here uses the blocked-plus-visible denominator.

| Samples | Relay | Signal | Adaptive | Shared | Combined |
|---|---:|---:|---:|---:|---:|
| 2 | 11,209 / .413 | 9,300 / .854 | 9,355 / .665 | 9,301 / .757 | 9,354 / .602 |
| 4 | 9,117 / .749 | 5,682 / 1.561 | 5,718 / 1.191 | 5,672 / 1.294 | 5,722 / 1.082 |
| 8 | 4,630 / 1.919 | 3,762 / 3.695 | 3,785 / 2.901 | 3,766 / 2.928 | 3,786 / 2.483 |

Each cell gives repeatable rejected blocks and GPU seconds summed across six 1080p exposures. The two Cycles controls must agree with one another and reject the treatment for the block to count. There is a single timed order per arm. These three poses per shot cannot measure temporal stability. Small differences require replication.

**Discarded pilot.** The generator changed during the first pass. The final shader comparison refused to certify the run. That consumed 30 worker launches with 28.01 seconds summed driver time. We froze the generator, checked both control sources against Signal, and rendered every arm again from a fresh destination. Only the second run appears in the ledger.

## Replay

Start with the same inputs as Signal. Remove `--render` to rescore artifacts into a fresh output file.

```sh
export PYTHONPATH=src
"$Y" -m experiments.glint_record output/forge/hero output/alloy output/finish \
  output/glint2 output/glint2.json --render
"$Y" -m pytest -q tests/test_glint_shader.py
```
