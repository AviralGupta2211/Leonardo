# Check report: chase (guide)

`renders/chase/guide`: 3 shots, 300 frames, 24 fps, 1920x804

**PASSED: 0 of 52 expectations failed**, 52 passed, 0 skipped.

## All expectations

| # | Result | Shot | Subject | Expectation | Measured | Limit | First bad frame |
|---|---|---|---|---|---|---|---|
| 1 | pass | film | film | number of shots | 3 | = 3 | - |
| 2 | pass | film | film | running time | 12.5 | 12.4..12.6 | - |
| 3 | pass | film | film | frame rate | 24 | = 24 | - |
| 4 | pass | film | film | frame width | 1920 | = 1920 | - |
| 5 | pass | film | film | frame height | 804 | = 804 | - |
| 6 | pass | 1 01-street | shot | length | 4 | 2..6 | - |
| 7 | pass | 2 02-pursuit | shot | length | 4 | 2..6 | - |
| 8 | pass | 3 03-corner | shot | length | 4.5 | 2..6 | - |
| 9 | pass | 1 01-street | runner | inside the frame, gap to the nearest edge on all frames | 0.019..0.385 | > 0 | - |
| 10 | pass | 1 01-street | runner | height as a share of the frame on all frames | 0.131..0.261 | 0.1..0.36 | - |
| 11 | pass | 1 01-street | runner | shrinks, ratio of screen size at the end to the start on all frames | 0.55 | <= 0.769 | - |
| 12 | pass | 1 01-street | car | visible, area share from 75% to 100% of the shot | 0.051..0.067 | >= 0.01 | - |
| 13 | pass | 1 01-street | car | left of runner, x offset from 75% to 100% of the shot | -0.282..-0.186 | <= 0 | - |
| 14 | pass | 2 02-pursuit | runner | inside the frame, gap to the nearest edge on all frames | 0.081..0.277 | > 0 | - |
| 15 | pass | 2 02-pursuit | runner | height as a share of the frame on all frames | 0.444..0.71 | 0.42..0.8 | - |
| 16 | pass | 2 02-pursuit | runner | centre x on all frames | 0.454..0.697 | 0.38..0.72 | - |
| 17 | pass | 2 02-pursuit | runner | grows, ratio of screen size at the end to the start on all frames | 1.47 | >= 1.2 | - |
| 18 | pass | 2 02-pursuit | car | inside the frame, gap to the nearest edge on all frames | 0.127..0.189 | > 0 | - |
| 19 | pass | 2 02-pursuit | car | left of runner, x offset on all frames | -0.379..-0.246 | <= 0 | - |
| 20 | pass | 2 02-pursuit | car | grows, ratio of screen size at the end to the start on all frames | 1.58 | >= 1.2 | - |
| 21 | pass | 3 03-corner | runner | inside the frame, gap to the nearest edge on all frames | 0.192..0.374 | > 0 | - |
| 22 | pass | 3 03-corner | runner | height as a share of the frame on all frames | 0.098..0.383 | 0.06..0.45 | - |
| 23 | pass | 3 03-corner | runner | height as a share of the frame on at least one frame | 0.373 | 0.3..0.45 | - |
| 24 | pass | 3 03-corner | car | visible, area share on all frames | 0.00441..0.092 | >= 0.0002 | - |
| 25 | pass | 3 03-corner | car | left of runner, x offset on all frames | -0.497..-0.053 | <= 0 | - |
| 26 | pass | 3 03-corner | car | width as a share of the frame on at least one frame | 0.433 | 0.3..0.7 | - |
| 27 | pass | 1 01-street | runner | moves right, travel of its centre on all frames | 0.196 | >= 0.1 | - |
| 28 | pass | 2 02-pursuit | runner | moves right, travel of its centre on all frames | 0.233 | >= 0.1 | - |
| 29 | pass | 3 03-corner | runner | moves right, travel of its centre on all frames | 0.217 | >= 0.1 | - |
| 30 | pass | 1 01-street | car | moves right, travel of its centre on all frames | 0.232 | >= 0.05 | - |
| 31 | pass | 2 02-pursuit | car | moves right, travel of its centre on all frames | 0.117 | >= 0.05 | - |
| 32 | pass | 3 03-corner | car | moves right, travel of its centre on all frames | 0.229 | >= 0.05 | - |
| 33 | pass | cut 1 > 2 | runner | keeps its screen direction across the cut | right then right | same way | 96 |
| 34 | pass | cut 2 > 3 | runner | keeps its screen direction across the cut | right then right | same way | 192 |
| 35 | pass | cut 1 > 2 | car and runner | keep their sides across the cut | left then left | same sides | 96 |
| 36 | pass | cut 2 > 3 | car and runner | keep their sides across the cut | left then left | same sides | 192 |
| 37 | pass | 1 01-street | camera | zoom rate on all frames | 0 | 0..0.0005 | - |
| 38 | pass | 2 02-pursuit | camera | zoom rate on all frames | 0 | 0..0.0005 | - |
| 39 | pass | 3 03-corner | camera | zoom rate on all frames | 0 | 0..0.0005 | - |
| 40 | pass | 1 01-street | camera | acceleration on all frames | 0..0.00182 | 0..1 | - |
| 41 | pass | 2 02-pursuit | camera | acceleration on all frames | 0..0.0023 | 0..1 | - |
| 42 | pass | 3 03-corner | camera | acceleration on all frames | 0 | 0..1 | - |
| 43 | pass | 1 01-street | camera | travels, path length on all frames | 17.4 | >= 15 | - |
| 44 | pass | 1 01-street | camera | speed on all frames | 4.41..4.41 | 0..5 | - |
| 45 | pass | 1 01-street | camera | height above the ground at y = 0 on all frames | 4.21..5.2 | >= 3 | - |
| 46 | pass | 2 02-pursuit | camera | travels, path length on all frames | 24.5 | >= 22 | - |
| 47 | pass | 2 02-pursuit | camera | speed on all frames | 6.2..6.2 | 0..7 | - |
| 48 | pass | 2 02-pursuit | camera | height above the ground at y = 0 on all frames | 1.1 | >= 0.8 | - |
| 49 | pass | 2 02-pursuit | camera | turn rate on all frames | 0..0.00008 | 0..1 | - |
| 50 | pass | 3 03-corner | camera | locked off, path length on all frames | 0 | <= 0.001 | - |
| 51 | pass | 3 03-corner | camera | turn rate on all frames | 0..28.8 | 0..32 | - |
| 52 | pass | 3 03-corner | camera | height above the ground at y = 0.15 on all frames | 0.45 | >= 0.3 | - |
