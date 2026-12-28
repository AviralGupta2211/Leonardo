# Does the stereo gesture survive export?

[Task #251](https://github.com/AviralGupta2211/Leonardo/issues/251) · [Original delivery](../iris/README.md) · [Test](replay.py) · [Measurements](result.json)

The moving effect lost much of its left and right travel in our default web copy.
Try the independent profile on a wide or moving mix and compare it with the default.
Keep the ProRes and PCM master. **Retain the default for existing work.**

We tested two bitrates and two combinations of stereo tools with the native FFmpeg
9.1 AAC encoder. The [FFmpeg AAC documentation](https://ffmpeg.org/ffmpeg-codecs.html#aac)
describes automatic mid/side and intensity stereo. Here “independent” switches both
tools off with `-aac_ms 0 -aac_is 0`. It also requests 384 kb/s. The decoder still
sees a two-channel AAC stream. We did not change the H.264 settings.

## What changed

Each cell shows signal power divided by sample error power, in dB, across all
480,000 sample frames in a ten-second stereo effect. More is better for sample
fidelity. These results cannot establish an audible preference.

| Original procedural source | 256 auto | 384 auto | 256 independent | 384 independent |
|---|---:|---:|---:|---:|
| Two separate rain beds | 14.59 | 20.40 | 14.68 | 21.02 |
| Gust with quiet rain on either side | 29.48 | 30.12 | 34.00 | 39.24 |
| Noise moving across the field | 18.69 | 18.85 | 23.39 | 29.29 |
| Identical channels | **53.02** | **64.32** | 39.33 | 45.78 |
| Opposite polarity stress case | 22.79 | 29.06 | 22.88 | 29.06 |

For each 2,000-sample picture interval we measured the right minus left energy,
divided by the total. For the moving effect the largest absolute error fell from
0.5276 to 0.0052. Raising the rate alone left 0.5273. For separate rain beds,
most of the improvement came from the rate. **Identical channels regressed
by 7.25 dB** with the proposed profile compared with the previous default.
Only select the profile after inspecting a matched test of the actual mix.

The option added 159,974 bytes to the ten-second 320 × 180 review file.
One timed encode with verification took 5.90 s for default and 5.10 s for
independent. The full local exercise took 35.41 s. These are single observations
on the same M3 Pro during a background render. No speed comparison follows.

The H.264 packet hash and entire master file matched across the two profiles.
For another control we ran the unchanged encoder at
[`7f15d1f`](https://github.com/AviralGupta2211/Leonardo/commit/7f15d1f888932c5ea92a853a334927fb31179257)
on the same numbered inputs. Both default movie files and the JSON receipt
matched byte for byte on this machine. Playback clocks, source colour and
packet replay still have their own checks. A default review substituted under
the new name failed verification with an intact independent receipt.

## Repeat the measurement

Use the project's film extra and installed FFmpeg and FFprobe. Choose a fresh
physical output folder. On macOS add the local Swift toolchain
for the AVFoundation check. No Apple account operation is needed.

```sh
mkdir -p output
xcrun swiftc -O -warnings-as-errors experiments/iris/native.swift -o output/native-stereo
python evidence/stereo-delivery/replay.py "$PWD/output/aural" --native "$PWD/output/native-stereo"
python -m pytest -q tests/test_iris_stereo.py tests/test_iris_delivery.py tests/test_iris_tile_color.py
```

Other platforms can omit the Swift step and the `--native` option. The script
creates five seeded effects, twenty audio encodes, two video pairs and a
deliberately mislabeled copy, then writes `result.json`. Use a new folder for
each run. Different builds can produce different packets. Compare on one build.

Apple decoded 240 nonblack frames at 24 fps and 480,000 sample frames per channel
at 48 kHz from each of the four files. The legacy two-argument invocation also
reopened both full-size IRIS exports at 360 frames and 720,000 stereo frames.
Tests rejected a relative movie path, a 216-frame request and an incorrect basename.
Native checks verify presentation, channel count, duration, nonblack frames and
sound presence. The Python replay compares the actual encoded streams.

## Use it on a fresh delivery

```python
from experiments.iris import delivery

options = dict(count=240, size=(1920, 1080), review="Review.mp4", aac="independent")
receipt = delivery.deliver(pictures, mix, fresh_folder, **options)
assert receipt == delivery.verify(pictures, mix, fresh_folder, **options)
```

The three permitted basenames are `Iris.mp4`, `Review.mp4` and `After Rain.mp4`.
Use a folder with only that movie and `Master.mov` as MP4/MOV files. Verification
now refuses extra movies or incorrect case. Other metadata can coexist.
Supply the same basename as the optional final argument after the frame count
in the native checker. Replay requires the expected options from the caller.
It proves packet equality to a fresh encode. Identical packets cannot identify
which settings created them. Neither tool authenticates material from strangers.

To undo a profile change, reuse the original export or make another fresh one
with default options. No existing film, audio stem or destination is overwritten.
