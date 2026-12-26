# Which combinations of diffuse and glossy reflections help?

[Issue #167](https://github.com/AviralGupta2211/Leonardo/issues/167) · [Raw controls](lobe-control.json) · [1080p study](lobe-study.json) · [Earlier depth screen](../160-transport/README.md)

**Keep the three-surface control.** Applying separate limits to a four-surface trace removed
most of the additional failures that appeared at the fourth surface. At 16 camera samples per
pixel the count fell from 2,628 to 2,027. The simpler control still had fewer failures (2,003)
and a lower trace cost (631 ms versus 788 ms). The limited three-surface variant gained four
blocks at 4 and 8 samples, lost seven at 16 and had a slower trace at every count. No renderer
promotion, speed credit or final quality claim.

## Experiment

Three camera sample counts, four policies, two seeds (37 and 271), two Hero layouts and
three poses (1, 48 and 96) give 144 new 1920 × 1080 PNG frames. Every trial used the same
Apple M3 Pro, shared queue, AgX transform and guided OIDN. Run order reverses on seed 271.
All 72 comparable control images match [#160](../160-transport/) by SHA-256, including all
sample counts. Trace is the mean GPU interval across all twelve frames of each condition.
Batch cost sums four three-frame jobs, including startup, readback and PNG writes. This
small development screen does not estimate an independent population or a delivery time.

A failure here means a 16 × 16 luma block falls below 0.92 SSIM against **both** earlier
Cycles references where those references agree. The bottom row is 16 × 8. Recurrent counts
cover 97,920 observations before excluding the 921 disputed locations for each seed. The
next column counts positions failing on both path seeds. Worst SSIM includes disputed
locations. Reuse of the same imperfect controls is deliberate for the comparison to #160.
[The separate reference study](https://github.com/AviralGupta2211/Leonardo/issues/169)
measures their disagreement. Temporal quality is unmeasured here.

| Samples | Surfaces | Separate limits | Recurrent | Both seeds | Worst SSIM | Trace ms | Batch seconds |
|---:|---:|:---:|---:|---:|---:|---:|---:|
| 4 | 3 | no | 5,681 | 2,221 | .272 | 158 | 4.81 |
| 4 | 3 | yes | 5,677 | 2,218 | .271 | 167 | 4.56 |
| 4 | 4 | no | 6,339 | 2,489 | .256 | 187 | 4.80 |
| 4 | 4 | yes | 5,699 | 2,229 | .269 | 196 | 4.96 |
| 8 | 3 | no | 3,160 | 1,175 | .403 | 312 | 6.30 |
| 8 | 3 | yes | 3,156 | 1,175 | .403 | 335 | 7.09 |
| 8 | 4 | no | 3,840 | 1,452 | .411 | 370 | 7.00 |
| 8 | 4 | yes | 3,193 | 1,187 | .401 | 396 | 7.51 |
| 16 | 3 | no | 2,003 | 742 | .523 | 631 | 10.16 |
| 16 | 3 | yes | 2,010 | 744 | .523 | 668 | 10.63 |
| 16 | 4 | no | 2,628 | 1,015 | .395 | 748 | 11.65 |
| 16 | 4 | yes | 2,027 | 751 | .517 | 788 | 12.05 |

The four-sample limited three-surface batch finished fastest once, despite the slower trace.
The experiment has no repeated timing trials per seed. Differences of a few blocks or
tenths of a second cannot establish a production advantage.

## One path, multiple histories

[Forge](../../experiments/forge_stage.py) requests at most one diffuse and two glossy bounces.
Cycles [sets separate limits](https://github.com/blender/blender/blob/v4.5.0/intern/cycles/scene/integrator.cpp#L171-L175)
and [tracks path state](https://github.com/blender/blender/blob/v4.5.0/intern/cycles/kernel/integrator/path_state.h#L147-L159).
Here we test a precise opaque-path model. We do not assume the two integrators match.

Hold the geometric path fixed. Write D and G for the two nonnegative RGB components of the
cosine-weighted response, each divided by the **original** proposal density. At depth k
maintain A for eligible paths with zero diffuse events and B for those with one. Begin at
(1, 0). To admit another shaded hit compute, component by component, from the old state

```text
A' = A G if k < 2, otherwise 0
B' = B G + A D                         (k = 0, 1, 2)
```

A + B is the eligible throughput there. This collects the allowed terms of the product
of (Dx + Gy) without subtracting nearly equal radiances. It relies on shared proposals
that do not depend on prior labels. A terminal lamp or sky contribution is evaluated
before the eligibility check for further shading, so the last connection uses the full
response from the previous eligible prefix. The light sampler, visibility, directions,
original PDFs, multiple importance weights and signed detail plane remain unchanged.
The estimate targets this truncated model. A different truncation can change the image.

The [exact CPU oracle](../../experiments/lobe_oracle.py) checks 125 trajectories and 500
prefixes. For a separate GPU check, trace each of eight label words with a factor of two
per chosen scatter. Averaging the eight runs counts each eligible prefix once. Eight poses
times eleven runs (deep, identity, compact and eight words) give 88 raw checks. The largest
absolute RGB discrepancy was 1.78814 × 10⁻⁶ and the maximum error divided by (1 + |mean|)
was 2.49135 × 10⁻⁷, below 32 float32 epsilons. The identity rewrite preserved raw and
display bytes. Signed detail matched across every arm. No diagnostic time was credited.

## Reproduce

From a clean Python 3.11 checkout the oracle and tests run without Apple hardware. Install
the project test dependencies and NumPy for the array tests. For GPU capture use the pinned
[Forge assets, OIDN and LUT from #160](../160-transport/README.md#reproduce) on Apple silicon.
Use the same output tree and a fresh directory. The large raw buffers remain local.

```sh
export PYTHONPATH=src
python -m experiments.lobe_oracle
python -m pytest -q tests/test_lobe_*.py
OUT="$PWD/output"
D="$OUT/lobe-replay"
mkdir "$D"
python -m experiments.continuation_native "$OUT" "$D/build" --oidn "$OIDN"
python -m experiments.lobe_control "$D" "$OUT/finish" "$D/lobe-control.json" --capture
python -m experiments.lobe_study "$D" "$OUT" "$D/lobe-study.json" --capture
```

Omit `--capture` and choose unused report paths for offline replay. Both archived reports
reproduced byte for byte from the retained captures. A new capture has different timings.
Revert the experiment commit to remove these isolated modules and evidence.
