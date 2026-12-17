# Nature take

Use `plan(brief)` on raw English. It returns a JSON-compatible dictionary for one primary subject or `None` for an unsupported scene. Read `requirements` and `unhandled` together. A plan can cover the subject while missing a requested action. The existing routing scores remain 84 and 50.

Pass the plan to `build(spec, asset, resources)` in an empty Blender 4.5 scene. The result lists hero meshes, animated objects, external assets and scene facts. The scene uses metres, widescreen framing and frames 1–96 at 24 fps. The controller owns output dimensions, Cycles settings, rendering and saving. Procedural mode needs no files. Hybrid mode packs `sky.hdr`. Under clear skies it contributes indirect diffuse illumination while the visible sky keeps its gradient.

## Directing a take

- A four-second duration describes the whole clip. A frame, a time in seconds or a midpoint cue places one main event. For a bloom this is the final pose. For a sliding bead it is the end of travel or release. Water contact after release happens later. A direct water strike uses the cue for impact.
- A gust peaks at the cue unless its onset is explicit. Stem arcs bend with a short phase lag, overshoot and settle. Ordinary breezes continue through the take. Flower heads follow stem displacement. Petal shape keys also support closing.
- A fixed camera has no transform animation. Tracking uses the moving subject position and translates the focal plane with it. Other options include an overhead or low view, an arc, lateral movement and a push or pullback. The default is a slow drift.
- Floating leaves, petals, lily pads and water lilies sample the same waves as the water mesh. Tethering suppresses horizontal drift. A nearby strike adds a traveling ring. Reflected woodland uses editable geometry visible to glossy rays. Relative motion comes from the camera, water normals and subject drift.
- A moving drop follows the surface normal on a leaf, blade, petal or fern midrib. It stretches and rounds as it detaches. The fall uses slowed gravity in the scene frame. A pool below receives ripples at the computed point of contact.

## Geometry and limits

Macro shapes include lobed oak and maple leaves, folded grass blades, fern fronds, notched pads, grain ears, feathery plumes and cattails. Flower forms include lilies, crocuses, cosmos, roses, tulips, poppies, sunflowers, daisies, lavender and lotus. Moss, mushrooms, forests, fields, mountains, rivers, lakes and ocean remain available. Mesh batches, linked background copies, transform keys, shape keys and material nodes remain editable without simulation caches.

Botanical forms approximate species. Water uses sampled height fields and simplified buoyancy. A rigid floating surface may intersect wave crests. The model cannot resolve fluid breakup, seed dispersal, drop merging, arbitrary event sequences or exact reflected imagery. Word matching can miss unusual phrasing and secondary subjects. Haze uses distance shading. Lighting, depth of field and reflected detail still need visual review.

## Local checks

Run `python -m pytest -q tests/test_take_nature.py` for language, timing, stem length, wind response, buoyancy, ripple arrival and drop travel.

For evaluated geometry and camera checks, use a fresh Blender process from the project root. These checks reset the scene between cases. They use CPU settings and never render or save a project.

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --threads 2 \
  --python-exit-code 1 --python tests/test_take_nature.py
```

The Blender checks measure the projected stem tip and root, tracked origin over all 96 frames and a drop before and after release. Projection checks cannot establish pixel visibility or final material appearance.
