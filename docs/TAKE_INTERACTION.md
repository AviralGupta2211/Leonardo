# Interaction shots

`experiments/take_interaction.py` exports two entry points. Call `plan(text)` in plain Python and pass its JSON result to `build(spec, asset, resources)` in an empty Blender 4.5 scene. Unsupported text returns `None`. Keep the controller responsible for Cycles, the 16∶9 output, verification and saving.

The builder uses metres and frames 1 through 96 at 24 fps. It creates editable meshes, curves, materials, lighting and a camera. Motion uses keyed transforms and relative shape keys. No simulation cache, driver or frame callback is needed. The procedural route loads no files. The hybrid route packs `sky.hdr` and packs `wood.jpg` when using wood.

## Coverage

- Spheres, rollers, blocks, cylinders and discs can move along a plane or incline. The planner reads direction, finish, nearby colors and simple camera instructions.
- Rigid interactions use one-dimensional transfers, wall reflection, decaying parabolic rebounds, rubber squash and wobbling disc motion. A cradle uses pivoted bobs. Dominoes pivot around their leading bottom edges, with rotation limited by the next tile.
- Soft surfaces receive stationary impressions and moving tracks. An optional `spec["recovery"]` supplies 60 finite residual indentation fractions spanning 0 through 2.5 seconds. The builder samples linearly, clamps to the unit interval and holds the endpoint. Missing or malformed curves use exponential decay. Fast rubber relaxation uses its own exponential. Persistent impressions and stationary loads that remain in place skip recovery.
- Water uses a radial mesh, a moving wave packet, an impact lip, a rebound jet and small airborne droplets. It supports one central wave source.

## Limits and checks

These are analytic approximations for close shots. Timing follows common seconds and frame expressions. The planner can miss long-distance references, negations and compound sequences. Gravity and damping are retimed for visibility. Exact mass, complex collisions, articulated actors, fluid conservation and multi-source waves are outside scope.

`hero` names visible subjects. `animated` includes transform owners, pivot controls and objects with animated shape keys. `external` identifies the packed resource files. Contact facts use model coordinates or sampled grid vertices. They do not certify the absence of intersection at every subframe.

From the repository root, run `python -m pytest -q tests/test_take_interaction.py` for the parser and interpolation checks. For nine procedural builds without rendering, set `TAKE_BLENDER` to the path of a Blender 4.5 executable and run the same file inside Blender.

```sh
"$TAKE_BLENDER" -b --factory-startup --disable-autoexec --offline-mode \
  --python-exit-code 9 --python "$PWD/tests/test_take_interaction.py"
```

The Blender checks sample evaluated transforms and ray-cast the pad at rest, under load and after release. The injected linear test curve is synthetic.
