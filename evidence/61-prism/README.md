# Prism · Project the evaluated surfaces

[Method, CPU prediction and commands](../../experiments/prism_crop.md) · [Control films](../56-window/README.md) · [Original pilot](original-pilot.json) · [Edit pilot](edit-pilot.json)

Two film allocations and a moving rectangle covering all projected surfaces reduced submitted pixels by another 8.5% and 11.2% relative to four-span Window. All 192 new full-resolution exposures passed the numerical comparison to the corresponding native film. Both movie archives decoded to the exact submitted frames.

| 96-frame film | Full s | Fixed s | Window s | Prism s | Film area | Lowest local SSIM | Worst temporal MAE | Max code difference |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Original](original-full.json) | 85.88 | 56.50 | 43.70 | 38.52 | 30.59% | .98458 | .00342 | 18 |
| [Edit](edit-full.json) | 99.28 | 56.63 | 39.20 | 33.30 | 27.58% | .98683 | .00281 | 16 |

Against the fastest measured Window policy the reductions in time were 11.9% and 15.1%. Against a full frame they were 2.23× and 2.98×. Both include planning at .727 and .706 seconds respectively. The three-frame pilots took 3.61 and 3.48 seconds, slower than several earlier cropped pilots. A pilot ranking would have ruled out the fastest full delivery. The two estimated gross savings of around 2.5 and 2.7–3.5 seconds were smaller than the measured differences of 5.18 and 5.90 seconds. System variation and differences in rendering cost make attribution uncertain.

The original had 18 border changes, the edit 20. At those changes the worst temporal errors were .00342 and .00258 respectively. No frame matched native byte for byte. The numerical pass extends only to the finite Interval studio with its calibrated exterior. No playback approval or general delivery claim. We used the same 1920 × 1080 Cycles Metal profile, 24 fps, seed 37 and eight samples on the M3 Pro. One observation per cell. Controls came from the previous Window run. Background activity and swap were uncontrolled. The Blender workers reported peak RSS of 1,015,988,224 and 954,875,904 bytes, excluding other processes and system-wide memory use.

## Reproduction

Use the [Window procedure](../56-window/README.md) for the matching saved stages and controls. Run the [Prism commands](../../experiments/prism_crop.md) in a new destination. Run both pilots before both full takes in original then edit order. The comparison command prints JSON. Save its output beside result.json as compare.json. Each linked file contains that comparison and the candidate result plus SHA-256 digests of the native and candidate result files. Keep the original inputs for offline decode. Only saved-stage verification through decoded movie and cleanup is timed. Creative selection, generation, the comparison pass and downstream work are excluded. Return to Window or full film if any guard fails.
