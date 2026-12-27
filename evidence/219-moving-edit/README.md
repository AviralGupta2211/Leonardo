# An edit behind a moving hand

[Issue 219](https://github.com/AviralGupta2211/Leonardo/issues/219) · [How to use it](../../previs/FORMATS.md) · [Tests](../../tests/test_moving_edit.py) · [What came before](../217-selective-edit/README.md)

"Change the mechanism behind the moving hand, but keep the hand, the camera and the strike."

**This is an editing test.** [scene.py](scene.py) draws flat layers so we can inject errors, see through the
foreground and compare every picture with a fresh build. The shot falls short of the earlier [Blender assembly](../44-forge/README.md).
[The next film](https://github.com/AviralGupta2211/Leonardo/issues/229) needs real geometry and a separate visual review.

Moving 22 cuts in the Signal 2 plan preserved **1,638 of 1,704** picture comparisons with camera motion tied
to the take, up from 412. The release replay on Mac measured **2.10× for the trim** and **2.51× for a moved contact**
including the separate judge. These numbers concern this synthetic shot on one machine. They give no speed estimate for Cycles.

![Seven pictures before and after, and what differs, three times as bright](before-after.jpg)

![What was made again, layer by layer](map.png)

## The camera belongs to the shot

A plan of format `previs-polish/2` names its cameras. Push-in, handheld path, shutter and seed run on the clock of the
take. A trim, a split, a repeat, a save or an undo does not touch them. `recut.py convert` turns an old plan into a new one and
leaves all 918 cameras of Signal 2 the same to the bit. Old plans work as before, on the clock of the piece.

[reach.py](reach.py) rolls each of 22 cuts by three frames and compares the source picture,
look, fade and camera settings in the plan. The same picture can enter more than one comparison.

| Signal 2, push-ins and handheld on | Pictures that stay |
|---|---|
| camera on the piece, as before | 412 of 1,704, 24% |
| camera on the take | 1,638 of 1,704, 96% |

The 66 changes are the three pictures at each cut that now use a different source frame.
At the first cut both pieces use `m01a.mp4`. The other 21 cuts switch takes. No comparison
changed solely because of the camera.

- Outside the approved stretch a move goes on, holds, or is fitted to the new cut, as the plan says.
- Jolts stay on their second of the film, or on a frame of the action.
- A test makes the pictures too: with a push-in and handheld on, two moved cuts make 6 of 96 pictures on the new
  clock and more than 80 on the old one.

## What each direction makes

At 958 × 410 the [lossless study](study.json) counts two things. **Made** counts new
pictures the editor builds while keeping work from all earlier directions. **Differ** counts
the pictures that changed between a clean build of the initial film and a clean build of the
requested edit. Work kept from an earlier edit can make the first count smaller than the second.
[judge.py](judge.py) reads both films with FFmpeg and OpenCV, checks the WAV samples and verifies
the time of every block of coded sound.

| Direction | First scene: made / differ | Second scene: made / differ | Strike at sample |
|---|---|---|---|
| Cut +3 | 3 / 3 | 3 / 3 | stays |
| Contact +3 | 52 / 52 | 62 / 61 | 216,000 to 222,000, and 202,000 to 208,000 |
| Another wheel while covered | 53 / 53 | 59 / 59 | stays |
| Another wheel for the whole shot | 126 / 130 | 130 / 133 | stays |
| A colder lamp | 123 / 123 | 135 / 135 | stays |
| Strike 4 dB quieter | 0 / 0, strike and mix remade | 0 / 0, strike and mix remade | stays |
| Undo | 0 / 0 | 0 / 0 | stays |

The numbers of the second scene were written down before anything was made faster, and nothing was tuned on it.
One of its 62 pictures was made for a change that is lost in the rounding to video colour.

- **Before, during and after the cover.** In the first scene the wheel is last seen in picture 76, covered from 77 to 91 and seen
  again in 92. With another wheel, 76 stays and 92 changes.
- **Its shadow shows first.** Picture 91 changes although the wheel is still covered, because its shadow already reaches past
  the hand. At 1920 × 822 the change starts in 92, as in the map above.
- **Protected pixels:** 17,839,582 and 14,567,751 in the pictures around the hand, compared before any coding. None changed. The hand and
  its shadow did not either.
- **The control of issue 217** still holds: six pictures, the click at sample 96,000, and at 102,000 with the contact.

**At 1920 × 822** the [original study](study-822.json) and the [release replay](mac-study-release.json)
agree. Three cells change from the smaller study. In scene one the concealed replacement makes
52 / 52 because the shadow stays behind the hand one picture longer. The whole-shot replacement
in that scene makes 126 / 129. In scene two, contact +3 makes 65 / 65. The second whole-shot
replacement still makes 130 / 133. Neither concealed replacement changed a protected pixel
in 71,896,440 and 58,710,201 comparisons respectively.

## Release verification on the Mac

[Lossless edits and fault controls](mac-study-release.json) · [Delivery timings and checks](mac-delivery-release.json) · [Release review](https://github.com/AviralGupta2211/Leonardo/issues/236)

A director should be able to undo the last sound layer and trust the movie and the mix beside it.
The [reviewed editor](https://github.com/AviralGupta2211/Leonardo/commit/cb7331815af3e23fde0f9d84e3363a633b9c824d) retires a previous WAV only when it still
matches its delivery record. It rolls that change back with the rest of the delivery on failure.
It also checks the bytes behind every source frame the edit needs, even on an audio-only change.
A stored receipt connects those bytes to the decoded RGB size and pixel hash. A cold seek in
synchronized MOV footage preserves the native frame sequence, including genuine holds.

Five regression cases failed on the [preceding revision](https://github.com/AviralGupta2211/Leonardo/commit/a74825c27842c12d3380a40307ce187955616d71).
The [tests](../../tests/test_moving_edit.py) cover 24 and 24000/1001 fps, missing and replaced
inputs with and without coded parts, WAV removal and undo, and interruptions during publication.
The [format notes](../../previs/FORMATS.md) explain the output directory and recovery rules.

Both 1920 × 822 scenes reproduced all eight lossless edit results. The study now fails if a
protected pixel, the foreground or its shadow changes, a wheel is revealed at the wrong boundary,
or either check misses one of the eight timing and stream faults. Across both scenes all 36
faults were rejected and all repairs passed. The stores detected 156 and 155 corrupt
entries, including verification receipts. In each scene the first repair restored 79 entries
byte for byte. That is the JSON count `as_before_after_one_run`. Comparing the retained
`faults/damage` and `faults/desk` folders showed two more valid records per scene with the
same payload and a different order of hidden layer names. The remaining 75 and 74 entries
still had the planted bit flip. The editor repairs them when an edit needs them.

The 1920 × 822 lossless and fault trials ran on tree
`cf3ddd2c42eaab00707387671c2905fab393e1ec`. Review caught a problem with the first acceptance rule.
At 958 × 410, three shadow pixels can change on frame 91 while the hand still covers the wheel.
The corrected check redraws the hand and compares composites without the wheel to identify
visible shadows or reflections. Only the post-check and its tests changed. The final check
re-evaluated the full-size observations and reproduced the same result file byte for byte.
A fresh 958 × 410 run also passed both scenes and the shadow case.

The timed integration with [main](https://github.com/AviralGupta2211/Leonardo/commit/41f39135f0a0970cec5346a54ec8888065c08a99) had tree
`68a70edfe2c69128c7cd328c43f5cba94d51c3f9`. All 60 deliveries passed in three rounds with rotated order.
Times include an independent decode of the delivered movie and checks of the pictures, cues,
timestamps, PCM samples and coded audio. Each cell gives median seconds and range at CRF 16.
Speedups use the unrounded medians of the fastest correct earlier method and the new method.

| Edit | Clean | Pieces | Reuse | Parts | Speedup |
|---|---|---|---|---|---|
| Initial film | 54.6 (53.0–54.7) | 53.1 (52.2–53.3) | 55.5 (54.8–56.8) | 33.8 (33.5–33.9) | 1.57× vs pieces |
| Cut +3 | 53.3 (52.7–54.3) | 40.5 (40.1–42.7) | 21.6 (21.5–21.6) | 10.3 (10.2–10.3) | 2.10× vs reuse |
| Undo | 55.4 (54.8–55.5) | 15.0 (14.9–15.0) | 14.0 (14.0–14.1) | 8.2 (8.2–8.3) | 1.71× vs reuse |
| Contact +3 | 53.5 (53.0–54.6) | 53.0 (51.5–53.2) | 46.4 (44.2–47.5) | 18.5 (18.3–18.6) | 2.51× vs reuse |
| Wheel behind hand | 55.1 (53.4–57.3) | 52.3 (52.2–55.1) | 44.2 (43.7–45.1) | 17.5 (17.3–17.7) | 2.53× vs reuse |

The 60 trials took 2,269.0 s, including a median of 6.0 s per verification.
Preparing the ten references took a separate 371.9 s. All ten movie hashes and all ten
WAV hashes matched the protected-save trial below. No edit needed manual intervention.
The same machine, software, rotation and measurement methods apply to both trials.

After five deliveries the median finishing footprint fell from 1,320.0 to 595.1 MB
(54.9% less). Counting the source takes and layers gives 1,552.0 and 1,256.9 MB
(19.0% less). Sampled peak memory for the trim was 2,931 MB with reuse and
1,062 MB with parts. Measure a production shot separately before choosing a method.

The [previous release review](https://github.com/AviralGupta2211/Leonardo/pull/235) repaired source aliasing, invalid picture sizes,
fades, rebased audio paths, interrupted publication and fractional video delays. Its
[lossless study](https://github.com/AviralGupta2211/Leonardo/blob/a74825c27842c12d3380a40307ce187955616d71/evidence/219-moving-edit/mac-study-release.json) and [timings](https://github.com/AviralGupta2211/Leonardo/blob/a74825c27842c12d3380a40307ce187955616d71/evidence/219-moving-edit/mac-delivery-release.json)
measured 2.11× for the trim, 2.54× for moved contact and 2.71× for the concealed replacement.
Those measurements predate the final source checks and WAV retirement.

## Earlier verified delivery on the Mac

[Raw timings and checks](mac-delivery.json) · [Original edit study](study-822.json) · [Full-size replay and fault controls](mac-study-822.json)

All 16 full-size edit cases agreed with fresh lossless builds. On the original submission, a separate Mac run
reproduced [the published JSON byte for byte](https://github.com/AviralGupta2211/Leonardo/issues/219#issuecomment-8116800187). Across the two concealed wheel replacements,
zero of 71,896,440 and 58,710,201 protected pixel comparisons changed. This tests preservation of the foreground and its shadow.
At 1920 × 822 the checks caught all 17 deliberate errors in each scene. Each repaired film passed.
The store detected 140 of 140 damaged entries in the first scene and 139 of 139 in the second.
One run rebuilt 53 and 46 entries respectively. Unused entries stayed damaged until requested.

Three rounds used [the editor with protected saves](https://github.com/AviralGupta2211/Leonardo/commit/611c9498fba618531110e1da6505615c13d7b9da) with the
[revised driver](bench.py), matching inputs, creative settings, 1920 × 822 resolution and CRF 16. The Mac ran x86-64 Python 3.11.4 and FFmpeg 9.1
on Apple silicon with 12 logical CPUs. Each round started with empty stores and rotated the order of the four
methods. The table gives seconds from starting an edit through the independent check, with median and range.
Ratios use unrounded medians and the fastest correct earlier method in each row.

| Direction | Clean | Pieces | Reuse | Parts | Speedup |
|---|---|---|---|---|---|
| Initial film | 58.3 (55.8–58.8) | 58.0 (57.7–58.1) | 60.0 (57.6–60.0) | 33.6 (33.4–34.5) | 1.73× vs pieces |
| Cut +3 | 57.0 (55.9–59.2) | 40.3 (40.2–40.6) | 21.4 (21.4–21.5) | 10.2 (10.2–10.2) | 2.10× vs reuse |
| Undo | 57.0 (57.0–59.6) | 14.9 (14.9–14.9) | 14.0 (14.0–14.0) | 8.1 (8.1–8.2) | 1.72× vs reuse |
| Contact +3 | 58.4 (58.0–59.6) | 55.7 (55.6–57.5) | 49.3 (49.2–51.9) | 18.2 (18.1–18.3) | 2.70× vs reuse |
| Wheel behind hand | 59.2 (56.8–59.9) | 55.8 (55.4–56.5) | 48.0 (47.6–50.5) | 17.3 (17.2–17.3) | 2.78× vs reuse |

All **60 of 60** delivered films passed. Building ten reference exports once took 386.5 s of editor time.
The 60 trials took 2390.2 s in total. Each includes its own verification of the delivered film against
a frozen reference, with a median verification cost of 6 s across trials. No manual intervention was needed
between edits. Reference preparation and benchmark bookkeeping are outside each trial.

The judge uses FFmpeg and OpenCV on both films and checks picture times, PCM, coded sound and cue timing.
The three older paths share an empty-store reference. Segmented H.264 changes the encoded pixels,
so parts use their own empty-store reference. The independent lossless study above compares the two paths
before lossy encoding. A matching compressed film alone cannot establish source quality.

In every round, parts made three pictures for the trim and coded a 12-picture segment.
The moved contact and the wheel change each made 52 pictures and coded 60. Undo made and coded zero.
The trim and wheel change reused all audio. Moving the contact rebuilt the strike and the levelled mix.

After all five directions, median finishing storage fell from 1320.0 MB with reuse to 595.1 MB with parts
(54.9% less). Including takes and layers, totals were 1552.0 and 1256.9 MB (19.0% less).
For the trim, sampled peak memory was 3003 MB with reuse and 1062 MB with parts.
This is summed resident memory for the driver and descendants at 0.4 s intervals. It may count shared pages
more than once and miss brief peaks. Compare only within this run.

A [separate three-round trial](mac-delivery-initial.json) on [the earlier editor](https://github.com/AviralGupta2211/Leonardo/commit/4f862bac412256d5e9795641215f67313e2d8eb8)
preceded the final save protections. All 60 deliveries passed there too. The earlier ratios were 2.10× for the trim,
2.81× for the contact and 3.03× for the wheel revision. The table above uses only the later trial.
The ten reference movies and their WAVs had the same hashes in both campaigns. The two complete
lossless studies also produced identical JSON.

The original timing driver missed a deliberately faulty third-round result. It could also accept stale work counts.
The [updated driver](bench.py) checks every export and stops accepting old reports. It saves partial results,
records failed stages, and withholds speed comparisons for failed edits. An editor failure, a missing second report and
a judge crash are covered in [the regression tests](../../tests/test_moving_edit.py).

## Original Linux timing, editor checks only

1920 × 822, `crf` 16, four processor cores, seconds. Median and range of three rounds, one after the other, in an
order that turns. From the direction to a film checked by its own tool. "Reuse" is issue 217, the fastest correct way before.

| Direction | Clean | Pieces kept | Reuse | `--parts` | Faster than reuse, each round |
|---|---|---|---|---|---|
| First film | 84.2 (81.1–86.2) | 84.1 (82.1–88.3) | 83.1 (78.6–84.6) | 76.2 (69.6–78.2) | 1.0, 1.1, 1.2 |
| Cut +3 | 81.7 (81.6–82.1) | 54.8 (54.3–55.1) | 27.8 (27.0–28.7) | **5.9 (5.8–6.0)** | 4.7, 4.9, 4.7 |
| Undo | 86.3 (79.9–86.6) | 12.9 (12.5–13.2) | 11.5 (11.4–11.8) | **3.0 (2.9–3.0)** | 4.1, 3.9, 3.8 |
| Contact +3 | 80.0 (75.6–82.3) | 77.6 (74.0–79.9) | 66.3 (60.8–67.5) | **24.2 (22.5–24.3)** | 2.7, 2.7, 2.8 |
| Another wheel while covered | 77.0 (73.7–82.0) | 74.0 (71.1–75.3) | 62.7 (61.2–63.5) | **22.1 (20.4–23.2)** | 2.7, 3.0, 2.9 |

A separate check took roughly 7 s per film. This older table excludes it. The segmented path was only checked
against a fresh export in round one. For the last two rows part of the gain is in drawing. The earlier methods
redraw the takes in full. The `--parts` run only redraws changed layers. No step was done by hand.

**Memory** at its peak: 597 MB in place of 1,658 MB for the trim. For the first film it is **higher**, 1,961 MB
in place of 1,801 MB.

**Disk**, after the same five films:

| MB | Reuse | `--parts` |
|---|---|---|
| Finished pictures, sounds and coded film | 1,320 | 595, 55% less |
| Takes and layers | 232 | 662 |
| Together | 1,552 | 1,257, 19% less |

The finishing store shrinks by more than half. The kept layers of a drawn shot take back most of that.
A film made from video takes has no such layers.

## Where it comes from

A trim with `--reuse` was nearly all coding (11.9 of 29.6 s of work in one process) and checking what was coded (10.2 s). So the
film is now cut into parts of at most 12 pictures, and only the parts near an edit are coded and checked. The
finished file is still decoded once in full. Each idea alone, median of three trims:

| Variant | First film, s | Trim, s | Kept, MB |
|---|---|---|---|
| Issue 217 | 54.7 | 27.1 | 861 |
| Only packed pictures | 58.6 | 29.9 | 462 |
| Only parts of 12 | 44.2 | 5.3 | 757 |
| **Both, parts of 12** | 44.5 | 5.5 | 358 |
| Both, parts of 6 | 42.9 | 5.5 | 353 |
| Both, parts of 24 | 51.2 | 6.6 | 368 |
| Both, but no pictures kept | 44.9 | 13.6 | 37 |

Parts bring the speed, packing brings the space. By itself packing makes a trim slower. Each variant ran once, so
differences under a second mean nothing. [ablate.json](ablate.json) also compares five ways to pack: WebP is smaller and takes 18 times as long.

## Faults that must be refused

The release study plants eighteen faults in each scene. It checks that every fault is caught and verifies each repair in the same folder.
For the two faults that both films share, the reference is made from nothing again too.

| Refused by | Faults |
|---|---|
| The judge | a stale camera, a hand that lets the wheel through, a stale shadow, a strike one sample late and one picture late, an altered picture read without its seal |
| Both the judge and the editor | Half a frame of delay from packet 70 onward, a single picture two fifths of a frame late, no sound, no pictures, one picture missing, sound that starts one picture late, a gap in the sound of one picture and of one sample |
| The judge, although both films are the same | the same silent film twice, the same late sound twice |
| The last check of the tool | a part in the place of another. No film is handed out, the old one stays |
| The seals of the store | damaged entries |

In the smaller study, one bit was flipped in 140 entries in each scene, and every one was noticed. One run makes the film right and brings back the 46
entries that it needs. That number depends on the machine and the size: it was 50 of 142 in the replay on a Mac. The others stay damaged until something asks for them, and are made again then.

## Do it again

```sh
pip install -e '.[dev,film]'      # ffmpeg is needed too
python evidence/219-moving-edit/study.py output/study        # directions and faults, both scenes
python evidence/219-moving-edit/study.py output/large --height 822  # both scenes, edits and faults
python evidence/219-moving-edit/bench.py output/bench --height 822 --rounds 3  # one machine, no competing jobs
python evidence/219-moving-edit/ablate.py output/ablate      # each idea alone
python evidence/219-moving-edit/show.py output/show          # the pictures above and both films in one
```

`study.py` stops with an error if anything is not as it should be. The recipe to direct is `RECIPE` in
[scene.py](scene.py). Raw results: [study.json](study.json), [bench.json](bench.json), [ablate.json](ablate.json), [reach.json](reach.json).

**To go back**, keep the old plan and leave out `--parts`. The `convert` command writes a separate file.
For fresh plans and generated shots, use a destination on a filesystem that supports hard links.
For the original timing protocol, use [the historical driver](https://github.com/AviralGupta2211/Leonardo/blob/49a774e6d456519f7815fd5b51faac5dd56b1205/evidence/219-moving-edit/bench.py) in its own checkout.

## What went wrong on the way

- **A slowed shot depended on its trim.** Half frames were rounded to the even number, counted from the cut. They are now
  rounded on the clock of the camera. Random edits in a test found it.
- **The limit on disk space was not a limit.** Sounds were not counted at first. The order in which old entries go was written again.
- **A planted fault was not planted.** After a shortcut for whole moments the stale shadow never got into the store, so there was nothing to refuse.
  It now goes into both names.
- **A comparison compared nothing.** In the first run of `ablate.py` the choice not to pack did not reach the tools, and two rows were
  wrong. The script now stops if packed and unpacked stores are alike.
- **The judge did not look at when the sound is played.** A film with all its samples right and a gap of one picture in the time stamps
  passed, and the last check of the tool let it pass too. The independent review of the pull request found it. Both now refuse a
  slip of one sample. Both scenes were compared again afterwards. The Linux timing predates that repair. The Mac timings above include it.
- **Some results were stated, not measured.** The repair of damaged entries and of files spoiled at the end was one of them. All are
  measured now, and the claim about damaged entries got smaller.
- **Better packing was too slow.** A median predictor made pictures 8% smaller and could not be undone fast enough.
- The timing was started again after that shortcut. In the round before it a trim took 8.8 s.

## Limits

- One synthetic shot in two variants, six seconds each. The signs of a real take, such as noise and blur over an edge, are not in it.
- The hand is a layer of its own here. In a filmed or generated take somebody has to cut it out first. This work does not.
- **The coded film is not the one that polish.py makes without `--parts`.** The pictures before coding are the same.
- An edit that changes light everywhere makes everything it lights again. There is no gain for that part.
- The editor and the original judge share an author. Independent replay found timing and reporting defects.
  The corrections here apply to this synthetic case. Transfer to a production shot remains open.
- The store is meant for one machine. OpenCV may round differently on another processor.
