# Reconstruction precision at the quarter-mass boundary

[Archived results](precision.json) · [CPU diagnostic](../../experiments/recon_iv_precision.py)
· [Controls](../170-reconstruction/controlled.json) · [Build](../170-reconstruction/build.json)

The #179 review finding reproduces on the retained #170 captures. The binary64 detail oracle
exceeded the original tolerance in **14 channels at six pixels**. All six lie outside the
sparse grid, which checked 26,928 channels at each stage. Rounding support mass to float32
only for the highlight clamp comparison brought all 14 channels within tolerance.
This diagnostic leaves the shader, scalar oracle,
sparse report, gates and [reconstruction decision](../170-reconstruction/README.md) unchanged.

## Scope and method

The captures use seed 37, four samples per pixel, mode 2 and profile 2. Before and after
the scan, the diagnostic checks source hashes and rebuilds the pinned control report
from 14 receipts, 28 captures and 80 raw arrays across seven methods. The three reduced
methods share identical film, reduced guides and low-resolution OIDN results per pose.

| Pose | Size | Frame | Threshold crossings | Failing pixels | Failing channels |
|---|---|---:|---:|---:|---:|
| Hero original | 640 × 360 | 1 | 251 | 0 | 0 |
| Hero original | 640 × 360 | 48 | 223 | 1 | 3 |
| Fill edit | 1920 × 1080 | 58 | 1,098 | 4 | 8 |
| Fill edit | 1920 × 1080 | 69 | 976 | 1 | 3 |

The [scalar oracle](../../experiments/recon_iv_filter.py) runs in 16-row strips with a
one-cell halo. Each pose contributes one shared reduction and three resolves against the
captured device arrays. Resolve uses the captured reduced inputs to isolate its error.
Each comparison covers 13,824,000 channels across 1,152,000 four-plane reduction cells or
4,608,000 full-resolution RGB pixels. A channel exceeds tolerance when
`abs(device - oracle) / (1 + abs(oracle))` exceeds 4 float32 epsilons for reduction or
64 for resolve. One epsilon is 2⁻²³.

| Comparison | Maximum scaled error | Failing channels |
|---|---:|---:|
| Reduction | 1.01708e-7 | 0 |
| Linear | 1.41349e-7 | 0 |
| Guided | 7.92693e-7 | 0 |
| Detail | 1.05805e-3 | 14 |
| Detail with float32 comparison | 4.39521e-7 | 0 |

Support mass sums four bilinear weights adjusted for normal and albedo agreement.
At Fill frame 58, zero-based pixel (363, 182), mass rounds from 0.24999999999999978
to 0.25. The strict `mass < 0.25` test flips. The blue channel had the largest scaled
error. Across the six affected pixels the largest absolute residual was 2.015e-8.

The comparison changed at 2,548 pixels. The clamp also requires two compatible neighbors
and an isolated peak. Seven oracle outputs changed, including one already within tolerance.
The diagnostic keeps the continuous blend in binary64. Passing rounded mass to the
entire refinement at crossings changed two more outputs through smoothstep.

A separate check used the [Metal tap order](../../experiments/recon_iv_filter.metal) and
rounded each operation to float32. Its threshold decisions agreed with rounding the final
mass on all four poses.
Other inputs can differ. The captures do not expose register values or fused operations.
The scan evaluates neither OIDN nor display and grants no quality, speed or delivery credit.

## Offline replay

From the checkout root with Python 3.11 and pytest installed, the fast public regression
checks the archived bytes, code, source evidence, counts and coordinates without private
assets or NumPy.

```sh
PYTHONPATH=src python -B -m pytest -q -p no:cacheprovider tests/test_precision_evidence.py
```

Full CPU replay needs the retained tree with `dec26/reconstruction-study/build`, all
14 `raw-*` job folders beside it, the linked Forge assets and `finish/agx.png`. Keep
all inputs private. Use the project environment with Pillow and NumPy 2.2.6. The
diagnostic reads the retained worker for verification and never runs it.

From the local worktree at `output/dec26/precision`, select the existing environment.

```sh
OUT=$(cd ../.. && pwd -P)
PY="$OUT/leonardo-iv/env/bin/python"
```

For a clean checkout, set `LEONARDO_RETAINED_OUTPUT` to the absolute retained output
root and activate the matching Python environment.

```sh
OUT="$LEONARDO_RETAINED_OUTPUT"
PY=python
```

With either setup, write to a fresh private directory and compare the report byte for byte.

```sh
set -eu
test -d "$OUT/dec26/reconstruction-study/build"
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$OUT/dec26/precision-private"
RUN=$(mktemp -d "$OUT/dec26/precision-private/replay.XXXXXX")
"$PY" -B -m experiments.recon_iv_precision "$OUT/dec26/reconstruction-study" "$OUT" \
  "$RUN/precision.json"
cmp evidence/182-precision/precision.json "$RUN/precision.json"
```
