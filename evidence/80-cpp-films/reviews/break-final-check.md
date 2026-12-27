# Check report: break (final)

`renders/break/final`: 4 shots, 240 frames, 24 fps, 1920x804

**PASSED: 0 of 40 expectations failed**, 40 passed, 0 skipped.

## All expectations

| # | Result | Shot | Subject | Expectation | Measured | Limit | First bad frame |
|---|---|---|---|---|---|---|---|
| 1 | pass | film | film | number of shots | 4 | = 4 | - |
| 2 | pass | film | film | running time | 10 | 9.95..10.1 | - |
| 3 | pass | 1 01-swing | exposure | no black frame, 99th percentile luma on all frames | 0.345..0.78 | >= 0.06 | - |
| 4 | pass | 2 02-hit | exposure | no black frame, 99th percentile luma on all frames | 0.455..0.518 | >= 0.06 | - |
| 5 | pass | 3 03-fall | exposure | no black frame, 99th percentile luma on all frames | 0.565..0.624 | >= 0.06 | - |
| 6 | pass | 4 04-breach | exposure | no black frame, 99th percentile luma on all frames | 0.302..0.757 | >= 0.06 | - |
| 7 | pass | 1 01-swing | exposure | pixels clipped to white on all frames | 0 | 0..0.03 | - |
| 8 | pass | 2 02-hit | exposure | pixels clipped to white on all frames | 0 | 0..0.03 | - |
| 9 | pass | 3 03-fall | exposure | pixels clipped to white on all frames | 0 | 0..0.03 | - |
| 10 | pass | 4 04-breach | exposure | pixels clipped to white on all frames | 0..0.00023 | 0..0.03 | - |
| 11 | pass | 1 01-swing | exposure | pixels crushed to black on all frames | 0..0.00002 | 0..0.03 | - |
| 12 | pass | 2 02-hit | exposure | pixels crushed to black on all frames | 0..0.00001 | 0..0.03 | - |
| 13 | pass | 3 03-fall | exposure | pixels crushed to black on all frames | 0..0.00001 | 0..0.03 | - |
| 14 | pass | 4 04-breach | exposure | pixels crushed to black on all frames | 0..0.00003 | 0..0.03 | - |
| 15 | pass | 1 01-swing | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.0001 | 0..0.03 | - |
| 16 | pass | 2 02-hit | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00117 | 0..0.03 | - |
| 17 | pass | 3 03-fall | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00128 | 0..0.03 | - |
| 18 | pass | 4 04-breach | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00178 | 0..0.03 | - |
| 19 | pass | 1 01-swing | camera | height above the ground at y = 0 on all frames | 0.666..0.742 | >= 0.2 | - |
| 20 | pass | 2 02-hit | camera | height above the ground at y = 0 on all frames | 1.3..1.32 | >= 0.2 | - |
| 21 | pass | 3 03-fall | camera | height above the ground at y = 0 on all frames | 0.399..0.4 | >= 0.2 | - |
| 22 | pass | 4 04-breach | camera | height above the ground at y = 0 on all frames | 0.849..0.97 | >= 0.2 | - |
| 23 | pass | 1 01-swing | camera | speed on all frames | 0.225..0.27 | 0..3 | - |
| 24 | pass | 2 02-hit | camera | speed on all frames | 0.083..0.083 | 0..3 | - |
| 25 | pass | 3 03-fall | camera | speed on all frames | 0.00852..0.232 | 0..3 | - |
| 26 | pass | 4 04-breach | camera | speed on all frames | 0.405..0.409 | 0..3 | - |
| 27 | pass | 1 01-swing | ball | visible, area share on at least 90% of frames | 100% of frames | >= 0.0002 | - |
| 28 | pass | 1 01-swing | ball | centre x on the first frame | 0.336 | 0..0.45 | - |
| 29 | pass | 1 01-swing | ball | centre x on the last frame | 0.6 | 0.45..0.8 | - |
| 30 | pass | 1 01-swing | ball | moves right, travel of its centre on all frames | 0.264 | >= 0.15 | - |
| 31 | pass | 1 01-swing | chips | absent, area share on all frames | 0 | = 0 | - |
| 32 | pass | 2 02-hit | loose | stays still, largest drift of its centre on shot frames 0 to 10 | 0 | <= 0.004 | - |
| 33 | pass | 2 02-hit | chips | absent, area share on shot frames 0 to 10 | 0 | = 0 | - |
| 34 | pass | 2 02-hit | ball | absent, area share on shot frames 0 to 10 | 0 | = 0 | - |
| 35 | pass | 2 02-hit | ball | height as a share of the frame at least once from 40% to 100% of the shot | 0.642 | 0.33..1 | - |
| 36 | pass | 2 02-hit | camera | nearest surface to the lens on all frames | 1.23..4.59 | >= 0.25 | - |
| 37 | pass | 3 03-fall | camera | nearest surface to the lens on all frames | 0.505..4.26 | >= 0.25 | - |
| 38 | pass | 3 03-fall | wall | visible, area share on at least 90% of frames | 100% of frames | >= 0.1 | - |
| 39 | pass | 4 04-breach | ball | visible, area share on at least one frame | 0.063 | >= 0.005 | - |
| 40 | pass | 4 04-breach | exposure | pixels clipped to white on all frames | 0..0.00023 | 0..0.02 | - |
