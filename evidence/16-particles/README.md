# Replacing smoke-like curls with windblown grains

Two reviewers [rejected the first HD dune](../14-dune/reel07.json). They saw smooth bands suspended above the crest and heavy ripple shadows. This experiment retains the original and revises the same retired prompt. Both new versions use the original fixed camera, lighting, 96 frames at 24 fps, and 47-frame rendering schedule. The independent sky and motion thresholds are unchanged.

[Previous veil](../14-dune/dune-full/preview.mp4) · [Larger particles](particle-hd/preview.mp4) · [Fine dust](dust-hd/preview.mp4)

![Fine windblown particles at frame 64](dust-hd/frame_0064.png)

## Two interventions

First reduce the ripple amplitude to 48% of the previous value and raise the base frequency from 8.1 to 11.6 cycles per metre along the warped coordinate. Replace the sheets with four editable meshes of independently launched triangles. Each grain starts at the crest, drifts left with a variable crosswind and returns to a point on the modeled slope. Heights follow a perturbed parabolic arc. Shape keys every two frames store those trajectories. A camera-facing triangle approximates a backlit grain’s footprint over a short exposure.

The first result looked like glitter. In the next trial we quadrupled the number of trajectories and halved the linear size of each triangle. Area scales quadratically, preserving expected coverage before projection, occlusion and filtering. We also mixed the emission proxy toward an assumed sky color. Size, density and lighting all changed. We cannot assign reviewer preference to one factor alone. Neither version models physical dust scattering or granular collisions.

| Take | Grains | Project bytes | Wall s | CPU s | Render s | Peak sky change | Left shift in frame widths |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Larger grains](particle-hd/summary.json) | 11,520 | 23,870,369 | 106.933 | 121.29 | 96.338 | [13.86%](particle-hd/air.json) | .172 |
| [Fine dust](dust-hd/summary.json) | 46,080 | 57,047,969 | 107.952 | 124.05 | 95.096 | [7.48%](dust-hd/air.json) | .118 |

Both runs passed the technical checks, including reopening the editable scene, camera stability, clear-frame identity, sustained airborne change, leftward drift and fade. The centroid tracks pixels exceeding a threshold, so reduced brightness can shrink the measured footprint. Both runs together cost **214.885 s** and 245.34 CPU s. The runs used Blender 4.5.18 LTS on the M3 Pro with Metal, network denied and zero human edits within each run. Agent development, visual review, export and CI are separate. No GPU energy or process peak measurements were taken. These are different images. No speedup is claimed.

## Independent sample review

Two new reviewers saw randomly labeled takes with no timings or method names. Both received original PNGs from frames 1, 50, 58, 64, 69, 77 and 90 at 1280 × 720. The [mapping](wind-mapping.json) was hashed before review. The [responses](sample-review.json) both preferred C, the fine dust. They described A as smoke and B as glitter. They still saw regular spacing in the sand. Review took about one minute in parallel. This preference on seven frames cannot certify the full motion or establish photorealism. The earlier rejection and original benchmark remain unchanged.

## Reproduce

Use the [dune setup](../14-dune/README.md) with fresh output directories. The first run was pinned at `ddda3edd30beca66f8c654ecb314df1ed98b4b08`, the fine version at `35253b27bb997d7e2976f5e3fa3e075d9666b353`. Both choices are available in this revision. Exit 4 means a technical pass on an incomplete draft. Exit 3 indicates an unresolved defect.

```sh
export PYTHONPATH="$PWD/src"
python -m experiments.dune "$O/particle-hd" --particles --reuse-clear --width 1280 --samples 16 --device METAL
python -m experiments.dune "$O/dust-hd" --fine-particles --reuse-clear --width 1280 --samples 16 --device METAL
python -m pytest -q tests/test_drift_grains.py tests/test_dune_film.py tests/test_sand_check.py
```

The manifests include hashes of the local projects and frames. The mapping lists the exact sampled PNG hashes. The files in Git include the movies, frame 64, measurements and source for regeneration. Device sampling, project hashes and timings may differ.
