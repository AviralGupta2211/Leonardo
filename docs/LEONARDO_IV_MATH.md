# Light transport and defect-aware sampling

[Leonardo IV roadmap](LEONARDO_IV.md) · Research protocol

Research question for Leonardo IV. Can the first samples of a frame guide more work, improve lighting decisions and contribute to the delivered image while protecting the single worst patch? Treat the design below as a set of hypotheses. No result or novelty claim has been earned.

## Start with a result we can check

[Leonardo III](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/LEONARDO_III.md#L9-L12) already proposed predicting radiance and occasionally correcting the residual. [Kirk and Arvo](https://doi.org/10.1145/122718.122735) studied bias in adaptive sampling. [Noh, Yang and Moon](https://cglab.gist.ac.kr/siga26isrr/) describe image-space Russian roulette with predicted contributions. Compare against prior art before describing a combination as an invention.

Consider one pixel and one linear color channel at the current shutter time distribution. Let μ denote its target mean under a fixed light transport model. Let P be the mean of a fixed number of initial samples. Choose the pilot weight a before drawing them. Use a separate random stream for the remaining samples.

**Baseline with fresh work at every pixel.** After the pilot, choose a positive follow-up count n from the pilot and history. Draw the n fresh samples with correct weights and average them into X. Return Y = aP + (1 − a)X. If E[P] = μ and the expected fresh mean given the pilot and history is μ, then E[Y] = μ. Keep both counts and costs in the receipt.

**Why the weight matters.** Imagine a fair coin used as a toy light sample. After a first value of one, take three more samples. After zero, take just one more. Pooling the results gives an expected value of 7/16 instead of 1/2. This is a small analytic test for a bug that could darken an adaptively sampled image.

Test black, constant, binary visibility, small bright emitters and near-zero contributions. Compare repeated raw linear means to analytic answers or independent high-sample estimates. A fixed pilot weight can become noisy as later samples increase. Compare predeclared weights and a pilot used solely for planning, including its cost.

## Reuse the proposal and check the present

Start with direct illumination. Let history suggest which light to try, then sample its current surface and evaluate current visibility, emission, distance, angle and material response. Use the light’s local coordinates and identity for motion. A stored bright pixel offers no evidence that the light is still visible.

One simple candidate is a mixture q = (1 − b)q₀ + bqₕ with 0 ≤ b < 1. The fresh distribution q₀ must cover every contribution, and qₕ is a normalized preference derived from valid history. Draw using the actual mixture and divide by its full density in the same measure. Include light selection, surface sampling and the correct combination with any material-sampling path. Set b to zero when history is invalid.

Benchmark against the existing four-light loop, fresh sampling and a shuffled history with the same cost. A small light set may make history more expensive than evaluating the four lights directly. Measure invalidations, secondary rays, shadow queries, memory traffic and GPU time. Recheck a moving blocker and a changing glossy reflection.

Only then test a weighted reservoir that keeps a representative light sample and its normalization. Follow the [ReSTIR direct-lighting method](https://research.nvidia.com/labs/rtr/publication/bitterli2020spatiotemporal/) and [generalized resampling conditions](https://research.nvidia.com/labs/rtr/publication/lin2022generalized/index.html). Audit support, multiplicity, correlations and any change of measure. Age limits and visibility checks alone do not prove correctness.

Treat indirect light reuse as a separate later branch. First compare a single extra bounce with a high-sample reference through occlusion, changing roughness and moving colored reflectors. Keep caustics, unsupported materials and new geometry on a fresh route until their own tests pass.

## A candidate rule for protecting the weakest region

[Priority](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/77-priority/README.md#L3-L20) improved the number of repeat failures, yet its worst patch deteriorated. [Mend](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/71-mend/README.md#L5-L13) missed defects even with high recall. The proposed allocation asks which regions prevent the whole frame from passing, and whether more rays can actually help them.

Use the existing 16 × 16 grid. Estimate each block’s error after n fresh samples per pixel as Dᵢ(n) ≈ Bᵢ + Vᵢ/n. Bᵢ represents persistent error such as a bad lighting model or a misaligned surface. Vᵢ estimates noise that can shrink. Include pilot uncertainty and reconstruction error in the fit. Estimate cost cᵢ per additional block sample from timings, accounting for smaller edge blocks.

Calibrate on disclosed shots with independent seeds, several sample counts and reference comparisons. Use only current guides, independent pilot differences, visibility changes, motion, normal changes, prior uncertainty and measured cost during delivery. Log prediction errors by material and event. Never give the decision maker access to scored reference frames.

For a proposed worst error t above Bᵢ, request nᵢ = max(nₘᵢₙ, ⌈Vᵢ / (t − Bᵢ)⌉). Search for the smallest feasible t under the remaining cost budget. Include pilot, planning, dispatch, filter and verification costs. Enforce fresh coverage everywhere in the first version. Recheck actual runtime because GPU batches share setup costs and may scale unevenly.

If the predicted floor Bᵢ already exceeds the target, direct the region toward a geometry, visibility or reconstruction repair. A sparse repair needs a surrounding margin and a seam check. If uncertainty is widespread or the cost cannot fit, use the conventional Direct Cycles route and charge the attempt. This model predicts a proxy. It cannot certify a similarity score or guarantee the budget.

Compare against uniform allocation, the earlier 6/2 split, an inverted ranking and an allocation proportional to √(Vᵢ/cᵢ). First match primary sample budgets, then match elapsed time. Report new failures as well as repaired ones. Repeat on moving shadows, thin parts, changed lights and unseen development shots. A discovery must improve the worst errors and measured cost outside the scenes used to fit it.

## Optional experiment with skipped follow-up work

Let M be a prediction, p the actual probability of doing follow-up work and I a selection indicator. Fix M, p and n using only the pilot and prior state. With 0 < p ≤ 1, use Y = aP + (1 − a)[M + I(X − M)/p]. If I is zero, skip X. On selection, X must have conditional mean μ. Record the real inclusion probability after all budget rules.

Given the pilot and history, the expected correction bracket is μ. Its conditional variance is σ²/(np) + (1 − p)(M − μ)²/p for independent fresh samples of variance σ². Even a long follow-up cannot remove the second term at fixed p. A bad prediction can create a rare, very bright error.

Always refresh uncertain history, silhouettes, changed lighting and newly visible surfaces. Preserve signed corrections. An unaccounted queue cutoff, clamping a large sample or averaging until a pixel looks good can invalidate the calculation. Keep this experiment only if avoiding setup or sub-sample work beats the always-fresh route at equal elapsed time and passes every independent check.

These expectation statements concern the raw estimator and its stated model. Denoising, display transforms, approximated materials and truncated paths can alter the delivered result. Score those separately in every configuration.
