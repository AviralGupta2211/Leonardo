# Review of event-horizon (final)

`renders/event-horizon/final/event-horizon-final.mp4`: 1920x804, 24 fps, 474 frames, 19.75 s, 4 shots.

## 1. Measured faults: fix these first

None. Every measured check passed. That says the file is sound, not that the film is good.

Worth a look, not counted as faults:

- cuts: 17 black frames at the head of the film: frame 0 (0.000 s, shot 01 01-drift, its frame 0)
- cuts: 5 black frames at the tail of the film: frame 469 (19.542 s, shot 04 04-title, its frame 133)

## 2. Measured facts

### Delivery (probe.py)

| Check | Found | Wanted | Result |
|---|---|---|---|
| container | mp4 | mp4 | ok |
| video codec | h264 | h264 | ok |
| profile | High | High | ok |
| pixel format | yuv420p | yuv420p | ok |
| resolution | 1920x804 | 1920x804 | ok |
| pixel shape | 1:1 | 1:1 | ok |
| frame rate | 24.000 (24/1) | 24 | ok |
| frame count | 474 | 474 | ok |
| colour primaries | bt709 | bt709 | ok |
| transfer function | bt709 | bt709 | ok |
| colour matrix | bt709 | bt709 | ok |
| colour range | tv | tv | ok |
| moov atom at front | yes | yes | ok |
| audio stream | present | present | ok |
| audio codec | aac | aac | ok |
| sample rate | 48000 | 48000 | ok |
| channels | 2 |  |  |
| sound minus picture | +0.0000 s (picture 19.7500, sound 19.7500) | within 0.0417 s | ok |
| sound start minus picture start | +0.0000 s | within 0.0417 s | ok |
| length | 19.750 s |  |  |
| file size | 38734988 bytes (15.69 Mbit/s overall) |  |  |

### Shots

| Shot | Frames | Seconds | Shot file | Luma mean (range), encoded | Clipped white, worst frame | Shimmer | Render s per frame | Largest on screen, at most | Shot note |
|---|---|---|---|---|---|---|---|---|---|
| 01 01-drift | 0-101 | 4.25 | ok | 0.034 (0.000 to 0.041) | 0.00% | 0.98 | 2.56 | disk 1.1% | Very wide: the hole small among the stars, right of centre. Steady drift in from 190 to 142 rs with a slow pan. |
| 02 02-rise | 102-215 | 4.75 | ok | 0.091 (0.061 to 0.131) | 0.00% | 0.94 | 3.37 | disk 27.2% | Full view. The camera rises through the disk plane, -1.5 to +9.5 degrees, and the lensed far side unfolds over the shadow. |
| 03 03-skim | 216-335 | 5.00 | ok | 0.220 (0.178 to 0.260) | 0.00% | 1.95 | 5.06 | disk 66.9% | Close pass skimming the disk, 13.5 to 11 rs out and a rs and a half above it, against the flow. Photon ring sharp, approaching side brighter. |
| 04 04-title | 336-473 | 5.75 | ok | 0.074 (0.000 to 0.120) | 0.00% | 1.15 | 2.12 | disk 22.7% | Pull back from 36 to 68 rs, decelerating. EVENT HORIZON arrives on the lower third with the low hit. |

Luma is 0 to 1 on the encoded picture. Clipped white, render time and what is on screen come from the renderer's metrics files; a dash means there were none.

### Cuts (cuts.py)

| Listed on frame | Seconds | Into shot | Found on frame | Offset | Status | Change across it (0 to 1) |
|---|---|---|---|---|---|---|
| 102 | 4.250 | 02 02-rise | 102 | +0 | found | 0.073 |
| 216 | 9.000 | 03 03-skim | 216 | +0 | found | 0.142 |
| 336 | 14.000 | 04 04-title | 336 | +0 | found | 0.199 |

- Abrupt changes the timeline does not list: none
- Black frames: 0-16, 469-473
- Frozen runs (the picture does not change): none
- Flash frames: none

### Picture stability (flicker.py)

| Shot | Mean luma range | Pump | Shimmer mean | Shimmer p95 | Worst frame | Worst patch | Area measured |
|---|---|---|---|---|---|---|---|
| 01 01-drift | 0.000 to 0.041 | 0.0001 | 0.98 | 1.15 | 85 | 1.40 (column 5, row 2) | 98% |
| 02 02-rise | 0.061 to 0.131 | 0.0003 | 0.94 | 1.27 | 214 | 1.91 (column 3, row 2) | 94% |
| 03 03-skim | 0.178 to 0.260 | 0.0002 | 1.95 | 2.14 | 328 | 3.68 (column 2, row 3) | 81% |
| 04 04-title | 0.000 to 0.120 | 0.0002 | 1.15 | 1.41 | 338 | 1.82 (column 3, row 2) | 93% |

- Luma jumps inside a shot: none
- Shimmer is in 8-bit steps, measured where the picture holds still; grain reads as shimmer too, so compare shots with each other.
- Worst patch: the picture is cut into 8 columns and 3 rows, counted from the top left, and each patch is averaged over the shot. A subject that boils in front of a quiet background shows here and not in the mean. Open that part of a few frames at full size before trusting either number.

![flicker](flicker.png)

### Sound (sound.py)

| Measure | Value |
|---|---|
| Stream | aac, 48000 Hz, 2 channels |
| Integrated loudness | -14.1 LUFS |
| Loudness range | 10.4 LU |
| True peak | -1.0 dBTP |
| Silence at head / tail | 0.31 s / 0.06 s |
| Clipped samples | 0 |
| DC offset per channel | +0.00027, +0.00011 |

Loudest moments. Check that each one sits on the picture event that causes it:

| Seconds | Frame | Shot | Momentary LUFS | Nearest cut |
|---|---|---|---|---|
| 15.20 | 364 | 04 04-title | -9.3 | +28 from the cut on 336 |
| 16.00 | 384 | 04 04-title | -9.5 | +48 from the cut on 336 |
| 11.50 | 276 | 03 03-skim | -10.3 | +60 from the cut on 216 |
| 10.30 | 247 | 03 03-skim | -10.6 | +31 from the cut on 216 |
| 12.30 | 295 | 03 03-skim | -11.1 | -41 from the cut on 336 |

![sound](sound.png)

## 3. Pictures to open

Open every one before scoring. Labels give shot, film frame and time.

- `sheet-overview.png`: stills of every shot: first, middle and last frame
- `sheet-cuts.png`: the frames either side of every cut; the yellow bar is the cut
- `flicker.png`: mean luma and shimmer for every frame, with the cuts
- `sound.png`: spectrogram and loudness on the film's time axis

A sheet is scaled down, so fine detail is lost. To look closely at one place:

```bash
python films/tools/contact_sheet.py renders/event-horizon/final/event-horizon-final.mp4 --at FRAME --crop 0.4,0.3,0.2,0.2 -o close.png
```

## 4. Scorecard: the judgments that need eyes

Score each line from 1 to 10 and name the evidence by shot and frame. 1 to 3: broken or missing. 4 to 5: reads, but looks like a test render. 6 to 7: competent, with visible faults. 8: good, a viewer would not stop on it. 9 to 10: you would put it next to the references. Score what the pictures show, not what the code intends.

| Category | Score | Evidence (shot, frame, what is seen) | Worst thing |
|---|---|---|---|
| Light | __ / 10 |  |  |
| Composition | __ / 10 |  |  |
| Motion | __ / 10 |  |  |
| Materials | __ / 10 |  |  |
| Sound | __ / 10 |  |  |
| Story clarity | __ / 10 |  |  |

**Light** (open sheet-overview). Is there a clear key direction, and do shadows fall where it says they should? Is the subject brighter or more contrasted than what surrounds it? Are blacks black and highlights held (see the luma and clipped columns)? Does the light match from shot to shot within a scene?

**Composition** (open sheet-overview). Is the subject where the eye lands, at a size that fits the shot's purpose? Is anything cut by the frame edge or hidden behind something? Is there depth: foreground, subject, background? Does screen direction hold across each cut (see the cut strips)?

**Motion** (open sheet-cuts). Across the first, middle and last still of a shot, does the camera move with a purpose and ease in and out? Do things have weight, or do they slide and pop? Do the frames either side of each cut differ enough to read as a cut and not as a jump? Check any luma jump, frozen run or flash frame listed above.

**Materials** (open a crop sheet). Zoom in before judging (contact_sheet.py --crop). Do surfaces tell metal from stone from skin, with detail at more than one scale? Is there noise, banding, shimmer or a crawling edge (see the shimmer column)? Do reflections and shadows touch the things that cast them?

**Sound** (open sound.png). Does each loud moment in the table sit on the frame of the picture event that causes it? Is there a bed under the events, or silence between them? Is the level steady from shot to shot, and does the film start and end cleanly? No picture can show timbre: say what the spectrogram suggests and mark the rest as unheard.

**Story clarity** (open sheet-overview). Cover the shot notes and describe each shot from its stills alone, then compare. Would a stranger know who or what to watch, what changes, and why the film ends where it does? Is every shot held long enough to read and no longer?

### Next step

1. Any measured fault in section 1 comes before every score.
2. Then the lowest score: name the one change that would raise it most, and make only that change.
3. Re-render only the shots it touches (`--shot N`), then prove the rest did not move: `python films/tools/review.py <folder> --against <previous folder> --changed N`.
4. Review again. Stop when section 1 is empty and no score is below 8, or when two rounds in a row raise nothing: then say plainly what is still weak.

Lowest score: ____  ·  Change to make: ____  ·  Shots to re-render: ____
