# What an editable draft delivers

The [third test](third.json) produced projects for **5 of 6** previously unseen prompts in each asset mode. **0 of 6** met all creative requirements. A usable file and a correct interpretation are separate outcomes. See the [author's requirements](third-required.json), [protocol](PROTOCOL.md) and [unedited results](unseen/summary.json).

| Panel | Projects | Technical passes | Creative passes | Wall s | CPU s |
|---|---:|---:|---:|---:|---:|
| [Second author's prompts, now development](development/summary.json) | 12/12 | 10/12 | 0 | 146.134 | 147.15 |
| [New third author](unseen/summary.json) | 10/12 | 10/12 | 0 | 111.200 | 118.13 |
| [Longer interaction tests on development prompts](motion/summary.json) | 2/2 | 1/2 | 0 | 111.382 | 134.35 |

Development and unseen previews used 12 frames at 640 × 360 and 8 samples on an M3 Pro. The first two panels each cover six prompts in both asset modes. No model calls, manual edits inside the loop or automatic retries. All 22 generated previews had **partial** coverage. Unresolved text is in each draft. Reported times cover generation, verification and audit through all jobs, including failed requests. They exclude independent authorship, external review and evidence export. Peak memory, hardware energy and total off-machine compute are unknown. There is no matched cost comparison in this experiment.

## Inspect the third test

| Prompt | Result and main gap |
|---|---|
| Amber bottle | [Editable bottle](unseen/checks/p1-procedural.json). The oval body, ribbed cap and patch of transmitted light remain unverified. |
| Shaving soap and lid | Unsupported in both modes. No proxy project was counted. |
| Woodland brook | [Forest and river](unseen/checks/n1-hybrid.json). The falling water phrase did not trigger the cascade control. |
| Dune and windblown sand | [Incorrect mountain scene](unseen/checks/n2-hybrid.mp4). The word “ridge” matched the mountain builder. The draft did not represent the gust or moving sand. |
| Six wooden dominoes | [Row with a red terminal tile](unseen/checks/k1-procedural.json). The fixed rig does not meet the requested count or certify the final hold. |
| Ball on suspended fabric | [Ball on a rigid surface](unseen/checks/k2-procedural.json). The requested moving support is missing. |

## Retired prompts and motion

A separate development panel adds [editable steam](development/checks/p1-hybrid.mp4), [a bottle and vase reveal](development/checks/p2-procedural.mp4), and [a cascade between boulders](development/checks/n1-hybrid.mp4). Steam is faint and the slate reads too light. A geometric layout check cannot prove clean silhouette separation at each camera angle. The cascade is already visible near the opening, and its procedural foam does not simulate fluid flow. The still-lake interpretation shows two mountain silhouettes but misses the prescribed reveal. Both short hook shots were dark. Short motion audits remain inconclusive.

For two independent 96-frame extensions, the [ball](motion/checks/k1-procedural.mp4) passed a separate sampled trajectory check for diminishing rebounds and sustained support. The [curved domino row](motion/checks/k2-procedural.mp4) passed the tipping and proximity tests but failed exposure. Both are authored trajectories. Bounds cannot prove continuous contact, impulses or material dynamics. The motion results are reproduced by the updated checker. More conservative tests now catch reflected paths and post-impact spikes. A repeat can be excused only in a verified static tail of a supported settling shot. Animated vapor and water require motion even with a locked camera.

## Reproduction

The freeze is `10e0d52d8604a94a24c0caa82fee03e7c1913b07`. The [author inputs](third.json) and criteria were sealed at `61664ff` before rendering. Source and data must be available locally. Use the [Studio environment](../08-studio/README.md) with the network denied and fresh output folders. E points to this directory, O to a fresh absolute output area. Run in a clean export of the frozen engine.

```sh
export PYTHONPATH="$PWD/src"
python -m experiments.draft_panel "$O/development" --briefs "$E/../10-direction/fresh.json" --device METAL
python -m experiments.draft_panel "$O/unseen" --briefs "$E/third.json" --device METAL
python -m experiments.draft_panel "$O/motion" --briefs "$E/motion/fresh-motion.json" --device METAL --modes procedural --frames 96
```

Use the current version of `experiments.studio_evidence` to recompute observations and hashes. Review fixes postdate the frozen runs. No holdout result was replaced. The seen prompts are now development-only.

To make a new draft, run `leonardo studio --draft --plan-only "Push in on a yellow mug with a curl of steam"`. Omit `--plan-only` and add `--out NEW_FOLDER` for an editable project and review movie. The draft records the original prompt and its approximations, even when the result passes basic checks. Exit 4 means a technically passing incomplete draft, 3 means unresolved technical issues and 2 indicates a rejected request or setup error. Always inspect the report. The heuristic grammar can still misidentify a subject or overlook a modifier.
