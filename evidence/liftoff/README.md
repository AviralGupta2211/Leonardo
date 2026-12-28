# Giving a takeoff weight

[Brief #258](https://github.com/AviralGupta2211/Leonardo/issues/258) · [Scene and operator drill](../after-rain/README.md) · [Motion code](../../experiments/liftoff)

In the departure shot of AFTER RAIN a butterfly needs to push against a wet
leaf before the first downstroke. An editor should be able to replace that
performance without surrendering the cut, effects, original or rollback.
This is a directed shot with a known subject and authored control points.
It is outside the six-brief test.

## What to try

| Take | What changes | Countercheck |
| --- | --- | --- |
| Original | Hold the existing pose and cut | Record contact, crop and shutter travel before giving direction |
| `spring` | Crouch, lift, release and stagger the tuck | Check actual pad geometry. A transform at the end of a leg is insufficient |
| `clarity` | Also follow the head with the focus pull, stop down and shorten the shutter near release | Inspect the first beat in motion. A shorter trail can introduce strobing |
| `flag` | Also dim one narrow backlight on the outgoing stroke | Check bright wing detail and body separation. Independently evaluate the specified light curve |

The order of events draws on a [study of pierid takeoff](https://pubmed.ncbi.nlm.nih.gov/23788714/).
The camera clock, timing, limb geometry and cue amplitudes are artistic choices.
This experiment cannot infer muscle forces, species-specific motion or airflow.

The [curve control](../../tests/test_liftoff_path.py) moves the root from
−1.02 mm at picture 176.5 to +2.05 mm at 181 relative to the original pose,
with 0.84 mm/frame of upward speed at release. In bough coordinates the ankle
stays planted. Two fixed radii put the knee on a circle. Transporting the
original bend plane by the shortest turn between rest and target hip–ankle
axes selects the knee without a discontinuous switch in a world-up vector.
The [solver](../../experiments/liftoff/joint.py) rejects impossible reach
and ambiguous inputs. Ordinary local quaternions carry the result in Blender.
No executable rig code is needed in a reopened scene.

At peak clarity the exposure width changes from 0.42 to 0.224 frame.
For the flag control, keep the same camera, pose and materials. Change only
the light named `Rift   /   leave the shadow` inside the plateau of the
original cue. Use a smooth envelope, from full output at 191 to 12% at
195 and 196, back to full at 200. Test that decision by isolating the lights
individually at the same camera time, then comparing power and source extent
against the original. A lighter patch can be motivated by the location or
distract from the action. Preserve both interpretations for review.

## Rehearse locally

Use a new trusted checkout and the local Blender 4.5 environment of the
[original production](../after-rain/README.md). Follow that page to make
the full-size Forest, lock it and complete the operator revision. Keep ROOT,
BLENDER, A, M, SCENE_PIN, OWNER_PIN and REVISED from that run. Use the same
`rain_blender` shell function, device and Blender build throughout. Do not
mix code from different revisions. Preserve the exact source tree alongside
its input pins for any older production.

```sh
python -m pytest -q -rs tests/test_liftoff*.py
L=experiments/liftoff
FILM=experiments.liftoff.package
rain_blender "$L/performance.py" -- "$ROOT/Forest" "$SCENE_PIN" "$ROOT/Study" spring --pilot
```

Record the two TAKE values separately. They are the manifest digest and
the saved scene digest. For a preview, use the first one as PILOT and
choose representative opening, release, exit and guard pictures.

```sh
rain_blender "$A/shoot.py" -- render "$ROOT/Study" "$PILOT" --frames 168 174 177 180 181 183 186 189 193 195 196 197 200 204
rain_blender "$L/performance.py" -- "$ROOT/Forest" "$SCENE_PIN" "$ROOT/Launch" flag
```

A pilot is 640 × 360. It cannot be used for final approval. Try another
variant in a fresh directory. Record the full-size TAKE values as PIN and
PROJECT. The following comparison expects the flag variant. Omit the
last argument to continuity.py for the other two interventions.

```sh
for check in ground clearance optics
do
  rain_blender "$L/$check.py" -- "$ROOT/Forest/Scene.blend" "$OWNER_PIN" "$ROOT/base-$check.json"
  rain_blender "$L/$check.py" -- "$ROOT/Launch/Scene.blend" "$PROJECT" "$ROOT/new-$check.json"
done
for check in witness droptest
do
  rain_blender "$A/$check.py" -- "$ROOT/Launch/Scene.blend" "$PROJECT" "$ROOT/new-$check.json"
done
rain_blender "$L/continuity.py" -- "$ROOT/Forest/Scene.blend" "$OWNER_PIN" "$ROOT/Launch/Scene.blend" "$PROJECT" "$ROOT/joins.json" --flag
```

Read each result before continuing. Ground looks at 161 instants on four
walking legs including intervals between output frames. Inspect loading,
tip contact patch, reach, velocity, clearance and rise. In early development
a shorter release transition looked acceptable at integer frames and
failed the finer joint-rate check. Clearance samples 209 instants, keeps
a separate near-contact list and distinguishes intentional attachment at
the wing roots. In addition to 178 wing comparisons it checks all 18 leg
parts against eight water objects at each sample. The synthetic wet pad
meets dew only at 182.375 while clearing the leaf by 0.397 mm. Optics
reports viewing-ray hits, missing observations,
frame exits, projected defocus and travel through the shutter. Check the
water release independently. These sampled checks can miss intervening
collisions, displacements from shading and defects in appearance.

Require passing ground, clearance, continuity, camera and water reports
for the replacement. Investigate optical gaps and all close calls. Inspect
the timing of the first wing leaving frame, both joins at shutter edges,
and the energy envelope. There are 37 potentially affected output frames
and 203 outside. The two cameras overlap for five of those 37 frames,
so the source ledger requires 42 replacement pairs and 222 retained pairs
out of 264. Altering a receipt, silently borrowing a pilot, mixing devices
repeating a retained picture in the replacement or dropping an unused handle
must fail. Replacing an exposure with the same bytes at its own coordinate
is permitted.

```sh
rain_blender "$A/shoot.py" -- render "$ROOT/Launch" "$PIN" --frames $(seq 168 204)
# Preserve the receipts digest from the FILM record as RECEIPTS.
python -m "$FILM" finish "$ROOT/Revision" "$REVISED" "$ROOT/Launch" "$PIN" "$RECEIPTS" "$ROOT/Departure" --blender "$BLENDER"
# Preserve the returned motion digest as MOTION.
python -m "$FILM" replay "$ROOT/Revision" "$REVISED" "$ROOT/Departure" "$MOTION" --blender "$BLENDER"
python -m "$M" copy "$ROOT/Revision" "$REVISED" "$ROOT/UndoLaunch"
python -m "$FILM" inspect "$ROOT/Revision" "$REVISED" "$ROOT/Departure" "$MOTION" "$ROOT/new-droptest.json" --undo "$ROOT/UndoLaunch" > "$ROOT/delta.json"
```

Keep the two scene owners, mixed plate ledger and both editorial releases.
A fresh render can vary in the low bits. Undo is the intact previous
package in another directory. Compare samples and decoded ProRes with the
approved revision. Report the inter-frame codec separately. A changed
reference picture can affect other decoded frames in a group of pictures.

## Decision

Screen whole cuts in both orders with anonymous names, first at normal
speed and then around the push, joined exposures, brightest reflection and
exit. Record the least convincing frame, the competing explanations, whether
sound and motion were assessed together and who actually watched. Preserve
rejected variants. No technical score grants a creative or human release.

Log rejected previews, analysis, render, finishing, verification, peak
memory and operator time separately. The count of plates reused measures
scope. A speed claim would require a matched fresh render of the same
accepted variation and the fastest successful conventional revision.
Production files, scene fingerprints and reviewer decisions remain local.
