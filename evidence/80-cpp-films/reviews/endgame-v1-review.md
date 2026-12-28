This is the first version of the film, the one that was turned down, judged by the review as it is today. The video file is not in the repository.

# Review of endgame (final)

`renders/_scratch/endgame-v1/final/endgame-final.mp4`: 1920x804, 24 fps, 240 frames, 10.00 s, 3 shots.

## 1. Measured faults: fix these first

- **flicker: shot 01 01-quiet: one part of the picture shimmers 4.66 8-bit steps on average through the shot, column 2 of 8 and row 3 of 3 from the top left (limit 4); look at it at full size**
- **flicker: shot 02 02-the-move: one part of the picture shimmers 4.64 8-bit steps on average through the shot, column 3 of 8 and row 3 of 3 from the top left (limit 4); look at it at full size**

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
| frame count | 240 | 240 | ok |
| colour primaries | bt709 | bt709 | ok |
| transfer function | bt709 | bt709 | ok |
| colour matrix | bt709 | bt709 | ok |
| colour range | tv | tv | ok |
| moov atom at front | yes | yes | ok |
| audio stream | present | present | ok |
| audio codec | aac | aac | ok |
| sample rate | 48000 | 48000 | ok |
| channels | 2 |  |  |
| sound minus picture | +0.0000 s (picture 10.0000, sound 10.0000) | within 0.0417 s | ok |
| sound start minus picture start | +0.0000 s | within 0.0417 s | ok |
| length | 10.000 s |  |  |
| file size | 39374864 bytes (31.50 Mbit/s overall) |  |  |

### Shots

| Shot | Frames | Seconds | Shot file | Luma mean (range), encoded | Clipped white, worst frame | Shimmer | Render s per frame | Largest on screen, at most | Shot note |
|---|---|---|---|---|---|---|---|---|---|
| 01 01-quiet | 0-77 | 3.25 | ok | 0.283 (0.127 to 0.295) | 0.00% | 2.10 | 6.10 | table 19.1%, frame 15.5%, tiles-dark 9.6%, tiles-light 8.9% | Close on the glass king, left third. Slow truck and push. Pawns, the far board and the lamps melt behind. |
| 02 02-the-move | 78-155 | 3.25 | ok | 0.290 (0.288 to 0.295) | 0.06% | 2.17 | 5.26 | table 23.9%, tiles-dark 10.0%, frame 9.1%, tiles-light 9.1% | Along the back rank. The brass queen glides in behind the glass king and stops; focus racks from king to queen. |
| 03 03-resign | 156-239 | 3.50 | ok | 0.188 (0.035 to 0.216) | 0.00% | 1.75 | 5.62 | table 26.8%, frame 16.5%, tiles-dark 6.5%, tiles-light 6.1% | King and queen on the same rank. The king is tipped, falls toward the corner, rocks and rests. Slow push-in. |

Luma is 0 to 1 on the encoded picture. Clipped white, render time and what is on screen come from the renderer's metrics files; a dash means there were none.

### Cuts (cuts.py)

| Listed on frame | Seconds | Into shot | Found on frame | Offset | Status | Change across it (0 to 1) |
|---|---|---|---|---|---|---|
| 78 | 3.250 | 02 02-the-move | 78 | +0 | found | 0.187 |
| 156 | 6.500 | 03 03-resign | 156 | +0 | found | 0.219 |

- Abrupt changes the timeline does not list: none
- Black frames: none
- Frozen runs (the picture does not change): none
- Flash frames: none

### Picture stability (flicker.py)

| Shot | Mean luma range | Pump | Shimmer mean | Shimmer p95 | Worst frame | Worst patch | Area measured |
|---|---|---|---|---|---|---|---|
| 01 01-quiet | 0.127 to 0.295 | 0.0002 | 2.10 | 2.30 | 72 | 4.66 (column 2, row 3) | 61% |
| 02 02-the-move | 0.288 to 0.295 | 0.0004 | 2.17 | 2.23 | 122 | 4.64 (column 3, row 3) | 72% |
| 03 03-resign | 0.035 to 0.216 | 0.0005 | 1.75 | 2.00 | 192 | 2.85 (column 6, row 3) | 73% |

- Luma jumps inside a shot: none
- Shimmer is in 8-bit steps, measured where the picture holds still; grain reads as shimmer too, so compare shots with each other.
- Worst patch: the picture is cut into 8 columns and 3 rows, counted from the top left, and each patch is averaged over the shot. A subject that boils in front of a quiet background shows here and not in the mean. Open that part of a few frames at full size before trusting either number.

![flicker](flicker.png)

### Sound (sound.py)

| Measure | Value |
|---|---|
| Stream | aac, 48000 Hz, 2 channels |
| Integrated loudness | -14.0 LUFS |
| Loudness range | 4.4 LU |
| True peak | -1.1 dBTP |
| Silence at head / tail | 0.05 s / 0.11 s |
| Clipped samples | 0 |
| DC offset per channel | +0.00001, -0.00001 |

Loudest moments. Check that each one sits on the picture event that causes it:

| Seconds | Frame | Shot | Momentary LUFS | Nearest cut |
|---|---|---|---|---|
| 8.30 | 199 | 03 03-resign | -9.0 | +43 from the cut on 156 |
| 5.30 | 127 | 02 02-the-move | -9.4 | -29 from the cut on 156 |
| 6.10 | 146 | 02 02-the-move | -11.7 | -10 from the cut on 156 |
| 4.50 | 108 | 02 02-the-move | -11.8 | +30 from the cut on 78 |
| 3.40 | 81 | 02 02-the-move | -14.3 | +3 from the cut on 78 |

![sound](sound.png)

## 3. Pictures to open

Open every one before scoring. Labels give shot, film frame and time.

- `sheet-overview.png`: stills of every shot: first, middle and last frame
- `sheet-cuts.png`: the frames either side of every cut; the yellow bar is the cut
- `flicker.png`: mean luma and shimmer for every frame, with the cuts
- `sound.png`: spectrogram and loudness on the film's time axis

A sheet is scaled down, so fine detail is lost. To look closely at one place:

```bash
python films/tools/contact_sheet.py renders/_scratch/endgame-v1/final/endgame-final.mp4 --at FRAME --crop 0.4,0.3,0.2,0.2 -o close.png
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
