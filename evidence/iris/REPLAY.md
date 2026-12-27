# Reproduce the IRIS shoot and its late edit

[Brief and findings](README.md) · [Production code](../../experiments/iris) · [Operator data review](../production-intake/README.md) · [Shot exchange](../studio-exchange/README.md)

Use only your own new builds in a private directory. Keep the receipt digests in
a separate trusted record. Hashes identify files. They do not make supplied projects safe.
These commands use a POSIX shell from the checkout root. The example assumes the existing
Python 3.11 film environment, FFmpeg with ffprobe, libx264, prores_ks, aac and the image
filters used here, and Blender 4.5.18 LTS. The exchange rehearsal also uses Node.
See the measured environment in the [exchange guide](../studio-exchange/README.md).

## Start with the first cut

From the repository root, select an absolute `BLENDER` path and an unused,
private physical directory, either a child of `output/` or outside the checkout.
The first command builds the scene, renders on Metal and finishes the initial
edits. This full-resolution job can take hours. Keep the two printed identities
separate from the job. `verify` reopens the saved edits and measures both exports.

```sh
python -m experiments.iris build output/Iris --blender "$BLENDER"
# RELEASE_SHA is the printed Screen/production.json SHA-256.
python -m experiments.iris verify output/Iris "$RELEASE_SHA" --blender "$BLENDER"
```

If rendering stopped before any cut was saved, recover complete plate and receipt
pairs from your own build. Keep the previous copy intact. Use the original device
and the trusted scene digest printed after authoring. Resume runs the same finish
as build, so a clean job does not need this step.

```sh
python -m experiments.iris resume output/Iris "$SCENE_SHA" --blender "$BLENDER"
```

An incomplete pair or an unverified timeline requires a fresh directory or an
earlier complete checkpoint. Hardware comparison uses Blender's device label.
Keep the same physical machine and software. Never regenerate a missing pin by
trusting the folder that needs verification.

## Build the editable master in stages instead

Set `BLENDER` to the full path of the tested executable. Use a clean physical parent
directory with plenty of disk space. Use the same variables for later steps
if the first cut is already finished and skip the four build commands. For a
fresh shoot keep `R` and the job names below unused. Avoid
percent characters in output paths because FFmpeg interprets image filename patterns.
The default device is Metal. To exercise CPU, add `--device cpu` to each render command
on a **separate** build. Record the device. Do not combine devices in one timed take.

```sh
mkdir -p output
R="$PWD/output/Iris"
P=experiments.iris
iris_blender() {
  iris_program="$1"
  shift
  "$BLENDER" --background --factory-startup --disable-autoexec --python-exit-code 1 \
    --python "experiments/iris/$iris_program.py" -- "$@"
}

iris_blender scene make "$R"
iris_blender scene render "$R" --frames 1 2 62 108 168 249 335
iris_blender scene render "$R"
python -m "$P.finish" "$R" --blender "$BLENDER"
python -m "$P.finish" "$R" --verify --blender "$BLENDER"
```

`Scene.blend` is the editable owner. `scene.json` binds its checksum, sources and settings.
The second render command includes both sides of each interior cut. It reuses an
exposure only after checking its receipt. Incomplete pairs stop the job. First save
any failed run for inspection. If the scene changes, start a new directory. During
replay, changes to the image generator, Blender build or encoder can change bytes.

`finish` creates and checks the titles, mix and original stereo stems. It builds three
separate Blender Video Sequence Editor projects. The master mix is enabled and the
stems are individually available on muted tracks. Unlock the relevant strip before
making a manual change. Keep the mix muted when auditioning the combined stems.

| Project in R | First pictures of the five shots | Purpose |
|---|---|---|
| `Cut.blend` | 1, 61, 133, 205, 277 | Original edit |
| `Revision.blend` | 1, 65, 133, 205, 277 | Four-frame extension of the opening |
| `Undo.blend` | 1, 61, 133, 205, 277 | Restore by rolling the saved revision back |

Each reopen decodes all 360 pictures through Blender and mixes audio. The display
check allows one 8-bit code of rounding. The disk conform preserves 16-bit display
RGB including the independent straight-alpha wordmark. The title is already graded
for this display space. Reapplying AgX would grade it twice. Blender can add a short
silent block. Check the tail and retain the 720,000-sample source for each channel.

Both `Screen/Cut` and `Screen/Revision` contain `Pictures/` and `Delivery/`. The latter
contains `Iris.mp4` for viewing, `Master.mov` for finishing and `delivery.json`.
Require `Screen/production.json` and a successful verify before relying on this take.
The MOV is ProRes 4444 from 10-bit 4:4:4 input with PCM16, with no alpha. The MP4 is
H.264 4:2:0 with AAC. Both use a 48,000-tick movie clock. Keep the RGB sources for
future work. Neither video is a scene-linear or HDR master.

## Inspect one release with a single command

Use a trusted record after the Blender verify step. For the original two edits,
use the same `Screen/production.json` digest. For later edits, keep the SHA-256
of the matching `report.json` when accepting that edit for inspection. This
step reads existing files. It does not render, replace a cut or approve art.

```sh
python -m experiments.iris.inspection output/Iris Cut "$RELEASE_SHA" output/inspect-opening
python -m experiments.iris.inspection output/Iris Revision "$RELEASE_SHA" output/inspect-revision
```

| Selection | First argument | Record inside that directory |
|---|---|---|
| Cut, Revision | Original studio | `Screen/production.json` |
| Directed | Original studio | `Direction/report.json` |
| Candidate | Retimed edit | `report.json` |
| Follow | Retimed edit with the alternate sound | `report.json` |
| Polish | Final light and sound trial | `report.json` |

Work in a stationary, private folder. Use a fresh destination outside the
film. The program checks the selected record, lossless sequence, mix, filenames
and actual movie hashes. It runs six measurements and writes a local
`review.json` with the most useful frames to inspect in each shot. A false
`action_and_sound` gives a failing exit code and preserves the measurements.
A wrong release or incomplete timeline stops publication. Inspect the listed
intervals, then view the full edit in context. A large highlight change can
be intentional, and repeated detail may defeat the tracker.

## Make the independent picture checks

```sh
python -m "$P.pupil" "$R/Screen/Cut/Pictures" output/iris-pupil.json
python -m "$P.temporal" "$R/Screen/Cut/Pictures" output/iris-first.json
python -m "$P.temporal" "$R/Screen/Revision/Pictures" output/iris-roll.json --cut 65
iris_blender exchange output/iris-gauge
```

The pupil test looks only at frames 139–195. It estimates the boundary from pixels
before comparing against timing and nominal projection. The [locked rule](aperture-check-v1.json)
predates the reopening. The temporal scan ranks all frames inside the shot boundaries
by repeated pixels, exposure changes and motion-compensated residuals. Review the
worst patches and uncertain tracks in the full film. A moving reflection can mimic a defect.
The separate 24-frame gauge is a self-generated Blender USDA control. Never supply
a downloaded USD file. Use the [full handoff](../studio-exchange/README.md) for the actual shoot.

On macOS, make a second decode with the installed Apple tools. Keep the width argument
at 1920 for all production cuts.

```sh
xcrun swiftc -O -warnings-as-errors experiments/iris/native.swift -o output/iris_native
output/iris_native "$R/Screen/Cut/Delivery" 1920
output/iris_native "$R/Screen/Revision/Delivery" 1920
ffmpeg -nostdin -hide_banner -i "$R/Audio/Mix.wav" -af ebur128=peak=true -f null -
```

## Request two changes after the take is locked

The independent note asks to make the iris action the payoff, retain the opening
and end card, and give the collar time to lock. It prefers an iris entrance at
sample 258,600 on a zero-based clock. The iris must still be visible through 207
and the collar by 209. [The direction file](note.json) contains constraints.
The solver chooses starts from the available handles. Use `PYTHONPATH=src` for a
source checkout. The receipt of the new decision is distinct from the source digest.

```sh
F=Iris
J="$PWD/output/iris-exchange"
S=experiments.studio_exchange
# IDENTITY is the trusted Scene.blend digest from the original scene.json.
# Capture this at authoring approval. Keep the value outside the media tree.
LAYERS=$(python -m "$S.layers" "$F" "$R")
python -m "$S.replay" "$F" "$R" "$IDENTITY" "$J" --layers "$LAYERS" --blender "$BLENDER"
# BUNDLE is bundle.manifest_sha256 from this run's Result.json.
D="$J/Handoff"
PYTHONPATH=src python -m leonardo.cli recut "$D" --sha256 "$BUNDLE" --repair \
  --direction evidence/iris/note.json --out "$R/Note"
# DECISION is the printed receipt digest.
PYTHONPATH=src python -m leonardo.cli recut "$D" --sha256 "$BUNDLE" \
  --verify "$R/Note" "$DECISION"
python -m "$P.direct" "$R" "$DECISION" --blender "$BLENDER"
python -m "$P.direct" "$R" "$DECISION" --blender "$BLENDER" --verify
python -m "$P.temporal" "$R/Note/Pictures" output/iris-direction.json --cut 61,130,208,277
python -m "$P.pupil" "$R/Note/Pictures" output/iris-pupil-directed.json
PYTHONPATH=src python -m leonardo.cli recut "$D" --sha256 "$BUNDLE" \
  --undo "$R/Note/Recut.json" "$DECISION" --out output/iris-restored
```

For this note the expected change spans are 130–132 and 205–207. The nearest legal
boundary is 600 samples early (12.5 ms). `Directed.blend` is a copy rolled from
`Cut.blend`. `Restored.blend` rolls the saved directed angles back. Both reopen,
decode and mix again. The code compares every source and composited title pixel
in the recut and tests undo against the original production hashes. Look for
`Direction/report.json` and `Direction/Delivery/`. Use the Apple check on this
delivery too. Keep the directed cut as an editorial candidate until reviewed.

The automated note starts from the approved cut. For a follow-up that keeps the
opening extension, roll the revised project explicitly. Each roll stores the
previous basename, exact project digest and shot starts. Include the parent
arguments at verification so a stale restoration from another take is rejected.

```sh
iris_blender edit roll "$R" --from-name Revision --from-cut 65 --name Follow --cut 65,130,208,277
iris_blender edit verify "$R" --from-name Revision --from-cut 65 --name Follow --cut 65,130,208,277
```

The two finishing commands also check predecessor identities when resuming.
Direction verification checks the saved scene and manifest, every earlier
project, picture file and original delivery against the local production record.
Keep that record under independent custody. To decode the originals again, use
`finish --verify`.

Copy the entire R directory to a fresh physical path, retain the original, and
repeat both `finish --verify` and `direct --verify` against the copy. They exercise
the relative links in the work files. Some stages leave diagnostic files after an
interruption. Keep old deliverables and require a complete verification before
promoting anything. The [edit command](../../docs/RECUT.md) has its own rollback.

## Decide whether to keep the operator layer

The camera experiment uses one 80-row [numeric extract](../../experiments/iris/closeup.csv)
from Camera Shakify's [The Closeup](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/shake_data.py#L11-L18),
covered by the separate [CC0 data dedication](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/LICENSE_DATA.md#L1-L5).
No upstream Python is imported. The optional `python -I evidence/iris/motion_origin.py FILE`
reads an already vetted local copy as inert text. The six channels have consecutive
samples −1…437 at 24 fps. Only indices 0…79 are stored as integers in millionths of
the source units. Subtract the first pose and scale the translation and Euler
channels by 0.012. Shot 2 spans source frames 57…136 including handles. A separately
keyed parent retains the designed dolly when the extra layer is removed.

```sh
Q="$PWD/output/Iris-Rail"
iris_blender scene make "$Q" --gain 0
iris_blender scene render "$Q" --frames $(seq 61 132)
iris_blender inspect_rig "$R" output/iris-track.json
iris_blender inspect_rig "$Q" output/iris-rail.json
O="$PWD/output/Iris-Operator"
python -m "$P.operator_check" "$R" "$Q" output/iris-track.json output/iris-rail.json "$O"
```

The comparison uses 72 full-size picture pairs, the same three seconds of sound
and the same encoder. It tests whether the effect survives. The choice is artistic.
For [private screening](../screening/README.md), use new independent assignments
and keep the receipts and order keys outside each viewer's folder.

```sh
V=experiments.screening.room
python -m "$V" prepare "$R/Screen/Cut/Delivery/Iris.mp4" "$R/Direction/Delivery/Iris.mp4" \
  output/iris-cuts --focus 129 130 131 132 133 204 205 206 207 208
python -m "$V" prepare "$O/TrackView/Iris.mp4" "$O/RailView/Iris.mp4" \
  output/iris-operator-pair --focus 24 25 26 48
```

Only share a copy of the relevant `Watch` folder with a cleared reviewer. Keep
the film, votes, account details and private working files off GitHub.

## Follow the optics and the clicks through compression

Use the authenticated release hash from the original delivery, kept outside the
work area. The focus check estimates the 1.5 engraving's offset in the moving
pointer's frame. It looks for approach, seating and a stable hold. The visible
check repeats focus and pupil measurements on both decoded movies. Decode starts
at the first frame, which avoids inaccurate keyframe seeks. Each measured frame
has an independently checked presentation timestamp.

```sh
D="$R/Screen/Cut/Delivery"
python -m "$P.focus_check" "$R/Screen/Cut/Pictures" output/iris-focus.json
python -m "$P.visible" "$D" "$DELIVERY_SHA" output/iris-visible.json
python -m "$P.cue_check" "$R/Audio" "$D" output/iris-cues.json
python -m "$P.stability" "$D/Iris.mp4" output/iris-stability.json --starts 1 61 133 205 277
python -m "$P.stability_control"
```

Repeat against Revision and Direction with fresh output names. Set starts to
`1 65 133 205 277` and `1 61 130 208 277` respectively. Use each delivery's own
`delivery.json` hash. The cue detector tests the rotor, latch, closure, opening and
lock using the expected attacks on each stereo channel. Keep the audio stems
separate. The Apple decoder defaults to 360 frames. For the shorter checks only,
pass the known length (72, 132 or 216) as a third argument after the width.
A nine-second preview must fail the normal fifteen-second test.

The native-size stability check divides a picture into patches. It estimates
translation from the two adjacent images and reserves the middle image for
measurement. When the translation test is inconclusive, estimate dense motion
in both directions and map each field halfway. Accept only mutually consistent
samples with similar endpoint brightness. Measurements retain the unaligned
response, peak frame numbers and the amount of coverage. A patch needs a quarter
of the shot's interior frames to contribute to the sustained estimate. A clean
number in a region with no tracks is meaningless. Repeating geometry can still
alias to a different physical feature. The next check addresses that case.

## Retiming a physical part while holding the action and edit fixed

Keep both camera motion and audio fixed. Independently sample each of the focus
sleeve's 156 ridges at eight facet centers and twelve heights in the saved scene.
Use the projection of the same point one frame earlier, along the axis normal to
the ridge. Divide that distance by one local projected ridge spacing. Count only
in-frame, front-facing, self-visible points shared between all three frames.
This test models the sleeve at shutter centers. It omits other occluders, blur
and optical transfer. A value above half a spacing is a sampling risk. The
experiment cannot certify what a viewer perceives.

```sh
M="$PWD/output/iris-map.npy"
N="$PWD/output/iris-new-map.npy"
T="$PWD/output/Iris-Speed"
PAIR="$PWD/output/Iris-Pair"
iris_blender rail_map "$R" "$M"
shasum -a 256 "$M"
python -m "$P.rail_check" "$R/Plates/02" "$M" output/iris-ribs.json
# MAP_SHA is the preceding digest.
iris_blender ramp "$R" "$M" "$MAP_SHA" "$T"
iris_blender inspect_rig "$T" output/iris-new-rig.json
iris_blender rail_map "$T" "$N"
shasum -a 256 "$N"
iris_blender scene render "$T" --frames $(seq 71 108)
python -m "$P.ramp_take" "$R" "$T" "$PAIR"
shasum -a 256 "$PAIR/proof.json"
# PAIR_SHA is the digest of proof.json. Retain each map's identity with its scene.
python -m "$P.ramp_check" "$PAIR" "$PAIR_SHA" "$M" "$N" output/iris-pair-check.json
output/iris_native "$PAIR/Original/Delivery" 1920 72
output/iris_native "$PAIR/Retimed/Delivery" 1920 72
python -m "$V" prepare "$PAIR/Original/Delivery/Iris.mp4" "$PAIR/Retimed/Delivery/Iris.mp4" \
  output/iris-ramp-review --focus 11 22 29 37 48
```

The [test criteria](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131145473)
were recorded before the new curve was evaluated. The heuristic first estimates
a feasible interval of angular speeds at each step using the previous view and
a 0.47 period limit. Fit the 37 speeds under those bounds with their original
sum. Minimize squared departure from the initial speeds plus nine times the
sum of squared first differences, with zero speed outside the pull. Each update
projects back to the box and the sum by clipping a common offset. The bounds
are approximate. **Always reopen and measure the new geometry.** Stop on
infeasibility. Never speed up the recording or drop a frame to make a pass.

The planned change affects only the rotation curve in a separate owner file.
The new take uses true Blender exposures, including the two shutter-boundary
frames. Other shot pixels come from the source. Both three-second movies carry
the original 144,000 stereo sample frames beginning at sample 120,000.

## Review a complete second candidate

Combine the retimed scene with the six-frame directive above. The variable
`DECISION` still points to the approved new note digest. This is a separate
editorial assembly. Preserve the original and alternate scene files as the
respective owners of their exposures.

```sh
C="$PWD/output/IRIS-Candidate"
python -m "$P.candidate" "$R" "$T" "$DECISION" "$C" --blender "$BLENDER"
python -m "$P.candidate" "$R" "$T" "$DECISION" "$C" --blender "$BLENDER" --verify
output/iris_native "$C/Delivery" 1920
python -m "$P.cue_check" "$C/Audio" "$C/Delivery" output/iris-candidate-sound.json
python -m "$P.visible" "$C/Delivery" "$CANDIDATE_DELIVERY_SHA" output/iris-candidate-action.json
python -m "$V" prepare "$R/Direction/Delivery/Iris.mp4" "$C/Delivery/Iris.mp4" \
  output/iris-candidate-review --focus 71 82 89 97 108
```

Use the digest of `$C/Delivery/delivery.json` for `CANDIDATE_DELIVERY_SHA`.
Keep the entire candidate folder together. `Candidate.blend` holds the editable
cut, its source PNGs include handles, and the separate stems remain available.
Reopen the saved directed cut to undo the physical change. Reopen the original
cut to undo both changes. Verify both paths from fresh directories before delivery.
Playback preference, manufacturability and final sound approval require separate review.

## Check the texture separately

[Before the new exposures](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131528667),
a reviewer looked only at original pixels and found a faster stripe than the
modeled spacing. The camera moves too. A strong reflection can cross the frame
three times as often as the same physical detail. Measure the apparent shift in
the upper grip between adjacent frames, without using the rig. A reported
half-period ambiguity is an unknown. Count jumps over half a period only between
two consecutive confident measurements. A jump describes a phase wrap. It need
not be a perceived change of direction.

```sh
python -m "$P.phase" "$R/Screen/Cut/Pictures" output/iris-phase-first.json
python -m "$P.phase" "$C/Pictures" output/iris-phase-new.json
```

For an independent movie check, use two new directories and verify the identity
of each release before extraction.

```sh
extract_iris_grip() {
  python -c 'from pathlib import Path
import sys
from experiments.iris.visible import extract
extract(Path(sys.argv[1]), Path(sys.argv[2]), 65, 129)' "$1" "$2"
}
extract_iris_grip "$R/Screen/Cut/Delivery/Iris.mp4" output/first-grip
extract_iris_grip "$C/Delivery/Iris.mp4" output/second-grip
python -m "$P.phase" output/first-grip output/first-encoded.json
python -m "$P.phase" output/second-grip output/second-encoded.json
```

Can a longer real exposure help? Use a separate copy of the retimed project.
The shutter rises from 0.42 to 0.88 frames. Test six pictures at the longer
setting, with normal travel and camera motion. `RAMP_ID` is the trusted SHA-256 of
the retimed Scene.blend. Measure the two spatial bands and run the unchanged
engraving test. The shorter exposure remains available even on a pass.

```sh
LONG="$PWD/output/Iris-Long"
iris_blender shutter "$T" "$RAMP_ID" "$LONG"
iris_blender scene render "$LONG" --frames 76 83 89 96 100 105
python -m "$P.shutter_check" "$T" "$LONG" output/iris-long.json
```

## Audition motion-dependent friction

[The optional sound experiment](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131429839)
keeps the picture identical to the second candidate. It reopens the alternate
scene, samples the saved grip rotation at all 74,001 positions from release to
seat, and drives contact position, friction and pan from that curve. A centered
10 ms estimate smooths the pressure response. A crossfade retains the onset
and returns to the original before seating. Verify the unchanged stems and
sample sums, then compare the two complete cuts. Keep the default mix available.

```sh
H="$PWD/output/Iris-Follow"
python -m "$P.candidate" "$R" "$T" "$DECISION" "$H" --follow --blender "$BLENDER"
python -m "$P.candidate" "$R" "$T" "$DECISION" "$H" --follow --blender "$BLENDER" --verify
output/iris_native "$H/Delivery" 1920
python -m "$P.cue_check" "$H/Audio" "$H/Delivery" output/iris-follow-sound.json
python -m "$P.visible" "$H/Delivery" "$FOLLOW_DELIVERY_SHA" output/iris-follow-action.json
python -m "$V" prepare "$C/Delivery/Iris.mp4" "$H/Delivery/Iris.mp4" \
  output/iris-sound-review --focus 71 78 89 102 108
```

Use the SHA-256 of the new delivery.json for `FOLLOW_DELIVERY_SHA`. Keep the
two candidate folders separate. They have the same file names and distinct
project and sound identities. Only the second uses `--follow`. The crossing
estimates are computed on 1,000 positions from 3.5 to 96.5 percent travel.
They describe the model of contact, not synchronization error measured by a listener.

## Test an exposure that protects the markings

The full-width long exposure above failed a scale check. A second test asks
whether the grip alone can look closer to a wider shutter without touching
the engraved scale. Review the [criteria](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131935345) and
[record of the frozen prediction](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131978698). This is a separate
three-second diagnostic. It is absent from both 15-second candidates.

A uniform exposure of width 0.84 frames averages two adjacent exposures of
width 0.42. With constant translation, their centers are at ±0.21 times the
displacement per frame. Estimate that displacement on the visible grip facets
from three neighboring projections. Fit a quadratic vector field in normalized
screen coordinates. Reject poor support or an RMS residual of 1.5 px or more.
Use bilinear lookup at the two displaced positions. Keep a 32 px transition
inside the supported region and ease in and out in time. Check unchanged pixels
below the first 300 rows and at both endpoint frames.

This is an approximation on graded RGB. It cannot account for hidden surfaces,
moving reflections, a nonlinear display transform, or every depth discontinuity.
The area of interest is the original central 768 × 96 crop at (416, 160).
The frequency bands come from the earlier global test. The offset comparison
uses the original short exposure as the legibility control, even when a new
long exposure fails to resolve a digit.

Keep the SHA-256 of the new track `$N` in `NEW_MAP_SHA` and that of the
retimed owner in `RAMP_ID`. Keep the SHA-256 of each output receipt separately.
Print and retain the prediction digest in `PATCH_SHA` **before** making any new
reference renders. Use sibling directories with physical absolute paths.

```sh
PATCH="$PWD/output/Iris-Exposure"
REF="$PWD/output/Iris-Reference"
TEST="$PWD/output/Iris-Short"
python -m "$P.sleeve" "$T" "$RAMP_ID" "$N" "$NEW_MAP_SHA" "$PATCH"
shasum -a 256 "$PATCH/proof.json" experiments/iris/sleeve.py
iris_blender exposure_probe "$T" "$RAMP_ID" "$REF"
shasum -a 256 "$REF/proof.json" "$REF"/Pictures/*.png
python -m "$P.exposure_check" "$T/Plates/02" "$PATCH/Pictures" \
  "$REF/Pictures" output/iris-exposure-check.json
python -m "$P.sleeve_take" "$PAIR" "$PAIR_SHA" "$PATCH" "$PATCH_SHA" "$TEST"
output/iris_native "$TEST/Delivery" 1920 72
python -m "$V" prepare "$PAIR/Retimed/Delivery/Iris.mp4" "$TEST/Delivery/Iris.mp4" \
  output/iris-exposure-review --focus 11 18 26 33 43 48
```

Check each picture's digest against its own record. Inspect `met_target`, the
four individual absolute errors and the component checks. Then inspect the
independent film test in `$TEST/proof.json`, including unresolved phase pairs.
A four-frame pass cannot establish movement quality. Agreement of a motion
estimator on fewer frames could simply mean that the stripes disappeared.
The timing printed by `sleeve` starts after the scene and map checks. The frame
measurements time the local operation alone. Neither is an end-to-end comparison.

## Move the reflection off the diaphragm

The [light test](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8132164070)
checks a specific objection at full resolution. A bright stripe competes with the
closing blades. Keep the original file and measure frames 160, 168 and 176.
Count the share of pixels with any display channel above 100/255 in the
central 90% of the measured pupil radius. Also measure mean RGB in the annulus
from 1.2 to 1.7 radii. A darker picture alone should fail.

The first test moves a single rectangular emitter 78 mm along world Y. The
displacement eases from frame 149 to 160, holds through 176 and eases back to
187. The original motion path remains in the file. Include both boundary frames
in the new exposures because the shutter extends past the frame center.

```sh
Y="$PWD/output/Iris-Light"
L="$PWD/output/Iris-Linked"
A="$PWD/output/Iris-Reflection"
iris_blender flag "$R" "$IDENTITY" "$Y"
# Store the new Scene.blend digest as LIGHT_ID.
iris_blender scene render "$Y" --frames 160 168 176
python -m "$P.flag_check" "$R" "$IDENTITY" "$Y" "$LIGHT_ID" output/iris-flag.json
```

The first experiment fails the brightness control. Keep that report. In the
[second experiment](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8132386769),
use [Cycles light linking](https://docs.blender.org/manual/en/4.5/render/lights/light_linking.html).
Three coated surfaces see the displaced emitter. The other mesh receivers
see its original path. The two objects share light data and have separate
animation actions. This deliberately breaks physical equivalence for artistic
control. Keep the same three development frames and compare the same criteria.
`flag_check` records a failed target even when the measurement itself succeeds.

```sh
iris_blender linked "$Y" "$LIGHT_ID" "$L"
# Store the new Scene.blend digest as LINK_ID.
iris_blender scene render "$L" --frames 160 168 176
python -m "$P.flag_check" "$R" "$IDENTITY" "$L" "$LINK_ID" output/iris-link.json
```

Continue only after `met_target` is true. Render the rest of the changed
interval. Use global frames 133 through 204 as a three-second A/B pair,
retaining every picture outside the change. The first picture corresponds
to stereo sample frame 264,000 of the original mix.

```sh
iris_blender scene render "$L" --frames $(seq 149 187)
python -m "$P.flag_take" "$R" "$IDENTITY" "$L" "$LINK_ID" "$A"
shasum -a 256 "$A/proof.json"
output/iris_native "$A/Original/Delivery" 1920 72
output/iris_native "$A/Offset/Delivery" 1920 72
python -m "$V" prepare "$A/Original/Delivery/Iris.mp4" "$A/Offset/Delivery/Iris.mp4" \
  output/iris-light-review --focus 15 21 28 36 44 51 58
```

Check `aperture_ok` and inspect the actual movement, especially near the
boundaries. Changes in selected light receivers can also change noise and
indirect illumination. The aperture test measures timing and the visible
edge. It cannot judge the plausibility of a reflection.

## Combine the light and sound notes

Use the candidate with its original mix as control. [The level changes](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8132533382)
reduce the frame-108 seating click by 2 dB, the frame-249 contact by 4 dB and
the separate collar movement by 4 dB. Retain the other three stems. Recompute
the sum after rounding. Check the sample count before listening.

```sh
# Save the trusted Candidate report digest as C_ID.
# MIX_ID is mix.pcm_sha256 from this record, the hash of the WAV file with its header.
# The distinct delivery.pcm_sha256 covers only the interleaved signal.
python -m "$P.balance" "$C/Audio" "$MIX_ID" "$PWD/output/Iris-Mix"
ffmpeg -nostdin -n -i "$C/Delivery/Iris.mp4" -i output/Iris-Mix/Mix.wav \
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 256k -map_metadata -1 \
  -movie_timescale 48000 -video_track_timescale 48000 -movflags +faststart output/level-check.mp4
python -m "$V" prepare "$C/Delivery/Iris.mp4" output/level-check.mp4 \
  output/iris-level-review --focus 71 108 218 234 249 254
```

The intermediate MP4 is for listening only. Compare once at the same volume and
again after compensating for overall loudness. Use `ffmpeg -i MOVIE -map 0:v:0
-c copy -f streamhash -hash sha256 -` on each file to compare the picture streams.

With the lighting comparison complete and checked, set `A_ID` to the retained
SHA-256 of its `proof.json`. The next command uses the same level changes
directly from the unchanged stems. It makes a separate edit with its own copies
of every layer and handle.

```sh
Z="$PWD/output/Iris-Polish"
python -m "$P.polish" "$C" "$C_ID" "$A" "$A_ID" "$Z" --blender "$BLENDER"
# Keep the new report digest as Z_ID. Test a moved copy before delivery.
python -m "$P.polish" "$C" "$C_ID" "$A" "$A_ID" "$Z" --blender "$BLENDER" --verify
output/iris_native "$Z/Delivery" 1920
python -m "$P.inspection" "$Z" Polish "$Z_ID" output/inspect-polish
```

`$Z/Candidate.blend` is the new timeline. Reopen `$C/Candidate.blend` to
remove both changes, or `$R/Cut.blend` to return to the very first version.
Keep every 3D owner, the light comparison, and the trusted records. A standalone
edit can be opened with its own folder. Full verification also needs its inputs.
