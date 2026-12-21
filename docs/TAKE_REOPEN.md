# Reopen a Studio take

Run from the repository root with `TAKE_BLENDER` set to the path of a trusted local Blender 4.5 executable. Start a new process for each saved project. The caller supplies factory startup, disables script execution before loading the file and selects the intended scene and view layer by saving them active.

```sh
"$TAKE_BLENDER" -b --factory-startup --disable-autoexec --offline-mode \
  --python-exit-code 9 /absolute/path/shot.blend \
  --python "$PWD/experiments/take_reopen.py" -- /absolute/path/check.json
```

An example check file follows.

```json
{"output":"/absolute/path/report.json","asset":"hybrid","samples":8,"facts":{"hero":["Body"],"animated":["Camera"],"external":["sky.hdr"]}}
```

Use a dedicated absolute output path in an existing writable directory. The verifier replaces the report atomically. Require process success, a fresh report, the expected project SHA-256, 96 frame rows and `passed == true`. Technical failures normally produce a report with `passed == false` and exit zero. Invocation, input parsing or output errors may prevent report creation. Keep the project unchanged during the check.

## Reading the evidence

For an HD take, put the same explicit `"size": [1280, 720]` or `"size": [1920, 1080]` in the build and reopen JSON jobs. Both default to 640 × 360. The legacy take runner and shift-only optical shortcut remain limited to 640 × 360. Use the standalone tools for HD validation.

- The checker hashes the file on disk, evaluates frames 1 through 96 separately, and checks the effective 24 fps rate, frame step, remapping, requested output size, Cycles sample count and PNG RGB settings. It never renders, saves the scene or imports a builder. Sampled playback or rendering elsewhere does not shorten this check.
- Each frame records camera position, focal length and both shifts in that order, a camera state change flag, camera-eligible face count, number of heroes intersecting the camera frustum, animated data blocks differing from frame 1, and any errors. The camera check includes finite transforms, optics, projection and valid clipping distances. It supports perspective and orthographic cameras.
- Every hero must exist and supply evaluated faces during the take. At least one must have a projected triangle in the frustum on every frame. Individual parts may leave the shot. The checker considers render visibility, collection exclusions, holdouts and camera-ray visibility. It checks evaluated transforms and vertex coordinates for finite values and requires editable hero geometry or materials.
- `hero_frames` and `animation` follow the input list order. Animation evidence includes parents, constraint targets, camera data and focus objects, light data, materials, node trees, shapes, modifiers, actions, NLA and drivers. A keyed component can hold still. An independent scene-level test requires evaluated change on a render component, its animation sources, the camera or the environment. No minimum movement or count of changing frames is imposed. A shifting lens, changing shader or moving background can supply that evidence.
- Procedural takes require an empty external list. Hybrid takes require packed file images with matching basenames and shader or node connections. The checker compares saved and connected file image sets separately, checks packed bytes and dimensions, and flags unpacked libraries, file fonts, audio, volumes, clips and cache files. Reports use indices and counts to avoid exporting names, paths or raw exceptions.

## Limits

This is a structural check of the active scene using Blender's evaluated viewport graph. Render-only modifiers, instances, simulation caches, nested node routing and alternate view layers may require separate inspection. The hero test targets meshes and convertible surfaces, curves, text and metaballs. Frustum overlap does not establish pixel visibility through occluders, alpha, fog or glass. No opaque first-hit rule is imposed. Use independent blind inspection of the actual footage to assess visibility, identity, subtle motion, atmosphere, timing quality and creative intent. An animation channel can change without affecting pixels. Packed image checks do not establish provenance.

## Offline tests

Run `python -m pytest -q -rs tests/test_take_reopen.py` from the repository root. With no environment variables set, the contract and settings tests run in plain Python. Set `TAKE_BLENDER` to enable the synthetic reopen tests. Blender supplies its own NumPy.

To include all three builders, set `TAKE_BLENDER` first and run the following command in a POSIX shell.

```sh
TAKE_BUILDERS=1 TAKE_RESOURCES="$PWD/src/leonardo/studio/resources" \
  python -m pytest -q -rs tests/test_take_reopen.py
```

These tests use temporary projects to check product camera shift, procedural interaction and hybrid nature scenes. They require no preview or video rendering.
