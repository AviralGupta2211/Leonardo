# Assay · Native verification of moving full-frame images

[Timings and score fingerprints](study.json) · [Current full-frame control](../66-direct/README.md) · [Rejected preview](../50-dispatch/README.md)

The native implementation and Pillow returned **exactly equal Python score records** for all four pairs. The common examiner read 96 full-resolution image pairs and 95 transitions per case, four times. All six numerical gates passed on both Direct films. Both Rapid films failed. The absolute worst Rapid local SSIM was −0.57374. The minimum passing value on Direct was 0.99840. Neither verdict establishes convergence or a preference in motion.

## Test on Apple M3 Pro

| 1080p sequence | Pillow metrics s | C++ metrics s | Pillow comparison s | C++ comparison s | Comparison ratio |
|---|---:|---:|---:|---:|---:|
| Direct original | 4.527 | 0.568 | 5.458 | 1.931 | 2.83× |
| Rapid edit | 3.918 | 0.570 | 4.842 | 2.132 | 2.27× |
| Rapid original | 3.861 | 0.598 | 4.721 | 1.907 | 2.48× |
| Direct edit | 4.444 | 0.536 | 5.455 | 2.245 | 2.43× |
| Pooled medians | 4.077 | 0.576 | 4.986 | 2.005 | 2.49× |

Each case has two observations per method in ABBA or BAAB order. The last row pools eight observations per method. Ratios divide unrounded medians. Comparing preexisting movies includes both input checks, probes, concurrent software decodes, RGB hashes, metrics, summaries and worker teardown. It excludes interpreter startup, study orchestration, source hashing for the study itself, report serialization and compilation.

A separate seventeenth comparison timed the **first use** continuously from before compilation through verification of the Direct original. It took **3.647 seconds**, including 1.122 seconds to build and load. Its complete score matched the other four observations on that pair. Existing compiler and file caches were left intact. No performance credit for rendering, sourcing, repairs or review. Both movies have to exist already.

The metric portion alone was **7.08× faster**. Pillow includes converting packed RGB into image objects. The native route processes the incoming bytes in four row bands and reuses a signed residual plane across frames. Median total CPU seconds including FFmpeg were 20.82 for Pillow and 19.14 for C++. The test changes language, memory traffic and parallelism together. It cannot isolate any one of those, establish hardware independence, or rank coding assistants. Power state, caching and other CPU activity were uncontrolled. No timed render ran concurrently. A failed worker invalidates the sequence, including negative, zero and out-of-order frame indices.

## Numerical contract

The [C++17 kernel](../../experiments/assay.cpp) computes histograms, signed temporal changes, color errors and the five luma moments together. All partial tiles in the three supported sizes have power-of-two area. Sums of squared 8-bit values per tile fit within the 24 significant bits used by the Pillow implementation. The native route rounds tile means, resolves ties in scan order and preserves the existing population-moment calculation. Fused multiply-add contraction and fast math are disabled. Python still takes the accurate mean and calls the original summary. The full per-frame list is compared exactly within the run before its digest is recorded. These checks cover the tested compiler, inputs and Pillow build. Recheck equivalence on every target platform.

## Replay

Use native Python 3.11 with Pillow, a C++17 compiler, FFmpeg and ffprobe. Supply the untouched local delivery directory D containing the pinned Dispatch and Direct movies and receipts, using a fresh path for the report. No compilation or runtime dependency is added to normal Leonardo use.

```sh
export PYTHONPATH=src
"$Y" -m experiments.assay_study "$D" output/assay-replay.json
python -m pytest -q tests/test_assay.py
```

The measured ledgers pin the exact project builds. Regenerating those projects will change their receipts. For an independent replication feed freshly trusted pins from a new matched study into `assay_study.compare` and run both implementations. Keep the original pins and published timings separate. The synthetic differential tests need no render archives. Use the existing Pillow route for fallback or revert this experiment.
