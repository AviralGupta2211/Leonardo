# check.h: measured checks on shots

Namespace `lk::check`. Needs `json.h` and the standard library only. It links no renderer: it reads
the files a film run leaves behind.

## What it is for

An agent that writes a film cannot trust its own impression of a frame. The film driver measures
every frame it renders. This module turns those measurements into pass or fail against expectations
the author wrote down before rendering, and says what to change when one fails:

```text
FAIL  2 push   camera: distance moved between frames on all frames   0.273   0..0.05   13 (shot frame 1), 11 of 11 frames
        range 0.273..0.273 over 11 frames; worst on shot frame 6
        -> the move is 5.46 times too fast at its peak (shot frame 6): give it 5.46 times as long, or cover 0.183 of the distance
```

## The two lines a film needs

```cpp
lk::check::expect().shot(2).object("car").height(0.20, 0.40);   // 1: state expectations, any number of them
return lk::run(film, look, argc, argv);                         // 2: the usual last line of a film
```

`lk::run` in `kit.h` handles `--check` itself; `lk::run(film, argc, argv)` with the default look
does too. State the expectations anywhere before that line, through `lk::check::expect()`, the
film's own list. Then

```bash
./film --mode preview --check
```

renders, prints the table, writes `check.md` and `check.json` next to `timeline.json`, and exits
with 3 if an expectation failed (0 if all held; the driver's own 1 and 2 for render and usage
errors are passed through). This is the normal way to check a film. `--shot 2 --check` checks after
a partial render: shots that were not rendered are judged if their measurements on disk are usable
and skipped if not. `--frame` and `--stills` write no measurements, so nothing is checked. `--help`
lists `--check` with the driver's own options.

Two other ways in, for programs that do not end in `lk::run`:

- A folder that is already rendered, with no film program:
  `return lk::check::run(ex, "renders/demo/preview");`
- A program that includes `film.h` and `check.h` but not `kit.h`:
  `return lk::check::run_film(film, lk::Options(), argc, argv);` parses the command line, renders
  and checks in the same way. It is built from `take_flag(argc, argv)`, which removes `--check`
  before the driver sees it, and `after_run(film, options)`, which judges what the run wrote.

## What is measured

`lk::check::load(dir)` reads `timeline.json` and each `metrics-shot-NN.jsonl`. Per frame the driver
records display luma (mean, 1st, 50th and 99th percentile, share of pixels at black and at white),
the nearest surface in the frame (`depth_min`, metres along its ray from the camera; -1 when the
frame shows only sky), the camera (position, target, focal length, sensor width, roll, f-stop,
focus) and, for every **named** object, the share of the frame its visible pixels cover, the box
around them and `dist`, the metres from the camera to the centre of the object's bounds. The
timeline also names the mode and the size the frames were measured at (`render_width`,
`render_height`: a preview renders smaller than the film). Files written before `depth_min`,
`sensor_mm`, `roll`, `dist` and the render size existed still load: those values read as NaN in
`FrameRow` and `Seen` (the render size as the film's size), and what needs them is skipped or
falls back as described under Limits. Conventions used everywhere:

- Screen positions and sizes are fractions of the frame: x from 0 (left) to 1 (right), y from 0
  (top) to 1 (bottom). `height(0.2, 0.4)` is 20% to 40% of the frame height.
- Shots are numbered from 1, as in the shot list and `--shot`. A shot can also be given by name:
  an exact name, or a part of it that only one shot contains.
- "Shot frame" counts from 0 within the shot. "Film frame" is the `N` of `--frame N`.
- Objects need `Object::name` to be measured. Objects that share a name are measured as one.
- **A name with a wildcard takes several objects as one.** `*` stands for any run of characters
  and `?` for any one. The matching objects are measured together: the box around all their
  boxes, their areas added, and the mean of their distances weighted by area. A mannequin called
  `hero` is 17 objects named `hero.head`, `hero.hips` and so on, and no object called `hero`
  (see [rig.md](rig.md), "What gets created: names"), so check it as `object("hero.*")`;
  `"car.wheel.*"` is the four wheels, `"*.head"` every head. A wildcard works wherever an object
  is named, including `left_of`, `keeps_direction` and `keeps_sides`. A name that an object has
  exactly always means that object. `object("hero")` fails, and its hint says to write
  `"hero.*"`.

## Stating expectations

```cpp
lk::check::Expect ex;                       // or lk::check::expect(), the film's own list
ex.film().shots(11).seconds(24.5, 25.5);
ex.all().seconds(1.0, 6.0);                 // every shot; one line per shot in the report
ex.shot(2).object("car").height(0.20, 0.40).in_safe_area();
ex.shot(2).object("hero.*").height(0.50, 0.80).distance(2.5, 4.0);   // a mannequin, as a whole
ex.shot("dive").camera().speed_max(12).accel_max(30).clear_of(0.3);
ex.all().exposure().no_clipping(0.01).no_black_frames().no_flicker();
ex.cut(1, 2).keeps_direction("car");
ex.cuts().keeps_sides("rider", "truck");    // every cut
```

Frame selectors apply to the expectations that follow them in the chain:

| Selector | Meaning |
|---|---|
| `always()` | on all frames (the default; also resets the span) |
| `sometime()` | on at least one frame |
| `mostly(0.8)` | on at least that share of the frames |
| `at(u)`, `at_start()`, `at_end()` | at progress `u` through the shot: 0 first frame, 1 last |
| `at_seconds(t)`, `at_frame(n)` | at a time, or a shot frame (`-1` is the last) |
| `during(u0, u1)`, `during_seconds(t0, t1)`, `during_frames(a, b)` | only within that span |

```cpp
ex.shot(3).object("ball").at_start().x(0.0, 0.33).at_end().x(0.66, 1.0);   // left third to right third
ex.shot(3).object("ball").during(0.5, 1.0).sometime().height(0.5);          // fills half the height at some point late on
```

### Film: `ex.film()`

`shots(n)`, `shots(lo, hi)`, `seconds(lo, hi)`, `duration(seconds, tolerance = 0.05)`, `fps(v)`,
`size(w, h)`.

### Shot: `ex.shot(3)`, `ex.shot("name")`, `ex.all()`

`seconds(lo, hi)`, `frames(lo, hi)`, then `.object(name)`, `.camera()`, `.exposure()`, and
`measure(what, unit, lo, hi, fn)` for a number of your own taken from a frame's record.

### Object: `.object("name")`

| Expectation | Measured |
|---|---|
| `height(lo, hi)`, `width(lo, hi)`, `area(lo, hi)` | box height or width as a share of the frame; visible pixels as a share of the frame area. Not visible measures 0 |
| `visible(min_area = 0.0002)` | area share at least that (0.02% is about 400 pixels at 1080p) |
| `absent(max_area = 0)` | area share at most that |
| `in_frame(margin = 0)` | gap from its box to the nearest frame edge; with 0 it must not touch an edge |
| `in_safe_area(margin = 0.05)` | the same with the action-safe margin; 0.10 is title-safe |
| `x(lo, hi)`, `y(lo, hi)` | centre of its box |
| `around(px, py, tol = 0.1)`, `starts_near(...)`, `ends_near(...)` | centre within `tol` of a point, in x and in y |
| `left_of(other, gap = 0)`, `right_of`, `above`, `below` | its centre against another object's |
| `moves_right(min = 0.05)`, `moves_left`, `moves_up`, `moves_down` | travel of its centre between the first and last frames it is visible on |
| `still(max_drift = 0.02)` | largest drift of its centre from where it began |
| `grows(ratio = 1.1)`, `shrinks(ratio = 1.1)` | linear size (square root of area) on the last visible frame over the first |
| `distance(lo, hi)` | metres from the camera to the centre of the object's bounds (`dist`). Skipped where the file has no `dist`: files from before it was recorded, and objects that are not meshes |

For position, framing and distance expectations an object that is not visible counts as a failing
frame.

### Camera: `.camera()`

| Expectation | Measured |
|---|---|
| `step_max(metres)` | distance moved between one frame and the next ("no jump over 5 cm": `step_max(0.05)`) |
| `speed_max(m/s)`, `accel_max(m/s^2)`, `jerk_max(m/s^3)` | first, second and third differences of position |
| `turn_max(deg/s)`, `turn_accel_max(deg/s^2)` | how fast the view direction turns, pan and tilt together |
| `lens_change_max(mm/s)`, `lens_fixed()`, `lens(lo, hi)` | zoom rate; focal length |
| `above_ground(ground_y = 0, clearance = 0.05)` | camera height above a flat ground |
| `height(lo, hi)`, `distance(lo, hi)` | camera y; distance to its target |
| `clear_of(metres)` | the nearest surface in the frame is at least that far from the lens (`depth_min`): fails when the camera passes through a wall or something brushes the lens. A frame of sky alone is clear. Skipped for files without `depth_min` |
| `travels(min_m)`, `locked(max_m = 0.001)` | length of the camera path |

### Exposure: `.exposure()`

`median(lo, hi)`, `mean(lo, hi)`, `p01(lo, hi)`, `p99(lo, hi)` on display luma; `clip_high_max(share)`,
`clip_low_max(share)`, `no_clipping(share = 0.01)`; `no_black_frames(level = 0.06)` (99th percentile
above the level); `no_blown_frames(level = 0.94)` (median below it); `no_flicker(limit = 0.02)` (no
frame's mean luma stands out from both neighbours in the same direction: a fade or a lasting change
passes, a one-frame pulse fails and is blamed on its own frame); `step_max(limit = 0.05)` (change of
mean luma between frames). Exposure expectations are skipped on guide renders, whose frames show
key colours and not light.

### Cuts: `ex.cut(1)`, `ex.cut(1, 3)`, `ex.cuts()`

`keeps_direction(object, min_travel = 0.01, window_s = 0.5)`: the object travels the same way, left
or right, in the last `window_s` before the cut and the first `window_s` after it.
`keeps_sides(a, b)`: `a` stays on the same side of `b`. Both fail when the camera crossed the line.

`keeps_direction` needs the object to move on screen on both sides of the cut. A camera that
travels or pans with its subject holds it in place, so the expectation fails with
`no clear motion`. When the camera moved at least 2 cm or turned at least 1 degree in those frames,
the hint says that the camera is tracking the object and gives the expectation that fits such a
shot: `ex.shot(N).object("name").still()`.

`ex.advise("text")` adds your own advice to the expectation stated last; it is shown if it fails.

## Results and reports

```cpp
lk::check::Report rep = lk::check::evaluate(ex, "renders/demo/preview");
rep.print();                               // table; rep.table() gives the text
rep.save_json("check.json");               // rep.json() gives the lk::Json
rep.save_markdown("check.md");             // rep.markdown() gives the text
for (const lk::check::Result* r : rep.failures()) ...;
return rep.exit_code();                    // 0, or 3 when anything failed or the folder is unreadable
```

Each `Result` has `status` (pass, fail, skip), `shot`, `subject`, `what` (the expectation in words),
`measured` (the worst value on failure), `lo`/`hi` (the limit), `seen_min`/`seen_max`, `frame` and
`local` (first offending frame as film frame and shot frame, -1 if none), `bad_frames` of `frames`,
`note` (what was seen), `hint` (what to change) and `fix` (the numbers in the hint, by name; also in
the JSON). The Markdown report lists each failure with its numbers, the command that renders the
offending frame (`--frame N --png ...`) and the command that re-renders the shot.

## Suggestions

| Failure | Advice computed | `fix` keys |
|---|---|---|
| size out of range | one camera distance or lens that brings every frame into range, worked out from the object's own recorded distance; says so when the size varies too much for any single change, and when the range is narrower than two measured pixels | `move_closer_m`, `camera_distance_m`, `lens_mm`, `scale` |
| object distance out of range | metres to move the camera, and the distance to end at | `move_closer_m`, `camera_distance_m` |
| outside frame or safe area | pan and tilt in degrees, using the recorded sensor width and allowing for the camera's roll, or how far to pull back when it is too big to fit | `pan_right_deg`, `tilt_up_deg` |
| something too near the lens | the frame, the distance, how far to move away, and whether the camera is inside an object | `move_away_m` |
| black frame | whether a surface is against the lens (from `depth_min`) or the lights are off | |
| no clear motion across a cut | whether the camera is tracking the object, and `still()` for that shot | `tracking_shot`, `camera_travel_m` or `camera_turn_deg` |
| camera step or speed | a single jump (named as a discontinuity) or a move that needs k times as long | `stretch_move` |
| acceleration, jerk | where the peak is, easing to use, how much longer the move must be | `stretch_move` |
| camera below ground | metres to raise it, and where | `raise_camera_m` |
| median, mean, percentiles | exposure change in stops (rough: the tone curve is not known here) | `exposure_stops`, `light_scale` |
| shot or film length | frames to add or cut | `add_frames`, `seconds` |
| grows, shrinks | end distance or end lens that reaches the ratio | as for size |
| wrong direction, crossed line | which side the camera has to be on | |
| object never seen | whether the name exists anywhere, and the names that do | |

The test applies the lens and the distance suggested for a too-small ball, renders again, and the
expectation passes.

## Loading and its errors

`load()` never aborts. `Run::errors` is non-empty when the folder cannot be checked at all:
`timeline.json` missing (the message names a `guide`, `preview` or `final` folder inside if there is
one), cut off, without shots or frame rate, or with shots that do not join up. A shot whose
measurements are unusable has `measured == false` and the reason in `problem`: file missing, a
broken line (with its number), a frame count or frame numbers that disagree with the timeline
("from an older version of the film"), frames missing. Its expectations fail with `no data` and the
command to render it, or are skipped when `Options::shots` says the shot was not part of this run,
or `Options::skip_unmeasured` is set. Frames measured twice (`--frames` appends) use the later line.

## Recipes

- **Every shot has a camera move, none of them jerky:**
  `ex.all().camera().travels(0.5).accel_max(20).turn_max(120).above_ground();`
- **Subject is two-thirds of frame height at the end of the push-in:**
  `ex.shot(4).object("giant").at_end().height(0.62, 0.72);`
- **Hidden in one shot, revealed in the next:**
  `ex.shot(5).object("creature").absent(); ex.shot(6).object("creature").sometime().visible(0.01);`
- **Nothing off the edge:** `for (name : cast) ex.all().object(name).mostly(0.9).in_frame();`
- **Screen direction for a chase:** `ex.cuts().keeps_direction("truck");`
- **A tracking shot:** `ex.shot(2).object("runner.*").still(0.05); ex.shot(2).camera().travels(3);`
- **The camera never passes through anything:** `ex.all().camera().clear_of(0.2);`
- **A number of your own:**
  `ex.all().measure("render time", "s", 0, 30, [](const lk::check::FrameRow& r) { return r.render_s; });`
- **Loop for an agent:** render with `--check`, read `check.md`, change what the first failure says,
  render that shot again with `--shot N --check`.

## Speed

Measured once on a shared four-core machine, one thread, `-O2`: loading 20 shots of 240 frames with
6 objects each (4,800 frames, 3.7 MB) took 53 ms (11 microseconds per frame); judging 46
expectations over all of them (900 results) took 11 ms; the three reports took 9 ms. The test
program, which renders 60 frames at 160x90 with the sketch renderer, takes about 0.7 s.

## Limits

- **A box covers visible pixels only.** Something passing in front of an object changes that
  object's box and area (the test shows a still tower "drifting" by 0.044 while a ball rolls past).
  An object cut by the frame edge measures smaller than it is, and how far it extends is unknown.
  `absent()` cannot tell out of frame from hidden behind something.
- **Sizes are quantised to the render size.** At quarter-size preview a pixel is 0.2% of the
  width; do not set ranges narrower than a few pixels.
- **Distance is to the centre of the object's bounds**, not to its nearest surface, and a wildcard
  name gives the area-weighted mean over its visible parts, so it shifts a little as parts are
  hidden. Advice to move the camera uses that distance. Only where the file has none (a file
  from before `dist` was recorded, or an object that is not a mesh) does it fall back to the
  camera-to-target distance, and angle advice to a 36 mm sensor; the hint says when it assumed.
- **`clear_of` sees only what is in the frame.** `depth_min` is the nearest surface among the
  pixels, so a wall just outside the picture does not count, and the ground under a low camera
  does.
- **Camera positions are stored to a thousandth of a millimetre**, which is below what matters.
  Files from the first driver stored 0.1 mm; at 24 fps that puts a floor of about 0.2 m/s^2 under
  acceleration and 10 m/s^3 under jerk, and limits below it fail on rounding alone (the hint says
  so, from the precision it finds in the file).
- **Roll is recorded but has no expectation of its own.** Use `measure`:
  `ex.all().measure("roll", "deg", -1, 1, [](const lk::check::FrameRow& r) { return r.roll * 57.2958; });`
- **`above_ground` knows only a flat ground** at a height you give. Over terrain, pass the highest
  ground under the path.
- **Exposure numbers are of the finished display image** and say nothing about colour.
- **Direction is read from the box centre**, which lags for an object entering or leaving frame;
  the sign stays right. `keeps_direction` reads left and right only.
- A stale measurements file is detected only when its frame numbers or count disagree with the
  timeline. A shot edited without changing its length looks current.

## What the driver records, and what it does not yet

The driver now writes `depth_min`, `cam.sensor_mm`, `cam.roll`, `objects.<name>.dist`, camera
positions with six decimals, and `mode`, `render_width` and `render_height` in `timeline.json`.
`check.h` uses each of them as described above and degrades as described under Limits when a
file lacks one. One field is still missing:

| Field | Meaning | Where computed |
|---|---|---|
| `objects.<name>.proj` | box of the projected bounds `[x0, y0, x1, y1]`, not clipped to the frame and ignoring occlusion. It would say how far an object cut by the frame edge extends, and tell out of frame from hidden | `Film::write_metrics`, 8 corners through `Camera::project` |
