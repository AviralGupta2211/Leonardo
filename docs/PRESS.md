# Brass press study

Use `--mint` with `experiments.press_run` for the wider 43 mm suspended press. The job field `mint` enables a three-ply cord, socket, mint foam shaders and a fixed three-quarter view. The line moves with the cylinder and reels past the frame edge. It is a kinematic attachment. This experiment does not solve tension or swing. Omit the flag to reproduce the closer ivory study.

Run the builder in Blender 4.5 LTS. Paths to the script and JSON can be absolute from any working directory.

```sh
"$BLENDER" --background --factory-startup --disable-autoexec --python-exit-code 1 --python /absolute/path/press.py -- /absolute/path/job.json
```

The JSON object supplies an absolute fresh directory in `dest`, an array of 96 finite numbers in [0,1] in `depths`, and an `asset` mode. Only hybrid needs `resources`. The script writes `press.blend` and `manifest.json` without rendering. The blend contains all animation data. Its relative output prefix `//frame_` resolves beside the current blend, including after relocation. Render frames 1–96 for `frame_0001.png` through `frame_0096.png` at 24 fps, 640 × 360 RGB, Cycles CPU, 16 samples, OpenImageDenoise and a fixed noise seed.

## Materials

- `procedural` uses only editable meshes, lights and node trees. It ignores the resources path.
- `hybrid` expects an absolute directory of licensed resources. It selects one local image recursively, preferring HDR, EXR and albedo files over generic bitmaps, breaking ties by path. Supported extensions include HDR, EXR, PNG, JPG, JPEG, TIF, TIFF and WebP. Wide HDR/EXR images and wide images named as environments, panoramas or HDRIs add restrained world lighting. Other images modulate the slate. The selected image is packed into the blend. The manifest records its relative source name and role. Supply a directory containing only images cleared for embedding. The builder cannot establish licensing and fails if a usable image is unavailable.

## Geometry and timing

One Blender unit is 1 cm. The camera is fixed. The tool and slab have identity rotations and unit scales. The tool axis is world Z through X = Y = 0.

| Object | World-space measurements in cm |
| --- | --- |
| Foam | Origin at the base center, X ±8, Y ±5.5, base 0, rested top 3.2 |
| Press | Origin at center of foot, radius 1.8, height 5.6, flat contact radius 1.69, rolled edge radius 0.11 |
| Camera | 68 mm perspective lens with shallow focus near the compression zone |

For 1-based frame `f`, set `d = depths[f-1]`. The center of the evaluated foam surface is `z = 3.2 - 1.6*d`. The press bottom is `z + gap`, its top is `z + gap + 5.6`. Define `s(t) = t*t*(3-2*t)` for t in [0,1].

| Frames | Gap in cm | Expected input |
| --- | --- | --- |
| 1–12 | 2.4 × (1 − s((f−1)/11)) | Approach with zero depth |
| 13–28 | 0 | Increase from 0 to 1 |
| 29–36 | 0 | Hold at 1 |
| 37–52 | 2.4 × s((f−36)/16) | Solver recovery |
| 53–96 | 2.4 | Continue recovery |

The gap remains fixed relative to the recovering center after frame 52, so the press can still rise in world space. The input controls all recovery rates. The builder validates the range and length only and preserves every sample.

## Editing and limits

Edit the Z location keys on Press and the two relative shape keys on Foam. Both weights are keyed at every frame and sum to the supplied depth. Frames 37–58 transfer the loaded footprint into a softened impression. The central sample is vertex 0. The shoulder and small displaced rim fade before radius 4.8 cm. The foam surface is a closed mesh with rounded edges. Pores use rest-space shading. The brass grip has modeled diamond cuts.

The spatial footprint is an artistic approximation. It models neither internal stress nor full volumetric flow. The clearance guarantee assumes the supplied dimensions, axis and shape keys. Changing those independently can invalidate contact. Shallow focus is tuned for Blender's default optical scale. The static camera and lighting are editable. At 16 samples some moving specular detail can shimmer.

## Verification

From the checkout root run `python3 -B tests/test_press.py` for the pure Python checks. To inspect an already built or relocated scene, run the following with the original job.

```sh
"$BLENDER" --background --factory-startup --disable-autoexec /absolute/path/press.blend --python-exit-code 1 --python /absolute/path/test_press.py -- /absolute/path/job.json
```

Local verification used synthetic depths and scratch image fixtures. The actual licensed resource collection and production solver were outside this test.
