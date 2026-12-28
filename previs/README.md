# previs: a rough 3D draft, then a realistic film

A film is staged first as grey shapes in 3D, where every position, lens and cut is a number and a
change costs nothing. Then a video model turns each shot into realistic footage while following the
draft. The tools here write, check and draw the draft, compile it into prompts, compare what comes
back with what was asked, and cut, finish and score the film.

![Four shots of Signal: the draft on the left, the film on the right](films/signal-2/draft-and-film.jpg)

Three films were made with it. [Signal](films/signal-2/README.md), above, is 40 seconds long, has a new
picture every 1.7 seconds and cost 181 Higgsfield credits with every rejected take and picture counted.
[Its first version](films/signal/README.md) and [High pass](films/high-pass/README.md) are the ones on
which the method was worked out. They were judged stiff, slow and unfinished, and show what was missing.

The idea comes from a tutorial, [How to use Claude for realistic AI films](https://www.youtube.com/watch?v=8DVWyRjdcXA),
in which Claude writes a draft in Three.js and Muse Video 2 makes the film. We tried its method, its
opposite and a few things in between, and measured the result.

## What we found

- **Send the draft clip.** The tutorial says never to upload it. With the clip, a finished picture
  and the reference sheets, 74 to 100 of 100 points in the picture moved as the draft's camera and
  depth say they should, in 13 of 15 takes. With the same pictures and the draft described in words,
  12 did.
- **Make one realistic picture per shot first.** Give an image model the draft frame, the character
  sheets and one finished picture for the light. This picture decides look, size and place, and the
  clip decides the movement. Every take in which a man was too large came from a picture in which he
  already was.
- **Write the sizes into the picture's request.** Without them people far away came out up to twice too
  large. `keys` writes them. Nano Banana 3 then kept them in 24 pictures of 24, GPT Image 2.6 in fewer.
- **Mend a picture by an edit** when one thing in it is wrong. It costs half a credit and changed
  nothing else in four edits of four.
- **Generate each shot on its own.** It costs the same per second and its length is exact. When two
  shots shared a clip, the cut between them came up to a second early.
- **Words, picture and clip have to agree.** The model follows the words when they do not: a man said to
  look "three-quarters to the camera" turned there, away from the woman he was talking to. And a clip
  of a camera that stands still does not say that it should: one take tilted up. Both are now written
  by the toolkit.
- **Do not name what cannot be seen.** "The train is coming" puts a train in the picture, on the
  wrong side. Say only where its light comes from.
- **Check the draft harder than the film.** Faults in the draft arrive in the film in perfect detail.
- **Move people by recordings.** A stiff figure in the draft gives a stiff person in the film. One shot
  of a running man, four ways: the same stride over and over with an animated figure, breath and a coat
  that lags once the words asked for them, and real strides once a recorded run moved the figure.
- **Give people in motion to Kling 4.0.** With the same recorded draft and the same picture it kept
  every step, and added what Muse Video 2 left out: legs that blur, a coat that moves as one cloth,
  water that jumps under each boot. It costs three times as much, so it gets only those shots.
- **Cut sooner, and on the beat.** At 5.0 and 4.3 seconds a shot, the first films were called slow.
  Feature films have been under 4 on average since 2000. The new Signal changes the picture every 1.7
  seconds. A take of four seconds has one good second in it, sometimes two: use those.
- **For acting on the spot, a picture in the pose and a text timed in seconds beat the draft clip.** With
  the clip and three sheets Kling staged a lever scene of its own. With the picture and the words alone it
  gave the pull, the strain and the fall.
- **The finish is a step of its own.** Light matched from shot to shot, a camera that somebody holds, a jolt
  where something heavy hits, light that spills, grain, and sound in layers. `polish.py` does it from one
  file. Effects that nothing in the picture causes were taken out again, all of them.
- **Let a program listen when no person can.** `hear.py` took the far whistle for a siren, a groan of iron
  for a drum, and showed that the music hid the train.
- **A clip that looks finished is copied, faults and all. A clip that looks like a diagram is
  interpreted.** Sparks drawn by code and sent as a guide came back as the same dots of light. Plain dots
  on flat grey shapes, with two pictures for the look, came back as fire, within 0.2 seconds of the
  times asked for.
- **Plan for two takes a shot at first.** In the first two films ten of 26 takes were used. The others
  looked just as real and had one thing wrong: a man turned away, a light behind a wall, a cut a second
  early, a word that meant nothing. In the third film it was 17 of 20.

## From an idea to a film

Run these inside `previs/`.

| Step | Command | Result |
|---|---|---|
| 1. Write the film file | copy [films/template/film.js](films/template/film.js), or [films/vertical/film.js](films/vertical/film.js) for an upright or a drawn film, read [WRITING.md](WRITING.md) | shots, cast, places, action |
| 2. Check it | `node cli.mjs check film.js` | faults, in seconds |
| 3. Look at it | `node cli.mjs still film.js --review` | one frame of each shot |
| 4. Draw it | `node cli.mjs render film.js`, then `pieces` and `keys` | draft films, clips to send, a board, prompts |
| 5. Reference sheets | `prompts/sheet-*.txt` into an image model | one sheet for each character, vehicle, place |
| 6. Key pictures | `prompts/key-NN.txt` with `keys/key-NN.draft.png` and the sheets, then `python finish/match.py output/signal key.png --shots 3` | one realistic picture per shot, checked for size, place and eyes |
| 7. Takes | `prompts/shot-NN.draft.txt` with `pieces/shot-NN.mp4`, the key picture and the sheets | two takes or more per shot |
| 8. Check the takes | `python finish/match.py output/signal --takes a.mp4 b.mp4 --shots 3` | what is wrong, and which take is closest |
| 9. Join | `python finish/splice.py edit.json --takes takes --draft output/signal --out film` | a first look at the whole, shot after shot |
| 10. Cut and finish | `python finish/polish.py polish.json --takes takes --out film` | the film: pieces of takes, matched light, camera, lens, grain, sound in layers |

Look at the pictures after steps 3, 6, 8 and 10. The programs find what is measurably wrong, and a wrong
story or a dead performance is not.

After a change draw only that shot again: `render film.js --shots 3`, then `pieces` and `keys`. Every
tool refuses a shot that changed after it was drawn, so an old clip never goes out with a new request.

The prompts are written for Muse Video 2, whose rules are in
[research/01-muse-video-2.md](research/01-muse-video-2.md). The `words` form works with any model that
takes a picture. [FORMATS.md](FORMATS.md) describes every file.

A film file can live in any folder. `previs`, `previs/moves/walk.js` and `three` always mean this copy of the
toolkit, so another project can keep its films to itself and use the toolkit at a commit of its choice.

Another renderer can take the draft over: `plan.json` holds the whole scene as shapes, colours and
keyed movement, within 2 mm of the original.

## Reading a style

`python finish/style.py clip.mp4 --name "Night market" --out output/style` measures clips you may use
and writes their cutting rhythm, palette, light on faces, camera habits and loudness, each with how
sure it is. `style.md` says what differs from ordinary footage and gives sentences for the film's
`look`. It reads files on your machine only, and it never copies a shot.

## Setting it up

```
cd previs
npm ci                                                # three.js
npm install --no-save playwright && npx playwright install chromium
pip install -e '..[film]'                             # numpy and OpenCV, for finish/
pip install ai-edge-litert                            # only for hear.py
```

If Playwright is already installed for the whole machine, leave out the second line and set
`NODE_PATH=$(npm root -g)`.

It needs Node 22.15 or newer, Python 3.11 or newer and `ffmpeg`. Drawing uses the processor only, so
every machine draws the same picture: six minutes for the 30 seconds of Signal on two cores. The
two detectors (YOLOX-s, Apache 2.0, and YuNet, MIT) and the listener (YAMNet, Apache 2.0) are fetched
on first use and checked by hash.

Tests: `npm test` and `python -m pytest tests`. Set `PREVIS_CACHE` to say where the detectors live.
Without them the tests that need them are skipped, and so are the five that draw when no browser starts.
With `PREVIS_REQUIRE_BROWSER=1` a missing browser is a failure instead, as on GitHub.

## What is where

| Folder | |
|---|---|
| `kit/` | What a film file is made of: shapes, figures, cameras, and the page that draws |
| `lib/` | Facts, draft rules, prompts, plan, rendering |
| `finish/` | Python: cuts, detectors, camera reading, the film checker, style reader, sound, joining, the finishing pass, the listener |
| `films/` | One folder per film |
| `moves/` | Recorded movement of real people, and whose it is |
| `research/` | Ten reports with sources, on which the rules and limits rest |

## Limits

- Tried on three finished films with two video models. All three are 21:9 and realistic: the upright and the drawn
  template were drafted, checked and finished at 1080x1920 without paying for a take.
- The newest film answers what was wrong with the first two. Whether the answer is good enough is for
  people to judge, and at the time of writing nobody had.
- The model guesses how far away the background is. In Signal's last shot it took three takes and a
  better picture to get it to move as drafted.
- Hands, faces and lip movement come from the video model. The draft does not steer them.
- Recorded movement covers a run, a walk, a stop, a haul on a lever, a look round, a wave with both arms and
  getting up. Anything else needs a recording first, see [WRITING.md](WRITING.md).
- The checker misses what nobody asked it about. [CHECKING.md](CHECKING.md) says what, with numbers.
- Nobody has listened to the films. Their sound was measured, and programs recognised the speech and the
  noises.
- Rules on labels and rights are in [research/09-rights-and-release.md](research/09-rights-and-release.md).
  It is research, not legal advice.
