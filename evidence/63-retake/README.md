# Retake · A four-exposure lighting revision

[Full results with every frame metric](comparison.json) · [Replay and method](../../experiments/retake.md) · [Original stage](../60-iris/README.md)

**5.741 seconds from an existing editable project and movie to a revised project and verified movie.** The corresponding partial full-frame workflow took 7.415 s, an observed ratio of **1.29×**. Rendering the entire revised film took 86.987 s, or 15.15× as long. The latter comparison includes the savings from skipping 92 unchanged frames available to both partial workflows. It earns no tenfold credit for a first delivery or against the fastest conventional partial workflow.

| Route | Traced frames | Wall s | Render and write s | Verification s | Worst local SSIM | Worst temporal MAE | Peak RGB code error |
|---|---:|---:|---:|---:|---:|---:|---:|
| Entire revision | 96 | 86.987 | 84.302 | .912 | reference | reference | reference |
| Native partial | 4 | 7.415 | 4.652 | .853 | .99073 | .00025 | 32 |
| Fixed partial | 4 | 8.027 | 4.482 | 1.337 | .98506 | .00493 | 16 |
| Four spans partial | 4 | 5.741 | 2.971 | .864 | .98658 | .00293 | 25 |

## What changed

The key gains 80, 240, 240 and 80 W at frames 47 through 50 of the nine-leaf shot. Each method independently creates a revised copy of the original, saves it and reopens it for verification. The camera and mechanism still move throughout. The small affected frame set follows from a known animation edit, a single energy curve and the absence of temporal dependencies in this render. Each of the four affected exposures recomputes indirect light, reflections and shadows.

Every partial method decoded and checked its own previous film, reused exactly 92 matching frames byte for byte, rendered the four changed ones and re-encoded and checked all 96. The new cue changes all four images. No frame was identical to the independently rerendered full control, even in the native partial case. All three partial films passed every numerical threshold. The four-span residual at the two splice boundaries was .00058 at frame 47 and .00111 at frame 51. Offline analysis took 22.70 seconds and is excluded. Encoding overlaps rendering, so the columns cannot be added.

One observation per route on the M3 Pro, in native, four-span, fixed then full order. Background activity, power and thermal state can affect these numbers. The clocks exclude prior asset and film creation, interpreter startup, final receipt serialization, independent analysis and creative review. This edit was specified in advance. Arbitrary edits, temporal effects and human acceptance are outside scope. For rollback, keep the unchanged source project and movie. A full native rerender remains available.
