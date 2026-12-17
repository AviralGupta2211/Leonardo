# Editable shot compiler, blind study 1

**0/6 general requests accepted, 0/2 transfers, 0/2 matched 2× speedups.** No 10× or 100× results. The new geometry makes some convincing images. It still confuses a plausible rendering with the requested action. No scored attempt received an edit by a person or outside agent. No reviewer could change an attempt.

[Protocol](../../docs/TAKE_STUDY.md) · [Precommitment](https://github.com/AviralGupta2211/Leonardo/issues/32#issuecomment-7803673035) · [Frozen implementation](https://github.com/AviralGupta2211/Leonardo/tree/70bf40eb14ca5bb6188f412b212187c512a3aefe) · [Requests sealed separately](https://github.com/AviralGupta2211/Leonardo/commit/d2b16c3da2cc51d91761d838e88754898c8e7f5c)

Separate Codex agents authored the [six requests](general.json) and [two optical requests](optics.json) without seeing the engine or each other's subjects. These are small AI-authored tests. The optical bottle is an unfamiliar composition of a familiar product type. All eight requests are retired. The new grammars, renderer integration, tests and evaluation were engineered by Codex agents. The [sampling kernel](../../docs/TAKE_KERNEL.md) was selected automatically by the isolated search. Neither DeepSeek nor Kimi ran in these scored workflows.

## Coverage

| Request | Previous draft | New compiler, both asset modes |
|---|---|---|
| A · perfume | No effective turn | [Convincing glass](a-perfume.mp4), overshot the three-quarter view and ended side-on |
| B · fan | Unsupported | Unsupported |
| C · leaf | Unsupported | Species and timing unresolved at preview |
| D · grass | Unsupported | Clip duration interpreted as a precise event, stopped at preview |
| E · tennis | Red ball, wrong setting and rebound count | Seam and trajectory unresolved at preview |
| F · wax seal | Unsupported | [Water splash](f-wrong-medium.mp4) in place of wax, downward motion instead of lift |

[General run receipts](general-runs.json) cover 36 logical evaluations and 24 physical attempts, including 8 encoded movies. Both paths of every new plan were identical with discovery disabled and enabled. Sharing those twelve outputs earns no incremental credit. The recovery law was never exercised. No category passed. The original drafts for A passed their original static-image expectation but failed the common motion test.

The [general review](general-review.json) records two independent AI judgments per technically eligible movie. IDs and order were randomized independently. Small sets can receive the same order. Each judge saw all 96 frames as sheets and inspected five full-size frames. This is a frame-based review, without a human real-time playback assessment. Reviews are listed by physical attempt after unblinding. They are not independent human preferences. All six eligible general movies failed the brief. The two frozen drafts stopped before review.

## Optical transfer

Both workflows produced a long-spout kettle on a reflective table with a dark background. The tip moved about 184 → 94 px instead of 215 → 125 px. Reviewers agreed the motion looked comparable and rejected every G result on fidelity. H stopped after interpreting “Hold the viewpoint fixed” as human interaction.

| G · physical attempt | Machine seconds | Mean luma MAE | Mean SSIM | Worst block SSIM |
|---|---:|---:|---:|---:|
| Procedural [direct](g-direct.mp4) | 115.27 | reference | reference | reference |
| Procedural [bilinear](g-bilinear.mp4) | 13.23 | 0.002249 | 0.993951 | 0.8492 |
| Procedural [learned](g-learned.mp4) | 16.53 | 0.002104 | 0.994378 | 0.8517 |
| Hybrid direct | 132.84 | reference | reference | reference |
| Hybrid bilinear | 15.88 | 0.002345 | 0.993660 | 0.8448 |
| Hybrid learned | 19.44 | 0.002205 | 0.994087 | 0.8463 |

The learned filter reduced average error and improved average SSIM in both variants of one shot. Captures differed at the file level. Repeating bilinear on the identical learned capture confirmed both directions. Every accelerated result missed the 0.92 worst-block floor. The learned filter itself added work over bilinear. Capture reuse accounts for the time reduction. It applies only to the documented stationary camera center and static set.

[Optical run receipts](optics-runs.json) · [Independent visual decisions](optics-review.json) · [Procedural frame scores](g-procedural-comparison.json) · [Hybrid frame scores](g-hybrid-comparison.json)

## Time accounting

Tested on Apple M3 Pro, 18 GPU cores, Blender 4.5.18 LTS, Metal, Python 3.11.14 arm64, Pillow 12.2.0, NumPy 2.2.6. The two offline controllers ran serial GPU work. CPU-only development, checks and reviews sometimes overlapped. One timed attempt per arm, with warm OS caches and uncontrolled background load. GPU energy and reviewer compute are unknown.

| Batch | Procedural s | Hybrid s | Controller wall s including setup | Additional blind preparation and review upper bounds s |
|---|---:|---:|---:|---:|
| Six briefs | 338.28 | 365.12 | 703.45 | 43 + 32 + 41 |
| Two optics | 156.90 | 180.44 | 337.41 | 47 + 40 |

Totals include skips and unsuccessful trials. The additional intervals include both judges and dispatch overhead, rounded outwards to whole seconds. For each set use the larger of the combined elapsed ceiling and the sum of the separately rounded preparation and review durations. The intervals can overlap rendering and are not a continuous wall clock. All fourteen encoded movies were verified against each of their 96 frame hashes and ordered project observations. The separate receipt replays took under one second per batch. The independent paired check took 5.40 s procedural and 4.89 s hybrid. A second, stricter verification took 5.36 s and 5.58 s. Charge each compared arm the full review interval. Charge the candidate all comparison time, setup and extra checks. As neither pair qualified, speed at accepted quality and break-even uses are undefined.

Initial synthetic kernel discovery including held-out assessment cost 1.825 s. Earlier calibration involved eight preview builds (40.75 s total), a development gate (19.48 s), a legacy draft (117.07 s), and two corrected gate runs (42.57 s together). Additional prototype, setup and engineering time is incomplete. No measured return on engineering cost.

## Replay

Use the sealed revision for exact generation and this revision for verification. The evaluator hardening after the run rejects incomplete logs and unsuccessful process exits. Replaying the two comparisons matched every non-timing field. CI now installs FFmpeg. No recipe, threshold or rendered frame was changed after the freeze for this study.

```sh
E=evidence/20-studio
for topic in general optics
do
  sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    python -m experiments.take_run "$E/$topic.json" "$OUT/$topic" --blender "$BLENDER"
  python -m experiments.take_record "$OUT/$topic" "$E/$topic.json" "$OUT/$topic-runs.json"
done
for asset in procedural hybrid
do
  root="$OUT/optics/g-$asset"
  python -m experiments.take_pair "$root-direct" "$root-bilinear" "$root-learned" > "$OUT/$asset.json"
done
```

Use a fresh absolute OUT path, a local Blender executable and the environment in the protocol. See the [review procedure](../../docs/TAKE_BLIND.md). Exact checksums identify this run, not a requirement for identical future Blender metadata, denoising noise or model opinions. Five deliberately versioned movies illustrate the misses. Editable files and original frames stay on the workstation.
