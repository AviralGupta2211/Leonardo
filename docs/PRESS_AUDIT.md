# Independent press audit

Run from the checkout root with Blender 4.5 in a new background process. Set `BLENDER` to the local executable, `BLEND` to the scene and `CHECK` to an absolute JSON input path.

```sh
"$BLENDER" --background --factory-startup --disable-autoexec --offline-mode \
  "$BLEND" --python-exit-code 1 --python "$PWD/experiments/press_audit.py" -- "$CHECK"
python -m pytest -q tests/test_press_audit.py
```

The external check object contains `depths`, a list of exactly 96 finite numbers in [0, 1] ordered from frame 1, and `output`, an absolute path to a fresh JSON file in an existing directory. The caller supplies the reference independently. The audit reads the already loaded file, advances the active scene and writes only the report. It never imports the builder, reads a manifest, renders or saves the scene.

Require a newly created report with `passed` equal to true. A normal Blender exit can also indicate a completed inspection with failures. Check `blend_sha256` against the input file. Error descriptions omit paths. `frames` holds world measurements in centimetres. Normalized depth is positive downward.

## Acceptance

* Use 0.001 cm (10 micrometres) for geometry and contact. Evaluate each integer frame with a fresh dependency graph query. Transform evaluated vertex positions into world space and cast vertical rays in each evaluated object's local coordinates. Use the first outward-facing surface from above for foam and from below for the tool. Missing or reversed hits fail inspection.
* Check the centered 3.6 cm diameter, 5.6 cm tall tool, 16 × 11 cm slab, base at zero and undeformed top at 3.2 cm. Allow the compressed lip to rise. Check surrounding support at radius 5 cm, four outer points and outer interior vertices. Sample the shoulder at radius 2.5 cm to distinguish a local indentation from uniform displacement.
* Compare measured center depression to 1.6 times each external depth. Require approach through frame 12, strict descent on 13–28 following 3t² − 2t³ for t = (frame − 12)/16, full stroke on 28–36, increasing lift and gap on 37–52, then 2.4 cm center clearance. Require a positive, strictly declining residual through frame 96. The external trace supplies the recovery law.
* Signed gap equals tool underside minus foam top. Require clearance before 12 and after 36, contact across the flat land on 12–36 and no penetration beyond tolerance. At the center and eight rings of 32 probes each, intersect the measured vertical spans of both solids. Record maximum positive intersection length separately from gap. Also check inner foam vertices for excursions between probes. For the 16 commanded descent frames, `union_frames` counts each frame with a gap or intrusion violation once, even if both occur at different points. No violations are allowed. `observed_descent_frames` distinguishes actual motion from stationary contact.
* Check camera projection, clipping, object visibility and first scene hits for the tool side and foam shoulder throughout. Require a clear view near the depression center from frame 52. A small lateral offset avoids mesh vertex ambiguity. Check editable local objects, camera, animated press and foam actions, two unlocked active deformation keys and distinct editable node materials with connected surface outputs. Require matching viewport and render modifier switches.
* Check Cycles, 640 × 360 at 100%, square pixels, full frame, RGB PNG, metric centimetre scale, frames 1–96 at unit step, no timing remap and 24 fps.

These are geometric samples and structural checks. They do not certify every triangle intersection, visual shading, exact brass or ivory appearance, render-only dependencies or motion between integer frames. Inspect rendered images separately for artistic acceptance.
