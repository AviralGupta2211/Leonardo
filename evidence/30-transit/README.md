# Transit · one editable shot through two renderers

[Shared five-plate scene](../../experiments/cards/transit.json) · [Six-plate edit](../../experiments/cards/ticket.json) · [Measurements and hashes](study.json)

![Transit at frame 48](transit.png)
![Ticket adds a moving turquoise card](ticket.png)

A camera translates and pushes in while five opaque plates move at different depths under a travelling rectangular emitter. The emitter changes elevation, width, height and radiance. A second ordinary JSON file adds an animated sixth plate. Both shots were exported to editable Blender geometry and materials, then reopened independently for 96-frame position, perspective, material and light checks. Blender reflects the source y axis. Both arms share the JSON as authoring authority. An arbitrary manual Blender modification cannot yet be round-tripped to this solver.

The comparison uses zero indirect bounces, a diffuse response, black world and camera-visible constant fill equal to 0.34 times linear albedo. It uses a box filter, Standard sRGB, no display dithering, no denoising, no motion blur and no adaptive sampling. The CPU renderer shades parallel rectangles with the [prior separable approximation](../27-solstice/README.md). It now splits every boundary pixel at all intersecting plate edges, integrates coverage of the frontmost cell, samples its irradiance at the centroid with the analytic rectangle integral and sums **linear** RGB before clipping and encoding. Coverage is exact in this model. Shading is approximate. Patterns, rotation, refraction, reflections and general geometry are outside this comparison. The C++ path requires an upper bound of 2 on the brightness multiplier.

## Why the first images failed

The pilot's emitting fill illuminated nearby objects in Cycles. Restricting it to camera rays reduced the red-channel offset at 512 samples from −1.306 to −0.325 display codes, but worst local structure barely moved. Resolving boundary colors before applying the display transform reduced the offset to +0.009 codes. These were coordinator-directed changes to the exporter and renderer. The final replay includes an explicit legacy switch for reproducing the fill mistake. Initial exported projects predate this switch and the corresponding stricter audit.

| Samples per pixel | Original comparison | Camera-only fill | Linear boundary pass |
| --- | ---: | ---: | ---: |
| 8 | 0.37558 | 0.38633 | 0.38633 |
| 32 | 0.78035 | 0.79065 | 0.79065 |
| 128 | 0.81483 | 0.81483 | 0.96007 |
| 512 | 0.81802 | 0.82160 | 0.99409 |

Each entry is the minimum 16 × 16 luminance SSIM across frames 1, 48 and 96 at 360p. These are diagnostics only. On the full 128-sample take, the two candidate comparisons each passed, but the references disagreed below 0.92 at frames 73, 74 and 90–93. The minimum was 0.89444. The unstable control earns no timing ratio. The 720p midpoint test used 256 samples and scored 0.98247 on three frames.

## Full takes on one Apple M3 Pro

All 96 frames and 95 transitions met the unchanged [pixel limits](../../experiments/take_metrics.py) on each of the three paired comparisons per row at 256 samples per pixel. Each control starts a fresh Blender 4.5.18 LTS process with a saved project. Both use Cycles Metal on the 18-core GPU with persistent data. The C++17 candidate uses one CPU thread for rendering and FFmpeg for PNGs. Each quoted ratio divides the **faster observed** Cycles wall time by the CPU path with hashes.

| Height | Cycles seeds 37 and 193 | C++ only | JSON to PNGs | With hashes | Component ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| 360p | 69.93 / 68.90 s | 0.302 s | 0.405 s | 0.438 s | 157.2× |
| 1080p | 587.75 / 575.13 s | 2.086 s | 2.488 s | 2.753 s | 208.9× |

| Height | Minimum local SSIM, Cycles pair | Minimum vs seed 37 | Minimum vs seed 193 |
| --- | ---: | ---: | ---: |
| 360p | 0.96721 | 0.98153 | 0.98357 |
| 1080p | 0.93171 | 0.96809 | 0.96827 |

At 1080p the candidate comparisons had maximum frame RGB MAE below 0.000291 and maximum temporal MAE below 0.000487. A distinct ground-light check through the source geometry found zero misses among 8,220 hard, soft and lit samples, with at most one display code of error. Freezing frame-one visibility failed 2,138 of them. Reopening the edit verified all 96 poses and the analytic backend rendered the complete edit at 360p. Three Cycles probes against the revision scored at least 0.98478. No full revision comparison or certified edit time follows.

### Where the time went

- Each arm starts from its own serialized representation of the same source. Export and audit of the final Blender original cost 1.018 s separately. Cycles timing includes Blender start to exit and excludes subsequent hash checks. The candidate includes JSON parsing, sampling, projection, shading, saving PNGs and hashing. Both exclude driver interpreter startup, development, compilation and retries. Compression and file metadata differ. The 1080p C++ renderer peaked at 31 MiB RSS, followed by 475 MiB for the PNG encoder. Process RSS excludes unreported Metal allocations.
- The separate lossless RGB archive procedure used identical libx264rgb settings and checked all 96 decoded frames byte-for-byte, plus every timestamp at 24 fps. The candidate took another 3.759 s at 1080p including 0.280 s in FFmpeg encoding. Each reference took about 4.14 s. Comparing the two references took 9.50 s. Comparing the candidate to each took another 9.69 and 9.58 s. Full reference generation and independent checks dominate these validation runs.
- Across the recorded calibration, seed pairs and probes, Blender rendered 606 frames in 1,418.35 s. Candidate process runs including the previous renderer's pilot consumed 6.51 s with hashes. Six movie jobs took 14.22 s. The costs of exporting, auditing, comparing, engineering, authoring and reviews are separate. No paid computation or human retouching. The coordinator designed the scenes and directed both fixes.

**This is a narrow component comparison.** The 18 GB laptop was charging. Separate development, CPU tests and small compilations continued during GPU work. No counterbalanced repeat, fastest-workflow search, authorized blind assessment or brief-to-accepted-project clock was run. There is no sealed trial or general 10× result. The next fair test should include tuned conventional controls and independently authored shots before adopting the path.

## Replay on a Metal Mac

Use Blender 4.5.18 LTS with Cycles Metal, Python 3.11 with Pillow, FFmpeg and ffprobe with libx264rgb, and a C++17 compiler. From the repository root set the executables and choose a new folder with several GB available. Expect substantial GPU time.

~~~sh
export BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
export PYTHON=python3
sh experiments/cards_replay.sh "$HOME/leonardo-transit"
python3 -m pytest -q tests/test_cards*.py
~~~

The script packages the separate development commands into one clean replay. It compiles both solvers, exports and reopens projects, runs all calibrations including the failed settings and compares ordered PNGs. The 720p diagnostic blocks escalation to the two expensive 1080p Cycles runs if the weakest local score is below 0.92. Full comparisons write receipts even on failure. The study requires two independent Cycles seeds, their full pair comparison, and **both** candidate comparisons before allowing a ratio. Its collector binds scene, project, binary, frame, raw and movie hashes. After review the four saved projects were independently reopened again to bind verified fill scope and unit box filtering to the project hashes. The later recheck is outside the original preparation timings. Replays collect those fields directly. The public digest of a sequence is SHA-256 of concatenated binary image hashes in frame order. Private working files include detailed per-frame error receipts, original PNG metadata and logs. New project hashes, hardware timings and Monte Carlo noise can vary. Only the benchmark scripts and inclusion guard around the earlier main function change. Revert the integration commit to remove the experiment.
