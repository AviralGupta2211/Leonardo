# An edit behind a moving hand

[Issue 219](https://github.com/AviralGupta2211/Leonardo/issues/219) · [How to use it](../../previs/FORMATS.md) · [Tests](../../tests/test_moving_edit.py) · [What came before](../217-selective-edit/README.md)

"Change the mechanism behind the moving hand, but keep the hand, the camera and the strike."

A trim of the test film takes **5.9 s in place of 27.8 s**, and a moved contact 24.2 s in place of 66.3 s. The camera of a shot
stays with the shot when a cut moves, with push-ins and handheld on: in the plan of Signal 2, **1,638 of 1,704** pictures
stay, 96% in place of 24%. In both test scenes the films match a clean rebuild in every picture and every sample.

The shot is synthetic, drawn by [scene.py](scene.py). Nothing in it is filmed. No generated or filmed take was timed.

![Seven pictures before and after, and what differs, three times as bright](before-after.jpg)

![What was made again, layer by layer](map.png)

## The camera belongs to the shot

A plan of format `previs-polish/2` names its cameras. Push-in, handheld path, shutter and seed run on the clock of the
take. A trim, a split, a repeat, a save or an undo does not touch them. `recut.py convert` turns an old plan into a new one and
leaves all 918 cameras of Signal 2 the same to the bit. Old plans work as before, on the clock of the piece.

[reach.py](reach.py) moves each of the 22 cuts between takes by three frames. It is a count on the plan, not on pictures.

| Signal 2, push-ins and handheld on | Pictures that stay |
|---|---|
| camera on the piece, as before | 412 of 1,704, 24% |
| camera on the take | 1,638 of 1,704, 96% |

The 66 that change are the three pictures at each cut that now show the other take. No other cause is left.

- Outside the approved stretch a move goes on, holds, or is fitted to the new cut, as the plan says.
- Jolts stay on their second of the film, or on a frame of the action.
- A test makes the pictures too: with a push-in and handheld on, two moved cuts make 6 of 96 pictures on the new
  clock and more than 80 on the old one.

## What each direction makes

958 × 410, lossless. The clean film is drawn by a plain path without a store. [judge.py](judge.py) reads both
films with ffmpeg and with OpenCV, reads the WAV by hand, and checks when every block of the coded sound is played. "Differ" is counted between the two clean films.

| Direction | First scene: made / differ | Second scene: made / differ | Strike at sample |
|---|---|---|---|
| Cut +3 | 3 / 3 | 3 / 3 | stays |
| Contact +3 | 52 / 52 | 62 / 61 | 216,000 to 222,000, and 202,000 to 208,000 |
| Another wheel while covered | 53 / 53 | 59 / 59 | stays |
| Another wheel for the whole shot | 126 / 126 | 130 / 130 | stays |
| A colder lamp | 123 / 123 | 135 / 135 | stays |
| Strike 4 dB quieter | 0 / 0 and 2 sound layers | 0 / 0 and 2 sound layers | stays |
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

**At 1920 × 822** all of it is right as well, in both scenes. Two counts differ: another wheel while covered makes 52 / 52 in the first scene,
because the shadow stays behind the hand one picture longer, and contact +3 makes 65 / 65 in the second. 71,896,440 and 58,710,201 protected pixels, none changed: [study-822.json](study-822.json).

## Time

1920 × 822, `crf` 16, four processor cores, seconds. Median and range of three rounds, one after the other, in an
order that turns. From the direction to a film checked by its own tool. "Reuse" is issue 217, the fastest correct way before.

| Direction | Clean | Pieces kept | Reuse | `--parts` | Faster than reuse, each round |
|---|---|---|---|---|---|
| First film | 84.2 (81.1–86.2) | 84.1 (82.1–88.3) | 83.1 (78.6–84.6) | 76.2 (69.6–78.2) | 1.0, 1.1, 1.2 |
| Cut +3 | 81.7 (81.6–82.1) | 54.8 (54.3–55.1) | 27.8 (27.0–28.7) | **5.9 (5.8–6.0)** | 4.7, 4.9, 4.7 |
| Undo | 86.3 (79.9–86.6) | 12.9 (12.5–13.2) | 11.5 (11.4–11.8) | **3.0 (2.9–3.0)** | 4.1, 3.9, 3.8 |
| Contact +3 | 80.0 (75.6–82.3) | 77.6 (74.0–79.9) | 66.3 (60.8–67.5) | **24.2 (22.5–24.3)** | 2.7, 2.7, 2.8 |
| Another wheel while covered | 77.0 (73.7–82.0) | 74.0 (71.1–75.3) | 62.7 (61.2–63.5) | **22.1 (20.4–23.2)** | 2.7, 3.0, 2.9 |

The judge takes about 7 s more a film, for every way. For the last two rows part of the gain is in drawing: the earlier ways
draw the takes again in full, `--parts` only the layers that are new. No step was done by hand.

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

Seventeen, in both scenes. Each is planted in a folder, refused there, and the next run in that same folder gives the right film.
For the two faults that both films share, the reference is made from nothing again too.

| Refused by | Faults |
|---|---|
| The judge | a stale camera, a hand that lets the wheel through, a stale shadow, a strike one sample late and one picture late, an altered picture read without its seal |
| The judge, and the last check of the tool as well | pictures half a frame late, no sound, no pictures, one picture missing, sound that starts one picture late, a gap in the sound of one picture and of one sample |
| The judge, although both films are the same | the same silent film twice, the same late sound twice |
| The last check of the tool | a part in the place of another. No film is handed out, the old one stays |
| The seals of the store | damaged entries |

One bit was flipped in 140 entries in each scene, and every one was noticed. One run makes the film right and brings back the 46
entries that it needs. That number depends on the machine and the size: it was 50 of 142 in the replay on a Mac. The others stay damaged until something asks for them, and are made again then.

## Do it again

```sh
pip install -e '.[dev,film]'      # ffmpeg is needed too
python evidence/219-moving-edit/study.py output/study        # directions and faults, both scenes
python evidence/219-moving-edit/bench.py output/bench        # times, about an hour, on a machine that does nothing else
python evidence/219-moving-edit/ablate.py output/ablate      # each idea alone
python evidence/219-moving-edit/show.py output/show          # the pictures above and both films in one
```

`study.py` stops with an error if anything is not as it should be. The recipe to direct is `RECIPE` in
[scene.py](scene.py). Raw results: [study.json](study.json), [bench.json](bench.json), [ablate.json](ablate.json), [reach.json](reach.json).

**To go back,** leave out `--parts`, and keep the old plan: `convert` writes a new file. Then nothing of this runs.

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
  slip of one sample. Both scenes were compared again afterwards. The films of the time measurement were judged before that.
- **Some results were stated, not measured.** The repair of damaged entries and of files spoiled at the end was one of them. All are
  measured now, and the claim about damaged entries got smaller.
- **Better packing was too slow.** A median predictor made pictures 8% smaller and could not be undone fast enough.
- The timing was started again after that shortcut. In the round before it a trim took 8.8 s.

## Limits

- One synthetic shot in two variants, six seconds each. The signs of a real take, such as noise and blur over an edge, are not in it.
- The hand is a layer of its own here. In a filmed or generated take somebody has to cut it out first. This work does not.
- **The coded film is not the one that polish.py makes without `--parts`.** The pictures before coding are the same.
- An edit that changes light everywhere makes everything it lights again. There is no gain for that part.
- The judge and the tool have one author, and a review found a hole in both. The camera count and, at 320 × 136, all 17 faults
  were replayed on a Mac by the reviewer. The times and the larger films were not, so it is not in the skill ledger.
- The store is meant for one machine. OpenCV may round differently on another processor.
