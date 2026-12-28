# Review of break (final)

`renders/break/final/break-final.mp4`: 1920x804, 24 fps, 240 frames, 10.00 s, 4 shots.

## 1. Measured faults: fix these first

- **flicker: shot 03 03-fall: shimmer 4.28 8-bit steps on average, worst on frame 137 (limit 3)**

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
| file size | 30975032 bytes (24.78 Mbit/s overall) |  |  |

### Shots

| Shot | Frames | Seconds | Shot file | Luma mean (range), encoded | Clipped white, worst frame | Shimmer | Render s per frame | Largest on screen, at most | Shot note |
|---|---|---|---|---|---|---|---|---|---|
| 01 01-swing | 0-53 | 2.25 | ok | 0.421 (0.220 to 0.513) | 0.00% | 1.98 | 6.66 | wall 29.6%, ground 18.3%, mill 10.3%, loose 9.6% | Wide, low, into the light, from the wall's shadow. The camera finds the ball at the top of its back swing and follows it down onto the wall. Cut on the touch. |
| 02 02-hit | 54-131 | 3.25 | ok | 0.263 (0.234 to 0.284) | 0.00% | 3.00 | 43.84 | loose 85.4%, wall 15.2%, ball 14.6%, mill 3.4% | One eighth speed, close and square to the sunlit face: ten frames of standing brickwork, then the joints open, it bursts and the ball comes through. Focus comes forward with the debris. |
| 03 03-fall | 132-179 | 2.00 | ok | 0.298 (0.266 to 0.325) | 0.00% | 4.28 | 52.42 | loose 57.8%, wall 55.9%, ball 8.0%, chips 0.8% | Half speed, medium, from the ground on the rubble side with the sun behind us. The ball swings out overhead; what stood over the hole lets go and the camera tilts down with it into its own dust. |
| 04 04-breach | 180-239 | 2.50 | ok | 0.268 (0.116 to 0.296) | 0.02% | 1.40 | 11.41 | wall 40.5%, mill 18.2%, ball 6.3%, loose 6.1% | Real time, wide, the first axis again. The sun stands in the breach and its light comes through the dust; the ball swings back through its own hole and across the sun. |

Luma is 0 to 1 on the encoded picture. Clipped white, render time and what is on screen come from the renderer's metrics files; a dash means there were none.

### Cuts (cuts.py)

| Listed on frame | Seconds | Into shot | Found on frame | Offset | Status | Change across it (0 to 1) |
|---|---|---|---|---|---|---|
| 54 | 2.250 | 02 02-hit | 54 | +0 | found | 0.237 |
| 132 | 5.500 | 03 03-fall | 132 | +0 | found | 0.146 |
| 180 | 7.500 | 04 04-breach | 180 | +0 | found | 0.165 |

- Abrupt changes the timeline does not list: none
- Black frames: none
- Frozen runs (the picture does not change): none
- Flash frames: none

### Picture stability (flicker.py)

| Shot | Mean luma range | Pump | Shimmer mean | Shimmer p95 | Worst frame | Worst patch | Area measured |
|---|---|---|---|---|---|---|---|
| 01 01-swing | 0.220 to 0.513 | 0.0008 | 1.98 | 2.32 | 50 | 2.37 (column 6, row 3) | 58% |
| 02 02-hit | 0.234 to 0.284 | 0.0008 | 3.00 | 5.32 | 66 | 3.34 (column 8, row 1) | 36% |
| 03 03-fall | 0.266 to 0.325 | 0.0010 | 4.28 | 5.45 | 137 | 6.33 (column 7, row 2) | 23% |
| 04 04-breach | 0.116 to 0.296 | 0.0011 | 1.40 | 1.56 | 192 | 1.80 (column 2, row 2) | 80% |

- Luma jumps inside a shot: none
- Shimmer is in 8-bit steps, measured where the picture holds still; grain reads as shimmer too, so compare shots with each other.
- Worst patch: the picture is cut into 8 columns and 3 rows, counted from the top left, and each patch is averaged over the shot. A subject that boils in front of a quiet background shows here and not in the mean. Open that part of a few frames at full size before trusting either number.

![flicker](flicker.png)

### Sound (sound.py)

| Measure | Value |
|---|---|
| Stream | aac, 48000 Hz, 2 channels |
| Integrated loudness | -14.1 LUFS |
| Loudness range | 2.5 LU |
| True peak | -1.4 dBTP |
| Silence at head / tail | 0.15 s / 0.11 s |
| Clipped samples | 0 |
| DC offset per channel | +0.00004, -0.00000 |

Loudest moments. Check that each one sits on the picture event that causes it:

| Seconds | Frame | Shot | Momentary LUFS | Nearest cut |
|---|---|---|---|---|
| 3.10 | 74 | 02 02-hit | -9.7 | +20 from the cut on 54 |
| 7.30 | 175 | 03 03-fall | -11.4 | -5 from the cut on 180 |
| 6.50 | 156 | 03 03-fall | -12.0 | +24 from the cut on 132 |
| 3.90 | 93 | 02 02-hit | -13.8 | +39 from the cut on 54 |
| 5.70 | 136 | 03 03-fall | -14.3 | +4 from the cut on 132 |

![sound](sound.png)

## 3. Pictures to open

Open every one before scoring. Labels give shot, film frame and time.

- `sheet-overview.png`: stills of every shot: first, middle and last frame
- `sheet-cuts.png`: the frames either side of every cut; the yellow bar is the cut
- `flicker.png`: mean luma and shimmer for every frame, with the cuts
- `sound.png`: spectrogram and loudness on the film's time axis

A sheet is scaled down, so fine detail is lost. To look closely at one place:

```bash
python films/tools/contact_sheet.py renders/break/final/break-final.mp4 --at FRAME --crop 0.4,0.3,0.2,0.2 -o close.png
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
