# A red dune, a gust and a locked camera

The [third independent panel](../11-drafts/README.md) exposed a failure. Asking for a red dune produced a mountain. This is an explicit procedural study of the disclosed n2 brief. That original result stays in the test. The new experiment runs on its own and has no automatic routing from the general planner.

[First attempt](dune-96/preview.mp4) · [Revised development shot](dune-flow/preview.mp4) · [Full HD reference](dune-full/preview.mp4) · [Reduced schedule](dune-sparse/preview.mp4)

![Dune and airborne sand at frame 64](dune-full/frame_0064.png)

## Editable geometry

The first trial produced an overly regular comb of ridges. The second uses the sum of two complex waves with varying amplitudes and phases. Where the amplitudes match and phases oppose each other, the wave vanishes. Powers of that sum add the sharper windward slopes while fading at each fork. This generates branching and terminating ripples without computing a discontinuous phase angle. A separate scouring field damps patches of relief.

The 121,180-vertex surface carries the ripples in the mesh. Three feathered sheets with animated shape keys and a set of small hopping grains rise from the measured ridge. Local rotations curl the sheets as they drift. The transparent, emitting material approximates backlit scattering for this view. The effect can look like ribbons or smoke. This model does not solve volumetric transport, erosion or individual grain collisions.

## Rendering only the changing interval

Only the gust layers animate. The camera, terrain, light, background and seed are fixed with motion blur disabled. Evaluate render visibility at all 96 integer frames. Render frame 1 and every frame containing a visible layer, then copy the first PNG to the remaining clear positions. The saved project keeps its full frame range and editable animation. The optimization is restricted to this generator. Changing another property over time or introducing shutter integration invalidates the assumption.

A separate Blender invocation reopens the project, checks time, camera pose, mesh presence, visibility and mean horizontal sheet position. The host verifies the recorded schedule against that inspection, every reused file against the original clear PNG and the project hash before and after reopening. These checks apply to the generated scene only. The independent pixel test sees only PNGs. It finds the boundary, measures sustained change above it, checks for flashes and foreground variation, tracks centroid drift and verifies that the sky clears. Generic motion detection is disabled for the deliberate hold. The dedicated test remains mandatory.

## Cost and quality

M3 Pro, 18 GPU cores, Blender 4.5.18 LTS, Cycles on Metal, network denied. Four seconds at 24 fps. The two development takes differ in geometry, wind, lighting and schedule. Only the HD pair uses the same scene design and sampling settings.

| Take | Size | Samples | Frames traced | Render s | Total s | CPU s |
|---|---|---:|---:|---:|---:|---:|
| [Comb](dune-96/summary.json) | 640 × 360 | 8 | 96 | 53.008 | 58.412 | 68.88 |
| [Branching](dune-flow/summary.json) | 640 × 360 | 8 | 47 | 35.444 | 40.818 | 41.85 |
| [Full](dune-full/summary.json) | 1280 × 720 | 16 | 96 | 203.023 | 212.663 | 233.77 |
| [Reduced](dune-sparse/summary.json) | 1280 × 720 | 16 | 47 | 103.437 | 112.936 | 123.40 |

The [paired audit](measure.json) added 14.268 s. Both HD runs passed the technical gates. Minimum block SSIM was .999868 at frame 68. Peak change covered 13.33% of the usable sky at frame 63. The visible centroid moved left by 14.06% of frame width. These observations cannot establish photorealism. **Both [independent reviewers](reel07.json) rejected the realism of both takes.** A was full and B used the reduced schedule. Both found the pairs visually comparable, the airborne material too smooth and smoke-like, and the large ripple shadows heavy. They inspected all numbered frames and verified decoded movies but could not attest to real-time playback. Their separate reviews took about four minutes in parallel. No matched-quality speedup qualifies.

All four runs plus paired audit cost 439.096 s using unrounded timers. Full ran first in the HD pair. These are single measurements with no variance estimate. CPU times include children. GPU energy, peak memory and external inference are unmetered. There were zero human edits inside each run. Agent-driven code changes between versions, remote assessment, packaging, CI and review time sit outside these measurements.

## Reproduce

Use a clean checkout with the development dependencies, Blender 4.5, ffmpeg and ffprobe. Set O to a writable absolute output root. Choose fresh directories. Run under network denial. Exit 4 means an incomplete creative draft with technical checks passed. Exit 3 means unresolved defects.

```sh
export PYTHONPATH="$PWD/src"
# Original at 3bd765eaff65e36251fe99b830db6d92fd2bcac5
python -m experiments.dune "$O/dune-96" --device METAL
# Revised at 2fc3bb2d566207f0d03f11660fbd72f6e47639e8
python -m experiments.dune "$O/dune-flow" --device METAL --reuse-clear
python -m experiments.dune "$O/dune-full" --device METAL --width 1280 --samples 16
python -m experiments.dune "$O/dune-sparse" --device METAL --width 1280 --samples 16 --reuse-clear
# Paired audit on the integrated revision
python -c 'from experiments.dune import compare_runs; import sys; print(compare_runs(*sys.argv[1:]))' "$O/dune-full" "$O/dune-sparse" "$O/measure.json"
```

The manifests cover local projects, all PNGs, movies and observations. Git contains the scripts, measurements, selected frames and review movies. Serialized Blender files, Monte Carlo results and elapsed times can differ across runs.
