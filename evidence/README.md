# Leonardo improvement experiments

The runnable entry point is `leonardo improve`. Read the [setup](../README.md), then start with a fresh output directory. To reconstruct the training ledger and run the paired comparisons, follow [stage 3](03-transfer/README.md). The suite is local. No chat provider, paid inference or cloud GPU is required.

| Stage | Question | Observed result |
|---|---|---|
| [1 · First repairs](01-studio/README.md) | Can the saved project and decoded imagery diagnose a damaged take? | Contact, framing, exposure corrected sequentially |
| [2 · Horizon and rollback](02-seam/README.md) | Can a new measured check catch a defect missed in review? | Top seam dropped from 17 codes to 0. Uneven feet remained unresolved |
| [3 · Transfer](03-transfer/README.md) | Does batching proven controls save work? | 5 takes to 2 on the primary pair. A harder case regressed from 5 to 6 |
| [4 · Residual correction](04-refined/README.md) | Can the near miss be recovered without accepting it prematurely? | 3 takes on the known harder case |
| [5 · Temporal continuity](05-continuity/README.md) | Can the system locate the offending key without rewriting the move? | Both observers located frame 47. Only one sensor key changed |
| [6 · Original shot](06-original/README.md) | Do the controls also work on the untouched input plan? | Under the chosen criteria the first combined candidate passed |

## Beyond repairs

[Stage 7 · Solstice](07-solstice/README.md) searches for two point-light transforms, minimizes keyframes and learns a cache comparison for direct shadow masks. These experiments have their own timing and quality checks.

## Measuring the work

The 15 original episode reports (excluding the subsequent strict serial rerun) cover 49 takes and 1,464 rendered frames. Their measured wall times sum to 409.69 s. The total includes the two intentional abstention runs and rejected takes. It excludes the separate pilot, development, review, tests, comparison-video assembly and GitHub operations. CPU time sums host and child process time. Render process time includes Blender startup, building, saving and rendering. Scheduled pixel samples approximate work. These are neither GPU counters nor energy measurements.

The command has no interactive repair step. Manual scene edits inside benchmark runs were zero by construction. A person or coding agent still chooses the fixture and thresholds, starts runs, inspects results, implements checks and decides which techniques deserve further testing. Those activities are outside the controller. No human time saving is claimed.

The active rules are in [repair.py](../src/leonardo/repair.py). SQLite retains versioned scalar settings and evidence for the executable rules. The ledger does not learn geometry from scratch. References are limited to the original plan, scene relationships, a declared quality contract and neighboring frames. No general aesthetic model is present.

## Check results

Run `python -m pytest` to audit stored reports and test the policy, image and geometry observers. Enable `LEONARDO_RENDER_TEST=1` for a live Blender test. Host CI audits published outcomes, budgets, parent links, starting-plan identity and promotion gates. It does not certify the individual pixels of a new render. The exact source at each stage is available in this branch's commit history. Later improvements can change intermediate choices. See the stage 3 correction before comparing new runs with the archived trials.

Each episode records plan and project digests, measured defects and controls, elapsed and CPU cost, and a checksum-list digest. Locally each take retains its full scene, frames, logs and checksum list. These run-specific binary artifacts remain outside Git. The repository contains measurements, reproduction commands and selected unmodified example frames.


## Evaluator v3

Call `leonardo.improve.evaluate_frames(folder, rows, count)` with a directory of numbered RGB or RGBA PNGs and one measured record per frame. Each record contains a one-based frame number (`frame`), a normalized bottom-left `bbox` of four edges, a boolean `supported` and a `gaps` mapping for `foot_L` and `foot_R`. This accepts evidence from any backend using that subject convention. It returns a reading, photometry and continuity peaks. Invalid image sequences raise `ArtifactError`. Reports map defect codes to the six categories in `repair.CATEGORIES`.

An uninterrupted run of identical decoded RGB frames with over one pixel of measured box movement now blocks acceptance. A stationary hold remains valid. This catches exact freezes and can miss near-duplicates or a frozen subject under a moving background. A new contract key isolates v3 from earlier training ledgers. Historical reports retain the original thresholds and version identifiers.
