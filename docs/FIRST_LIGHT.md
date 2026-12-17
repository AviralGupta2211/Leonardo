# First Light · first real integration render

On 17 December 2026 the original robot lost its lower body when the builder treated world positions as parent-relative transforms. The old sample field was ignored. The fixed pipeline snapshots rest matrices before parenting and converts each child once. The shot now has a staged power-up, moving camera, 100 planned components including the root and a separate inlaid base.

## Reproduce locally

Use Blender 4.5.18 LTS on Apple Silicon or compare with a compatible 4.5 LTS build. Install the project and optional test tools per [README](../README.md). Point BLENDER_BIN at Blender if it is outside the default locations. Choose a fresh output directory.

```sh
leonardo doctor
LEONARDO_RENDER_TEST=1 python -m pytest
leonardo render "First light" --out output/first-light --width 1280 --height 720 --duration 4 --samples 48
ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,r_frame_rate,nb_read_frames,duration output/first-light/preview.mp4
```

## Recorded local evidence

During review, `leonardo doctor` reported Blender 4.5.18 LTS at
`$HOME/Applications/Blender.app/Contents/MacOS/Blender` (home path abbreviated),
Python 3.15.3 on Darwin and FFmpeg at `/usr/local/bin/ffmpeg`. The log records
the saved file reopening and Blender exiting. It includes a locale fallback to C.

- Apple M3 Pro, 18 GiB unified memory, macOS 14.6.1. Native arm64 Blender, EEVEE, 48 samples and AgX. Host Python 3.15.3 under x86_64 translation. The sandboxed graphics startup failed. The render used the native macOS graphics session.
- Blender took 53.007 seconds. Total time including verification and encoding was 56.33 seconds. This is one run with warm caches and no comparison against other machines.
- All 96 frames decoded at 1280 × 720. Every file had a distinct SHA-256. FFprobe decoded 96 H.264 frames at 24 fps over 4.000 seconds. Frame 48 was inspected for complete framing, visible core and joint placement.
- A separate Blender process reopened the saved project with auto-execution disabled. The verifier sampled frames 1, 48 and 96, checked camera, component hierarchy and final world rest transforms, and confirmed the effective render settings. Inspect reopened.json for the actual centers, run-manifest.json for the run, and blender.log for both processes.
- This fixture demonstrates editable assembly and deterministic motion. The timing is hand-authored. Contacts, arbitrary text-to-geometry, aesthetic judgment and physical simulation remain open.

| SHA-256 | Observed value |
|---|---|
| Input plan | `337dd4a4f55e95372f768a3897fd97d382b8ca32ddf4ef7a28237a214fe177ce` |
| Builder script | `d6d008cc7a853dec5ec9916ffe9957f4688e961a001cd60bd2613e48ef1f0f00` |
| Saved project | `7a56e2eee1ce84bb45394b62d4e1d451aa60c727b0a7a45935632af4962a25e1` |

Keep the binary project, movie and raw frames outside Git. These hashes identify the measured run. Blender project bytes can differ on another system.
