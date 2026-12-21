# Leonardo III · What actually limits a moving shot?

[Watch Meridian](meridian.mp4) · [Verified replay](report.json) · [Exploratory run](exploratory.json) · [Frame timestamps](write-times.json) · [Offline model results](advice.json) · [Research plan](../../docs/LEONARDO_III.md)

A brass hand sweeps across a dial while a softbox travels 8.4 metres and the camera orbits by 0.55 radians. The hand casts a moving shadow, crosses the lettering and changes the brass reflections. The editable project uses only Blender geometry, text, lights and materials. The movie shows the 12-sample reference. The comparison uses the original 8-bit RGB PNGs before encoding.

## Development result

Two runs each used a single saved project, 96 frames at 640 × 360, 24 fps, Blender 4.5.18 LTS, Cycles Metal on one 18-core M3 Pro GPU with 18 GB unified memory. Each row below is one process from launch to exit in the exploratory run. A separate framing test preceded that run. Driver cache state was not measured. The first two renders used the default Open Image Denoise settings. Their receipts lack a device request, so those fields are null. Frame hashes in this initial run were computed during analysis.

| Configuration | Seconds | Worst block SSIM | Frames below 0.92 | Finding |
| --- | ---: | ---: | ---: | --- |
| 12 samples, seed 37 | 50.27 | — | — | Starting point |
| 4 samples, seed 37 | 47.41 | 0.5399 | 96 | Reject |
| 12 samples, seed 193 | 50.68 | 0.4400 | 90 | Reference is unstable |
| 12 samples, seed 37, GPU denoising requested | 23.11 | 0.9982 | 0 | Repeat this configuration |

The GPU denoising request gave a 2.18× raw time ratio in the first run and a 0.63× ratio in the replay. **No repeatable speedup established.** Both requests are conventional Cycles settings. The GPU selector records the request and adapter. It does not instrument the driver to verify each denoising kernel. Include both settings among future controls.

During the replay, the median of the first 24 intervals between GPU-requested frame writes was 0.210 s. The last 24 had a median of 2.488 s. The longest interval lasted 4.966 s. A compiler test overlapped part of the slowdown. The machine also reported very low battery despite detecting external power. The cause is unresolved. Separate system load and power state before the next ordering test.

The four-sample rendering averaged 0.991 frame SSIM, yet frame 62 failed badly in the block starting at (256, 192). Changing only the reference seed produced a worse minimum on frame 37. Before certifying any shortcut, repeat independent reference seeds at higher quality. Keep the local floor and test motion separately. No blind approval, 10× result or end-to-end claim follows from this pilot.

**Replay with stronger receipts.** The four configurations in table order took 50.28, 46.37, 50.62 and 79.28 seconds. The two failures repeated on the same blocks. The GPU request still passed all image limits, with a minimum of 0.9981. All four assembly audits passed again. Total rendering time across another 399 frames was 295.36 s.

## Reusable construction

The [assembly compiler](../../src/leonardo/assembly.py) solves a graph of signed anchor distances for each axis at both ends of motion. An edge may carry travel. Consistent paths must agree. If the bounding intervals overlap on both tangent axes at both ends, linear interpolation with one shared progress parameter preserves that overlap. This guarantee applies to the box bounds. It does not certify curved contacts or collision-free solids.

[Suitcase with second stage](case.png) · [Four-bay cabinet](cabinet.png)

| Reopened plan | Parts | Structural change |
| --- | ---: | --- |
| Retired suitcase | 27 | Single-stage handle and four floor contacts |
| Revised suitcase | 29 | Wider shell, longer stroke and an additional nested rail per side |
| Cabinet | 10 | Horizontal slide instead of vertical extension |
| Revised cabinet | 16 | Four bays and two sliding fronts |

The same compiler and mesh adapter generated all four. No catalog builder ran. The plans were authored explicitly. A separate Blender process checked evaluated part bounds, camera framing, a moving light and floor contact throughout each 96-frame animation. All four passed within 0.1 mm, with at least 9% image margin. Each has three Cycles probes at frames 1, 48 and 96. The cabinet is an example of structural transfer. Neither example counts as an unfamiliar brief. Recompiling an authored edit does not demonstrate preservation of a later artist edit.

## Agent and compute costs

The local [alignment test](../../experiments/assembly_advice.py) crossed two beam spans, four faulty placements and four clean controls. Geometry from coordinates solved all eight. DeepSeek with coordinates got one right and moved all four clean beams. Kimi with images kept every beam, as did the agreement rule. Each scored four correct. Keep exact alignment in the geometry solver. The task is small and the inputs differ by role.

The two model runs including verification and setup took 28.79 s with network access disabled. The four complete renderings and five sets of probes took 184.15 s across 399 frames. These totals exclude development, a separate framing preview, project creation, auditing, comparisons, encoding, testing and review. The first framing preview clipped the lower bezel. A coding agent adjusted the camera before freezing the project. No manual edits were made during the measured renders. No paid inference, energy measurement or human labor estimate is included.

## Reproduction

Install the repository with its development dependencies, Blender 4.5 and FFmpeg. Use a fresh directory outside Git. The published run used native arm64 Python 3.11 and Pillow 12.2.0 for metrics. Launch from the checkout.

```sh
export B="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
export PY="$PWD/.venv/bin/python"
export R="$HOME/Leonardo-meridian-replay"
sh experiments/meridian_replay.sh
"$PY" -m pytest -q tests/test_assembly*.py tests/test_meridian.py tests/test_take_sizes.py tests/test_take_format.py
```

The script regenerates projects, renders, audits, report, publication stills and movie in sequence. It omits model trials and the initial preview. The exploratory trial placed the model test between the second and third complete renders. Rebuilding a Blender project can change file hashes. Within each replay, the controller checks that every timed comparison uses its intended project. At render completion it hashes the ordered concatenation of binary SHA-256 digests of PNG files. The report recomputes this digest and checks the geometry audits against project and plan hashes. Time and pixel values can vary.

To repeat the model test, first follow [the offline setup](../../docs/MODEL_SETUP.md). Point MODELS at the directory containing DeepSeek and Kimi. Without the models option, the same command runs just the controls.

```sh
export PYTHONPATH="$PWD/src"
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$MODELS/Kimi/.venv/bin/python" -m experiments.assembly_advice "$R/advice" --models "$MODELS"
```

Keep raw responses and local logs private. The baseline checkout is [35e8768](https://github.com/AviralGupta2211/Leonardo/tree/35e8768b44ad6e02c222f90d66838b92e691f35a). To reproduce the earlier behavior, use that revision in isolation. The previous studio path stays available and its raster defaults remain unchanged.
