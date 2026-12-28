# From shot list to editable Sequencer cameras

[Task #264](https://github.com/AviralGupta2211/Leonardo/issues/264) builds on the
[studio exchange](../studio-exchange). It tests the **offline** handoff. No Unreal
Editor execution, plug-in installation, host render or approval is claimed.
Retain the real stage, pictures, observations, plans, version pins and costs locally.
This directory contains the method and synthetic controls only.

## What the editor receives

Each cut has a possessable Cine Camera, six transform channels, a focal length
track on its child component, a static filmback and one exclusive camera-cut
interval. The source edit can change a cut without deleting unused stage motion.
The exported rows select only the visible samples. To expose more handles,
recompile both edits from the original complete stage. This importer supports
the four predefined demonstration edits only.

The CSV has already reflected world Y and converted metres to centimetres.
Column order is forward, right and up. Pitch is the elevation of forward,
yaw its azimuth, and roll comes from the negative vertical component of right
against the vertical component of up. Unwrap roll and yaw inside each shot.
Reject a singularity, reflection, unsupported gate motion, malformed clock,
missing edit or inconsistent shared source samples. Frame 1 is tick 0.
Rotation channels X, Y and Z mean roll, pitch and yaw in degrees. Preserve FOV
using millimetres and square pixels. The receiving camera uses f/5.6 and
a 0.01 cm near plane for this geometry experiment. The CSV does not describe
the original focus, depth of field, clipping, exposure, color pipeline, shutter
or subframe motion. Linear keys between centres are a reconstruction assumption.

### Shift remains a separate editorial operation

The original centre is `(cx,cy)` with Y increasing down. Multiply both filmback
dimensions by 1.4 at the same focal length and render 2688 × 1512. Translate by
`(cx - 1344, cy - 756)` into a 1920 × 1080 destination. Equivalently, sample
from the exact fractional `crop` origin carried alongside each track. The
sampling density stays constant because raster and filmback have the same scale.
The field of view expands. Never round the crop or deliver the whole padded
frame. The editor script does **not** apply this crop. The operator must keep
the returned plan, including every shot's `crop`, together with the sequence.

This conservative projection costs **1.96× as many raster pixels** before
cropping. It can soften a silhouette and change bokeh, occlusion or culling.
Check the [edge-transfer trial](../edge-transfer) before adopting it. Unreal
5.7 documents horizontal and vertical sensor offsets. A direct implementation
would need measured signs, units, framing, temporal stability and edge returns
on the actual renderer. This rehearsal sets them to zero. Use the native
shifted render for final pictures until the replacement passes those tests.

## Replay without a host

The project Python environment needs Pillow. The optional independent OpenCV
control needs NumPy and OpenCV. The editor-facing modules are standard-library
Python plus the host API on explicit invocation.

```sh
python -B -m pytest -p no:cacheprovider -q -rs tests/test_cine_camera*.py
python -B -m experiments.cine_camera.rehearse
python -B -m experiments.cine_camera.rehearse --seed 1796
python -B -m experiments.cine_camera.rehearse --seed 23488
python -B -m experiments.cine_camera.rehearse --seed 72230
```

In each synthetic run, the two edits of each of two fixtures drive the recorder
over 912 frames and 6,384 animated scalar keys. The recorder supplies channels
in reverse order, records writes and returns single-precision filmback settings.
A separate implementation constructs a camera basis, checks centres and steps,
then compares nine landmarks per frame against the original CSV. Maximum
displacement across these four fixture seeds was under 0.00049 px against a
0.02 px limit. These are **mathematical** results. An object with named Python
methods cannot prove that the host calls exist, that interpolation matches
between frames, or that the intended pictures were rendered.

The controls alter cuts, branches, bindings, actor and lens association,
units, unsupported properties, optical settings, orientation, clock, missing
keys, subframes, scales, crop and verification inputs. Failure must be visible
to the operator. A recorder uses no plug-ins, other projects or remote control.

For the private run, first verify the studio exchange independently. Check the
re-export of both edits against the exact approved `Cameras.csv`. Use
its previously retained SHA-256. A new hash of uncertain input provides no
provenance. Supply an absolute regular path without aliases or links.

```sh
python -B -m experiments.cine_camera.rehearse --trusted Forge "$FORGE_CSV" "$FORGE_PIN"
python -B -m experiments.cine_camera.rehearse --trusted Iris "$IRIS_CSV" "$IRIS_PIN"
```

The timer includes local compilation, checks and a simulated return. Keep
startup, actual host import, shader compile, cold and warm renderer, crop,
transfer, edit, operator and review costs separate in production benchmarking.

## Authorized native trial still required

1. Use an isolated, disposable, already authorized UE 5.7 project. Confirm
   Python and Sequencer Scripting availability separately. Use an empty, clean,
   saved map at `/Game/LeonardoCameraLab/Lab.Lab`, with no other camera, game
   session, level editing, source control, autosave target of value or untrusted
   content. Use a fresh copy per edit. Keep a known backup of the entire lab.
2. In a controlled editor Python environment with the reviewed package on
   the normal module path, an operator may call
   `experiments.cine_camera.editor.create(csv_bytes, pin, "Iris", "Original", disposable_lab=True)`.
   The last argument acknowledges creation of new actors and an asset. The
   function never saves. The editor itself may persist packages. Reject any
   unexpected property, channel, return, clamp, missing ID or prompt. A failure
   can leave a partial lab. Discard it in full. Do not retry on top of it.
3. Inspect the returned sequence, camera bindings, decoded records and checker
   summary. Store a separate immutable copy of the plan. Independently observe
   the active camera at every frame, especially both sides of cuts. Measure a
   calibration chart at the exact gate, including the frame edges, in the
   renderer. Use linear ungraded diagnostic frames with motion blur and lens
   effects disabled. Record clipping, wrong actor parenting and display-rate
   conversion. Apply the external crop to each frame and compare landmarks.
4. Save the level and sequence only in the approved scratch copy. Reopen in
   a new editor process. Locate cameras by the recorded binding IDs and
   labels, confirm their parentage, sample the evaluated values again and
   compare with `verify.check` and the rendered chart. Shift a cut using
   the second edit, confirm the requested changed frames and unchanged
   surroundings, restore the first copy and repeat. Include temporal
   sampling and transparency before any artistic or performance claim.
5. Discard the lab for rollback. The source stage and handoff are read-only.
   Revert the integration commit to withdraw the supplied tools.

## API references and remaining assumptions

Epic documents [Sequencer scripting](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-scripting-in-sequencer-in-unreal-engine),
[sequence bindings and cuts](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MovieSceneSequenceExtensions?application_version=5.7),
[section channels](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MovieSceneSectionExtensions?application_version=5.7),
[double-channel keys](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/MovieSceneScriptingDoubleChannel?application_version=5.7),
[filmback offsets](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/CameraFilmbackSettings?application_version=5.7)
and [cine camera properties](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/CineCameraComponent?application_version=5.7).
Exact transform channel labels, component lookup context, property binding path,
enum spellings, default lens ranges, near-plane handling and any tracks created
implicitly are assumptions to test on that build. Treat incompatible behavior as
a failed rehearsal. Keep any returned production evidence private.
