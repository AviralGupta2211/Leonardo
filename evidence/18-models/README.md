# Local DeepSeek and Kimi motion trials

**Both roles passed against [the previous detector](https://github.com/AviralGupta2211/Leonardo/tree/4eb1d1b86ba48df422825bef9129115ad607dd8f). Two deterministic methods tied the best result.** Prefer geometry for this narrow translation problem. The models have no demonstrated advantage over it or over each other here.

The [public commitment](https://github.com/AviralGupta2211/Leonardo/issues/29#issuecomment-7802851912) pinned [the experiment](https://github.com/AviralGupta2211/Leonardo/tree/f70530ff62bbe4e21e71a5b246bce82dc4d3702f) before the first prediction. Two independent seeds produced 24 unique seven-frame sequences. Each panel included eight faults involving eleven keys and four clean controls. All 24 cases counted. The single trial used 240 binary decisions with no retry, human corrections or copy-and-paste between models.

## Observed counts

Both panels separately gave the following counts. Localization requires the entire set of affected frames. Each repair must leave every correct key unchanged and end within one pixel of the intended track on each faulty key.

| Arm | Exact localizations A | Exact localizations B | Repairs A | Repairs B |
|---|---:|---:|---:|---:|
| Old confirmed detector | 4/8 | 4/8 | 4/8 | 4/8 |
| All suspected peaks | 4/8 | 4/8 | 0/8 | 0/8 |
| Old detector + DeepSeek | 8/8 | 8/8 | 8/8 | 8/8 |
| Old detector + Kimi | 8/8 | 8/8 | 4/8 | 4/8 |
| Old detector + agreement | 8/8 | 8/8 | 8/8 | 8/8 |
| DeepSeek decisions alone | 8/8 | 8/8 | 8/8 | 8/8 |
| Kimi decisions alone | 8/8 | 8/8 | 0/8 | 0/8 |
| Pixel registration + geometry | 8/8 | 8/8 | 8/8 | 8/8 |
| Camera track + geometry | 8/8 | 8/8 | 8/8 | 8/8 |

Every arm had zero false alarms, collateral edits and edits to clean cases. DeepSeek added four repairs on each panel by picking the interval for a supplied linear interpolation. Kimi independently located four additional defects on each panel. Its role cannot edit. Agreement added no further gain. A separate reviewer reran the scorer and matched all receipts excluding the new scoring duration.

These are synthetic translations with large displacements and exact, stationary or linear intended paths. Kimi sees the sheet and the magnitude of one registered residual per decision. Identical magnitudes on a given sheet yield identical prompts. This test establishes no image-only capability. DeepSeek sees the two-axis residual and examples. Preprocessing carries substantial information. This experiment measures decisions about camera keys, with no Blender renders, production promotion or claim of general reasoning.

## Compute and access

The trial ran sequentially on one 18 GB Apple M3 Pro Mac with arm64 CPython 3.11.14 and Pillow 12.2.0. The [setup](../../docs/MODEL_SETUP.md) pins all inputs. DeepSeek-R1-Distill-Qwen-7B Q4_K_M ran under llama.cpp b13404 with full Metal offload. Kimi-VL-A3B-Thinking 4-bit ran with the original Moonshot vocabulary and a local single-token MLX 0.29.3 adapter. Both were offline. These are specific local variants.

| Measurement | A | B |
|---|---:|---:|
| Shared input preparation | 1.95 s | 1.99 s |
| Legacy detector within preparation | 0.074 s | 0.077 s |
| Registration within preparation | 1.38 s | 1.39 s |
| DeepSeek wall including verification | 50.34 s | 48.82 s |
| DeepSeek weight and executable hashes | 2.37 s | 2.39 s |
| DeepSeek child peak RSS | 306 MiB | 305 MiB |
| Kimi wall including verification | 21.08 s | 20.94 s |
| Kimi model and tokenizer hashes | 4.89 s | 4.97 s |
| Kimi child peak RSS | 1,123 MiB | 1,132 MiB |
| Kimi peak MLX allocation | 1.256 GiB | 1.256 GiB |

The four model runs used 141.19 s total. DeepSeek starts one process per key. Kimi processes each panel in one process. The agreement arm replays both outputs. RSS undercounts device allocations. Total unified memory, energy, human engineering time and exact setup costs are unknown. No person evaluated or altered scored outputs. Codex agents authored the model interface, tests, geometric methods and policy. No paid or remote inference was used for the two roles.

No hosted route was established with sufficient account eligibility, permitted sharing and enforceable zero billing. The local controller has no automatic hosted fallback. See [DeepSeek API pricing](https://api-docs.deepseek.com/quick_start/pricing/), [Kimi API limits](https://platform.kimi.ai/docs/pricing/limits), and the [NVIDIA trial terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf). The experiment did not request credentials or use web chat automation.

## Failures and engineering changes

Development seed 131 was excluded from qualification. A changed source fingerprint and an occupied model lock blocked early launches. The first real DeepSeek response included a runtime end marker. The adapter now strips only that literal suffix. The first image smoke test also misread a digit.

| Development attempt | Observation |
|---|---|
| Raw Kimi sheet and registrations | 2/8 standalone, 198.03 s wall, 10.268 GiB peak MLX |
| DeepSeek signed track deviations | 0/8 standalone in 22.54 s, always predicted clean |
| DeepSeek distance table | Always chose frame 2 on disturbed sequences. One collateral edit in the assisted arm. 23.63 s |
| Smaller Kimi sheet with distance table | Stopped after about six minutes of memory pressure. Incomplete |
| Independent yes/no Kimi queries | Flagged all 60 interior keys. Rejected by the interval validator. 16.37 s worker, 1.258 GiB peak MLX |
| Examples and per-key questions | Both 8/8 standalone for their roles. 37.91 s DeepSeek and 20.88 s Kimi wall |

Short diagnostic probes tried coordinate comparisons, threshold questions and few-shot classification. Generic questions often elicited a constant answer. The final prompts were selected on development evidence alone. Diagnostics used different runtimes, prompts and sheet sizes. They cannot establish a matched-quality speedup.

**MLX implementation.** Process a layer across the panel, release its weights, then proceed. Image prefixes share projections. Suffixes use independent attention and positions. On two development sheets all ten grouped choices matched independent calls (15.66 s wall, 1.248 GiB peak MLX). An additional five-question test with unequal lengths gave no decision changes versus separate calls but a maximum absolute option-logit difference of 0.359375. Changing the third question flipped its decision and left all four other logits unchanged. These checks do not establish numerical equivalence with a reference implementation.

## Reproduce

Follow [the protocol](../../docs/MODEL_TRIALS.md) for two fresh panels. On a development job run the same network-denied command with `experiments.motion_parity` in place of `experiments.motion_consistency` for the perturbed-question check. To check the published [aggregate](aggregate.json) without any weights, use the PR revision in a checkout with project dependencies.

```sh
python -m experiments.motion_report evidence/18-models/aggregate.json \
  --seal 0eae821753c0773c2fef7bb9475f402ffc96ca8f7217a8fd3d9e80bf86bf3d5a
```

The public check verifies field consistency, source fingerprints, role thresholds and declared commitment. Reproducing the exact scored inputs, seal and inference history requires the private archive. The frozen per-key field called `request_sha256` inside private answer records binds requests **and votes**. [Request-only hashes](requests.json) were computed afterward from ordered signatures, including image hashes in place of paths. The archive owner can append `--jobs "$T"` to verify these without opening the answers. These supplementary hashes are outside the original commitment.

All code here is opt-in. To roll back this change, revert the reviewed merge relative to its first parent. The previous production engine, editable projects and assets are unchanged.
