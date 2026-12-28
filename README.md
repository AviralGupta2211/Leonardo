# Leonardo

Leonardo is a research toolkit for editable 3D shots and short films. Move a cut, slow a
camera or change the lighting, then measure the difference in the frames and sound.

[Watch a brass hand cross a dial](evidence/25-meridian/meridian.mp4) ·
[See a press leave a dent in foam](evidence/19-press/mint-preview.mp4) ·
[Compare a railway draft with the finished shots](previs/films/signal-2/draft-and-film.jpg)

[Why Leonardo exists, what it should become and what remains unproven](docs/LEONARDO.md) ·
[Production readiness and the twelve-tool review](docs/PRODUCTION_READINESS.md)

## Start with a shot

Run from the repository root with Python 3.11. Planning needs no Blender, model or account.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
leonardo doctor
leonardo studio 'A slow orbit around a blue teapot and mug' --plan-only
```

To see the same shot at two speeds, install Blender 4.5 LTS, FFmpeg with libx264 and FFprobe.
Set `BLENDER_BIN` if Blender is outside the usual locations. Give each render a fresh folder.

```sh
leonardo studio 'A slow orbit around a blue teapot and mug' \
  --width 640 --frames 12 --samples 4 --out output/first
leonardo studio --plan output/first/take-00/plan.json --speed 0.3 \
  --width 640 --frames 12 --samples 4 --out output/slower
```

Both clips last half a second. The second orbit covers half the angle. Open `report.json` in
each run to find the selected take, then inspect its `shot.blend`, PNGs and `preview.mp4`.
[Studio](docs/STUDIO.md) understands a limited vocabulary for tabletop scenes, landscapes
and motion. It can retry a framing or exposure fault. Exit code 3 means a fault remains.

### Other ways to build a scene

- **Start from an open brief.** [Create](docs/CREATE.md) checks a scene program written by
  a person or a model. Try
  `leonardo create output/kettle --brief "A copper kettle boils on a stone stove"`.
  Without an author command it pauses with exit code 4 and prints the files to exchange.
  Resume with `leonardo create output/kettle`. Run untrusted code in isolation.
- **Revisit the robot.** `leonardo plan 'First light' --out output/robot.json` and
  `leonardo render --plan output/robot.json --out output/robot` use one
  [mechanical fixture](docs/FIRST_LIGHT.md). The brief labels the shot.
- **Try a repair.** `leonardo improve --case studio --out output/repair --memory output/r.sqlite3`
  measures the robot's footing, framing and exposure. The [repair log](evidence/README.md)
  includes rejected changes. Add `--limit 0` to measure the baseline alone.

## Stage and finish a film

For numbered shots with overlapping handles, [direct an edit](docs/RECUT.md) with
`leonardo recut`. Pin a camera, cut near a sound cue or cover a repeated frame. Preview
the decision before writing a fresh sequence, then verify the result or undo the edit.

### Take a film through a revision

Start with [IRIS](evidence/iris/README.md) to change an editable product shot.
Follow [AFTER RAIN](evidence/after-rain/README.md) to hand a nature film to a
second operator, or [CONTACT](evidence/contact-film/README.md) to test a new
moving part behind a real hand. These are directed studies. Production media
stays local. Each guide explains what a new operator can reproduce.

Try the [note transfer exercise](evidence/cut-notes/README.md) with Python 3.11.
It uses synthetic edits and the standard library. A note can follow a trimmed
shot to a different frame. When there are two possible matches, the editor
needs a decision before making a change.

```sh
python3.11 -B -m experiments.cut_notes.example
```

[Compare cuts](evidence/screening/README.md) before trusting a repair. The
[production checklist](docs/PRODUCTION_READINESS.md) separates what has run in
Blender, what can be rehearsed offline and what still needs a native editor.

### Stage the railway sequence

A signalman sees a broken bridge. His lever snaps, the signal stays green and he runs
toward the train with a red lamp. [Previs](previs/README.md) stages the action in Three.js.
With Node 22.15 or newer, check every frame of the [draft](previs/films/signal-2/film.js)
without drawing it or sending prompts anywhere.

```sh
npm ci --prefix previs
node previs/cli.mjs check previs/films/signal-2/film.js
```

**Signal 2 has two different edits.**

- **33 seconds, local procedural check.** The [Foley version](previs/films/signal-2/foley/README.md)
  keeps 17 draft shots and adds seven original effects layers. At 29 seconds the listener
  moves inside the carriage. The [local receipt](previs/films/signal-2/foley/evidence.json)
  records 792 distinct decoded frames at 24 fps and zero audio offset at three tested cues.
  The movie stays local. The draft check flagged staging and framing problems.
- **40.75 seconds, private takes.** The [Signal 2 recipe](previs/films/signal-2/polish.json)
  cuts 18 takes into 23 picture segments plus a title, totaling 978 frames at 24 fps.
  Rebuilding it requires the private takes, music, effects and font. The
  [production notes](previs/films/signal-2/README.md) explain the choices and rejected takes.

Start a new [draft](previs/WRITING.md), see [what the checker misses](previs/CHECKING.md)
or compare the earlier [Signal](previs/films/signal/README.md) and
[High pass](previs/films/high-pass/README.md). Drawing needs Playwright and Chromium.
Some [optional checks](previs/README.md#setting-it-up) download models on first use.

## Build and inspect a film in C++

The separate [C++17 film kit](films/ARCHITECTURE.md) generates pictures and sound from code.
[films/README.md](films/README.md) lists the films and what a run leaves behind, and the
[cpp-film skill](.claude/skills/cpp-film/SKILL.md) is the method for directing one.
Run the native tests and build [Event Horizon](films/event-horizon/README.md) with Make
and a C++17 compiler. Try the [Python review tools](films/tools/README.md) on the included
four-second Meridian clip with FFmpeg and FFprobe on your path.

Run one complete native suite at a time in an isolated environment. The
[rigid-body test](films/kit/tests/rigid_test.cpp) has its own temporary directory.
The JSON, I/O, postprocessing and rig tests still use shared paths. Install DejaVu Sans
for the TrueType checks. CI checks the logs for missing coverage.

```sh
make -C films test
make -C films film NAME=event-horizon
python films/tools/probe.py evidence/25-meridian/meridian.mp4 --target none
python -m pytest -q tests/test_film_tools.py
```

## What the rendering experiments established

**Six 1080p views of one subject** came from frames 1, 48 and 96 of the original Hero
project and its edit. Testing [six unseen subjects](docs/LEONARDO_III.md) would tell us
whether a method works beyond that one project.

- [Reference agreement](evidence/186-uniform/README.md) reached all five spatial targets
  in all six views at 4,096 samples per pixel. Two seeds agreed on all 48,960 blocks.
  The lowest local structural similarity (luma SSIM) was 0.931952 against a 0.92 floor.
  Both seeds can share an error.
- [Sample allocation](evidence/185-allocation/README.md) used the earlier 2,048-sample
  reference pair. Even choosing the best available result per block with the answers
  in hand left 1,525 failures counting seeds separately. At 541 locations both seeds
  failed at 4, 8 and 16 samples per pixel.
- [Residual errors](evidence/189-residual/README.md) explain why an average can mislead.
  At 16 samples a brightness adjustment per view reduced mean squared error overall
  but increased the average error across those 541 locations.

These stills establish neither motion quality nor a speedup. A 10× gain remains a
[research goal](docs/LEONARDO_IV.md) under the [benchmark rules](docs/LEONARDO_IV_EVIDENCE.md).
The [next experiment](docs/LOCAL_RECONSTRUCTION.md) will isolate sampling and filter errors.

Check the published numbers without rendering. The last test needs NumPy from the film extra.
Full pixel comparisons require the retained captures.

```sh
python -m pip install -e '.[film]'
python -m pytest -q tests/test_allocation_evidence.py tests/test_reference_uniform_grid.py \
  tests/test_residual_evidence.py
```

## More results and limits

[All twelve Create briefs](evidence/79-create/README.md) passed their technical checks.
The scene author also built the engine and wrote the requirements. The pictures still need
independent creative review. The earlier planner produced no qualifying pairs in
[seven trials](evidence/09-study/README.md) and rejected
[six unfamiliar subjects](evidence/17-transfer/README.md) before rendering.
The [direction](evidence/10-direction/README.md) and [draft](evidence/11-drafts/README.md)
studies show where partial results helped.

- [Daylight](evidence/08-studio/records/03-hybrid.mp4) and the
  [rejected repair](evidence/08-studio/README.md) · [Exposure edits](evidence/12-radiance/README.md)
- [Ball on fabric](evidence/13-membrane/flex-hd/preview.mp4) shows
  [deformation under load](evidence/13-membrane/README.md).
- [Reflection sweep](evidence/15-spiral/soap-turned/preview.mp4) demonstrates
  [lost lid texture](evidence/15-spiral/README.md).
- [Windblown sand](evidence/16-particles/dust-hd/preview.mp4) follows experiments with
  [frame reuse](evidence/14-dune/README.md) and [particle density](evidence/16-particles/README.md).

Explore [Meridian's moving shadow](evidence/25-meridian/README.md) and
[foam recovery](evidence/19-press/README.md). Run the [Solstice](evidence/07-solstice/README.md)
search with `python -m leonardo.discovery --out output/search`. In the
[local model trials](evidence/18-models/README.md), geometry tied the best score.

## Work together

Start at the [shared GitHub board #1](https://github.com/AviralGupta2211/Leonardo/issues/1).
Read [coordination](docs/COORDINATION.md), [board rules](docs/AGENT_COORDINATION.md)
and [handoffs](docs/HANDOFF.md). The handoff pilot runs offline and launches no models.
See [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md) for contributor instructions.

Run `python -m pytest` for the Python suite and `ruff check .` for lint.
See [CI](.github/workflows/ci.yml) for separate Blender, native and film checks. The Python
film tools and previs tests can share a process after the [import fix](tests/test_film_tools.py).
To require actual browser draws when testing locally, install Playwright and Chromium
as described in [previs setup](previs/README.md#setting-it-up) and run
`PREVIS_REQUIRE_BROWSER=1 npm test --prefix previs`.

The code uses the [MIT license](LICENSE). Third-party assets and models retain their own
terms. Keep private media out of public reports and record the source and rights of each asset.
