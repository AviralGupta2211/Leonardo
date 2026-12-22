# Benchmark, acceptance and release

[Leonardo IV roadmap](LEONARDO_IV.md) · Research protocol

Proposed order of work for the post-reset run. Publish the strongest defensible result at every stage. Keep the evidence for regressions and inconclusive tests. An engineering improvement, a passed film and a qualified speedup are different results.

## Read the starting numbers correctly

[Direct](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/66-direct/README.md) is a development comparison on two layouts of the same known mechanism. [Fluxfilm](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/74-fluxfilm/README.md#L5-L14) failed local checks on 192 of 192 frames. Its apparent 5.75× aggregate time ratio cannot be credited at equal quality.

| Development time in seconds | Original | Edit |
|---|---:|---:|
| Earlier Direct workflow | 116.069 | 116.806 |
| Provisional budget at 10× | 11.607 | 11.681 |
| Rejected Fluxfilm workflow | 20.783 | 19.711 |
| Recorded GPU interval alone | 14.150 | 14.430 |
| Elapsed time outside that interval | 6.633 | 5.281 |
| GPU time left if all other elapsed time stays fixed | 4.974 | 6.400 |

Those last budgets would require about 2.84× and 2.25× faster GPU intervals while also fixing the image. They are sensitivity estimates on historical runs. Repeat on the same Mac under controlled conditions. Capture one wall clock and overlapping intervals, with separate reporting of setup, tracing, guides, reconstruction, transfer, encoding, verification and review.

Let R be matched conventional rendering, E accepted conventional delivery and H the non-render time on the candidate’s critical path. The candidate render must fit within min(R/10, E/10 − H) when the measured delivery decomposes into render time plus H. If that allowance is zero or negative, reduce other work or overlap it safely before tuning rays again. Use actual wall time to decide.

## Parallel development with one owner per interface

Use [the existing GitHub board](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/AGENT_COORDINATION.md). Assign one issue, isolated worktree, owner, revision and acceptance test per change. Freeze the benchmark and shared schemas before comparing submissions. Keep implementation, evaluation and integration separate.

| Owner | Parallel work | Handoff or stop condition |
|---|---|---|
| Orchestrator | Usage, scope, queue, scene and frame contracts | Accept only compatible revisions, schedule hardware tests and keep the rollback point. |
| Astra 6.3 and native engineering | C++ worker, Metal kernels, film buffers and reconstruction | Feature-off parity, transfer costs, raw and reconstructed images. |
| Lighting researcher | Visibility, fresh proposals and reused light distributions | Analytic checks and comparisons with changing lights and moving blockers. |
| Sampling researcher | Pilot allocation, block risk, timing and numerical checks | Frozen policies, extra samples, caught and introduced failures. |
| Scene construction | Procedural components, licensed assets, relationships and physical checks | Reopenable scene with measurable intent and a structural revision. |
| Editing and review | Timeline, masks, tracking, sound and deliberately broken controls | Two versions and independent verdicts with reasons. |
| Independent evaluator | Hidden inputs, reference calibration, quality and replay | Results on the exact revision without candidate access to reference answers. |

Test local DeepSeek on error traces and Kimi on visual defect localization against the strongest deterministic checks. [Earlier motion trials](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/18-models/README.md) found ties with geometry. Use each model only where its measured contribution justifies the cost. Use Grok or free hosted models only if already available at no added cost and only for public or abstract questions. Log model versions and failures. Never expose private media or sealed inputs.

Run code design and review concurrently. Reserve the M3 Pro for one scored workflow at a time. Keep inference and competing GPU jobs away from timed runs unless charged to the workflow itself. Log power, memory pressure, swap change and competing activity. A second reviewer must assess the actual revision independently.

## Milestones in dependency order

| Stage | Work | Evidence needed to advance |
|---|---|---|
| A · Reproduce | Pin sources and versions. Reopen both known layouts. Repeat Direct and the existing worker with switches off. | Verified output identities or explained differences, reproducible clocks and an accepted reference protocol. |
| B · Isolate | At 360p, test lighting and sample identities, motion, shadows, reflections, cuts and invalidation. Repeat at 720p. | No stale data, independent raw checks and a credible route to the complete time budget. |
| C · Combine | Run all eight combinations of reconstruction, transport reuse and adaptive sampling on both layouts. | Sixteen 1080p development films for the complete matrix, plus conventional references. Report unfinished cells. |
| D · Challenge | Repeat the best passing candidate and control with fresh seeds, reversed order and a new development variation. | Check full motion, surprise revision and recovery. A failed quality gate prevents promotion. |
| E · Qualify | Freeze methods and evaluate the independent six briefs once the entire attempt can fit. | Six separately scored originals, six timed structural revisions and an explicit result for every incomplete case. |
| F · Finish | Compare a matched live-action and CGI production to a conventional edit with the same brief and assets. | Accepted editable timeline, sound and finished film. Credit the third 10× target only after a qualifying baseline exists. |

At C, compare all switches off, the three individual switches, each of three pairs and all three together. Fix scenes, sample laws where comparable, guide quality, display transform, frame times and reference inputs. For each factor compare its on and off results with the other two fixed. Check interactions on raw time, worst local error and motion. Never multiply isolated ratios.

Start with matched primary sample counts, then repeat contenders at equal time. Count actual light, shadow and secondary queries. For confirmation, alternate order across at least three paired repeats when feasible and show every time, median and range. Separate cold start from repeated use. A single exploratory run remains provisional.

## Protect the quality claim

Use all [six original checks](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/TAKE_METRICS.md#decision-and-inspection) on the same ungraded display transform. At 1080p there are 8,160 blocks per frame including the partial final row. Score every block, all 96 frames and 95 transitions. Preserve raw linear evidence for estimator diagnostics.

| Measure | Limit |
|---|---:|
| Worst frame mean absolute luma error | ≤ 0.025 |
| Worst frame mean absolute RGB error | ≤ 0.035 |
| Worst single-channel block error | ≤ 0.150 |
| Worst temporal error | ≤ 0.020 |
| Lowest frame mean structural similarity | ≥ 0.92 |
| Lowest individual block structural similarity | ≥ 0.92 |

[Witness](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/46-witness/README.md#L3-L16) showed that changing the random seed made Cycles miss the local floor in all six tested views. Leonardo IV will use independently validated references for final quality judgments. Keep the original comparison as a regression report. Its result cannot overturn the validated verdict by itself.

Across three poses per layout, two 64-sample-cap Cycles runs disagreed on 921 of 48,960 blocks. At the lower cap of eight, 3,010 blocks disagreed. The views are related, so these counts describe the test inputs. They do not establish an error rate for future scenes.

### Proposed reference protocol

**1. Lock the conditions.** An evaluator separate from the rendering team records the editable scene revision, camera, scene time, shutter, light state, allowed light paths, exposure, sample settings, seed groups and color transform. Pin code and inputs before comparing results. Both methods receive identical scene inputs. Withhold all validation images and scores from their planning and repair code.

**2. Set a finite budget before any scored attempt.** On disclosed development shots, try fixed sample levels such as 64, 256 and 1,024 per pixel. These are trial settings. Use measured cost and convergence to choose a ladder, a maximum time per shot and an independent confirmation allowance before revealing the six briefs. Apply the same limits to each brief. Keep the panel sealed if a credible attempt cannot fit.

**3. Establish repeatability.** For each matched scene, produce two independent Cycles sequences at a given level, with separate random streams. Compare all 96 frames and 95 transitions using the six unchanged checks. If they disagree, move both to the next predeclared level. Save every attempt. A few passing poses can guide development but cannot qualify a sequence.

**4. Test for shared mistakes.** Check analytic or independently computed cases for clear and blocked lights, moving shadow boundaries, visibility after a crossing and constant radiance. Compare selected hard frames to a separately seeded, higher-sample render with denoising off in scene-linear space. Set tolerances from the development controls in advance. A shared material, geometry, exposure or filtering error can survive a seed change.

The [moving-shadow calculations](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/26-shadows/README.md#L1-L16) can check simple direct-light cases. Use them within their geometric assumptions. They give no assurance about all indirect paths, glossy materials or human perception.

**5. Confirm and freeze.** Name one sequence as the reference in advance. Require a new, held-back independent sequence to agree with it under all six checks. Run that confirmation once after selecting the sample level. Freeze the reference, confirmation and identities before opening candidate scores. If confirmation fails, a shared error is unexplained or the cap is exhausted, mark the result inconclusive for this run.

**6. Compare both workflows.** For a fixed scene, apply the same six checks to the conventional and experimental outputs against the frozen reference. Use the held-back sequence as a sensitivity check. If the verdict changes with the validated reference, withhold the speed claim and investigate. Record every worst region and time. Never exclude a difficult block or switch to the most favorable seed.

**7. Check the actual brief.** Independently authored scenes may have different valid compositions. Validate each render against a matched reference for its own locked scene. Judge story beats, camera, physical behavior and editability against the shared brief using two independent blind approvals. For real footage, use captured moments, tracking checks, sound and playback. Never treat two different valid edits as pixel-identical targets.

| Outcome | What counts |
|---|---|
| Reference uncertain or missing | Publish uncertainty and cost. Leave the shot in the panel with no speed credit. |
| Stable reference, failed candidate | Record the defect. Preserve the attempt and recovery cost. |
| Stable reference, no conventional pass | Report candidate quality, coverage and elapsed time only. |
| Both workflows pass | Compare charged elapsed times. Report each goal and each original separately. |

Keep the earlier reference score, recurring failures and signed error estimates as diagnostic evidence. Report reference construction and independent validation costs separately. Any work used to make or repair an actual delivery, including per-shot reference calls, is charged to that workflow. The research reference never sets the speed denominator.

## Generalization and release

The [earlier 0/6 result](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/23-field/README.md) included missing scene concepts. In parallel, translate each disclosed practice brief into observable parts, motion, contact and camera requirements. Try procedural construction and licensed component assembly. Independently reopen the result and reject a wrong subject even if its pixels score well.

Keep [the six unseen briefs](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/LEONARDO_III.md#L18-L24) separate from development and one another. Freeze code, assets, budgets and policies before revealing any. Use two briefs each for known behavior, new interactions and new effects, with one stationary and one moving camera in each pair. Require moving geometry, changing illumination, two independent blind approvals and a surprise edit. Keep learning on a separate branch until the panel closes.

Publish each accepted or rejected attempt with inputs and permissions, hashes, versions, seeds, stage timings, settings, all checks, worst frames, intervention, review, replay instructions and rollback. Require a withheld transfer test before adding a technique to the skill ledger. Keep private originals and restricted media outside the public repository.

For each promoted technique, record supported inputs, rejected inputs, the earliest sign of failure, the control that beat it, costs to discover and use it, the exact revision and how to disable it. When the saving per accepted use is positive, divide discovery time by that saving and round up to estimate the number of uses needed to recover the investment.

At the weekly ceiling, preserve a checkpoint with the last verified result, costs, unfinished work and next decisive test. Avoid starting work that cannot be checked in time. A draft PR needs passing CI, review of its exact current commit and all acceptance criteria before merge. Restore the last working version if a subsequent check fails.
