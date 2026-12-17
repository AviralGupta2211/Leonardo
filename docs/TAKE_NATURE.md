# Nature take

The controller calls `plan(text)` on raw English. It returns a JSON-compatible dictionary or `None`. Specific matches score 84 and weaker ones score 50. The rules choose one dominant subject. The visible requests and known gaps are estimates.

Pass that plan to `build(spec, asset, resources)` inside an empty Blender 4.5 scene. The build uses metres, a 16∶9 composition and frames 1–96 at 24 fps. The controller owns output dimensions, Cycles settings, rendering and saving. Procedural mode needs no files. Hybrid mode mixes the packed `sky.hdr` into the sky.

## Coverage

- Macro shots include folded leaves, fern fronds, grass blades, dew, flowers, moss and mushrooms. Petals open through shape keys. Moving drops follow the blade before release.
- Wide shots include tree stands, meadows, ridgelines, stream banks, lakes and open ocean. Linked trees share geometry. Grass tips and water surfaces use animated mesh deformation.
- Camera options include a fixed view, lateral movement, an arc, a push and a pullback. A frame or numeric time can place one impact or set the end of a bloom or drop journey. Default motion is a slow camera drift.
- The result lists hero meshes, animated objects including rigs and shape key owners, packed asset names and scene facts.

## Limits

Species and weather are approximations. Haze uses distance shading. The water animation approximates waves and impacts without fluid simulation. There is no detailed surf, spray, volumetric sunlight or arbitrary sequence scheduling. Complex mixed prompts may omit secondary subjects. Rejection rules can miss unusual wording.

## Local checks

From the repository root, run `python -m pytest -q tests/test_take_nature.py` for the planner. The optional [Blender reopen tests](TAKE_REOPEN.md#offline-tests) also build and reopen a hybrid leaf scene.

Six CPU stills at 576 × 324 and eight samples informed revisions. The last material and framing changes were checked by building only. Full animation playback and final render quality remain unverified.
