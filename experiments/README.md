# The Wing That Escaped Its Shadow

Two independently rendered Blender projects use the same seven engraved brass vanes, Sun, orthographic camera and opening angles. In the second take the vanes also recoil along a guide. The guide is inferred from six measurements using the [analytic experiment](../docs/leonardo_probe.py). The shot uses the original hard key for its primary shadow. The fill lights, brass reflections, receiver visibility and contact shading can change.

## Run

Run from the repository root with Blender 4.5 LTS. Use empty destination names. Replace the example path if needed. On other machines substitute `--path-trace` for `--metal` to use CPU Cycles. The default EEVEE preview is useful for staging but the two recorded takes used Cycles with Metal.

```sh
B="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
"$B" --background --factory-startup --python-exit-code 1 --python experiments/wing.py -- --out output/recoil --stroke 32 --samples 8 --metal
"$B" --background --factory-startup --python-exit-code 1 --python experiments/wing.py -- --out output/calm --stroke 0 --samples 8 --metal
"$B" --background --factory-startup --disable-autoexec --python-exit-code 1 --python experiments/check_wing.py -- output/calm output/recoil output/wing-comparison.json
ffmpeg -n -framerate 24 -start_number 1 -i output/calm/frames/frame_%04d.png -framerate 24 -start_number 1 -i output/recoil/frames/frame_%04d.png -filter_complex hstack -c:v libx264 -crf 15 -pix_fmt yuv420p -movflags +faststart output/comparison.mp4
```

The comparison has the calm take on the left. Try pausing around frame 47. The native projects open at this pose. The timeline contains editable, baked position and rotation keys. Regenerate each take to change the procedural settings. The CLI planner still uses its own robot fixture.

## What passed on the Mac

The [saved measurement record](wing-comparison.json) covers the full 96-frame sequence. An independent process reopened both files with scripts disabled. It measured each vane origin and linear transform in the evaluated Blender scene. Then it fired rays from a 152 × 120 grid spaced 1 mm apart on the receiver toward the Sun, including the guide, end stop, stems and decorative geometry. It rejected an empty paired mask and required actual camera-space motion. It did not use the builder's projection helper to determine visibility.

| Check | Result |
|---|---|
| Maximum displacement of a vane origin in the camera plane | 31.6523 mm |
| Maximum displacement of the projected origins on the receiver | 0.00001885 mm |
| Direct visibility at corresponding time samples | 0 differences out of 1,751,040 paired rays |
| Minimum sampled shadow intersection over union | 1.000 |
| Negative control, rotate the ray direction 18° on frame 47 with guides unchanged | 774 of 18,240 rays disagree |

These are finite samples on the paper plane under one light. A 1 mm grid can miss finer deviations and subframe events. No claim of pixel equality in the beauty frames, full-resolution edge certification, a physically manufacturable mechanism, contact simulation or measured acceleration follows. Both takes were rendered separately. The next test is to propose a change of rig or timing for a new brief and preserve the measured properties automatically.
