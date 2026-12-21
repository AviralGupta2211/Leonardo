# Parallel lossless delivery

[First order](forward.json) · [Reversed order](reverse.json) · [Renderer and image quality](../45-relay/README.md)

Feeding frames to the encoder while the GPU works reduced the time from an exported scene to a verified movie by 30–31% on an M3 Pro. All **384 paired 1080p frames** matched byte for byte across two runs of each layout. Even the MP4 hashes matched on this installation. The four runs cover just two different shots. This verifies the transfer of the two-sample preview, including its known image defects. It confers no visual or full delivery credit.

| Layout | First route | Saved frames, s | Stream, s | Saved / stream | Stream verification, s |
|---|---|---:|---:|---:|---:|
| Original | Saved | 11.900 | 8.273 | 1.44× | 1.377 |
| Edit | Stream | 11.991 | 8.382 | 1.43× | 1.376 |
| Original | Stream | 11.816 | 8.230 | 1.44× | 1.323 |
| Edit | Saved | 12.074 | 8.317 | 1.45× | 1.318 |

## What changed

Each route starts a new Relay worker from the same audited scene, Metal shader, settings and display table. The conventional file handoff writes PNGs in two threads, reopens them and encodes an RGB lossless archive. The streaming handoff sends packed pixels to one writer while the worker traces subsequent frames. Only two writes can be outstanding. Backpressure protects memory. Both use libx264rgb at CRF 0, the ultrafast preset, the same 24 fps timeline and automatic decoder threading for FFprobe. The pixel decode and the presentation timestamp probe are separate checks. The streaming route checks ordered decoded hashes before publishing with a no-overwrite hard link. It intentionally omits individual PNGs.

Each clock records the route, shot and exact result hashes to reject accidental substitution. A monotonic clock surrounds each render and archive operation, including validation. Times overlap within an operation. After the clocks stop, the study decodes both archives again, compares every byte with the corresponding PNG and checks receipts. CPU is summed across the driver and reaped children. Native peak RSS values are process-lifetime high water marks, in bytes on Darwin. The study excludes scene creation, calibration, installation, creative selection and external comparison.

A preliminary run with the default single-threaded probe took 63.66 and 10.97 seconds on the original and 14.54 and 11.03 seconds on the edit, saved first in each pair of numbers. The first GPU run varied from about 0.06 to over 1 second per frame during a low-battery transition. These pilot times are excluded. Using automatic probe threads on the same movie returned identical metadata in 0.48 seconds versus 3.16 seconds. The table gives that improvement to both routes. An initial pair of orders before the clock binding change yielded 28–30% time savings. We repeated both orders after binding the clocks and moving the final input check ahead of publication. Only those new runs appear in the table. Power state and scheduling remain uncontrolled. Two repetitions are insufficient to estimate a population speedup.

## Replay

Complete the [Relay replay](../45-relay/README.md). Use the same native Python, FFmpeg and Metal installation. The third path is the directory containing the AgX table. Use new output names.

```sh
export PYTHONPATH="$PWD/src"
H=output/forge-replay/hero
A=output/alloy-replay
"$PYTHON" -m experiments.stream_record "$H" "$A" "$A" output/saved-first output/forward.json --run
"$PYTHON" -m experiments.stream_record "$H" "$A" "$A" output/pipe-first output/reverse.json --run --reverse
"$PYTHON" -m pytest -q tests/test_stream*.py tests/test_cards_movie*.py
```

For offline verification remove `--run` and use a new JSON destination with the existing run directory. Preserve `--reverse` on the second run. Source project and binary hashes can differ on another build. The equality check applies inside each pair. Revert the scoped commit to remove the optional path. The existing saved-frame default remains unchanged.
