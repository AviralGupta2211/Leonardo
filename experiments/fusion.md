# Fusion · OIDN inside the Relay worker

Use the existing `experiments.relay_run` or `experiments.stream_relay` driver. A
private root contains `relay`, `kernels/fusion.metal`, `fusion-build.json` and
links to the Forge hero's design and two exports. Treat those links as inputs.
Use a new output directory for every run. The worker accepts Relay's original
batch and 65³ RGBA table, emits RGB24 and writes one timing JSON line per frame.

## Build on Apple Silicon

From the repository root, set `Y` to a Python with Pillow. The compiler targets
arm64 even when the build script runs under Rosetta. The default OIDN library is
`~/Applications/Blender.app/Contents/Resources/lib/libOpenImageDenoise.dylib`.
Override it with `--oidn PATH`. This command requires a fresh destination.

```sh
export PYTHONPATH=src
Y=${PYTHON:-python3}
F=output/fusion
"$Y" -m experiments.fusion_build output/alloy "$F" --hero output/forge/hero
```

For a prebuilt root skip the build line. With `--transfer auto`, the builder
selects shared imports when both OIDN Metal symbols are present. Use
`--transfer shared` to require them. If an import fails at runtime, the worker
reports the error and exits. Build in another fresh directory with
`--transfer copy` for an explicit buffer control. Both builds use OIDN Metal.
The transfer choice and library hashes are in `fusion-build.json`. Keep it
with the run because the Relay receipt alone does not identify external dylibs.

## Device checks for the measurement owner

The existing `--iterations` field selects a profile. Each nonzero profile runs
the HDR RT filter once per frame. The separate `--mode` still controls path depth.

| Iterations | Profile | OIDN inputs in addition to smooth radiance |
|---:|---|---|
| 0 | raw | Bypass OIDN, recombine the two sampled terms |
| 1 | color | None, matching Alloy paired |
| 2 | guided | RGB base color and camera-space normal averaged over radiance rays |
| 3 | albedo | Only the sampled RGB base color |
| 4 | grid | Base color and normal averaged over four additional fixed primary rays |
| 5 | grid-clean | Same footprint as 4 with OIDN `cleanAux` enabled |

```sh
K="$F/kernels/fusion.metal"
"$Y" -m experiments.relay_run "$F" original "$F/raw-original" output/finish "$K" \
    --iterations 0 --samples 4 --mode 1 --height 1080 --seed 37 --frames 1,48,96
"$Y" -m experiments.relay_run "$F" original "$F/color-original" output/finish "$K" \
    --iterations 1 --samples 8 --mode 2 --height 1080 --seed 37 --frames 1,48,96
```

Compare the first run to `output/forge/hero/neutraloriginal` for Relay raw
reconstruction and `identityoriginal` for the host display. Compare the second
to the same frame numbers in `output/forge/hero/movieoriginal`, the existing
Alloy paired host handoff. Repeat for `edit`. Alloy runs OIDN on Metal too.
It transfers float planes through Python, restores detail on the CPU and uses
the host LUT. Check per-channel differences and their locations before
attributing any gains to the change in handoff. Display rounding can differ.
Use matched full timelines for wall-time comparisons.

At low sample counts, hold the shot, frame list, seed, samples and mode fixed
across profiles 1–5. Compare 2 with 3 for normals, 2 with 4 for the guide
footprint and 4 with 5 for the clean-guide assumption. Each grid profile
charges four extra primary intersections per pixel, with no lighting paths.
Fixed subpixel positions can reduce guide variation or miss thin edges.
Check the moving highlights, tooth boundaries, worst blocks and temporal
residuals on both shots. A fixed four-ray estimate can still alias.

## Data and timing

The generator checks Relay source identities, verifies the radial calibration
through `alloy_transfer.build`, and keeps the tangent variant's complete
display code. Plane 0 holds smooth HDR, plane 1 holds signed detail, plane 2
holds normals and plane 3 holds linear material RGB. Alloy's variable
`albedo` accumulates signed detail in the paired tracer. OIDN never receives
that plane. Relay adds it at full strength after filtering and before AgX.
The nonlinear filter can still bias radiance.

One filter and its bindings persist across the batch. The shared build imports
the film and a separate output buffer on the trace queue. It commits trace,
executes OIDN synchronously, checks trace completion and submits display.
There are no application-side float-plane copies in that path. OIDN may use
internal scratch storage. The copy build waits for trace, uploads only selected
planes and reads filtered HDR directly into the display input.

`setup_s` covers device, pipeline, filter and acceleration setup. `gpu_s` spans
trace GPU start through display GPU end, including queue gaps and any host
waits between commands. It measures elapsed time across those stages.
OIDN time is already inside the worker wall clock. Relay's per-PNG
`filter_s` stays zero. Compare end-to-end wall time and charge build,
encoding, verification and retries where required by the campaign.
