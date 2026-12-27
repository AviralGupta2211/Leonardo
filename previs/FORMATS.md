# File formats

What the draft tool writes and the finishing tools read. Everything is in metres, seconds and
degrees unless a name says otherwise. The world is right-handed with +Y up. Positions on the
picture are fractions of its width and height with the origin at the top left, so `x = 0.25` is a
quarter of the way across.

A draft is one folder, by default `previs/output/<film>/`:

| File | What it is |
|---|---|
| `clean.mp4` | The draft as a video model should see it: flat colours, no text |
| `review.mp4` | The same with labels, a plan view, the shot list and the words |
| `shots/shot-NN.mp4` | One clean file per shot |
| `shots/tail-NN.mp4` | The moments after the cut, for a shot that does not fill its clip |
| `shots/drawn.json` | Which version of each shot its files show, see below |
| `pieces/shot-NN.mp4` | What a video model gets for a shot: shot and tail, 4 to 10 whole seconds |
| `keys/key-NN.draft.png` | The draft frame of a shot that an image model turns into a real picture |
| `timeline.json` | Shots and cuts. The same fields as the C++ film kit's |
| `metrics-shot-NN.jsonl` | One line per frame: the camera, and where each named object is |
| `spec.json`, `spec.md` | What each shot is, measured from the scene, for programs and for people |
| `plan.json` | The scene itself: shapes, colours and movement, for another renderer |
| `passes/` | Object numbers and depth for every frame |
| `prompts/` | Text for video and image models, each with a list of what to attach |
| `board.png` | First, middle and last frame of every shot |
| `check.json`, `check.md` | Faults the draft checker found |

Shots are drawn again one at a time, so the review film and the passes are kept shot by shot as well
(`review/`, `passes/id-NN.gz`, `passes/depth-NN.gz`) and joined after every run. `spec.json` gives each
shot a `code` for all that it shows, and `drawn.json` notes the code that was drawn. When the two
differ, `pieces`, the film checker and the joiner refuse the shot and say which command draws it.

## timeline.json

```json
{"format": "previs-timeline/1", "name": "signal", "fps": 24, "width": 1680, "height": 720,
 "frames": 720, "seconds": 30.0,
 "shots": [{"index": 1, "id": "valley", "name": "The valley", "start": 0, "end": 143,
            "frames": 144, "start_seconds": 0.0, "seconds": 6.0, "lens_mm": 24.0,
            "story_start": 0.0, "speed": 1.0, "note": "...", "main": "engine"}],
 "cuts": [144]}
```

`index` counts from 1. `end` is the last frame of the shot, not the one after it. `cuts` holds the
first frame of every shot after the first. `story_start` and `speed` say which stretch of story
time a shot shows, so two shots can cover the same moment.

## metrics-shot-NN.jsonl

```json
{"frame": 0, "shot": 1, "local": 0, "story": 0.0,
 "cam": {"pos": [0, 1.6, 5], "target": [0, 1.5, 0], "focal_mm": 35, "roll": 0, "hfov": 54.4},
 "objects": {"keeper": {"area": 0.031, "box": [0.41, 0.2, 0.55, 0.9],
             "full": [0.41, 0.2, 0.55, 1.1], "head": [0.45, 0.2, 0.51, 0.33],
             "depth": 6.2, "facing": 35.0, "pos": [0, 0, 0]}}}
```

- `area` and `box` describe the pixels that can be seen, after anything in front has hidden part.
  An object that cannot be seen is left out.
- `full` is the whole object as if nothing hid it and the frame did not end. It can lie outside 0 to 1.
- `head` is given for figures that have one.
- `depth` is the distance from the camera along its view direction, to the object's middle.
- `facing` is 0 when the object faces the camera, positive when it is turned towards the right of
  the frame, and 180 when it is seen from behind.
- `roll` is in degrees. Positive tips the horizon clockwise on screen.

## passes/

`passes/passes.json`:

```json
{"width": 336, "height": 144, "frames": 720, "fps": 24,
 "id": {"file": "id.u8.gz", "names": {"1": "keeper", "2": "engine"}},
 "depth": {"file": "depth.u16.gz", "unit_m": 0.01, "none": 65535}}
```

Both files are gzipped raw arrays of shape `[frames, height, width]`, top row first, little-endian.
Object 0 is scenery and sky.

```python
raw = gzip.open("passes/id.u8.gz").read()
ids = np.frombuffer(raw, np.uint8).reshape(frames, height, width)
```

## spec.json

```json
{"format": "previs-spec/1", "film": "signal", "fps": 24, "width": 1680, "height": 720,
 "cast": {"keeper": {"label": "the signalman", "class": "person", "colour": "#d9a21e"},
          "carriages": {"label": "the carriages", "colour": "#6f2f2a", "part": "engine"}},
 "shots": [{"index": 1, "id": "valley", "start": 0.0, "end": 6.0, "seconds": 6.0, "code": "9f27…",
   "lens_mm": [24, 24], "hfov": [73.7, 73.7],
   "camera": {"height": [12.0, 7.5], "pitch": [-12, -5], "distance": [180, 120],
              "moves": [{"name": "crane down", "percent": 34.0, "amplitude": "", "speed": "slow"}],
              "steadiness": "locked"},
   "subjects": [{"name": "engine", "main": true, "size": ["wide", "wide"],
                 "x": [0.82, 0.55], "y": [0.5, 0.52], "height": [0.03, 0.06],
                 "facing": [80, 70], "travel": -0.27, "seen": 1.0, "at_key": {"tall": 0.05, "facing": 75}}],
   "counts": {"person": 0, "train": 1}, "scenery": ["land", "track", "bridge"],
   "speech": [{"who": "keeper", "line": "...", "language": "Hindi", "start": 1.2, "end": 2.0}],
   "events": [{"at": 2.4, "does": "...", "sound": "...", "contact": true}], "key": 5.9}]}
```

Pairs are the value at the start and at the end of the shot. `start` and `end` are seconds of film
time; times inside `speech` and `events` count from the start of their shot. `travel` is how far the
subject moves across the picture, as a fraction of its width, positive to the right. `percent` is
the size of a camera move in percent of the frame over the whole shot. The camera's `height` is above
the ground that the main subject stands on, not above zero. `scenery` lists the `k.set` names with
anything inside the frame, hidden or not. `key` is the second of the
shot that its realistic picture shows, and `at_key` how large something is there as a share of the
frame's height (the whole of it, or its `head` when the frame cuts the rest off) and which way it
faces: 0 is towards the camera, 90 to the right of the frame. `class` uses the names of
the COCO data set where one fits, so a detector can look for it. `part` names the larger thing that
an object belongs to: a detector sees an engine and its carriages as one train. `recorded` is there, and true, for somebody
who plays recorded movement in that shot.

## plan.json

The whole scene as plain data, for a renderer that does not run JavaScript.

```json
{"format": "previs-plan/1", "name": "signal", "fps": 24, "width": 1680, "height": 720,
 "sensor_mm": [36.0, 15.43],
 "shots": [{"index": 1, "id": "valley", "start": 0, "frames": 144,
            "camera": {"frames": [0, 10, 143], "pos": [[0, 12, 180]], "target": [[0, 8, 0]],
                       "focal_mm": [24], "roll": [0]}}],
 "objects": [{"name": "keeper/body", "of": "keeper", "colour": "#d8a21b",
              "shape": {"type": "box", "size": [0.4, 0.6, 0.25]},
              "tracks": [{"shot": 1, "frames": [0, 143], "pos": [[0, 1, 0]],
                          "quat": [[0, 0, 0, 1]], "scale": [[1, 1, 1]], "visible": [true]}]}],
 "meshes": {"hill-1": {"positions": [], "indices": []}}}
```

- `frames` inside a track count from the start of the shot. Between keys, interpolate positions,
  scale and lens in a straight line and rotations along the shorter arc. A list with one entry
  holds for the whole shot. Baked keys stay within 2 mm and 0.1 degrees of the scene.
- Shapes, all centred on their own origin: `box` (`size`), `sphere` (`radius`), `ellipsoid`
  (`radii`), `capsule` and `cylinder` (`radius`, `height`, along Y; a capsule's height leaves out its
  two caps), `cone` (`radius`, `height`, tip at +Y), `mesh` (`mesh`, a name under `meshes`).
- `quat` is x, y, z, w. `target` is a point the camera looks at. `roll` is in degrees, as above.
- `sensor_mm` is the used part of a 36 mm wide sensor. Horizontal view: `2 atan(sensor_mm[0] / (2 f))`.

## moves/*.js

Recorded movement of one body, made by `cli.mjs move` and played by `follow` and `perform`. The file
exports a list, so that several strides can be mixed.

```json
{"format": "previs-move/1", "name": "16_46", "credit": "CMU Graphics Lab Motion Capture Database, subject 16, trial 46",
 "loop": true, "seconds": 0.675, "heights": 1.6506,
 "bones": ["spine", "shoulders", "hipline", "leftUpper", "leftLower", "...", "crown", "gaze"],
 "frames": [[1, 530, 6, -53, 997, 54]]}
```

- 60 frames a second, in thousandths. The first three numbers of a frame are the middle of the hips in
  heights of the person, then come three for each of `bones`: the direction it points in. Directions
  fit a body of any size.
- The person heads along +Z, +Y is up and +X is to their left. `spine` points from the hips to the neck,
  `shoulders` and `hipline` from right to left, `crown` from the neck to the top of the head, `gaze`
  the way the head looks, and every limb away from the body.
- In a `loop` the last frame leads back to the first, which has the left leg furthest ahead. The way
  covered is left out of the frames and stands in `heights`, for one loop.

## prompts/

| File | For |
|---|---|
| `shot-NN.draft.txt` | A video model that gets the draft clip, the key picture and the sheets |
| `shot-NN.words.txt` | The same shot without the clip, for a model that takes none |
| `key-NN.txt` | An image model that turns the draft frame into a real picture |
| `sheet-NAME.txt` | An image model that makes a reference sheet |

Next to each lies a `.json` that says what goes with the text, in the order the text counts it:

```json
{"shots": [3], "form": "draft", "seconds": 6, "aspect": "21:9", "video": "pieces/shot-03.mp4",
 "pictures": [{"kind": "key", "shot": 3, "at": 3}, {"kind": "sheet", "id": "keeper", "of": "keeper"}]}
```

`seconds` is the length to ask for. A `key` picture shows its shot at `at` seconds, a `sheet` is the
reference sheet of one member of the cast or one place, and a `draft` picture is `keys/key-NN.draft.png`.

## edit.json

Which stretch of which take becomes which shot. The film checker writes one when it ranks takes,
whoever cuts the film goes on with it, and `finish/splice.py` reads it.

```json
{"format": "previs-edit/1", "film": "signal",
 "shots": [{"shot": 2, "take": "p1-draft-a.mp4", "from_frame": 140, "gain_db": -1, "carry": 0.8}],
 "sound": [{"make": "wind", "gain_db": -12, "fade": [1.0, 2.0]}],
 "fade_out": 1.0, "label": "AI-generated video"}
```

- The shots stand in the order of the draft, each of them once. A take is looked for in the folder
  given with `--takes`, everything else beside the edit.
- `frames` is taken from the draft unless the line gives it, and so are the size and the rate.
- `carry` lets a shot's sound run on for that many seconds after its cut, fading under the next one.
  Where the take ends sooner, its last sound is played backwards, which nobody hears in wind, rain or
  an engine. Everybody hears it in a voice, so a shot in which the draft lets somebody speak runs on only
  as long as its take does. `"mirror": true` allows it there as well, for a line that ends early enough,
  and `"mirror": false` forbids it in any shot.
- Each line of `sound` lies under the whole film. It is a `file` or `"make": "wind"`, with `at`,
  `seconds`, `gain_db` and `fade`.
- `label` is text, or `{"text", "at", "size", "font"}`, or `{"picture": "label.png"}` for a script
  that needs shaping, such as Hindi. The picture is as large as the frame and clear where the film shows.
- `loudness` is `{"lufs": -14, "peak_db": -1}` unless given, and is measured in the finished file.
- A `note` can stand anywhere. Any other setting is refused by name.

`film.json`, written next to the finished film, holds what was used: every take with its hash and
frames, whether each shot is the same as last time, the loudness, the step in level at each cut, and
notes on anything that looks wrong.

## polish.json

The whole cut, finish and sound of a film, in the order of the film. Read by `finish/polish.py`.
[films/signal-2/polish.json](films/signal-2/polish.json) is a full one.

```json
{"format": "previs-polish/1", "film": "signal-2", "size": [2352, 1008], "fps": 24,
 "look": {"bloom": 0.05, "halation": 0.08, "vignette": 0.14, "grain": 0.016},
 "pieces": [
   {"take": "m02a.mp4", "from": 10, "frames": 60, "view": [[1.04, 0.5, 0.5], [1.08, 0.48, 0.5]],
    "hand": 0.4, "ev": 0.15, "rain": 0.3, "own": {"gain": -10, "carry": 0.5}},
   {"title": "SIGNAL", "note": "AI-generated video", "frames": 60, "font": "fonts/title.ttf"}],
 "jolts": [{"at": 13.5, "size": 7}],
 "sound": [{"file": "music/a.wav", "until": 32, "gain": [[0, 10], [23, 4], [23.2, -3]]}]}
```

**Write new plans as `previs-polish/2`**, where the camera belongs to the shot and a trim leaves it alone: see
[below](#a-camera-for-each-shot). A `previs-polish/1` plan keeps working as it always did.

**A piece** is a stretch of one take, or a title. The same take can stand in several pieces.

| Setting | Meaning | Usual |
|---|---|---|
| `from`, `frames` | first frame of the take, and how many | |
| `speed` | 2 shows every second frame | 1 |
| `view` | how the camera looks at the take: `[zoom, x, y]`, one or several, moving evenly from each to the next | `[[1.04, 0.5, 0.5]]` |
| `hand` | a camera that somebody holds, 1 is the shoulder | 0 |
| `rumble` | a camera bolted to a running engine | 0 |
| `fade` | frames from black and to black | `[0, 0]` |
| `own` | the take's own sound: its level in dB, or the settings of a layer, with `lead` and `carry` | none |
| `title`, `note`, `font`, `weight` | the words, a small line under them, a font file, its weight | |

It never shows anything beyond the edge of a take, whatever the zoom and the shaking ask for, so a
piece that moves needs a `view` of 1.03 or more.

**The look** holds for all pieces, and a piece can change any part of it for itself.

| Setting | Meaning | Usual |
|---|---|---|
| `ev` | exposure in stops | 0 |
| `warm` | to amber above 0, to blue below, about -1 to 1 | 0 |
| `contrast`, `saturation` | | 1 |
| `black` | light taken off everywhere, so that a grey night gets its black back: 0.0005 to 0.003 | 0 |
| `bloom` | share of the light that the lens spreads | 0.05 |
| `halation` | the red edge that strong light burns into film | 0.1 |
| `vignette` | stops lost towards the corners, about | 0.12 |
| `soft`, `fringe` | corners that lose sharpness and get colour edges | 0.35, 0.5 |
| `grain` | of full scale, strongest in the middle tones | 0.016 |
| `rain`, `wind` | streaks near the lens, lit by what is behind them, and how many degrees they lean | 0, 8 |

**A jolt** shakes the camera at a second of the film: `size` in thousandths of the width, `hz` how fast
(9), `fade` how many seconds until a third of it is left (0.14).

**A layer of sound** is a `file`, looked for beside the plan, or a `take`.

| Setting | Meaning |
|---|---|
| `at`, `from`, `until` | where it begins in the film, where in the file, and where it ends in the film, in seconds |
| `gain`, `pan` | dB, and -1 left to 1 right. A number, or `[[second, value], ...]` with straight lines between |
| `fade` | seconds in and out. `until` with a short one stops a sound dead |
| `low`, `high` | takes away what is higher than `low` and deeper than `high`, in hertz |
| `echo`, `echo_seconds` | a wide dark valley, and how long it rings |
| `speed` | as with a tape: slower is deeper |
| `lead`, `carry` | only in `own`: how long the sound of a take is heard before its picture and after it |

`loudness` is `{"lufs": -14, "peak_db": -1}` unless given. `crf` is the quality of the picture, 16. A
`note` can stand on every layer of sound. Any other setting is refused by name, and so is a file that is
not there, before anything is drawn.

Each run checks the requested pictures, then replaces `film.mp4` and `report.json` in the output
directory in that order. An interruption between the two replacements can leave a stale report.
The full cut includes the planned sound and reports the level of each layer. A run with `--only`
produces a silent preview of the selected pieces, even if you select every piece.

**Use a separate output directory for previews.** Reusing the full cut's directory replaces
both the movie and its report with the preview. For a two-piece plan, run from the repo root
with your own plan and source directory.

```sh
python previs/finish/polish.py polish.json --takes takes --out output/master
python previs/finish/polish.py polish.json --takes takes --out output/preview --only 2
```

The tool checks for conflicts with the plan's inputs before writing. Each output directory
keeps its own `pieces/` cache. The key includes the settings and picture source. A checksum
lets the tool redraw changed or damaged pieces.

**`--reuse` keeps single pictures and sound layers too**, in `kept/` in the output directory. Use it while
you move cuts: a piece whose length or start changed is put together from the pictures that are still
right, and only the others are made. `reuse.json` lists every picture and sound, whether it was made
or kept, and what had changed. Titles are always made. In a `previs-polish/1` plan a cut that moves changes
the push-in and the `hand` in all of a piece, and it is all made again: convert it first. A kept picture takes as much
disk as it does uncompressed. Nothing is ever removed: delete `kept/` when you like. `--wav` also writes
the finished sound before it is coded. [How it was tested](../evidence/217-selective-edit/README.md).

### A camera for each shot

In `previs-polish/1` a push-in is spread over its piece, and the hand is drawn anew for the frame where the
piece starts. A cut that moves by one frame gives both shots another camera. In `previs-polish/2` the
movement stands under `cameras`, and `view`, `hand` and `rumble` are no longer settings of a piece.

```json
{"format": "previs-polish/2", "size": [2352, 1008], "fps": 24,
 "cameras": {
   "wide": {"from": 10, "frames": 60, "view": [[1.04, 0.5, 0.5], [1.08, 0.48, 0.5]], "hand": 0.4, "seed": 172}},
 "pieces": [{"take": "m02a.mp4", "from": 10, "frames": 63, "camera": "wide"}],
 "jolts": [{"id": "bar", "at": 13.5, "size": 7},
           {"id": "door", "camera": "wide", "frame": 40, "size": 4}]}
```

| Setting of a camera | Meaning | Usual |
|---|---|---|
| `from`, `frames` | the stretch of the take that the movement was approved for. Leave both alone when you trim the piece | must be given |
| `speed` | the speed of the piece at that time | 1 |
| `view`, `hand`, `rumble` | as for a piece above | |
| `seed` | which path the hand takes | made from the name |
| `count` | what the camera's counter shows at `from`. Only for the phase of the hand | 0 |
| `beyond` | what the move does outside the approved stretch: `continue` at the speed it had, `hold`, or `fit`, which spreads the move over the piece as it is now, so that it ends on the new cut. The hand stays on the take | `continue` |
| `jolts` | for a jolt by its id: which way it throws this shot, 1 or -1, for as long as the shot lasts, or 0 for not at all | |

- **Two pieces with one camera** are one shot, before and after a split. Two uses that should be directed
  apart need two cameras. A camera belongs to one take.
- When a take has its own sound, `split` keeps the mix settings on the first piece and writes
  `"own": {"continue": true}` on the following piece. Moving the internal cut keeps the original
  sound, lead and fade across both parts. A continuation needs consecutive frames of the same
  take at the same speed. To edit their sound independently, give each piece its own mix settings.
- **A slower, faster or held piece** slows, speeds up or holds its camera too.
- **On the clock of the film** stay grain, rain, fades, `rumble` and a jolt with `at`. A jolt with `camera` and
  `frame` stays on that frame of the take. Every jolt needs an `id`. `side` is 1 or -1, `reach` is how many
  seconds it can be felt.
- **A cut before the first or after the last frame of a take** is refused.

`finish/recut.py` makes these changes on the file. `convert` gives an old plan its cameras, and the film stays
the same to the bit. Do that before the first trim. `roll` moves a cut, `longer` changes the length of a piece
and of the film, `split` cuts one in two, `again` gives a second use its own camera. Rolling back by as much gives
the plan that was there before. Use a new filename for each revision to keep both plans. For an intentional
in-place edit give `--out` the input plan's own path. Other existing files, links and in-place conversions
are refused. Saving in another directory keeps relative sound files (including those attached
to a piece) and title fonts attached to the original assets. Continue to pass the same take root
to `--takes`. Python callers moving a
plan should supply `source=original_path` to `recut.write`. A cut that would truncate a fade
is refused, including after splitting a shot.

```sh
python previs/finish/recut.py convert polish.json shots.json
python previs/finish/recut.py roll shots.json 3 3 --out trimmed.json
```

### Edits in seconds: --parts

```sh
python previs/finish/polish.py shots.json --takes takes --out film --parts
```

`--parts` does what `--reuse` does and also codes the film in parts of at most 12 pictures. After an edit only
the parts near it are made, coded and checked. The rest is laid end to end as it is, and the finished film is decoded once
in full. The same plan gives the same file, whatever was in the folder before.

- **The coded film is not the one that polish.py makes without it.** The pictures before coding are the same. Each part
  starts with a whole picture, which costs a little size.
- `kept/` holds finished pictures, packed without loss, and sounds. `parts/` holds the coded parts. Use separate
  directories for inputs. These two cache folders and their storage buckets must be real directories.
  The retention target `--keep-mb` defaults to 2000. Older films go first, then the pictures far from every cut.
  Eviction verifies entries and paired files before removal. The newest parts, unrelated files and unverifiable
  entries stay even when the folders exceed the target. A failed optional cache write need not stop the export.
- Titles are kept too, under the content of their font.
- `--only` and `--still` work without it.

**A take can be a list of pictures** in place of a video, for a shot that is drawn here: `"take": "close.json"`.
`finish/layers.py` writes it. A scene says for each moment which layers it has and the numbers that they are drawn from, and only
layers whose numbers are new are drawn. What the foreground covers completely is not drawn at all.

```json
{"format": "previs-frames/1", "size": [1920, 822], "fps": 24, "store": "../layers",
 "frames": [["name in the store", "sha256 of what the picture holds"]]}
```

Such a take has no sound and works only with `--parts`. Keep the list and the frames it references
separate from all outputs, including reports. For every frame used in the cut, the editor checks
the stored bytes again even when it reuses the entire picture track. A receipt in `kept/` ties
those bytes to a successful check of the RGB size and pixel hash. Missing receipts cost a decode.
Missing or mismatched source pictures stop publication. Keep inputs stable during the export.

Use a dedicated output folder with one writer on a filesystem that supports hard links. The editor
stages the movie, reports and requested WAV there, then replaces each file by rename. It links the
previous versions into a private folder first and rolls back on an exception or keyboard interrupt.
If a second error prevents recovery, preserve the reported `.previous-*` directory and restore the
affected files from it before continuing. The final successful rename commits the delivery. A
cleanup warning after that point identifies leftover temporary files and leaves the complete new
version in place. Concurrent readers can observe the short interval between
renames. A process kill or power loss during that interval requires inspection before delivery.

The folder reserves `sound.wav`. With audio and `--wav`, `reuse.json` records the checksum of the
delivered mix. Removing the last layer or dropping `--wav` retires the old WAV in the same
transaction as the movie. If the WAV was changed, is linked to an input, or comes from an older
export without a matching record, publication stops. Preserve it elsewhere or choose a fresh
output folder before exporting again.

[How all of this was tested](../evidence/219-moving-edit/README.md).

## match.json

Written by the film checker for one take against its draft.

```json
{"format": "previs-match/1", "film": "take.mp4", "draft": "output/signal", "shots_covered": [1, 2],
 "clock": {"stretch": 1.0, "offset_s": 0.0}, "verdict": "fail",
 "cuts": [{"draft_s": 6.0, "film_s": 6.08, "off_s": 0.08, "result": "pass"}],
 "shots": [{"index": 1, "id": "valley", "film_s": [0.0, 6.08], "verdict": "warn", "action": "look",
   "why": "one plain sentence", "sheet": "shot-01.jpg",
   "checks": [{"name": "camera.pan", "draft": 14.2, "film": 9.6, "unit": "% of width over shot",
               "limit": "0.6 to 1.6 of draft", "result": "pass", "trust": "high",
               "look_at_s": [0.1, 3.0, 5.9]}]}]}
```

`result` is `pass`, `warn`, `fail` or `not measured`, which never counts as a pass. A check that was
not measured but has a value in `film` rests on colour alone: a person has to look. `action` is
`keep`, `trim`, `redo`, `respec` or `look`. [CHECKING.md](CHECKING.md) lists the checks and what they
miss.

## style.json

Every field is `{"value", "unit", "n", "ci95", "usual", "confidence", "goes_to"}`. `n` counts shots.
`goes_to` lists who can use the number: `draft`, `still`, `words`, `edit`. See
[research/06-measuring-style.md](research/06-measuring-style.md) for the fields. `style.md` next to it
says the same on one page, and its "Prompt words" are ready to go into the `look` of a film file.
