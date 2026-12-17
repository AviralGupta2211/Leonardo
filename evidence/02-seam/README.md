# 02 · Find a defect missed by the first contract

![After replacing the floor with a curved studio backdrop](after.png)

A reviewer noticed the horizontal band at the top of the [previous result](../01-studio/after.png). This was a human discovery during development. The new image observer identifies coherent signed row changes across at least 75% of the width in the top 9%, matching both sides and suppressing gentle gradients. It will miss short seams and can flag intentionally horizontal artwork.

The controller took the prior winner as input, measured a peak of 17 luma codes against a trigger of 5, and replaced the plane with a curved, editable backdrop. The new peak was 0 over 24 frames. Worst framing margin stayed at 9.5%. Median p95 went from 0.614 to 0.612. The two full passes took 11.16 s. No hand edits inside the run. See [the recorded pair](report.json). The image test and geometry gate ran on the saved shots.

```sh
leonardo improve --plan output/studio/take-03/scene-plan.json --out output/seam
leonardo improve --case uneven --out output/negative
```

The first command assumes the stage 1 output from commit fb520b5. The second is a negative control with one lifted foot. It should return 3 and preserve the original. The [initial abstention](../01-uneven/report.json) was recorded with the stage 1 policy.

## What changed after review

The stage 1 report used an inferred response for exposure. Its original SQLite file has been retired. The updated controller keys memory by a new version, keeps an estimated response only for analysis, and stores only actually applied, accepted parameters from full steps. Mixed edits receive no single-skill credit. A cold run cannot change the training ledger. Separate clipping and brightness tests prevent aggregate scores hiding regressions. The horizon-only run above predates these bookkeeping changes, which do not change the applied backdrop setting.
