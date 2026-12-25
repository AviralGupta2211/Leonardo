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
| `shots/shot-NN.mp4` | One clean file per shot, so any run of shots can be joined without re-encoding |
| `timeline.json` | Shots and cuts. The same fields as the C++ film kit's |
| `metrics-shot-NN.jsonl` | One line per frame: the camera, and where each named object is |
| `spec.json`, `spec.md` | What each shot is, measured from the scene, for programs and for people |
| `plan.json` | The scene itself: shapes, colours and movement, for another renderer |
| `passes/` | Object numbers and depth for every frame |
| `prompts/` | Text for video and image models |
| `board.png` | First, middle and last frame of every shot |
| `check.json`, `check.md` | Faults the draft checker found |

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
 "cast": {"keeper": {"label": "the signalman", "class": "person", "colour": "#d8a21b"}},
 "shots": [{"index": 1, "id": "valley", "start": 0.0, "end": 6.0, "seconds": 6.0,
   "lens_mm": [24, 24], "hfov": [73.7, 73.7],
   "camera": {"height": [12.0, 7.5], "pitch": [-12, -5], "distance": [180, 120],
              "moves": [{"name": "crane down", "percent": 34.0, "amplitude": "", "speed": "slow"}],
              "steadiness": "locked"},
   "subjects": [{"name": "engine", "main": true, "size": ["wide", "wide"],
                 "x": [0.82, 0.55], "y": [0.5, 0.52], "height": [0.03, 0.06],
                 "facing": [80, 70], "travel": -0.27, "seen": 1.0}],
   "counts": {"person": 0, "train": 1},
   "speech": [{"who": "keeper", "line": "...", "language": "Hindi", "start": 1.2, "end": 2.0}],
   "events": [{"at": 2.4, "does": "...", "sound": "...", "contact": true}]}]}
```

Pairs are the value at the start and at the end of the shot. `start` and `end` are seconds of film
time; times inside `speech` and `events` count from the start of their shot. `travel` is how far the
subject moves across the picture, as a fraction of its width, positive to the right. `percent` is
the size of a camera move in percent of the frame over the whole shot. `class` uses the names of
the COCO data set where one fits, so a detector can look for it.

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

`result` is `pass`, `warn`, `fail` or `not measured`, which never counts as a pass. `action` is
`keep`, `trim`, `redo`, `respec` or `look`.

## style.json

Every field is `{"value", "unit", "n", "ci95", "usual", "confidence", "goes_to"}`. `n` counts shots.
`goes_to` lists who can use the number: `draft`, `still`, `words`, `edit`. See
[research/06-measuring-style.md](research/06-measuring-style.md) for the fields.
