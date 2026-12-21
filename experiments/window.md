# Window · native Cycles crops on Interval

Run one arm of the saved [Interval](interval.md) demonstration. The same editable project supplies the moving perspective camera, changing key, rotating mechanics, plinth, materials, shadow receivers and world to every arm. Nothing is hidden, removed, rekeyed or saved back to the blend. Only render settings and the film border change in memory.

**The movie check certifies lossless storage of the assembled RGB frames.** Cropping changes the context seen by native OIDN, and replacing the exterior with constant color can change pixels. Compare every candidate to an uncropped native render of the same stage. There is no promise of identical pixels, visual acceptance or acceleration.

## Three 1080p probes

From the repository root on the shared Mac, choose unused output paths. Supply either the Interval build directory or its `interval.blend`. Keep the adjacent `job.json`, `worker.json` and `result.json` from the Interval build. An edited file with an old receipt is rejected.

```sh
export PYTHONPATH=src
export BLENDER="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
Y=${PYTHON:-python3}
S=output/delivery/interval3/original/stage
P=output/delivery/window-probes
"$Y" -m experiments.window_run "$S" "$P/native" native
"$Y" -m experiments.window_run "$S" "$P/moving" moving
"$Y" -m experiments.window_run "$S" "$P/fixed" fixed
"$Y" -m experiments.window_run "$S" "$P/interval" interval
"$Y" -m experiments.window_run "$S" "$P/tight" tight
```

Each invocation renders only frames 1, 48 and 96 to full-size `frame_0001.png`, `frame_0048.png` and `frame_0096.png` directly under its destination. The default is `--frames pilot --height 1080 --samples 8 --adaptive 0.05 --seed 37 --grid 32 --margin 32 --runs 4 --transport png`. The literal `--frames 1,48,96` is also accepted. Pilots never start an encoder. Other probe heights are 360 and 720. With no explicit adaptive threshold, 64 or more samples selects .02. Zero disables adaptive sampling.

For a quick offline pixel diagnostic, run e.g.

```sh
"$Y" -m experiments.cards_metrics "$P/native" "$P/moving" "$P/moving-probes.json" \
  --height 1080 --frames 1,48,96
```

Inspect the worst local block as well as mean SSIM, tile errors, seam pixels and the actual pictures. The sparse comparison has no temporal pairs. It cannot pass the take protocol. Compare `writes[].rgb_sha256` for pixel equality. PNG file hashes also depend on compression and metadata. Try a fresh `--margin 64` or `--grid 64` run to diagnose context sensitivity. Keep the original failures and record any tuning.

## Complete delivery

Use the machine exclusively for one timed arm at a time. Blender 4.5 Metal, Pillow, FFmpeg with libx264rgb and ffprobe are the existing dependencies. No external OIDN library argument is needed. Example matched runs follow.

```sh
F=output/delivery/window-takes
"$Y" -m experiments.window_run "$S" "$F/native" native --frames full
"$Y" -m experiments.window_run "$S" "$F/fixed" fixed --frames full
"$Y" -m experiments.window_run "$S" "$F/moving" moving --frames full
"$Y" -m experiments.window_run "$S" "$F/interval" interval --frames full
"$Y" -m experiments.window_run "$S" "$F/tight" tight --frames full
```

Each full take writes `movie.mp4` at 24 fps, 96 frames. The shared sink supports 1080p and 360p. Default movie runs discard scratch stills and keep no full PNG sequence. Add `--keep-frames` to retain PNGs beside the movie for `experiments.cards_metrics --frames full`. Use the same retention choice across compared arms. The optional `--transport tga` requests raw 24-bit Targa scratch files instead of low-compression RGB8 PNGs. Pilot outputs are still PNG. Pilot both transports against each other before attributing gains to transport. Keep sampling, transport, stage, resolution and storage requirements matched.

For a different supported layout, use a separate Interval stage generated from the Forge `edit` plan. The stage build, upstream audit and any earlier development work lie outside the saved-scene clock.

## Window rules

All requested exposures are freshly rendered. Native Cycles uses persistent data, the saved bounce limits, fixed seed, box filtering, GPU OpenImageDenoise with the accurate prefilter, albedo and normal guides, and the saved AgX Medium High Contrast look. The host never runs a second denoiser. Every cropped arm evaluates **all 96 poses**, including on pilot runs. Only the native control skips projection.

| Mode | Decision |
| --- | --- |
| `native` | Full film, no crop or fill. |
| `fixed` | One stationary union of all aligned windows. |
| `moving` | One constant width and height for the take. Move only when no single grid origin can cover a longer consecutive group. |
| `interval` | Minimum total submitted area under a limit of `--runs` constant-size spans. Use the same origin rule within each span. |
| `tight` | Smallest outward-aligned border per pose, regardless of allocation changes. |

Rectangles are top-down, half-open integers. Interval projects the evaluated bounding boxes of every mesh, adds its existing eight-pixel safety pad, and falls back to the full gate for uncertain depth or bounds reaching an edge. Unsupported scenes stop. Window adds the requested margin (minimum 16), clips at the film and rounds **removed margins** down to multiples of 32 or 64. Thus both left and right removals, and both top and bottom removals, stay on the grid. A 1080-high film leaves a height congruent to 24 modulo 32 or 56 modulo 64. Origin and far edge have the same respective phases as the full film. This follows Lumen's empirical alignment rule. It does not establish an OIDN stride.

The minimum feasible size for a contiguous group is the maximum aligned width and maximum aligned height. Every difference of aligned widths or heights is a grid multiple, so these dimensions also fit at the film boundary. Intersect the legal origin ranges until the next pose makes the intersection empty, then hold a central grid point for that whole prefix. This minimizes origin holds for those dimensions because shortening a feasible prefix cannot reduce the holds needed on the remaining suffix. The interval planner considers every possible last span for each prefix and number of spans. It minimizes pixels, breaking ties toward fewer spans. One run reproduces `moving`. The actual renderer may still reallocate or synchronize on origin changes.

## Sky and rejection

The uniform world is visible on unoccluded primary misses. All actual surfaces, including static receivers, remain inside the support calculation. The display-space sky is fixed at **RGB (46, 60, 77)**, the modal exterior of all three existing native Interval 360p probes. The outer corners differed by up to 16 codes there. This calibration is specific to the saved sky, lights, view transform and denoiser.

At each synthetic cut, inspect a 12-pixel strip. Reject a channel deviation from the calibrated sky above 24 in the outer two-by-two corners, above four elsewhere, or above three in the four retained rows next to the seam. Require geometric clearance for the strip and visible contrast in the product crop. Discard the eight outer pixels at each synthetic cut, preserve natural film edges and copy the remainder with no scaling or blending. The discarded rim is already outside projected support. Any failed guard stops that take. A guard cannot independently detect a disconnected omitted object, a similar-colored part or an interior OIDN change. The constant fill also omits the small frame-edge deviations seen in full native renders. Check all 95 transitions, especially when a border jumps or first touches a natural film edge.

## Clock and receipts

One Blender process publishes the complete schedule, then announces each completed still using Dispatch's ordered event protocol. While the next exposure renders, the host validates the crop, checks its edges, assembles RGB and feeds the bounded [stream sink](stream_sink.py). The sink overlaps hashing and FFmpeg writes, checks the stream and timestamps, decodes every RGB frame, compares hashes, and rechecks inputs before publishing. A failed run may leave logs or partial PNGs. Use a fresh destination for a retry.

* `job.json` binds project and Interval build hashes, modes and settings. Scratch paths are ephemeral. `plan.json` holds all 96 ordered bounds and render rectangles. Native has null bounds. `worker.json` records actual settings, exposure times and camera, key and wheel witnesses. `cycles.log` captures Blender and announcements.
* `result.json` includes those worker fields plus ordered `writes` with per-cut errors, RGB hashes, optional PNG hashes, duplicate links and read/assembly times. `unique_rgb` must be 96 for a distinct full take. `fraction` counts submitted area over rendered frames. `planned_fraction`, `size_runs` and `rect_runs` describe all 96 poses. They are not speed measurements.
* `wall_s` spans input verification through final stills or verified movie, scratch cleanup and receipt preparation. It excludes Python startup, imports, final result serialization, independent scoring and review. `worker.wall_s` includes startup, planning, the render loop, overlapped host consumption and worker exit. `sink.encode_s` already contains worker time. `sink.verify_s` covers post-encode readback. Do not add overlapping times. `driver_cpu_s` and `children_cpu_s` are separate. `worker.peak_rss_bytes` covers the Blender process, excluding GPU allocations. Measure swap and machine-wide load externally.
* `sink` is null for probes. For movies, compare `sink.rgb_sha256` and `sink.decoded_rgb_sha256` to the ordered assembled frame hashes. For an independent receipt replay use the following optional check, outside the delivery clock.

```sh
"$Y" - "$S" "$F/moving" <<'PY'
import sys
from pathlib import Path
from experiments.window_run import checked
r = checked(Path(sys.argv[1]), Path(sys.argv[2]), redecode=True)
print(r["unique_rgb"], r["wall_s"], r["sink"]["movie_sha256"])
PY
```

`checked(stage, dest)` replays the schedule from recorded bounds, validates project and worker bindings, reads retained PNGs, and checks the archived movie hash where applicable. `redecode=True` repeats the movie verification. It cannot reproject a scene or inspect discarded raw rims without a new render. Compare against the fastest acceptable matched control. A cheaper empty sky may limit any gain even when the crop saves many pixels. These development shots establish neither original Forge floor coverage nor general delivery speed.
