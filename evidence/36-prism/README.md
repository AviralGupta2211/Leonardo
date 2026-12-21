# Prism · protecting tiny moving reflections

[Measurements and per-frame hashes](study.json) · [Silver movie receipt](silver-movie.json) · [Chain movie receipt](chain-movie.json)

![Chain, frame 48 rendered at 1920 × 1080 with selective double precision](chain.png)

A 4 × 4 grid on the GPU lost a highlight that the same grid on the CPU retained. Taking more spatial samples alone did not explain this failure. In Silver frame 45 at (975, 352), a single bright pixel drove the worst 16 × 16 block down to 0.482 SSIM, even though full-frame SSIM stayed above 0.9999. The changed Chain layout also had a failing frame, number 5.

## What changed

Each thread traces the [Halo](../35-halo/README.md) model in float on Metal. Sampling starts with a center ray per pixel. A difference in path ID or radiance between adjacent centers can request a 4 × 4 replacement. That test can completely miss a reflection smaller than a pixel.

Mode 9 additionally projects a pixel footprint through mirror paths. For origin uncertainty e, direction uncertainty u and displacement q to a sphere center, use e + |q|u as a transverse distance allowance. Widen at grazing intersections and increase reflected direction uncertainty as the allowed hit displacement grows relative to radius. A potential change in hit topology requests refinement. Mode 10 tests the simpler alternative of refining every sphere hit.

Modes 11 and 12 keep mode 9 for the centers. They also check the refined rays for precision risk. The broad rule propagates a second narrow cone. The cheaper rule tests proximity to tangency on both hits and misses using a tolerance scaled by distance, radius and incidence. One warning on any refined ray sends the whole pixel to the shared double-precision CPU integrator. The replacement uses the original double poses. No reference frame is available to the candidate. These are heuristics. Clipping, floating-point error in the lighting integral and unresolved features remain possible.

## Timed comparison

Each row covers 96 frames at 24 fps with camera, object and emitter changes. The reference for each scene and resolution is the same model on eight CPU threads with a fixed 16 rays per pixel. The block floor is 0.92. All other protocol limits from [take_metrics.py](../../experiments/take_metrics.py) also apply. Failed frames in the table count violations of the block floor.

| Scene | Mode | Wall s | Rays per pixel | CPU pixels repeated | Worst block | Failed frames |
|---|---|---:|---:|---:|---:|---:|
| Silver 360p | Center | 1.68 | 2.47 | 0 | .10775 | 67 |
| Silver 360p | Cone | 1.92 | 4.97 | 0 | .97221 | 0 |
| Silver 360p | All curved hits | 1.97 | 6.51 | 0 | .97221 | 0 |
| Silver 360p | Selective | 2.32 | 4.98 | 23,283 | .99936 | 0 |
| Chain 360p | Cone | 2.66 | 5.07 | 0 | .97165 | 0 |
| Chain 360p | Selective | 3.04 | 5.09 | 25,842 | .99951 | 0 |
| Silver 1080p | Uniform GPU | 16.74 | 16.00 | 0 | .48199 | 1 |
| Silver 1080p | Cone | 10.18 | 3.54 | 0 | .48199 | 1 |
| Silver 1080p | Broad | 44.54 | 3.82 | 3,485,235 | .99953 | 0 |
| Silver 1080p | Selective | 12.68 | 3.56 | 204,850 | .99018 | 0 |
| Silver 1080p | Selective repeat | 12.75 | 3.56 | 204,850 | .99018 | 0 |
| Chain 1080p | Uniform GPU | 21.84 | 16.00 | 0 | .88747 | 1 |
| Chain 1080p | Selective | 16.11 | 3.42 | 229,691 | .98426 | 0 |

Silver needed 142.66 s on CPU and 12.68 s with selective recovery, an **11.25× internal speedup**. Chain needed 191.57 s and 16.11 s, **11.89×**. This combines different processors, process launch counts, batching, precision and sample selection. Avoid attributing the whole gain to the math. Chain was previously seen at 360p. Its 1080p response was checked after choosing the rule. Both are open development shots.

Silver's 12.68 s included 6.61 s of GPU time, 2.03 s of scan and repair and 3.80 s of PNG transfer and hashing. Costs include runtime shader setup. Building the binary, creating the scenes, comparison, editing, review and encoding are separate. The two lossless RGB archives took 7.61 and 7.31 s to produce and verify by decoding. The full table including controls covers 1,632 images, 527.96 s in render drivers and 61.43 s for comparisons. This includes CPU controls reused from Halo. Pilot builds, repeated verification and development time are outside that sum. Runs on one M3 Pro mixed AC and battery power and shared a machine with development work. These timings are observations without a controlled thermal or power study.

The fixed grid is a numerical control with its own sampling error. Silver and Chain use only spheres, a plane, diffuse direct light and ideal mirror paths. [Independent Cycles checks](../35-halo/README.md) remain unresolved. Neither the photorealistic rendering target nor the conventional delivery target has been established.

## Replay and recovery

Use an Apple Silicon Mac, Command Line Tools, Blender 4.5, FFmpeg with libx264 and ffprobe, and Python with the repository development extras. From the root, use a fresh destination.

```sh
python3 -m pytest -q tests/test_halo*.py tests/test_prism.py
BLENDER=blender PYTHON=python3 bash experiments/prism_replay.sh /tmp/prism-replay
```

Rebuild and reopen the editable Blender projects from the same pose files as [Silver](../35-halo/silver-audit.json) and [Chain](../35-halo/chain-audit.json). The script measures every arm and recomputes all comparisons from the saved images. Source, binary, scene and frame hashes identify local runs. Recompilation or different hardware can change them. The CPU controls used the pre-extraction executable. Three rerendered Silver probes at 360p agreed pixel for pixel after moving the CPU functions to the shared header. To disable the experimental path, use the Halo driver with grid 4. Revert this study's squash commit for a source rollback. The original projects are untouched.
