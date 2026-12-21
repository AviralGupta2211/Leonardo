# Autofilm · Forecast the film policy before rendering

A simple time model trained on two gear layouts selected the four-span schedule on a new diaphragm. It predicted **56.76 s**. Measured saved-stage deliveries took **57.89 and 58.65 s**. Both were faster than the two controls tested on each project. Two unmeasured policies remain. This result is a small prospective development test.

| Layout | Native s | Fixed s | Four spans s | Four-span error s | Actual savings vs native s |
|---|---:|---:|---:|---:|---:|
| [Forecast](forecast.json) | 91.87 | 88.36 | 56.76 | — | — |
| [Nine leaves](original.json) | 92.26 | 92.43 | 57.89 | +1.13 | 34.37 |
| [Twelve leaves](edit.json) | 92.06 | 88.44 | 58.65 | +1.89 | 33.41 |

## Method

Fit ordinary least squares to the ten whole-movie clocks from [Window](../56-window/film.json). [Calibration](calibration.json) pins the input digest. The predicted time in seconds is 15.172 plus 0.38531 times total submitted megapixels plus 0.32414 per extra size run. In this model a change must save about 0.84 MP to break even. The model uses no rendered colors, timing from the new layouts or complexity annotations. It cannot distinguish two materials or scenes with identical bounds. The gear native times themselves differed by 13.4 s despite the same model inputs.

The Aster pilot projections were available before the full takes. We generated predictions from each set of 96 [bounds](bounds.json) before running the six full takes. The two inputs and predictions were byte-identical, so we retain one copy. Both report paths reproduce the original forecasts and comparisons. Git history records the completed experiment. Its digests establish content and consistency, without independent proof of forecast time. The two iris variants share a silhouette and count as one new support pattern. The ranking is only checked among native, fixed and four spans. No timing multiplication or unseen-subject credit.

## Replay and fallback

Use Python 3.11 from the repository root. The last command in the loop needs the [Aster film evidence from #117](https://github.com/AviralGupta2211/Leonardo/blob/8590f4715461972767d19c7df6f22acdcc381834/evidence/60-iris/film.json). The pinned file has SHA-256 `b8fdf2669621b396fec8dc555597cde26e5f18344b46f323f010e372e45549e9`. For an isolated checkout without that directory, extract it from the named commit in a separate worktree and supply that path below. The same report can use the three actual film directories instead of a film JSON and shot name.

```sh
set -e
export PYTHONPATH=src
E=evidence/62-autofilm
python -m experiments.autofilm calibration | cmp - "$E/calibration.json"
python -m experiments.autofilm predict "$E/bounds.json" --validated-window | cmp - "$E/forecast.json"
for s in original edit
do
  python -m experiments.autofilm report "$E/forecast.json" evidence/60-iris/film.json --shot "$s" | cmp - "$E/$s.json"
done
python -m pytest -q tests/test_autofilm.py
```

The flag attests that the exact eight-sample Metal profile and finite uniform stage constraints were checked independently. On any new stage recompute bounds at every pose. Validate the actual recipe and geometry before applying a recommendation. Without the attestation use full film. A forecast never authorizes delivery. Keep Window guards, movie readback and independent quality checks. Time for selection, projection pilots and quality review lies outside the predicted saved-stage clock. Ignore the module to roll back.
