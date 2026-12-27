# films: films written in C++

A film here is one C++ program. `films/kit` is a header-only C++17 library (namespace `lk`) with
a path tracer, a denoiser, a lens and grade, rigid bodies, water, a black hole, procedural worlds,
mannequins, camera craft, 2D type and synthesized sound. It needs a compiler and the `ffmpeg`
command. Everything runs on the CPU.

    make -C films film NAME=template
    ./films/build/template --list                    the shot list
    ./films/build/template --mode guide --check      flat key colours, then judge the expectations
    ./films/build/template --stills 2                two full-quality stills per shot
    ./films/build/template --mode preview --check    quarter-size render with sound
    ./films/build/template --mode final              the film
    make -C films test                               every kit test
    make -C films revisions                          is every source the one its REVISION records?

Start with [the skill](../.claude/skills/cpp-film/SKILL.md), which is the method, and
[the template](template/film.cpp), which is the method in 150 lines. [ARCHITECTURE.md](ARCHITECTURE.md)
holds the conventions, among them what makes a saved frame count as current ("What a saved file
is"). Each module has a page in [kit/docs](kit/docs).

## The films

| Film | What it is | Length | Final render on 4 cores |
|---|---|---|---|
| [event-horizon](event-horizon/README.md) | A black hole and its disk, light bent exactly, ending on a title | 19.75 s | 29 minutes |
| [endgame](endgame/README.md) | The last move of a chess game in glass and brass, with a rack focus | 10 s | 63 minutes |
| [flood](flood/README.md) | An open ocean at dawn, a buoy and a lighthouse | 11 s | about 30 minutes |
| [break](break/README.md) | A wrecking ball through a brick wall, two shots in slow motion | 10 s | 2 hours 3 minutes |
| [chase](chase/README.md) | A motion guide in flat colours: a runner, a car, a corner | 12.5 s | seconds per shot |
| [template](template/film.cpp) | The starter film: a ball rolls up to a brass slab | 8 s | not rendered as a final |
| [reel](reel/film.cpp) | The two title cards of the showcase reel | 6.5 s | 2 minutes |

Every pixel is computed by the kit and every audio sample by `kit/audio.h`. The `ffmpeg` program
only compresses and joins. No models, textures, fonts or sounds are imported.

## What a run leaves behind

`renders/<film>/<mode>/` holds the joined film, one file per shot, `timeline.json`,
`shotlist.md`, one `metrics-shot-NN.jsonl` per shot with measurements of every frame (exposure,
camera, the screen box of every named object), and `check.md` when `--check` was given.
`renders/` is ignored by git.

## Reviewing a film

[tools/](tools/README.md) reads a finished film from its files: contact sheets, a delivery probe,
cut detection, loudness, flicker, a comparison of two renders, and `review.py` for all of it.
[research/](research) holds fourteen sourced notes behind the kit's choices.

## Limits worth knowing first

- People drawn by code look like mannequins. Use them for guides, or keep them small.
- One frame costs seconds, not milliseconds: a ten-second film at full size is half an hour to
  two hours, and most of the two hours is blur (the wall film's slow-motion shots).
- The denoiser works on one frame at a time, so a subject can shimmer at low sample counts. Set
  `film.temporal.radius = 3` for a final and each frame also uses the samples of three frames on
  each side ([kit/docs/temporal.md](kit/docs/temporal.md)). Judge the result on crops at full
  size, three frames in a row, never on a contact sheet.
- Each module page ends with its own "Limits and traps".
