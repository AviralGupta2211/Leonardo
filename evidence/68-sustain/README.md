# Sustain · Single-call Cycles animation on moving metal

Issue #129 uses the [published Direct control](../66-direct/README.md) for each Forge hero request. Both workflows enable persistent data. Direct renders 96 individual stills in one Blender process. Sustain calls `render(animation=True)` once and announces each closed TGA through `render_write`. Direct's producer, Duet archive, full decoded RGB verification and publication checks stay in the delivery path.

## Result on the M3 Pro

**Keep Direct.** One animation call preserved all 192 poses and passed every numerical gate. It did not reduce delivery time. The [new series](study.json) was slightly slower even than the [new Direct repeats](repeat.json). Use the earlier, faster successful Direct measurements for the development budget.

| Layout | Published Direct s | Direct repeat s | Sustain success s | Sustain charged s | Worst block SSIM | Worst temporal error |
|---|---:|---:|---:|---:|---:|---:|
| Original | 116.069 | 130.007 | 130.376 | 130.376 | .998402 | .000070 |
| Edit | 116.806 | 125.403 | 126.491 | 245.392 | .998389 | .000066 |

Sustain and the published Direct film differed on every frame by at most one code per channel. Each movie decoded exactly to its own archived RGB. The repeated Direct movies passed against their earlier Dispatch controls, with minimum local similarity .998449 and .998506. All comparisons are at a common eight-sample setting. They establish repeatability only. [Independent-seed controls](../46-witness/README.md) expose the separate question of convergence.

The first edit took 118.901 seconds and failed the pose audit. Its recorder read stale object values for the light and gear despite a changing camera. The corrected recorder reads evaluated objects from the render dependency graph. We checked three poses, then captured the edit again and the original. The failed clock and log digest are preserved. A clean replay uses the corrected code and should have no such failure. It will not reproduce the discarded attempt. Diagnostic time between attempts is outside the totals. The independent score took 20.49 seconds in addition to delivery.

The single animation still logged 96 initialization and 96 first sample messages per layout. For frames 2–96 the mean elapsed time to the first sample was 52.5 and 38.8 ms, respectively 13.5 and 5.9 ms more than historical Direct. Saving even all of that setup would leave most of the budget in tracing, reconstruction and output. One observation per route and request, Apple M3 Pro with 18 GB, changing AC and battery power, memory pressure and overlapping CPU work. Small differences cannot be attributed solely to the API.

## Measurement

Use the same machine, Blender 4.5.18 LTS, native Python 3.11 with Pillow, FFmpeg and FFprobe as Direct. Set `Y` and `B` to the Python and Blender executables and `D` to the directory containing the original `direct3` deliveries at their recorded paths. Run each command from the worktree root. Reserve the machine for one delivery at a time and record power and competing activity.

```sh
export PYTHONPATH=src
"$Y" -m experiments.sustain_run edit "$B" output/sustain
"$Y" -m experiments.sustain_run original "$B" output/sustain
```

Each parent times a fresh child through request solving, construction, independent reopen, geometry and clearance checks, 96 full 1920 × 1080 frames at 24 fps, lossless archive, decoded readback, receipts and exit. The child uses the new audited hero directly. It retains the 59 mm Track camera, moving gears and lights, eight samples, seed 37, adaptive threshold 0.05, guided OIDN and AgX. The worker copies actual render graph poses when available and otherwise reads the scene at the write callback. Each frame records its source.

A 600 s deadline covers the child process group. Keep every numbered attempt, including timeouts and partial output. A failed command may be repeated in the same series. A successful delivery closes that shot. Do not move the folders before verification. The private temporary stills are removed on normal exit. A hard timeout can leave scratch data in its attempt.

## Offline comparison

After both runs, use a fresh report path. Allow about 1.2 GB of temporary disk space for the independent RGB decodes.

```sh
"$Y" -m experiments.sustain_record "$D/direct3" output/sustain output/sustain-study.json
```

The verifier pins the Direct study and rechecks both delivery chains. It requires matching audited geometry, settings and all actual camera, key light, energy and driver poses. For each complete pair it probes every timestamp, independently decodes both MP4s, verifies every frame against its RGB digest, and applies Direct's six numerical checks. It retains numerical failures and unsuccessful attempts. Missing or changed evidence stops comparison.

- `clock.wall_s` and `control.clock.wall_s` are continuous delivery times. `speedup` divides the historical Direct time by the completed Sustain time. `offline_s` is separate.
- `phase_saved_s` reports Direct minus Sustain for each serial phase. The remainder includes child startup, final receipt work and exit. The encoder overlaps the worker. `mean_to_sample_zero_saved_s` is a separate diagnostic for frames 2–96.
- `charged_wall_s` adds all recorded attempts for a shot. `baseline` retains Direct unless Sustain passes and costs less after those charges. Gaps between attempts are excluded. Original receipts are unchanged.
- `diagnostics` reports the first write and later mean intervals. Direct measures individual still calls. Sustain measures time to the first write and then between writes. Both worker clocks include startup and shutdown. Blender's rounded time to Sample 0/8 includes scene synchronization and other work before sampling. Compare frames 2–96 separately from frame one. Missing markers leave that comparison unavailable. Direct's historical progress log was not pinned by its original study.

These are development comparisons with historical controls. One observation per shot cannot establish a causal initialization saving. Independent visual and motion review and all existing acceptance gates still apply.


## Repeating the conventional control

Set NEW to an unused directory. The comparison needs the earlier Dispatch movies under D/fresh. Supply a fresh path for the report. Keep the historical and repeated measurements separate.

```sh
mkdir -p "$NEW"
for shot in edit original
do
  "$Y" -m experiments.direct3_run "$shot" "$B" "$NEW/direct3-$shot"
done
"$Y" -m experiments.direct3_record "$D/fresh" "$NEW" "$NEW/repeat.json"
```
