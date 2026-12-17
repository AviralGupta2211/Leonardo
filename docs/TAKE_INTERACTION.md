# Interaction shots

Call `plan(brief)` in plain Python. It returns a JSON-compatible specification, or `None` when it cannot identify a supported action. Inspect `unhandled` before using a partial plan. Pass the specification to `build(spec, asset, resources)` in an empty Blender 4.5 scene. The caller controls rendering, verification and saving.

The scene uses metres and frames 1 through 96 at 24 fps. The first frame is time zero and the last sample is at 95/24 seconds. A four-second shot covers the whole sequence. Explicit frame numbers are one-based. The planner treats durations, motion counts and event times separately. It uses nearby descriptors to distinguish a mover, a receiver, markings, support and background.

## Motion and geometry

- Travel uses keyed distance and rolling angle. An incline can join level ground through a circular fillet. Receivers wait for contact. A pair can approach head on, a wall can return the mover, and a line can pass successive impulses across small gaps.
- A rebound is one complete flight from separation through landing. Two rebounds have three contacts, including the final landing. Parabolic arcs share a retimed gravity. An explicit first hit fixes the drop time and may reduce restitution to fit the remaining interval. Contact strain expands the transverse axes to preserve volume. A separate parent can keep this strain normal to the floor while the ball rotates. Stripes, seams and lacing follow the ball.
- A pendulum follows a fixed radius and can strike a receiver at the bottom of its swing. Cradles alternate active ends. Dominoes pivot about their leading edges and stop against adjacent tiles. Discs precess toward a flat rest.
- Soft supports use keyed contact meshes. A moving load leaves a local history of compression. An optional `recovery` array supplies 60 finite residual fractions over 2.5 seconds. The builder interpolates and clamps these values and holds the endpoint. Missing or invalid curves use exponential recovery. Rubber relaxes quickly. Persistent impressions skip recovery. A vertical rebound on an elastic bed drives the load and bed from the same contact pulse.
- A stamp can descend, hold and lift or start under load. A shared grid gives the die and impression complementary faces. Simple reliefs include polygons, stars, flowers, rings and hearts. Wax has an irregular rim and a translucent finish. Water uses a separate radial surface with a travelling wave packet, cavity, jet and droplets.
- The procedural route uses native materials without external files. Hybrid builds pack `sky.hdr` and pack `wood.jpg` for wood. Meshes, curves, transforms, shape keys and materials remain editable. Playback needs no callbacks or simulation caches.

## Independent checks

The returned facts identify visible subjects in `hero`, keyed owners in `animated` and packed inputs in `external`. The `unhandled` list carries the planner's known omissions.

- `phases` gives named intervals in seconds. Overlap is intentional when two effects occur together. Rebound heights are clearances above the support. A compression phase can report the minimum normal scale.
- `contacts` predicts event times, fractional frames and participating object names. Entries may also give a contact point, position along a plane, peak compression time, release time or separation time. A loaded opening has a contact at time zero. Continuous travel need not have an impact. Ramp joins use `support_transition` and pendulum crossings use `crossings_s`.
- To verify a prediction, set the integer frame and remaining subframe. Read evaluated world transforms so parent motion is included. Compare the lowest surface point with a ray cast against the evaluated support. For a receiver, check the frames before and after contact as well.
- Reaction measures include indentation, recovery source, residual fraction, contact gap and domino tip error where applicable. These are model or grid predictions. They cannot certify every interpolated frame.

The grammar can miss distant references, negation and interleaved actions. Gravity, damping and contact times are chosen for readable motion. Off-axis scattering, exact mass and dimensions, complex logos or sports panels, articulated actors, multiple wave sources and fluid conservation remain outside the model. Short events can fall between frames. Corners, bevels and decorative seams can introduce small contact errors.

## Local tests

Run `python -m pytest -q tests/test_take_interaction.py` for planning and analytic checks. Set `TAKE_BLENDER` to a local Blender 4.5 executable for procedural builds, evaluated transforms and surface probes without rendering.

```sh
"$TAKE_BLENDER" -b --factory-startup --disable-autoexec --offline-mode -t 1 \
  --python-exit-code 1 --python "$PWD/tests/test_take_interaction.py"
```
