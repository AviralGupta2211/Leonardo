# Finish · measuring the cost of photographic detail

[Full study and decoded movie receipts](study.json) · [Original Lathe assemblies](../37-lathe/README.md)

![Nightshift, frame 96 from the revised four-second shot](needle.png)

Nightshift now has continuous shallow relief across separate playing bands, finer rubber ribbing, matte label ink and a thinner cantilever with the same touchdown. Single carries these changes to the smaller, faster pressing and revised arm trajectory. Satsuma and Trio have finer cup liners, shallower petal relief and more variation across glaze finishes.

![Trio, frame 48 with three place settings](trio.png)

All four revisions are new editable files. The original design generators are unchanged. The revision function works on a deep copy, before export and a new 96-frame Blender audit. Nightshift has 112 bodies and 256,704 exported faces. Satsuma has 107 and 205,440. Single has 114 and 214,656. Trio has 116 and 248,640. These are planned changes after critique on the [first set](../37-lathe/README.md). They have no sealed benchmark credit.

## Selection

The main renderer starts from the revised, validated scene JSON. It rebuilds a hierarchy for the rigid transformations, intersects profiles analytically, and samples a rough reflection and diffuse model with up to four interactions. Two secondary arms test Disk, the earlier approximate lighting model, and Hybrid, which spends the path calculation on small bodies, the area near the assembly and grazing angles. Its distance thresholds are fixture-specific. Disk retains its [known bias](../37-lathe/lobe.md).

Each arm produces a linear film and two guide images, even when only the film is used. Guides contain base color and camera-space normals averaged over four stratified primary rays. One Open Image Denoise RT filter persists across the frames of a shot. The main experiment compares keeping raw RGB, denoising linear RGB alone and adding surface guides, before applying the same sampled Blender AgX display transform. Rendering, data transfers and image writes are included. The next GPU render and the current filtering call can overlap. The reported GPU and filter time columns must not be added.

The two Cycles controls use matching audited projects and persistent scene data on Metal with denoising. They cap adaptive sampling at 64 samples and 0.02 or 8 samples and 0.05. The table shows the worst 16 × 16 block SSIM over frames 1, 48 and 96 against the 64-sample control. Values closer to 1 indicate better agreement.

| Method | Nightshift 360p | Single 360p | Satsuma 360p | Trio 360p | Nightshift 1080p | Satsuma 1080p |
|---|---:|---:|---:|---:|---:|---:|
| Raw 8 | .247 | .208 | .130 | .129 | .030 | .060 |
| Color 8 | .662 | .670 | .676 | .595 | .222 | .657 |
| Guided 8 | .497 | .652 | .678 | .623 | .133 | .627 |
| Guided 16 | .744 | .716 | .709 | .628 | .142 | .591 |
| Guided Disk 8 | .013 | −.134 | .103 | .089 | −.229 | −.066 |
| Guided Hybrid 8 | .497 | .652 | .677 | .624 | .133 | .582 |
| Cycles 8 | .483 | .383 | .685 | .548 | .097 | .678 |

**Color 8** had the best worst-block score among the native options on both full-resolution probe sets. We used it on all four movies. The choice was made on these development subjects. Changing resolution reversed the lead held by Guided 16 in all four small images. No method hit the .92 floor. Low-sample reference variation, mesh tessellation, finish functions, sampling, material models and denoising can all contribute to residuals. The candidate has no access to a reference image during rendering.

## Independent visual judgments

Two fresh AI reviewers each saw one unlabeled pair of columns per subject. The three rows showed 360p frames 1, 48 and 96. The script drops file metadata and shuffles the order by subject. Both reviewers chose the left column for Satsuma and Nightshift, and the right column for Trio and Single. Decoding the placement gives **eight preferences for 64-sample Cycles out of eight judgments**. Neither method looked photographic to either reviewer across all three frames.

The reviewers cited clearer metal fittings, label printing, glazing, foot rings and rim separation. They still saw dense shadows, uniform decoration, implausible suspension of the lid and insufficiently directional groove reflections. This paired inspection addresses appearance on stills, without a blind playback acceptance or a human preference claim. The results do not isolate the effect of geometry revision from the renderer.

## Delivery measurements

Each complete shot contains 96 frames at 1920 × 1080, 24 fps. The competing full renders both use eight samples as the limit. The control uses the fast Cycles setting above. Both arms share the same project creation and reopening cost. Columns are seconds.

| Configuration | Build and audit | Render to PNG | Lossless encode and verify | Timeline checks | Component sum |
|---|---:|---:|---:|---:|---:|
| Nightshift · Color | 2.69 | 50.84 | 6.06 | 2.20 | 61.79 |
| Nightshift · Cycles | 2.69 | 155.50 | 6.10 | 1.68 | 165.96 |
| Satsuma · Color | 2.42 | 78.38 | 4.99 | 1.94 | 87.73 |
| Satsuma · Cycles | 2.42 | 154.65 | 5.25 | 1.73 | 164.05 |
| Single · Color | 2.38 | 52.13 | 6.62 | 2.29 | 63.41 |
| Trio · Color | 2.50 | 77.59 | 4.77 | 1.96 | 86.81 |

All six archives decoded to their original pixels and passed the integrity checks. For Nightshift the mean frame SSIM was .9649, maximum mean RGB error .01328 and maximum temporal error .01101. The worst block scored −.0305 in frame 84. Satsuma averaged .9907 with maximum mean RGB error .00927 and temporal error .00423. Its worst block scored −.0467 in frame 18. Its largest tile error was .22353, beyond the .15 limit.

**All 96 frames in both comparisons had at least one block below .92.** The timing differences earn no qualified speedup. They compare performance on authored designs. Neither a successful conventional baseline nor a full independent delivery from an unfamiliar brief has been demonstrated.

The component sums use separately measured stages with a fixed design and existing code. They exclude authoring, setup and compilation, display-table creation, probe selection, unsuccessful attempts, repeated receipt validation and visual review. There was no manual modeling intervention during the scripted runs. All 54 runs together produced 720 frames in 695.45 render-driver seconds. The 44 comparisons took 17.39 s. On this M3 Pro, the Python driver was native arm64. The device alternated between power sources during the campaign. Additional code work and lightweight testing continued. The measurements do not isolate thermal effects, caches or background load.

## Repeat

Use Apple Silicon and a native arm64 Python 3.11 with the repository's development extras installed. Use Blender 4.5 with its compatible Open Image Denoise 2.x Metal library, Command Line Tools, FFmpeg with libx264 and ffprobe. The native library must match the Python architecture. Set the paths to the installed executable and library, then run in the checkout using a fresh directory.

```sh
export BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
export OIDN="/Applications/Blender.app/Contents/Resources/lib/libOpenImageDenoise.dylib"
python3 -m pytest -q tests/test_finish*.py tests/test_lathe_oidn.py tests/test_lathe_refine.py
PYTHON=python3 bash experiments/finish_replay.sh /tmp/finish-replay
```

The replay reconstructs the projects and panels, recomputes comparisons directly from PNGs and reopens and decodes each lossless archive. Local paths and Cycles metadata stay outside version control. Tool versions, binary builds and timestamps can change artifact hashes. Revert this study's squash commit to remove the optional film buffers, filter bridge and detail pass. Earlier modes and all original designs remain available.
