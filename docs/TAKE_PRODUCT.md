# Product studies

Call `plan(brief)` with an English description of one studio product. A declined brief returns `None`. An accepted plan survives a JSON round trip. Its `score` estimates routing confidence. Read `requirements` for intended features and `unhandled` for recognized omissions. This rule-based parser can miss unfamiliar wording.

Call `build(spec, asset, resources)` in an empty Blender 4.5 factory scene. The timeline runs from frame 1 through 96 at 24 fps in 16∶9. The caller controls sampling, resolution, saving and rendering. The procedural route needs no images. Hybrid packs the supplied sky and uses the supplied wood image for a wood surface.

## Geometry contract

The returned facts use Blender object names.

- `root` names the product transform. Its scale converts local design units to metres. Every piece of the product descends from this object, including hinges, handles and any lettering.
- `hero` lists just the product mesh objects. `hero_geometry` includes those meshes plus editable curves and fonts. For silhouette bounds use the latter list or filter the root’s recursive descendants to those three types. Evaluate geometry and world transforms at the requested frame. Release temporary meshes after reading their vertices.
- `stage` names a separate transform. `props` lists its geometry, including any riser, floor and backdrop. Exclude these from product bounds. Camera, lighting and focus controls are outside the geometry lists.
- `camera` identifies the perspective camera. `animated` names keyed objects and `external` lists packed resources. A lens shift request leaves the scene stationary at frame one with no animation. The caller owns pixel placement and camera shift keys.

## Appearance and movement

The planner separates body, trim, named parts, surface, backdrop and lighting. A matching sweep shares color across the floor and cove. An explicit light direction takes priority over the opposite of a cast shadow. A separate reflection strip can move across a finish. Labels and lettering are opt-in. Short quoted names replace sample lettering on supported products.

The camera fits evaluated product geometry across sampled poses. A push or pull can target a named detail such as a dial, cap or grille. A three-quarter view is 45° from the front. A quarter-turn is 90° and three quarters of a revolution is 270°. Separate clauses can time closure travel, camera moves, product rotation, focus and light movement. A locked camera can accompany explicit object or lighting motion. With no shot direction the default is a gentle arc and approach.

## Coverage and limits

- Vessels and packaging include fragrance, serum, pumps, jars, candles, bottles, flasks, cans, mugs, vases, tubes and presentation boxes.
- Personal items include watches, lipstick, pens, toothbrushes, razors and flashlights.
- Electronics and appliances include earbud cases, headphones, speakers, phones, gamepads, mice, cameras, kettles, toasters, desk fans and table or task lamps.

Fans have an independent spindle. Head oscillation, watch complications, elaborate props, multiple products, human interaction, moving liquids, exact artwork and location reconstruction remain outside scope. Water beads are fixed. Closure motion uses designed paths with simplified interiors and no collision simulation. The can aperture stays fixed. A flip tube rises clear of the table. Lighting, color and framing are approximations.

## Checks

Run `python -m pytest -q tests/test_take_product.py` for the planner. For a Blender build check use factory startup in background mode with one CPU thread, automatic script execution disabled and Python errors configured to exit. Check evaluated transforms, shader inputs and projected vertices at several frames. These checks do not establish rendered appearance.
