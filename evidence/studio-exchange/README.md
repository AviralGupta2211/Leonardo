# A shot can survive the handoff and still lose its edges

[Task #243](https://github.com/AviralGupta2211/Leonardo/issues/243) · [Trust boundary](../production-intake/README.md) · [Production plan](../../docs/PRODUCTION_READINESS.md) · [Implementation](../../experiments/studio_exchange)

**Keep the native Blender project.** These controls can transfer rigid geometry, camera
decisions, plates, handles, original sound layers and an editable cut. The printed measurements
are for Blender and local code. **Unreal Engine and After Effects have not run this test.**
A native trial still needs to check framing, motion, sound and revision.

## Two local transfers

| Retained local record | [Forge](Forge.json) | [IRIS](Iris.json) |
| --- | ---: | ---: |
| Frames × edits | 96 × 2 | 360 × 2 |
| Rigid parts | 24 | 174 |
| Evaluated vertices per pose | 120,988 | 462,191 |
| Part poses over time | 2,304 | 62,640 |
| Landmark observations | 1,536 | 5,760 |
| Peak after Blender reopen, px | 0.00076 | 0.00190 |
| Peak if camera shift is lost, px | 145.43 | 366.72 |
| Peak with fractional crop, px | 0.00076 | 0.00231 |
| Extra raster for that crop | 18.4% | 9.0% |
| Max returned RGB8 error | 0 | 1 |
| Max returned PCM error | 0 | 0 |
| Timed replay stages, s | 100.492 | 711.609 |

The projection rows cover both edits. A pose counts once per part and scene frame.
The larger raster is a pixel count estimate. It excludes the cost of shading,
interpolation and storage. The returned PNGs and PCM came through an offline
rehearsal of the layer decisions. The checks passed again with the handoff at a
different location.

### Edges in the shifted-camera targets

| Film | Lens | Frame | Shift, px | Fractional, px | Rounded, px | Peak alpha gap |
|---|---|---:|---:|---:|---:|---:|
| Forge | Lens01 | 35 | 0.0171 | 0.0189 | 0.3894 | 0.2945 |
| Forge | Lens03 | 73 | 0.0148 | 0.0090 | 0.4161 | 0.2882 |
| IRIS | Lens05 | 285 | 0.0193 | 0.0149 | 0.2942 | 0.2800 |

The pixel columns give worst centroid error over eight markers. The last column
compares shifted and fractionally cropped alpha on a 0–1 scale, pixel for pixel.
Use the crop for placement tests. Check edge coverage separately before compositing.
The reference, controls and replay costs are in each linked record.

## Rebuild the controls

Use an isolated work area, a known Blender 4.5.18 LTS binary, Python 3.11 with the film
dependencies, FFmpeg and Node. We used the installed Blender USD 0.25.2, NumPy 2.2.6,
Pillow 11.3, OpenCV 4.11, FFmpeg 9.1 and Node 18.17.1 on an M3 Pro. No server, plug-in,
downloaded script, foreign stage or custom search path is needed. Keep all media local.

1. Rebuild [Forge](../forge-control/README.md) or [IRIS](https://github.com/AviralGupta2211/Leonardo/issues/241).
   Use an owned, finished build. Set `ROOT` to its physical directory containing
   `Studio/Forge-Studio.blend` for Forge or `Scene.blend` for IRIS. Set `IDENTITY` to that
   file's SHA-256 from the trusted build. Never bless an outside file by hashing it.
2. Set `BLENDER` to the absolute path to the executable and `J` to an unused output path
   outside the production. Work from the repository root. Use `F=Iris` for the second film.
3. Capture the sound and title digest at authoring approval. Keep it separate from the
   transfer. Reuse that approved value on later runs. Generating the digest from a
   returned folder would let incorrect layers set their own reference.

```sh
F=Forge
S=experiments.studio_exchange
LAYERS=$(python -m "$S.layers" "$F" "$ROOT")
python -m "$S.replay" "$F" "$ROOT" "$IDENTITY" "$J" --layers "$LAYERS" --blender "$BLENDER"
shasum -a 256 "$J/Result.json" "$J/Chart/Card.exr"
python -m pytest -q tests/test_studio_exchange*.py
node experiments/studio_exchange/test_editor.cjs
```

Keep the new `Result.json` and its hash separately. Compare measurements against the limits.
A fresh render can have different digests. Treat a missing result, a
failure, or a changed input as an incomplete take. Work in a new folder on retry.
The replay includes a one-sample audio delay and a substitution of the wrong edit.
Both have to fail on the right channel. Never import a stage or run a script from
an unknown origin. The USDA checks apply only to the file generated inside this job.

Keep `RESULT_SHA` and `CARD_SHA` from the previous two hashes. Exercise misleading
returns on temporary copies. A doubled lens with a doubled gate must fail even
though it frames the same picture. Displace an untracked part by one millimetre at
the end of the shot. Swap two sound identities, substitute a held title sequence
on IRIS and try returning half-float renders to the full-float test. These are
local failure controls. They never change a production.

```sh
python -m "$S.trials" "$J" "$RESULT_SHA" "$CARD_SHA"
python -I evidence/studio-exchange/check.py "$F"
```

The second command checks consistency of the published numbers using only the
standard library. It cannot establish that the software was run. Add `--job "$J"`
only for the retained job that produced this exact record. Replay seconds include
the local Blender interchange, the offline editorial comparison and verification.
The original shoot, separate relocation, trials and target renders are outside
that interval. Concurrent tasks make this a cost record for this run.

To check a moved copy, use the original result's `bundle.manifest_sha256` as
`BUNDLE` and `stage_receipt` as `STAGE`. Set `D` to the copy of `Handoff`.
The bundle includes `Manifest.json`, its listed files and no footage from elsewhere.
The camera keys live alongside the stage folder in the job. They can be regenerated.

```sh
python -m "$S.bundle" verify "$F" "$D" "$BUNDLE"
python -m "$S.cameras" check "$F" "$D/Stage" "$STAGE" "$J/Cameras.csv"
python -m "$S.landmarks" "$F" "$D/Stage/OriginalScene.csv" "$D/Stage/ReopenedScene.csv"
python -m "$S.poses" "$F" "$D/Stage/OriginalPoses.csv" "$D/Stage/ReopenedPoses.csv"
python -m "$S.conform" "$F" Original "$D" "$J/Returns/Original"
python -m "$S.conform" "$F" Revision "$D" "$J/Returns/Revision"
python -m "$S.chart" check "$J/Chart"
```

This Mac also loaded the generated file with `/usr/bin/usdcat --loadOnly` and
`/usr/bin/usdchecker --strict` from Apple USD Tools 0.25.11. Verify the local
stage digest against `scene.usd_sha256` first. These checks establish basic stage
validity. Only a native round trip can establish application fidelity.

## Measure the camera twice

`Stage/Stage.usda` uses metres and Z up. It contains baked rigid parts and perspective
cameras on integer poses. Use the edit and camera mappings separately. Eight separated
vertices per picture in the two CSVs are measurement points. Some can be occluded.
The geometry check also compares part topology, local geometry, transforms and a larger
sample of projected positions. It makes no promise about skinning, materials, textures,
lights, depth of field, subframes, motion blur, live text or constraints. IRIS bakes
its lettering and curve to meshes. The editable source keeps those controls.
An early Forge replay failed because the unused Track camera was included. Now the
transfer explicitly selects the three cameras in the cut.

`OriginalPoses.csv` records **every** rigid part on **every** frame, including parts with
no selected landmarks. The twelve row-major coefficients represent the first three
rows of the world-from-local matrix in Blender axes with translations in metres.
The last row is always 0, 0, 0, 1. One part can drift while all eight landmarks still match.

`Cameras.csv` gives the pose of the active camera in each edit. Use centimetres, reflect
world Y, and read the forward, right and up vectors. Filmback and focal length are in
millimetres. `cx_px` and `cy_px` locate the principal point from the top left of a
1920 × 1080 gate. A pixel's center is at half-integer coordinates. A frame starts at
`tick24 = frame - 1`. Evaluate poses at the indicated frames without an extra tick.
Check focal length and both filmback dimensions independently against the approved
reference. Scaling all three together leaves framing unchanged but changes the optics.

If a host loses principal point offset, preserve focal length, orientation, pose and
pixel density. Enlarge the physical gate and resolution together. For each axis, add
the ceiling of the absolute offset plus three guard pixels to both sides when shifted.
Subtract the original principal point from the new center to get the exact crop
origin. Zero shift costs nothing. `fallback.OriginalScene.apertures` gives these settings.
[Reframe](../../experiments/studio_exchange/reframe.py) rebuilds actual centered cameras
and measures all CSV rows, including the fractional crop. Test the raster separately.

```sh
# KEYS = cameras.sha256 and POINTS = scene.OriginalScene_sha256 from the retained result
"$BLENDER" --background --factory-startup --disable-autoexec --python-exit-code 1 \
  --python experiments/studio_exchange/fiducials.py -- \
  "$J/Cameras.csv" "$KEYS" "$J/Stage/OriginalScene.csv" "$POINTS" "$J/Markers"
```

This renders eight 24-pixel-radius opaque targets on transparent film at the actual
world positions in one separated pose per shifted camera. Read PNG alpha from disk,
compare the shifted render, the bilinear fractional crop and an integer crop. Require
the first two centroid errors ≤0.1 pixel and a failure after rounding. Independent
sampling and interpolation both affect the edges. An accurate centroid does not
guarantee coverage or material parity. Use native shift whenever it survives.

## Run the native tests when available

**Unreal.** Confirm the [platform requirements](https://dev.epicgames.com/documentation/en-us/unreal-engine/macos-development-requirements-for-unreal-engine)
and project rights first. In a clean project with no third-party plug-ins, test the
owned stage using Epic's [USD workflow](https://dev.epicgames.com/documentation/en-us/unreal-engine/universal-scene-description-in-unreal-engine).
Start with a low-resolution memory test on the 18 GB Mac. Measure acceptance at full resolution.

1. Check a measured length, handedness and key counts against the stage.
   Use Epic's [axis convention](https://dev.epicgames.com/documentation/en-us/unreal-engine/coordinate-system-and-spaces-in-unreal-engine)
   and [Cine Camera](https://dev.epicgames.com/documentation/en-us/unreal-engine/cinematic-cameras-in-unreal-engine).
   Set square pixels, lock exposure, apply explicit filmback and put both edits in
   [Sequencer](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-scripting-in-sequencer-in-unreal-engine)
   at 24 fps. Keep the reference files immutable.
2. Export **observed** poses and measurements back into the same CSV schemas, undoing the
   unit and axis change for world vertices and both spaces of each part transform.
   Substitute those files for the last arguments of `cameras check`, `poses` and
   `landmarks`. Require all rows, ≤0.001 mm error per optic, ≤0.1 px principal-point
   and projection errors, ≤0.00002 m translation and world error, and ≤0.00002
   coefficient error. A host may reorder vertices. Track the identity or fail this test.
3. Render the shifted marker control and one lit sequence through
   [Movie Render Queue](https://dev.epicgames.com/documentation/en-us/unreal-engine/cinematic-rendering-export-formats-in-unreal-engine).
   Use EXR, disable the tone curve for the linear control, measure centroids and inspect
   silhouettes, highlights and timing. Reopen, revise a light and camera, revert, then
   test recovery without the host. Count setup, correction, render, memory and total time.

**After Effects.** In a licensed compatible installation, verify the moved bundle and
inspect the generated `Edit.jsx` before use. It embeds only a fixed local plan.
Start with an empty, new, unsaved project. Use Adobe's [Run Script File](https://helpx.adobe.com/after-effects/desktop/automate-in-after-effects/automate-animation/scripts.html)
to execute **the copy inside the verified bundle**. If import fails, close the unsaved
project. Preserve the approved edit. The Node double exercises the script's layer
decisions and failures without running After Effects.

- In `Original` and `Revision`, verify the 24 fps square-pixel
  [footage interpretation](https://helpx.adobe.com/after-effects/desktop/work-with-footage-items/import-and-interpret-footage-items/importing-interpreting-footage-items.html),
  straight title alpha and source frame boundaries against `ShotMap.csv`. The out point
  is exclusive. Only the stereo mix starts enabled. Keep individual stems and the native
  draft text layer disabled for the reference return. Raster titles remain separate.
- Preserve the display-referred RGB code values. Avoid an extra view transform. For this
  comparison blend the title in display space and maintain precision until the final 8-bit
  output. For a scene-linear workflow use the **separate** premultiplied `Chart/Card.exr`.
  Composite it over black and white and retain HDR values through 4.0. Return only
  `Black.exr` and `White.exr` as full-float RGB or RGBA in a new directory outside
  the chart. Use the approved digest of the original card. Run
  `python -m "$S.chart" native "$J/Chart" "$CARD_SHA" "$RETURN"`. Inspect edges
  and require a maximum absolute channel error ≤0.0025. The local half-float
  control cannot satisfy this precision requirement. Verify the actual host separately.
- Return only `0001.png` onward as RGB8 and a plain stereo PCM `Mix.wav` in each new
  folder, 48 kHz, 24-bit for Forge or 16-bit for IRIS. Run `conform` with the returned
  folder as its last argument. Limits are one RGB code and one PCM count on every channel.
  Check sync by listening. Save and reopen the project, make a separate native title
  change and roll a cut within handles. Undo both and repeat the reference check.
  Measure round-trip time before recommending the extra tool.

For an ordinary local trim the [recut command](../../docs/RECUT.md) takes the same
`Handoff` and manifest digest. Roll back a failed handoff by discarding the new job
and reopening the untouched owner. Keep the receipts and failed measurements private
until they have been stripped of media and identifying information.
