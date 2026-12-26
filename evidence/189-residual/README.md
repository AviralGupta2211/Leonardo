# Which errors repeat across seeds?

[Question #189](https://github.com/AviralGupta2211/Leonardo/issues/189) ·
[Per-view fits, counts and held-out scores](results.json)

**A single adjustment per view misses the hardest patches.** At 16 primary
samples the fitted brightness adjustment reduces mean squared error by 1.24
across all eligible pixels, yet increases it by 0.47 on the persistent group.
Of the 37.86 squared codes of estimated repeatable error there, 30.50 are
variation within blocks. The next useful experiment should isolate reconstruction
and surface shading locally while keeping the path samples fixed.

## Frozen comparison

Reuse the exact [allocation panel](../185-allocation/README.md). It contains
36 three-surface candidates and 12 fixed 2,048-sample controls in six 1080p
views of Hero. Pair candidate seeds 37 and 271 with control seeds 12011 and
14009 in order. Keep the four disputed locations excluded. Of the remaining
48,956 locations (12,440,576 pixels), 541 (138,240 pixels) fail both controls
on both paths at all three sample counts. Report these, the complement and
the complete eligible population. Weight pixels equally including the last
partial row of blocks.

All numbers below use displayed 8-bit luma, in squared code values per pixel.
MSE averages the two paired errors. The product multiplies their signed errors
pixel by pixel before averaging. The corrected column averages the four possible
candidate-control squared errors, then subtracts half the candidate pair MSE
and half the control pair MSE. Repeat this calculation separately for the
16×16 block means and for deviations from those means. Their sum recovers
the corrected column up to rounding.

| Population | Samples | MSE | Product | Corrected | Block means | Within blocks |
|---|---:|---:|---:|---:|---:|---:|
| All | 4 | 28.33 | 18.04 | 18.04 | 6.64 | 11.40 |
| All | 8 | 22.24 | 14.97 | 14.96 | 6.46 | 8.50 |
| All | 16 | 18.12 | 12.78 | 12.78 | 6.35 | 6.44 |
| Persistent | 4 | 93.77 | 63.70 | 63.70 | 10.32 | 53.38 |
| Persistent | 8 | 74.95 | 49.65 | 49.65 | 8.68 | 40.97 |
| Persistent | 16 | 58.35 | 37.82 | 37.86 | 7.36 | 30.50 |

## Can one simple adjustment explain it?

For each view and sample count independently, fit one coefficient set on all
eligible pixels of one pair. Score on the opposite pair, reverse once and
average. Test each family separately. Offset adds a constant, contrast scales
deviations from each candidate block mean and translation uses the first-order
image gradient with a half-pixel Euclidean limit. The table gives changes in
MSE. Positive numbers mean more error.

| Population | Samples | Offset | Contrast | Translation |
|---|---:|---:|---:|---:|
| All | 16 | −1.2407 | −0.0038 | −0.0047 |
| Persistent | 4 | −0.4264 | −0.1101 | +0.0307 |
| Persistent | 8 | +0.1796 | +0.0115 | +0.0315 |
| Persistent | 16 | +0.4718 | +0.0467 | +0.0134 |

Two seeds cannot establish convergence. Interpreting the corrected value or
product as squared bias requires independent draws and a fixed mask. Selection
uses both seeds here, even though coefficients are held out. This can bias the
estimates and the scored gains. The controls can share systematic errors.
These are diagnostic fits only. They do not identify a physical cause, change
a single delivery pixel or earn speed credit.

## Replay

From a checkout with the original [candidate](../160-transport/README.md)
and [control](../173-reference-pair/README.md) capture roots, using Python 3.11,
NumPy and the image dependencies for #185, run

```sh
PYTHONPATH=src python -m experiments.allocation_residual_report "$STUDY" "$REFS" /tmp/leo-189-new.json
cmp /tmp/leo-189-new.json evidence/189-residual/results.json
PYTHONPATH=src python -m pytest -q tests/test_allocation*.py tests/test_residual_evidence.py
```

The report pins both #185 artifacts and checks the source images. Three local
replays produced identical JSON. The published evidence supports aggregate
checks without the local raw images. Full pixel recomputation needs those
images. Use a fresh output path and the same numerical environment for byte
comparison.
