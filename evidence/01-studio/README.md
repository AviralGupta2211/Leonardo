# 01 · A closed loop on a mechanical shot

![Seeded shot](before.png)
![After three verified edits](after.png)

Frame 12 of 24. A deliberately cropped, lifted and dimmed shot tests three independent controls. Only the benchmark constructs these faults. The observers receive the reopened Blender scene or decoded PNGs and projected boxes. The controller receives measured errors and the current plan. [Run record](report.json)

## Reproduce

Use the branch containing this directory, Python 3.11+, Blender 4.5 LTS, and FFmpeg for the optional MP4. Install the project per the root README. Start with a new path and a fresh database.

```sh
leonardo improve --case studio --out output/studio --memory output/learned.sqlite3
```

Each take retains an editable project, input plan, images, manifest, geometry and photometry observations. A separate Blender process verifies the saved hierarchy and another measures the evaluated meshes at every frame. Distances use Blender world units. Framing uses the worst signed edge distance divided by its frame dimension. Exposure uses the median over time of the 95th percentile display luma in the visible projected rectangle. This includes background. These are task-specific acceptance gates, not an aesthetic score.

| Take | Worst contact error | Worst margin | Median p95 | Remaining |
|---|---:|---:|---:|---|
| 00 | 0.220 | −10.31% | 0.133 | Contact, crop, exposure |
| 01 | <0.00001 | −7.69% | 0.129 | Crop, exposure |
| 02 | <0.00001 | 9.50% | 0.135 | Exposure |
| 03 | <0.00001 | 9.50% | 0.614 | None under v1 |

A single run on Apple M3 Pro, macOS 14.6.1 and Blender 4.5.18 LTS with EEVEE took 20.17 s wall time including fresh Blender startups, 96 rendered frames, checks and encoding. Aggregate host and child CPU time was 23.89 s. Pixel samples are scheduled width × height × frames × samples, a work proxy. No GPU time, electricity or financial cost was measured. A developer selected the challenge and started the run. There were zero manual scene edits or approval steps inside the controller. Human review followed. The top background has a visible horizontal seam outside the three checks. Later stages test this limitation.

The input projects remained outside the run directories. Git keeps the measurements and two exact rendered frames. Project and image hashes identify this particular run, not cross-device reproducibility.
