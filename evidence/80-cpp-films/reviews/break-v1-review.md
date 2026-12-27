This is the first version of the film, the one that was turned down, judged by the review as it is today. The video file is not in the repository.

# Review of break (final)

`renders/_scratch/break-v1/final/break-final.mp4`: 1920x804, 24 fps, 240 frames, 10.00 s, 4 shots.

## 1. Measured faults: fix these first

- **flicker: shot 02 02-hit: one part of the picture shimmers 4.16 8-bit steps on average through the shot, column 4 of 8 and row 1 of 3 from the top left (limit 4); look at it at full size**
- **flicker: shot 03 03-fall: one part of the picture shimmers 4.46 8-bit steps on average through the shot, column 2 of 8 and row 3 of 3 from the top left (limit 4); look at it at full size**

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
| file size | 34039254 bytes (27.23 Mbit/s overall) |  |  |

### Shots

| Shot | Frames | Seconds | Shot file | Luma mean (range), encoded | Clipped white, worst frame | Shimmer | Render s per frame | Largest on screen, at most | Shot note |
|---|---|---|---|---|---|---|---|---|---|
| 01 01-swing | 0-53 | 2.25 | ok | 0.556 (0.265 to 0.599) | 0.00% | 1.66 | 4.47 | ground 20.7%, bricks 12.1%, ball 1.3%, rigging 0.2% | Wide, low, backlit. The wall stands between us and the sun; the ball tops its back swing on the left and falls toward it. Slow push. |
| 02 02-hit | 54-125 | 3.00 | ok | 0.298 (0.266 to 0.351) | 0.00% | 2.60 | 11.53 | bricks 70.7%, ball 8.9%, ground 8.0%, rigging 0.6% | Quarter speed, far side, low: six frames of a still sunlit wall, then the ball comes through it left to right. The camera creeps in and follows it out. |
| 03 03-fall | 126-173 | 2.00 | ok | 0.208 (0.188 to 0.221) | 0.00% | 2.06 | 11.55 | ground 75.2%, bricks 25.8%, ball 5.1%, rigging 1.3% | Half speed, straight down from under the jib. Bricks fan across the slabs and land with their long shadows; the ball rises toward the lens. Slow descent, slow roll. |
| 04 04-breach | 174-239 | 2.75 | ok | 0.597 (0.255 to 0.651) | 0.00% | 1.61 | 4.78 | bricks 21.3%, ground 13.3%, ball 4.6%, rigging 0.4% | Real time, the first axis again. The sun stands in the breach; the last bricks settle; the ball swings back through its own hole and up over us. |

Luma is 0 to 1 on the encoded picture. Clipped white, render time and what is on screen come from the renderer's metrics files; a dash means there were none.

### Cuts (cuts.py)

| Listed on frame | Seconds | Into shot | Found on frame | Offset | Status | Change across it (0 to 1) |
|---|---|---|---|---|---|---|
| 54 | 2.250 | 02 02-hit | 54 | +0 | found | 0.301 |
| 126 | 5.250 | 03 03-fall | 126 | +0 | found | 0.141 |
| 174 | 7.250 | 04 04-breach | 174 | +0 | found | 0.428 |

- Abrupt changes the timeline does not list: none
- Black frames: none
- Frozen runs (the picture does not change): none
- Flash frames: none

### Picture stability (flicker.py)

| Shot | Mean luma range | Pump | Shimmer mean | Shimmer p95 | Worst frame | Worst patch | Area measured |
|---|---|---|---|---|---|---|---|
| 01 01-swing | 0.265 to 0.599 | 0.0003 | 1.66 | 1.93 | 12 | 2.61 (column 2, row 3) | 74% |
| 02 02-hit | 0.266 to 0.351 | 0.0003 | 2.60 | 2.92 | 109 | 4.16 (column 4, row 1) | 50% |
| 03 03-fall | 0.188 to 0.221 | 0.0002 | 2.06 | 2.25 | 144 | 4.46 (column 2, row 3) | 64% |
| 04 04-breach | 0.255 to 0.651 | 0.0009 | 1.61 | 1.91 | 227 | 2.49 (column 1, row 3) | 68% |

- Luma jumps inside a shot: none
- Shimmer is in 8-bit steps, measured where the picture holds still; grain reads as shimmer too, so compare shots with each other.
- Worst patch: the picture is cut into 8 columns and 3 rows, counted from the top left, and each patch is averaged over the shot. A subject that boils in front of a quiet background shows here and not in the mean. Open that part of a few frames at full size before trusting either number.

![flicker](flicker.png)

### Sound (sound.py)

| Measure | Value |
|---|---|
| Stream | aac, 48000 Hz, 2 channels |
| Integrated loudness | -14.1 LUFS |
| Loudness range | 5.2 LU |
| True peak | -1.0 dBTP |
| Silence at head / tail | 0.15 s / 0.12 s |
| Clipped samples | 0 |
| DC offset per channel | +0.00001, -0.00010 |

Loudest moments. Check that each one sits on the picture event that causes it:

| Seconds | Frame | Shot | Momentary LUFS | Nearest cut |
|---|---|---|---|---|
| 2.70 | 64 | 02 02-hit | -8.5 | +10 from the cut on 54 |
| 3.50 | 84 | 02 02-hit | -10.1 | +30 from the cut on 54 |
| 7.50 | 180 | 04 04-breach | -10.6 | +6 from the cut on 174 |
| 8.70 | 208 | 04 04-breach | -14.4 | +34 from the cut on 174 |
| 4.30 | 103 | 02 02-hit | -14.9 | -23 from the cut on 126 |

![sound](sound.png)

## 3. Pictures to open

Open every one before scoring. Labels give shot, film frame and time.

- `sheet-overview.png`: stills of every shot: first, middle and last frame
- `sheet-cuts.png`: the frames either side of every cut; the yellow bar is the cut
- `flicker.png`: mean luma and shimmer for every frame, with the cuts
- `sound.png`: spectrogram and loudness on the film's time axis

A sheet is scaled down, so fine detail is lost. To look closely at one place:

```bash
python films/tools/contact_sheet.py renders/_scratch/break-v1/final/break-final.mp4 --at FRAME --crop 0.4,0.3,0.2,0.2 -o close.png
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
