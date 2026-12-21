# Guided reconstruction with selective shadow rays

[Paired images, costs and error intervals](study.json) · [Shadow policies](../53-veto/README.md) · [Guided reconstruction](../54-fusion/README.md)

Applying the strong shadow policy inside guided Fusion saved **10.4% of GPU time** at eight samples. It increased the aggregate repeatable failure count by 33. At two samples the midpoint policy reduced it by 89 with a small timing change. Neither result passes the local floor. Do not promote either policy.

## Six matched probes per arm

All runs use the same private Metal worker, OIDN profile 2, seed 37, original and edited Forge layouts, and frames 1, 48 and 96. Each cell lists repeatable rejected blocks and total GPU seconds. The last column is the maximum absolute change in one displayed RGB channel from guided identity across the six eight-sample exposures.

| Policy | 2 samples | 8 samples | Largest 8-sample change |
|---|---:|---:|---:|
| Identity | 7,080 / .9685 | 1,557 / 2.4214 | 0 |
| Exact | 7,080 / 1.0009 | 1,557 / 2.5337 | 0 |
| Selective | 7,090 / 1.1808 | 1,559 / 2.3138 | 16 |
| Strong | 7,139 / 1.0709 | 1,590 / 2.1704 | 20 |
| Indirect | 7,077 / .9986 | 1,560 / 2.2718 | 20 |
| Midpoint | 6,991 / .9509 | 1,576 / 2.2448 | 20 |

Each counted block fails against two agreeing independent Cycles controls. The exact policy gave identical RGB here. The two-sample strong policy changed at least one channel by 129 codes. A small average difference is insufficient for an edit or render decision. The ledger's ray bounds are conservative. We did not instrument this combined worker. There was one timing per layout and policy, with offline CPU scoring concurrent on the same machine. Full-take temporal scores, accepted movies and end-to-end timing for this combination remain unmeasured.

## Sensitivity to reference noise

For an alternative pixel x, identity y and possible target t, the squared-error difference (x − t)² − (y − t)² is affine in t. Allow every target channel to range independently between the two Cycles observations a and b. Its midpoint is the error difference evaluated at (a + b)/2. Its half-width is |x − y| × |a − b|. Summing these half-widths and dividing by the channel count and 255² gives an exact radius for the possible change in displayed mean squared error under this assumption. The implementation computes the dot product using sums of squares of absolute byte differences.

Every paired interval included zero. These two seeds alone cannot establish a robust improvement under the box assumption. The box is a sensitivity analysis. Two noisy controls need not bracket the true expected value, and the intervals carry no statistical coverage guarantee.

## Replay

Use the frozen private build from the Fusion study. Choose fresh destinations for the run and its ledger. Use `--check` for preflight, or omit the flag to recheck a completed run into a new report.

```sh
export PYTHONPATH=src
OIDN="$HOME/Applications/Blender.app/Contents/Resources/lib/libOpenImageDenoise.dylib"
"$Y" -m experiments.kernel3_record output/forge/hero output/alloy output/finish \
  "$OIDN" output/fusion1/build output/kernel3 output/kernel3.json --render
"$Y" -m pytest -q tests/test_kernel3.py
```
