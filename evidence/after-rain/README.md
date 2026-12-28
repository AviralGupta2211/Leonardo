# AFTER RAIN

[Brief #250](https://github.com/AviralGupta2211/Leonardo/issues/250) · [Source](../../experiments/after_rain) · [Production checks](../../docs/PRODUCTION_READINESS.md) · [Takeoff study #258](https://github.com/AviralGupta2211/Leonardo/issues/258)

An apparently brown butterfly unfolds blue wings in a patch of sunlight. A leaf
crosses our view. The butterfly leaves, the perch rebounds and one drop falls.
The goal is a reversible ten-second nature film, a second operator's independent
revision and evidence that a later production can repeat the handoff.

The project is an original interpretation of a blue morpho. See the
[Florida Museum](https://www.floridamuseum.ufl.edu/exhibits/blog/blue-morpho-butterflies-in-exhibit/),
[Rainforest Alliance](https://www.rainforest-alliance.org/species/blue-morpho-butterfly/)
and [NC State's brush-footed family description](https://genent.cals.ncsu.edu/insect-identification/order-lepidoptera/family-nymphalidae/).
The four articulated walking legs, reduced forelegs, scales, wing eyespots, wet
vegetation, water and illumination are constructed locally. All sounds are
original procedural effects. No footage, textures, fonts, recordings, music
or trained models are required. This is art direction using a slow camera
clock. It does not establish natural-history, fluid or aerodynamic accuracy.

## What stays editable

| On-screen frames at 24 fps | Intent | Controls |
| --- | --- | --- |
| 1–48 | Find the eye behind the antennae | Macro lens, moving focus, layered facial geometry |
| 49–104 | Show camouflage and interrupt the silhouette | Moving foreground geometry, brown reverse, perch and moving reflection |
| 105–168 | Open into the light | Four deforming membranes, iridescent material, moving lights and orbit |
| 169–240 | Leave the frame, let the water fall | Articulated departure, flexible perch, water release, drawn type and six effects |

The native scene owns the rig and camera keys. The native video edit owns
relative media paths, cut placement and one stereo mix. The six stems and
cue timings remain editable through the post commands. Four real handles
on either side of each internal cut give 264 camera exposures for 240
delivered pictures. The camera scripts render one camera at a time so that
a timeline marker cannot switch the view inside a handle. Re-render a
changed camera or surface in a new job. The post commands only revise
the edit, title and sound.

## Build a private version

Use the reviewed repository root on a trusted machine. The exercises used
Blender 4.5.18 LTS, Cycles, Python 3.11 with the film dependencies, FFmpeg
and ffprobe. Set BLENDER to the full path of your trusted executable.
Budget for several large versions and additional transient scratch space.
Keep their SHA-256 values separately, outside the work area. A hash from
a stranger does not establish a safe input. Use only stationary directories
and the sources, projects and media Leonardo authored in this run.

```sh
export AFTER_RAIN_BLENDER="$BLENDER"
python -m pytest -q -rs tests/test_after_rain*.py
A=experiments/after_rain
M=experiments.after_rain
ROOT=$(mktemp -d)
ROOT=$(cd "$ROOT" && pwd -P)
rain_blender() {
  "$BLENDER" --background --factory-startup --disable-autoexec --python-exit-code 1 -P "$@"
}
rain_blender "$A/shoot.py" -- build "$ROOT/Forest" --width 1920 --samples 224 --threshold 0.009
```

Record the SCENE value as SCENE_PIN. It pins scene.json, the packed owner
and its authoring sources. Record the separate Scene.blend SHA-256 from
that verified build as OWNER_PIN. Run all three geometric inspections before
rendering. Inspect the reports even when Blender exits successfully.

```sh
rain_blender "$A/shoot.py" -- verify "$ROOT/Forest" "$SCENE_PIN"
for check in witness droptest facets
do
  rain_blender "$A/$check.py" -- "$ROOT/Forest/Scene.blend" "$OWNER_PIN" "$ROOT/$check.json"
done
python -m "$M.strain" > "$ROOT/strain.json"
rain_blender "$A/shoot.py" -- render "$ROOT/Forest" "$SCENE_PIN" --device metal
python -m "$M" lock "$ROOT/Forest" "$SCENE_PIN" "$ROOT/Locked" --blender "$BLENDER"
```

The camera and water reports must each have a true headline pass. Inspect
the actual triangles and the screen location of the largest compressions
in the facets report separately. The water study checks 473 instants from
frame 181 through 240. It tests the evolving contact patch and volume,
edge separation and world-space motion. The first hand-placed pin could
cross the blade. A second construction still missed part of the rim. The
current model uses the low point of each cross-section and preserves the
release point across the shape change. It approximates the water surface.
It cannot validate appearance or the final splash sound.

Metal is optional. Use `--device cpu` consistently on a CPU-only machine.
A smoke test can substitute `--width 320 --samples 8` on a fresh build.
Use 1920 × 1080 for optical acceptance. `--frames 45` restricts a render
to missing exposures at that clock time, including the other shot's handle.
A second invocation with the same settings resumes complete pairs. A single
orphaned PNG or receipt must fail. An exclusive rename publishes each
complete file. A hard stop between files requires recovery to a sibling
using the procedure below. An interruption after both moves leaves a
usable pair even if staging still exists.

Keep all directories and hashes private. Preserve the exact code for each
build and edit alongside its receipts. Even compatible changes to the
author or post scripts require a fresh production for that revision. To
verify an earlier rehearsal, use its archived checkout. Never rewrite
the old records to accept new code.

The lock prints a release identity. Keep it as ORIGINAL. It binds paths,
bytes, the camera ledger, post code, controls and both exports. A project
with an incomplete or stale manifest must fail before a new cut is published.
Hardware labels and timing are local observations. A checksum alone cannot
prove what hardware performed a render.

```sh
python -m "$M" verify "$ROOT/Locked" "$ORIGINAL" --blender "$BLENDER"
python -m "$M.beats" "$ROOT/Locked" "$ORIGINAL" "$ROOT/droptest.json" > "$ROOT/av.json"
python -m experiments.iris.stability "$ROOT/Locked/Delivery/After Rain.mp4" "$ROOT/stability.json" --starts 1 49 105 169
```

The picture and audio clocks are not inferred from the file name. The native
project is reopened, each frame is compared with an independent RGB16
conform, and the original stereo mix is compared with the editor and
master. The viewing copy uses the independent-channel profile from
[the stereo study](../stereo-delivery/README.md).
The cue study checks both decodes for the crossing, opening, departing
strokes, final glint and sound placement. A glint can shift inside a drop.
An image change, soft edge or occlusion can invalidate a tile match.
Inspect the fastest movement and low-confidence regions at native size.

The departure test follows coloured wing area in the decoded film. It
requires a lift, a downstroke near the first sound, a return to the right
and an exit at upper left. It is specific to this composition and palette.
The two later wing sounds are timed off screen. The leaf must be visible
across the displacement measurement. A disappearing stationary patch is
not motion. Missing stems report a null peak. Silent reference windows
carry no lag estimate. Timing checks require measurable signal.

## A second operator

Give the next operator a relocated intact backup, its separately approved
release hash, and an independent creative note written **after** the lock.
The following JSON is an illustrative drill only. The first picture is
always 1. Supply only the other three starts. Gains are absolute dB relative
to the original layer. Unspecified controls retain the prior direction.

```sh
python -m "$M" copy "$ROOT/Locked" "$ORIGINAL" "$ROOT/Studio"
NOTE='{"starts":[51,105,167],"title":{"design":"stack","height":72,"tracking":20,"color":"mist"},"gains":{"canopy":-1}}'
python -m "$M" edit "$ROOT/Studio" "$ORIGINAL" "$ROOT/Revision" --blender "$BLENDER" --note "$NOTE"
# Keep the returned release identity as REVISED.
python -m "$M" verify "$ROOT/Revision" "$REVISED" --blender "$BLENDER"
python -m "$M.beats" "$ROOT/Revision" "$REVISED" "$ROOT/droptest.json" > "$ROOT/revised-av.json"
python -m "$M" copy "$ROOT/Studio" "$ORIGINAL" "$ROOT/Undo"
python -m "$M.compare" "$ROOT/Locked" "$ORIGINAL" "$ROOT/Revision" "$REVISED" --note "$NOTE" --undo "$ROOT/Undo"
```

Compare rolls, actual title pixels, lossless pictures, decoded ProRes,
every 48 kHz stereo sample and the 264 source pairs. Report the changed
pictures in the inter-frame viewing copy separately. An editor can change
the sound alone. If the intended cue changes, keep the previous targets
visible as the comparison. Use a blinded viewing to decide creative impact.

Exercise failure by making one **new copy** that omits an unused handle
while retaining its receipt. Attempt the edit there, check the rejection and
the absence of a published output, then restore a new location from the
sealed intact backup. Never remove a file from the approved input. An
incomplete camera shoot uses a different path.

```sh
python -m "$M" recover "$ROOT/Interrupted" "$SCENE_PIN" "$ROOT/Restored"
rain_blender "$A/shoot.py" -- render "$ROOT/Restored" "$SCENE_PIN" --device metal
```

This rescues complete verified pairs from an interrupted local shoot.
Check that all other pairs match the source. A fresh exposure can differ
by a small amount and needs its own receipt. Only returning to the sealed
original gives exact undo. Keep any failed directories for diagnosis.

## What the membrane math buys

[The local bow correction](../../experiments/after_rain/planform.py)
holds vertical drive fixed. For a smooth section with resting height h(x),
let the added slope be q(x) = a + bx. To second order, integrate
−h′(x)q(x) − q(x)²/2 along the section to correct span. Nine shape keys
store the linear and quadratic modes. Rendering requires ordinary Blender
keys. No dynamic solver or executable scene text is needed.

The following synthetic section tests come from `strain.py` on NumPy 2.2.6.
They compare fractional segment-length changes as percentages. The mesh
diagnostic includes both diagonals. Use `facets.py` to check the triangulation
actually present in the saved scene.

| Probe | Segments | Plain RMS | Corrected RMS | Plain peak | Corrected peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frame centres | 645,120 | 0.6614% | 0.0135% | 6.873% | 0.255% |
| Between frames | 556,416 | 1.2109% | 0.0252% | 7.016% | 0.266% |
| Extreme input combinations | 21,504 | 3.8197% | 0.1737% | 15.205% | 1.332% |
| Ribbed mesh | 1,282,688 | 0.9458% | 0.4644% | 10.010% | **10.452%** |

The smooth-section result is useful. The worst local mesh edge gets worse.
Neither a preserved arc nor a smaller RMS certifies a whole surface.
For 324,240 synthetic vertices, median time in the displacement calculation
was 0.88 ms for plain bend, 7.00 ms for the correction and 66.72 ms for
16-point quadrature on this M3 Pro. These measurements exclude the rest
of the pipeline. No film rendering speedup follows from them.

The mesh samples the endpoints with float64. The float32 artwork samples
texel centres only. Keep these domains. Directly passing the endpoint 1 as
float32 to the rim's square root of sine can produce a nonfinite value.

Keep authoring time, rejected look tests, the full shoot, selective work,
finishing, verification, operator intervention, peak memory and disk usage
in separate private records. Treat this as a supervised production exercise.
A human release decision, real footage, unseen-subject performance and a
matched end-to-end speed gain all need their own evidence.
