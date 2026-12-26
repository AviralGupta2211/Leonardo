# Check report: break (preview)

`renders/break/preview`: 4 shots, 240 frames, 24 fps, 1920x804, measured at 480x202

**PASSED: 0 of 50 expectations failed**, 50 passed, 0 skipped.

## All expectations

| # | Result | Shot | Subject | Expectation | Measured | Limit | First bad frame |
|---|---|---|---|---|---|---|---|
| 1 | pass | film | film | number of shots | 4 | = 4 | - |
| 2 | pass | film | film | running time | 10 | 9.95..10.1 | - |
| 3 | pass | 1 01-swing | exposure | no black frame, 99th percentile luma on all frames | 0.42..0.929 | >= 0.06 | - |
| 4 | pass | 2 02-hit | exposure | no black frame, 99th percentile luma on all frames | 0.529..0.549 | >= 0.06 | - |
| 5 | pass | 3 03-fall | exposure | no black frame, 99th percentile luma on all frames | 0.475..0.537 | >= 0.06 | - |
| 6 | pass | 4 04-breach | exposure | no black frame, 99th percentile luma on all frames | 0.396..0.969 | >= 0.06 | - |
| 7 | pass | 1 01-swing | exposure | pixels clipped to white on all frames | 0..0.00002 | 0..0.03 | - |
| 8 | pass | 2 02-hit | exposure | pixels clipped to white on all frames | 0..0 | 0..0.03 | - |
| 9 | pass | 3 03-fall | exposure | pixels clipped to white on all frames | 0 | 0..0.03 | - |
| 10 | pass | 4 04-breach | exposure | pixels clipped to white on all frames | 0..0.00007 | 0..0.03 | - |
| 11 | pass | 1 01-swing | exposure | pixels crushed to black on all frames | 0 | 0..0.03 | - |
| 12 | pass | 2 02-hit | exposure | pixels crushed to black on all frames | 0..0.00021 | 0..0.03 | - |
| 13 | pass | 3 03-fall | exposure | pixels crushed to black on all frames | 0..0.00004 | 0..0.03 | - |
| 14 | pass | 4 04-breach | exposure | pixels crushed to black on all frames | 0..0.00001 | 0..0.03 | - |
| 15 | pass | 1 01-swing | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00056 | 0..0.03 | - |
| 16 | pass | 2 02-hit | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00051 | 0..0.03 | - |
| 17 | pass | 3 03-fall | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.00067 | 0..0.03 | - |
| 18 | pass | 4 04-breach | exposure | no flicker, mean luma standing out from both neighbours on all frames | 0..0.001 | 0..0.03 | - |
| 19 | pass | 1 01-swing | camera | height above the ground at y = 0 on all frames | 0.634..0.812 | >= 0.3 | - |
| 20 | pass | 2 02-hit | camera | height above the ground at y = 0 on all frames | 0.85..0.95 | >= 0.3 | - |
| 21 | pass | 3 03-fall | camera | height above the ground at y = 0 on all frames | 8.5..9.7 | >= 0.3 | - |
| 22 | pass | 4 04-breach | camera | height above the ground at y = 0 on all frames | 0.878..0.99 | >= 0.3 | - |
| 23 | pass | 1 01-swing | camera | speed on all frames | 0.498..0.498 | 0..3 | - |
| 24 | pass | 2 02-hit | camera | speed on all frames | 0.159..0.159 | 0..3 | - |
| 25 | pass | 3 03-fall | camera | speed on all frames | 0.039..0.919 | 0..3 | - |
| 26 | pass | 4 04-breach | camera | speed on all frames | 0.591..0.591 | 0..3 | - |
| 27 | pass | 1 01-swing | ball | visible, area share on all frames | 0.0075..0.013 | >= 0.0002 | - |
| 28 | pass | 1 01-swing | ball | inside the frame, gap to the nearest edge on all frames | 0.035..0.385 | > 0 | - |
| 29 | pass | 1 01-swing | ball | moves right, travel of its centre on all frames | 0.214 | >= 0.15 | - |
| 30 | pass | 1 01-swing | ball | height as a share of the frame on the last frame | 0.153 | 0.1..0.3 | - |
| 31 | pass | 1 01-swing | bricks | inside the frame, gap to the nearest edge on all frames | 0.114..0.149 | >= 0.02 | - |
| 32 | pass | 1 01-swing | bricks | height as a share of the frame on all frames | 0.48..0.525 | 0.3..0.6 | - |
| 33 | pass | 1 01-swing | bricks | centre x on all frames | 0.625..0.635 | 0.52..0.8 | - |
| 34 | pass | 1 01-swing | bricks | stays still, largest drift of its centre on all frames | 0.012 | <= 0.06 | - |
| 35 | pass | 1 01-swing | ball | left of bricks, x offset on all frames | -0.359..-0.079 | <= 0 | - |
| 36 | pass | 2 02-hit | bricks | width as a share of the frame on all frames | 0.704..1 | 0.6..1 | - |
| 37 | pass | 2 02-hit | bricks | height as a share of the frame on the first frame | 1 | 0.7..1 | - |
| 38 | pass | 2 02-hit | ball | visible, area share from 35% to 100% of the shot | 0.02..0.089 | >= 0.01 | - |
| 39 | pass | 2 02-hit | ball | moves right, travel of its centre from 35% to 100% of the shot | 0.276 | >= 0.15 | - |
| 40 | pass | 2 02-hit | ball | centre x at 70% of the shot | 0.668 | 0.35..0.8 | - |
| 41 | pass | 3 03-fall | ball | visible, area share on all frames | 0.014..0.051 | >= 0.01 | - |
| 42 | pass | 3 03-fall | ball | moves right, travel of its centre on all frames | 0.445 | >= 0.03 | - |
| 43 | pass | 3 03-fall | ball | grows, ratio of screen size at the end to the start on all frames | 1.88 | >= 1.1 | - |
| 44 | pass | 3 03-fall | ball | right of bricks, x offset on all frames | 0.094..0.308 | >= 0 | - |
| 45 | pass | 3 03-fall | camera | camera height on all frames | 8.5..9.7 | 8..10 | - |
| 46 | pass | 4 04-breach | bricks | height as a share of the frame on all frames | 0.693..0.787 | 0.35..0.95 | - |
| 47 | pass | 4 04-breach | bricks | centre x on all frames | 0.649..0.665 | 0.5..0.8 | - |
| 48 | pass | 4 04-breach | ball | visible, area share on at least one frame | 0.046 | >= 0.01 | - |
| 49 | pass | 4 04-breach | ball | moves left, travel of its centre on all frames | 0.721 | >= 0.1 | - |
| 50 | pass | cut 2 > 3 | ball | keeps its screen direction across the cut | right then right | same way | 126 |
