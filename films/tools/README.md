# Review tools

Seven command-line tools that answer questions about a rendered film from its files: what it
looks like, whether it will play, where the cuts are, how loud it is, whether the picture
flickers, and what changed since the last render. `review.py` runs the others and writes one
report with a scorecard. The tools only read a film; they never change it.

They measure the delivered file. They do not say whether a film is good (that is the scorecard,
filled in by someone who looked), and they do not check a frame before it is rendered (that is
`kit/check.h`).

They need Python 3 with `ffmpeg` and `ffprobe` on the path, and Pillow for anything that draws or
compares pixels. Nothing is installed: run them as `python3 films/tools/<tool>.py`.

## Quick start

```bash
g++ -std=c++17 -O2 -pthread -I films /tmp/lk/all.cpp -o /tmp/lk/all
/tmp/lk/all --mode preview --out renders/_scratch/docs/all
python3 films/tools/review.py renders/_scratch/docs/all
```

The film is 12 frames, one shot, no sound. The review took 0.8 s and printed:

```text
review of renders/_scratch/docs/all/preview/all-preview.mp4
written to renders/_scratch/docs/all/preview/review/review.md
  probe    ok
  cuts     ok
  flicker  1 faults
  sound    ok
  shots    ok
FAIL  flicker: shot 01 01-wide: shimmer 4.11 8-bit steps on average, worst on frame 8 (limit 3)
warn  sound: the file has no audio stream
result: FAILED
```

The exit code was 1: the grain of an 8-sample preview reads as shimmer (see the traps).

## What the tools read

A film run writes `<out>/<mode>/` with the joined film `<name>-<mode>.mp4`, one
`shot-NN-<shot>.mp4` and one `metrics-shot-NN.jsonl` per shot, `timeline.json`, `shotlist.md`,
and `<name>.wav` when the film has a score.

- A tool that takes a video looks for `timeline.json` beside it; `--timeline FILE` names another.
  The timeline gives the shots their names and lists the frames where cuts should be.
- A tool that takes a folder accepts the mode folder, or its parent when only one of `final`,
  `preview` and `guide` exists there; otherwise add `--mode`.

Every tool ends its report with `FAIL` lines, `warn` lines and `result: ok` or `result: FAILED`,
and takes `--json FILE` to write the same facts as JSON (`--json -` prints JSON instead of text).

| Exit code | Meaning |
|---|---|
| 0 | Everything that was measured is as it should be. |
| 1 | The film has a fault the tool looks for. |
| 2 | The tool could not run: bad arguments, a missing file or program. The reason is on stderr. |

The examples below use two folders. `all` is the film above. `duo` is a 72-frame film with two
shots and a soundtrack, built from `renders/_scratch/docs/tools_film.cpp` in the same way.

## contact_sheet.py: what does it look like?

```text
contact_sheet.py VIDEO [--timeline F] [--frames N | --per-shot K | --at LIST | --cuts [R]]
                 [--crop X,Y,W,H|centre]... [--cols N] [--width 1600] [--max-height 1200]
                 [-o OUT.png] [--json FILE]
```

- `--per-shot K` takes K stills from every shot (the default, 3, when there is a timeline).
- `--frames N` takes N evenly spaced frames (the default, 12, without a timeline).
- `--at 0,6,11` takes the frames you list.
- `--cuts R` draws R frames (default 3) either side of every cut, one row per cut.
- `--crop X,Y,W,H`, in fractions of the frame, or `--crop centre`, adds an enlarged crop of each
  still. It can be repeated.

It writes labelled PNG sheets, 1600 px wide: by default `<video name>-sheet.png` in the current
folder, and `-01`, `-02` pages when a sheet would be taller than `--max-height`. Exit 1 means a
frame you asked for is not in the video.

```bash
python3 films/tools/contact_sheet.py renders/_scratch/docs/all/preview/all-preview.mp4 \
    --at 0,6,11 --crop centre -o renders/_scratch/docs/all-crop.png
python3 films/tools/contact_sheet.py renders/_scratch/docs/duo/preview/duo-preview.mp4 \
    --cuts 2 -o renders/_scratch/docs/duo-cuts.png
```

```text
renders/_scratch/docs/all-crop.png  1600x664  6 cells
result: ok
renders/_scratch/docs/duo-cuts.png  1600x405  4 cells
result: ok
```

## probe.py: will it play, and is it what the kit promises?

```text
probe.py VIDEO [--timeline F] [--no-timeline] [--target kit|none] [--expect KEY=VALUE]...
         [--audio any|required|absent] [--json FILE]
```

It checks the container, codec, profile, pixel format, resolution, pixel shape, frame rate,
decoded frame count, colour tags, that the index is at the front of the file, and, when there is
sound, its codec, sample rate, and that sound and picture start and end within one frame of each
other. The `kit` target wants mp4, H.264 High, yuv420p, BT.709 tags, TV range and AAC at 48 kHz;
resolution, frame rate and frame count come from the timeline. `--expect` overrides one value
(`width`, `height`, `fps`, `frames`, `channels`, ...; `any` drops the check). It writes only its
report. Exit 1 means a value differs from what was wanted.

```bash
python3 films/tools/probe.py renders/_scratch/docs/all/preview/all-preview.mp4 --audio required
```

```text
check               found                               wanted   result
------------------  ----------------------------------  -------  ------
frame rate          24.000 (24/1)                       24       ok
frame count         12                                  12       ok
moov atom at front  yes                                 yes      ok
audio stream        none                                present  FAIL
FAIL  audio stream: found none, wanted present
result: FAILED
```

Four of its sixteen rows are shown. The exit code is 1; without `--audio required` the same file
passes with exit 0.

## cuts.py: are the cuts where the timeline says, and is anything broken between them?

```text
cuts.py VIDEO [--timeline F] [--tolerance N] [--allow black,frozen,flash,extra]
        [--min-change 0.01] [--ratio 3] [--black-level 0.06] [--black-amount 0.98]
        [--freeze-level 0.0006] [--freeze-min 2] [--json FILE]
```

It finds abrupt changes of picture and compares them with the cuts in the timeline (`found`,
`moved`, `weak` or `missing`), then lists abrupt changes the timeline does not mention, single
flash frames, runs of black and runs of frozen frames. `--tolerance` accepts a cut that many
frames away; `--allow` names kinds of finding that are meant. It writes only its report. Exit 1
means a cut is missing or moved, or something was found that is not allowed; a faint cut is only
a warning.

```bash
python3 films/tools/cuts.py renders/_scratch/docs/duo/preview/duo-preview.mp4
```

```text
renders/_scratch/docs/duo/preview/duo-preview.mp4: 72 frames at 24 fps
listed  into shot   found  offset  status
------  ----------  -----  ------  ------
36      2 02-close  36     +0      found
unlisted abrupt changes: none
flash frames: none
black runs: none
frozen runs: none
result: ok
```

## sound.py: how loud is it, and is the sound clean?

```text
sound.py FILE [--timeline F] [--fps N] [--picture PNG] [--target-lufs L] [--tolerance 2]
         [--max-true-peak -1] [--silence-level -60] [--moments 5] [--allow-missing] [--json FILE]
```

It measures integrated loudness, loudness range, true peak and sample peak (EBU R 128), silence at
the head and tail, clipped samples and DC offset, and lists the loudest moments with their frame
and shot, so each can be matched to a picture event. `--picture` writes a spectrogram over a
loudness curve. Exit 1 means no audio stream (unless `--allow-missing`), silence throughout,
clipping, a true peak above the limit, a DC offset above 0.01, or, with `--target-lufs`, a
loudness outside the tolerance.

```bash
python3 films/tools/sound.py renders/_scratch/docs/duo/preview/duo-preview.mp4 \
    --picture renders/_scratch/docs/duo-sound.png
```

```text
measure                value
---------------------  ----------------------------
stream                 aac, 48000 Hz, 2 ch, 3.008 s
integrated loudness    -14 LUFS
loudness range         none
true peak              -1 dBTP
clipped samples        0
loudest moments:
      1.70 s   -10.5 LUFS  frame 40  shot 02 02-close
picture: renders/_scratch/docs/duo-sound.png
result: ok
```

Five rows and three moments are left out here. The loudest moment sits four frames after the cut
on frame 36, where the film's score places a boom. On the silent `all` film the tool prints
`FAIL  the file has no audio stream` and exits 1.

## flicker.py: does the brightness jump, pump or shimmer?

```text
flicker.py VIDEO [--timeline F] [--plot PNG] [--jump 0.02] [--jump-ratio 4] [--max-pump 0.004]
           [--max-shimmer 3] [--max-patch 4] [--json FILE]
```

Per shot it reports mean luma (0 to 1), jumps of luma inside a shot, pumping (brightness that
wobbles) and shimmer: how much pixels change, in 8-bit steps, where the picture holds still.
`--plot` writes luma and shimmer for every frame with the cuts marked. Exit 1 means a jump inside
a shot, a pumping shot, shimmer above the limit or one patch of the picture above its own limit.

The worst patch is there because a mean over the frame hides a subject. The picture is cut into
eight columns of about square patches, each patch is averaged over the shot, and the highest is
reported with its column and row from the top left. A chess film whose glass pieces boiled in
front of a quiet board read 2.1 on the frame and 4.7 on the patch that held the king; rendered
again with each frame using its neighbours' samples it read 1.0 and 1.7. The frame mean alone had
passed the first version. Either number is a pointer, not a verdict: open that part of a few
frames in a row at full size.

```bash
python3 films/tools/flicker.py renders/_scratch/docs/all/preview/all-preview.mp4 \
    --max-shimmer 5 --max-patch 6
```

```text
shot        frames  luma   luma range   pump    shimmer  shimmer p95  worst patch
----------  ------  -----  -----------  ------  -------  -----------  -----------
01 01-wide  0-11    0.538  0.536-0.539  0.0004  4.11     4.19         4.46 at 8,4
result: ok
```

With the default limits of 3 and 4 the same command reports the shimmer as a fault and exits 1.

## compare.py: did anything change that should not have?

```text
compare.py A B [--timeline F] [--changed LIST] [--sheet PNG] [--sheet-mode diff|side]
           [--sheet-frames 3] [--gain 8] [--no-metrics] [--json FILE]
```

A and B are two videos or two output folders. Every decoded frame is hashed, so "identical" means
every pixel. Frames that differ get a PSNR and an SSIM figure (`--no-metrics` skips them). With
folders, each shot file is compared with its partner, and the joined films too. `--changed 2,5`
names the shots that are meant to differ. `--sheet` writes a picture of the differences,
brightened by `--gain`, or side by side. Exit 0 means identical, or only the named shots differ;
exit 1 means anything else differs.

```bash
/tmp/lk/all --mode preview --out renders/_scratch/docs/all-b            # the same film again
/tmp/lk/all --mode preview --seed 2 --out renders/_scratch/docs/all-c   # another noise seed
python3 films/tools/compare.py renders/_scratch/docs/all/preview renders/_scratch/docs/all-b/preview
python3 films/tools/compare.py renders/_scratch/docs/all/preview \
    renders/_scratch/docs/all-c/preview --changed 1 --sheet renders/_scratch/docs/all-compare.png
```

The first comparison prints `film  12/12  identical (same bytes)` and exits 0: a render repeats
exactly. The second prints `shot 01  12/12  differs in 12 frames  0  34.84  0.8066` (first
differing frame, worst PSNR in dB, worst SSIM) and exits 0 because shot 1 was named; without
`--changed 1` it exits 1.

## review.py: everything at once, and a scorecard

```text
review.py FOLDER [--mode final|preview|guide] [--out DIR] [--per-shot 3] [--cut-frames 3]
          [--crop X,Y,W,H]... [--allow LIST] [--tolerance 0] [--target-lufs L]
          [--against FOLDER] [--changed LIST] [--json FILE]
```

It runs probe, cuts, flicker and sound on the joined film, checks every shot file, compares the
encoded brightness with what the renderer recorded in the metrics files, and draws the sheets.
It writes into `<mode folder>/review/` unless `--out` names another place:

| File | Holds |
|---|---|
| `review.md` | 1. measured faults, 2. measured facts, 3. pictures to open, 4. the scorecard. |
| `review.json` | The same facts for a program. |
| `sheet-overview.png` | First, middle and last still of every shot. |
| `sheet-cuts.png` | Frames either side of every cut (when there are cuts). |
| `sheet-crops.png` | Enlarged crops (with `--crop`). |
| `flicker.png`, `sound.png` | The plots of flicker.py and sound.py (sound only when there is sound). |
| `sheet-compare.png` | Differences from the `--against` folder. |

Exit 0 means no measured fault, 1 at least one, 2 that it could not run. The quick start shows a
run; the guide render of a two-shot film reviewed clean in 3.2 s.

`lktools.py` is the code the seven share: finding the timeline and the output folder, decoding
frames, tables, sheets and exit codes. It is not run on its own.

## The review loop

1. **Render.** `film --mode guide` to block the shots, then `--mode preview`.
2. **Measure.** `python3 films/tools/review.py <out>`. Read the exit code and section 1.
3. **Look.** Open every picture section 3 lists. Sheets are scaled down, so crop before judging
   detail: `contact_sheet.py VIDEO --at FRAME --crop 0.4,0.3,0.2,0.2`.
4. **Score.** Fill in the scorecard in section 4: Light, Composition, Motion, Materials, Sound and
   Story clarity, each 1 to 10, with the shot and frame that is the evidence.
5. **Fix the worst thing first.** A measured fault comes before every score. Then take the lowest
   score and make the one change that would raise it most. Re-render only the shots it touches
   (`--shot N`) and prove the rest did not move:
   `review.py <out> --against <previous out> --changed N`.

Repeat until section 1 is empty and no score is below 8, or until two rounds in a row raise
nothing; then say plainly what is still weak.

## Speed

On the 12-frame, 320x180 film each tool took 0.1 to 0.3 s and `review.py` 0.8 s. On the
72-frame film with sound a review with crops took 4.5 s. `compare.py` took 0.3 s for identical
folders and 1.0 s when every frame differed and was measured. Every tool decodes the whole film,
so time grows with frames and pixels.

## Limits and traps

- A clean exit says the file is sound, not that the film is good.
- Preview renders are grainy, and grain reads as shimmer: both example previews measured about 4.1
  against a limit of 3, so `review.py` exits 1 on them, and it has no option to raise the limit.
  Compare shimmer between shots, or judge it on a final render. A guide render has no grain.
- Noise above about 15 steps moves even the blurred picture that `flicker.py` uses to tell what
  holds still, so it is taken for movement and left out of the shimmer. A picture that noisy
  fails by eye first; the number is for the range where the eye is unsure.
- A camera that pans or tilts slowly over fine texture reads as shimmer. `flicker.py` counts a
  pixel as still when the blurred picture around it changes by no more than 2 steps. Brick or
  gravel that slides a pixel or two a frame passes that test on its flat faces, and its grain
  sliding underneath is then counted as wobble. The wall film's third shot read 4.28 (worst patch
  6.33) under a camera that tilts 7 to 10 pixels a frame; with three frames lined up by hand, flat
  brick faces changed by 2.3 steps, against 1.5 to 1.8 in the shot where the camera stands still.
  The figure for a shot with a moving camera is an upper bound: settle it on crops at full size.
  A control with a known answer shows the same: a card of fine grain, 240 by 268 pixels and 11
  steps either way, on a flat frame of 1920 by 804. Standing still it reads 0. Sliding one row or
  one column a frame, and otherwise the same in every frame, its patch reads 6.7 and the film
  fails.
- `flicker.py` looks at one pixel in sixteen of a film 1920 pixels across. It reads frames 480
  pixels across by taking single pixels, so that a pixel's wobble keeps its true size, and the
  pixel it takes is the third of every four, across and down. Render noise lies on every pixel
  and is sampled fairly. A wobble locked to the pixels in between is not seen at all: the same
  card standing still, with the first two columns of every four going 28 steps up and down
  against each other from frame to frame, reads 0 and passes.
- An area that flickers as a whole is not shimmer to `flicker.py`. Where the blurred picture
  changes, the pixels count as moving and are left out, so the card going up and down by 28
  steps on every pixel reads shimmer 0. Only the pump figure sees it, through the frame's mean
  brightness: the card at 4 % of the frame fails on pumping (0.0092 against a limit of 0.004),
  at 2 % it still fails (0.0045), and at 1 % it passes every check (0.0023).
- These three were measured after a review of the tool with two controls of its own (pull
  request 220). The limits stand as they are: a figure over the limit is settled on crops at full
  size, never by raising the limit, and a clean figure is no proof that nothing flickers.
- A contact sheet is a tenth of the picture's size and averages noise away. Shimmer and speckle
  are judged on crops at full size, three frames in a row.
- `contact_sheet.py --cuts` on a film without cuts exits 2 with `there are no frames to show`.
- `contact_sheet.py` writes into the current folder unless `-o` says otherwise.
- `compare.py` takes two files or two folders, not one of each (exit 2).
- Loudness range is left out for very short films (fewer than 30 measured windows): it shows
  `none`.
- Guide renders have no soundtrack; a review of one warns about it and still exits 0.
- Without a timeline the tools still measure, but shots have no names, `--per-shot` cannot work
  and `cuts.py` can only list what it finds.
