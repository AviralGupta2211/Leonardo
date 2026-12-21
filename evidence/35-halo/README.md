# Halo · curved visibility with moving light

[Derivation and quadrature](math.md) · [Timings, hashes and failures](study.json) · [Verified archive receipt](movie.json)

![Silver, frame 48 from the uniform 1080p CPU render](silver.png)

Silver has nine moving or static solids and three moving or variable spherical emitters. The eye travels along an arc. Gold follows its own orbit, two beads bob above the assembly and the emitter on the left crosses the surface highlights. A second composition, Chain, has eleven solids. The JSON poses are the editable source for both a CPU renderer and a Blender export. Reopening the two projects verified their geometry, tracks and shader settings at each of 96 frames. See [Silver](silver-audit.json) and [Chain](chain-audit.json). Rebuild from poses after edits. Blender-only changes do not flow back into the CPU solver.

## Which part is analytic?

Follow a pinhole ray through a plane and disjoint spheres, mixing a diffuse response with up to three ideal mirror reflections. For every diffuse event, integrate each visible spherical emitter against the cosine term by adding oriented arcs of the clipped boundary. Overlapping blockers on the sphere of directions count only once. The horizon can clip both emitters and blockers. There is no diffuse interreflection, rough specular lobe, refraction, motion blur or participating medium. The plane is infinite on CPU. The Blender scene uses a large plane and smooth polygon approximations to spheres.

For a sphere at displacement q and radius r, the product of the positive ray-intersection distances is |q|² − r². Two disjoint spheres intersected by the same ray have non-overlapping intervals, so the smaller product identifies the front one. This gives one depth test per blocker and shading point, independent of direction. An emitter can block another emitter. The ray cutoff is 1e-10 scene units. Keep these meter-scale fixtures well away from subnormal angle differences and tiny geometry. The integral uses a unit normal and returns irradiance divided by π. Independent latitude quadrature agreed to within 6.63 × 10⁻¹⁵ absolute error across 721 checks. This describes the scalar test set. The rendered picture also depends on visibility, spatial sampling and radiometry.

## The failure that matters

First shade the center of each pixel. If any four-neighbor path signature changes or a linear channel changes by over 0.03, replace the center with a 4 × 4 box average. Count all work, including the discarded center. Compare this policy with 16 uniform primary samples, both using double precision and the same analytic light calculation. All runs cover the full 96 frames on the same M3 Pro, eight CPU threads.

| Shot | Uniform seconds | Adaptive seconds | Mean primary samples | Worst local SSIM | Frames below 0.92 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Silver 360p | 19.87 | 5.87 | 2.465 | 0.10775 | 66 |
| Chain 360p | 25.44 | 7.44 | 2.504 | 0.27972 | 84 |
| Silver 1080p | 142.66 | 25.72 | 1.601 | 0.20633 | 89 |

The worst 1080p **frame mean** was 0.99976. Small reflected highlights can slip between all the center rays. A global mean would hide this defect. Keep the uniform frames and discard this acceleration for production. The 16-ray target is a reference for policy error only. It can miss smaller features too.

![Chain, uniform reference at 360p](chain.png)

## Conventional controls

Three-frame Cycles probes used frames 1, 48 and 96 on Metal. At 360p even two independent 512-sample seeds missed the worst-block limit at 0.85278. At 1080p the two 256-sample seeds took 43.38 and 38.32 seconds and reached only 0.44768. A 64-sample adaptive denoised control took 17.63 seconds at 1080p and also missed. Against the first 256-sample reference, the CPU uniform 1080p probe took 3.89 seconds with 0.00440 peak frame RGB MAE and 0.22014 worst local similarity. No cross-renderer speed claim survives the gate. Specular paths through smooth meshes and through mathematical spheres need not coincide.

The collector enforces the named scene, size, policy, frame set, seeds, device consistency and native executable hash within this replay. It recomputes every comparison from the recorded PNGs before summarizing. This extra verification is outside the reported comparison times. It assumes trusted local execution and cannot authenticate a fabricated timing.

The 615 frame writes in the measured matrix include 369.35 seconds of summed render process and driver work, including JSON preparation, CPU subprocesses or Blender startup, readback, PNG and hashing. Comparisons add 11.20 seconds. This excludes builds, offline development trials, editing, independent review and machine load from other software. A separate lossless RGB H.264 archive of Silver took 7.31 seconds including timing and byte checks. The shot is an open development fixture. No complete delivery or blind acceptance score is claimed.

## Replay

Use the repository Python with Pillow, C++17, FFmpeg, ffprobe and Blender 4.5.18 on Apple Silicon. The background geometry test uses a local macOS temporary directory. Run from the repository root with a fresh output path. The CPU kernels and native tests also run separately on Linux. Keep normal floating-point semantics.

```bash
mkdir -p output
export PYTHON="$PWD/.venv/bin/python"
export BLENDER="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
HALO_BLENDER="$BLENDER" "$PYTHON" -m pytest -q tests/test_halo*.py
bash experiments/halo_replay.sh output/halo-replay
```

Inspect each full comparison under `scores` in the new study. A completed run includes failed experiments. The default engine is untouched. Revert the squash commit after reverting any dependent experiments.
