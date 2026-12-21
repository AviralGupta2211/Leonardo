# Lathe · four editable product configurations

[Study, comparison rows and verified movie receipts](study.json) · [Highlight derivation](lobe.md) · [Numerical checks](lobe.json)

![Nightshift at stylus touchdown, 1080p frame 76](nightshift.png)

Nightshift cues a 12-inch record. The pivot, arm and cartridge form a kinematic chain. The turntable spins at 33⅓ rpm. **Single** replaces the record with a 7-inch 45, changes the label, adds an adapter, moves the selector and recalculates the landing, tracking and camera. The base scene has 105 rigid bodies and 178,752 exported faces. The revision has 111 bodies.

![Satsuma with raised lid, 1080p frame 48](satsuma.png)

Satsuma opens a porcelain tea caddy above two cup and saucer sets. The raised flowers and metal inlays are geometry. **Trio** repacks three smaller settings around the caddy. It increases the body count from 107 to 116. The unassisted lid lift is a product animation convention. There is no gravity simulation.

These are authored procedural development scenes and planned revisions. The four JSON designs generate separate editable Blender projects. A fresh Blender process checked topology, corner normals, material settings, lights, camera, part placement and all 96 time samples for each. Constraint tests cover seating, landing and clearances on these fixtures. The designs remain authoritative. No arbitrary Blender edit import is claimed.

## Two rendering paths on the same profiles

A profile is a simple closed counterclockwise polygon in (radius, height). Linear segments produce annuli, truncated cones or cylinders. The native analytic intersection test clips to a finite cylinder and solves per edge in local coordinates. A bounding volume hierarchy (BVH) is rebuilt in world space per frame. Stackless traversal can skip a whole subtree. At 360p the accelerated and linear variants agreed pixel for pixel on the three probes of both base scenes.

Each shot changes camera, geometry and four spherical lights. Both methods have a constant world. The Blender export uses 192 angular sectors and Principled materials. Metal uses ideal revolutions, approximate object-space finish functions and a 65³ color table baked through the Blender AgX Medium High Contrast view. The two material graphs, interreflection, specular models, sampling and denoising differ. The recorded Disk diffuse estimate also drops an inverse projection factor. This dims nearby emitters, as quantified in the [derivation](lobe.md).

Post-run validation also checks for degenerate cameras and profiles after conversion to float32 and bounds bodies and emitters to 2,400 units from the origin. This keeps distances between them inside the 5,000-unit ray cutoff. All recorded designs passed the additional checks. A separate decode and probe verified both archives again against their receipts and RGB frames. The recorded runtimes precede those extra validation steps.

* **Disk** integrates a planar approximation to the highlight. Shadow rays sample each emitter, and one further ray models rough reflection. Direct-only mode omits this reflection. The approximation underestimates the measured grazing example by 84.7% and overestimates a transverse example by 694%. The latter has absolute error 0.00705. See [the analysis](lobe.md).
* **Path** samples the same exact profile geometry with a diffuse and visible-normal GGX mixture. Direct sphere samples and BSDF hits use multiple importance sampling. Paths have at most four scattering events, a small throughput cutoff and no image denoising. The sampler uses fixed per-pixel shifts across time. Occlusion by one light of another is omitted from direct shadow tests. Neither path handles general mesh transport, transmission, volumes or motion blur.

## Where the time went

Linux CI covers portable tests. Native timings are on Apple M3 Pro, with an arm64 worker, Blender 4.5.18 Metal, an x86-64 Python driver and a mix of battery and AC power. Driver times include input validation, BVH construction where applicable, runtime shader compilation, rendering, transfer, PNGs and hashes. Blender loads the already audited project, retains persistent data and uses GPU Open Image Denoise. Reference and fast controls have sample limits 64 and 16 with adaptive thresholds 0.02 and 0.04. The high control uses 192 and 0.008. The first and last frames run separately from the middle at this setting.

| Three 1080p probes | Nightshift wall s | Satsuma wall s | Nightshift worst block vs 64 | Satsuma worst block vs 64 |
|---|---:|---:|---:|---:|
| Cycles 64 | 22.15 | 24.66 | — | — |
| Cycles 64, independent seed | 22.20 | 22.41 | .6983 | .8185 |
| Cycles 16 | 8.79 | 8.99 | .6281 | .7620 |
| Disk 16 | 1.27 | 1.87 | −.3503 | −.0501 |
| Path 16 | 2.04 | 3.95 | .0358 | .1132 |
| Path 64 | 8.16 | 17.23 | .0433 | .2678 |

Even at 192 samples, the independent Cycles runs reached minima of .6654 and .8798 across these probes. The 16 × 16 block floor is .92. Neither control nor candidate has earned a qualified comparison. Near-identical frame means can hide missing highlights. A three-frame test cannot establish temporal agreement.

On the 360p probes, changing from Disk to Path at 64 samples reduced worst mean absolute RGB error from .0391 to .0134 on Nightshift, .0421 to .0148 on Single, .0148 to .0112 on Satsuma and .0148 to .0109 on Trio. The remaining grain and local errors are visible. The comparison uses denoised Cycles as a diagnostic.

**Full movies** use Disk at 16 samples per pixel, 1920 × 1080, 96 frames at 24 fps. Nightshift rendered in 39.00 s, with 12.93 s to encode and verify losslessly and 4.63 s to inspect the sequence. Satsuma took 53.91 s, 10.93 s and 4.29 s. Both decoded byte for byte, had 96 distinct frames and triggered no discontinuity alerts. Each sequence detected 95 repeated, 96 blank, 94 altered and 96 truncated-frame simulations. The first three inject faults into reduced images. Corruption tests truncate the real PNG bytes in memory. None tests semantic realism.

The matrix includes 300 rendered frames and 504.47 s of render-driver wall time plus 3.82 s in pairwise comparisons. This excludes design and review, building the projects and executable, firmware and thermal variation, pilot builds, failed attempts outside the matrix and repeated verification. No total delivery speedup is inferred. The original authoring, tuning and review used multiple agents. No manual scene correction by a human was requested.

## Blind visual critique

Two independent AI reviewers saw paired, metadata-free panels showing frames 1, 48 and 96. Each only had the images and a critique prompt. One focused on light and material response, the other on composition and product detail. The placement was shuffled by subject. The saved panel hashes reproduce the images they saw.

| Subject | Left | Right | Lighting reviewer | Composition reviewer |
|---|---|---|---|---|
| Satsuma | Cycles | Disk | Left | Left |
| Trio | Cycles | Disk | Right | Left |
| Nightshift | Disk | Cycles | Right | Right |
| Single | Cycles | Disk | Left | Left |

Neither reviewer found a method that looked photographic across all three views. Both raised oversized vinyl grooves, and noted the quality of the reflected highlights on the conventional turntable. Other concerns included speckles, banded ceramic interiors, excessive relief, heavy shadows, rubber ribbing and a bulky stylus. These are still-image critiques. The full blind playback and unfamiliar-subject benchmark remain open.

## Repeat or revert

On a Metal-capable Apple Silicon Mac with Command Line Tools, Blender 4.5, FFmpeg with libx264, ffprobe and Python with the development extras installed, run from the repository root using a new path.

```sh
LATHE_BLENDER="$(command -v blender)" python3 -m pytest -q tests/test_lathe_*.py
BLENDER=blender PYTHON=python3 bash experiments/lathe_replay.sh /tmp/lathe-replay
```

Compare the generated study, audit receipts, panel images and lobe report. Exact hashes can vary with the toolchain, machine and Blender metadata. Raw Cycles frame metadata and local projects stay outside Git. Only the two native stills are published. To roll back, keep the unmodified source designs and revert the squash commit. Existing studies are independent of this module.
