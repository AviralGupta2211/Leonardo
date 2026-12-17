# 04 · Correct the last error without accepting a failed take

![Frame 12 after the verified second correction](after.png)

The [stage 3 reverse case](../03-transfer/06-reverse-warm.json) cost more with memory than without it. This iteration uses one additional candidate when an otherwise successful grouped proposal misses only exposure, and the computed correction is at most one stop. The first candidate remains rejected. Only a complete rerender with all gates passing can replace the incumbent. No skill is promoted from the compound change. A failed refinement falls back to independent controls if the edit budget allows.

After training per [stage 3](../03-transfer/README.md), run

```sh
leonardo improve --case reverse --memory output/validated.sqlite3 --frozen --out output/refined
```

[Run record](report.json). Three takes, 72 frames, 16.51 seconds against the previous six takes and 30.59 seconds. The final median p95 was 0.753 and peak clipping fraction 0.00161. Contact and framing remained inside the gates. The 25.03 s cold comparison did not use memory. These are single measurements on a known development case. The unchanged stage 3 trial driver disables this refinement to reproduce the initial comparison.
