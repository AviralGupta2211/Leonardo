# Product studies

`experiments/take_product.py` exposes two entry points. Call `plan(text)` with the original English shot description. A declined shot returns `None`. Accepted plans are JSON values. The score expresses routing confidence. Requirements describe intended visible features and unhandled lists recognized omissions.

Pass a JSON round trip of the plan to `build(spec, asset, resources)` in an empty Blender 4.5 factory scene. The result names the mesh objects, animated objects, product root, camera and packed assets. The product root converts local design units to metres. The scene spans frames 1–96 at 24 fps with a 16∶9 camera. The caller controls Cycles, sampling, output resolution, saving and rendering.

## Coverage

- Vessels include fragrance atomizers, serum droppers, pump bottles, jars, candles, bottles, insulated flasks, cans and mugs.
- Personal items and packaging include squeeze tubes, lipsticks, pens, toothbrushes, electric razors, flashlights and presentation boxes.
- Electronics and kitchen appliances include earbud cases, headphones, speakers, watches, phones, gamepads, mice, cameras, kettles and toasters.

The grammar builds one hero. It uses original lettering by default where appropriate. Short quoted names and requests for blank packaging can override it. Colors, finish, surface and backdrop are inferred from nearby words. The procedural route uses generated geometry and shaders. Hybrid adds the packed sky and packs wood only for a wood surface.

## Motion and limits

The camera can orbit, approach, retreat or hold. Object turns, hovering, moving highlights, focus changes and selected closures use separate editable transforms. Frame ranges and second ranges can be attached to distinct clauses. For example, “A perfume bottle on oak. The cap lifts from frames 12 to 44. Camera pushes in from frames 50 to 88.” An unspecified move defaults to a gentle arc and approach. A fixed camera can use a moving highlight.

Recognition uses rules. Complex staging, multiple subjects, physical interactions, actors, liquids in motion, exact branding and location reconstruction are outside scope. Water beads are fixed geometry. Closures use designed paths without collision simulation. Some interiors are simplified. The can tab pivots over a static opening. The tube lifts clear of the table for its flip lid. The lipstick cap rests alongside the mechanism.

## Checks

From the repository root, run `python -m pytest -q tests/test_take_product.py` for the planner. The optional [Blender reopen tests](TAKE_REOPEN.md#offline-tests) build and reopen a hybrid earbud case scene with camera shift and packed resources. These checks do not establish visual quality for every variant.
