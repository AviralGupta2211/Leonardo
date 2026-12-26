# What can better allocation repair?

[Research question](https://github.com/AviralGupta2211/Leonardo/issues/185) ·
[Block records](blocks.json) · [Decisions and costs](bound.json)

**Allocation alone cannot clear these images.** Even an oracle that knows every
answer leaves 1,525 failures against two 2,048-sample references. At 541 locations
both path seeds fail at all three sample counts. This is a lower bound for choosing
among these three fully reconstructed outputs. Different samples, transport,
filters or denoising contexts can change what is achievable.

## Measurement

Use the three-surface controls from [the ladder](../160-transport/README.md),
four, eight and sixteen primary samples per pixel. The six Hero views are original
and edit at frames 1, 48 and 96, each rendered with seeds 37 and 271. Keep their
36 PNGs fixed. Analyze the earlier cap-64 pair separately from the
[fixed 2,048 pair](../173-reference-pair/README.md). The latter still has four
disputed blocks. Neither pair is certified.

A block recurs when both comparisons fall below 0.92 luma SSIM on a block where
the references agree locally. Out of 48,960 view locations, 921 are excluded by
cap-64 and four by fixed 2,048. The tables count each seed separately. Both-seed
intersections count each location only once. A different exclusion set changes
the population. Comparing the two totals directly would be misleading.

| Assignment | Cap-64 failures | Fixed 2,048 failures | Mean primary samples/pixel including pilot |
|---|---:|---:|---:|
| Uniform 4 or oracle capped at 4 | 5,681 | 5,811 | 4 |
| Uniform 8 | 3,160 | 2,804 | 8 |
| Uniform 16 | 2,003 | 1,690 | 16 |
| Oracle capped at 8 or 16 | 1,822 | 1,525 | 4.254 or 4.265, excluding access to answers |
| Detail first | 3,249 | 2,853 | 12 |
| Inverted order | 5,680 | 5,798 | 12 |
| Fixed permutation | 4,494 | 4,426 | 8 |

Under cap-64, 685 locations fail all three counts for both seeds. The corresponding
fixed-2,048 count is 541. Increasing from 8 to 16 clears 1,276 and introduces 119
under cap-64, or clears 1,218 and introduces 104 at fixed 2,048. Selection can
therefore outperform uniform 16 on this objective. It cannot cure persistent errors.

## Cost and oracle proof

Each view has 8,040 full 16 × 16 blocks plus 120 clipped 16 × 8 blocks. Charge all
2,073,600 pixels, including excluded locations. Start every block at four samples.
For each failing block with at least one passing output, choose the cheapest passing
level. A change costs the incremental samples per pixel times that block's pixel count.
Every such repair saves exactly one failure. An exchange replacing any expensive
repair by a cheaper unselected one conserves the objective. Sorting by cost then
raster index gives a deterministic minimum count and minimum primary charge for the
budget. A passing four-sample block never benefits from a change in this objective.
Every attainable repair fits the 8-sample cap on every pose here.

The oracle reads the references and **all already denoised outputs**. Its primary
count describes a hypothetical assignment. It excludes learning where to spend,
rendering unselected results, shared denoiser neighborhoods, rays after the first
intersection, seams, reconstruction, motion and encoding. No stitched frame was
created. No attainable timing or speed credit follows from the oracle.

## Blind comparison

Before reading reference colors the collector ranks the other path seed's four-sample
display luma. Each block's score gives 50% weight to fine detail, 25% to adjacent
differences and 25% to range. The terms use exact rational arithmetic and clipped
counts, with raster ties. The inverted schedule reverses that ordering. Random sorts
the SHA-256 digest of `185/` followed by the decimal block index, once for all views.
This is one data-free comparison order. Variation across random orders remains untested.

Each ranking promotes four to sixteen until it spends eight on average, skipping
unaffordable cells. Detail and inverted charge an additional four per pixel to
compute a separate pilot for each target. Random needs none. All three spend the
same primary target count here. The pilot ranks better than random on aggregate
but beats uniform eight on only five of twelve renders for either panel. The same
images serve as targets and pilots in opposite directions. The results are paired
and exploratory. They are unsuitable for an independent held-out claim.

## Reproduce

Use Python 3.11 from the checkout root. Public replay requires no renders.
The block records contain input hashes, complete rankings, control
disputes and three sorted failure sets per seed. They reproduce assignments, counts
and costs. To check their derivation from pixels use the retained assets below.

```sh
export PYTHONPATH=src
D=evidence/185-allocation
python -m pytest -q tests/test_allocation*.py
python -m experiments.allocation_bound_report replay-185 --blocks "$D/blocks.json"
cmp "$D/bound.json" replay-185/bound.json
```

For private replay set `STUDY` to the complete #160 study with the full depth ladder,
`OUT` to the output root including Forge and finish, and `REFS` to the exact #173
batch folder. Use a fresh destination and the pinned local environment.

```sh
python -m experiments.allocation_bound_report measured-185 --captures "$STUDY" "$OUT" "$REFS"
cmp "$D/blocks.json" measured-185/blocks.json
cmp "$D/bound.json" measured-185/bound.json
```

Two complete local extractions agreed byte for byte. New captures can change identities.
Revert this isolated study to remove it. No changes to the renderer or the original shots.
