# previs: a rough 3D draft, then a realistic film

A film is staged first as grey shapes in 3D, where every position, lens and cut is a number and a
change costs nothing. Then a video model turns each shot into realistic footage while following the
draft. The tools here write, check and draw the draft, compile it into prompts, compare what comes
back with what was asked, and join the chosen takes into a finished film with sound.

![Four shots of High pass: the draft on the left, the film on the right](films/high-pass/draft-and-film.jpg)

Two films were made with it. [High pass](films/high-pass/README.md), above, is 17 seconds long and cost
40 Higgsfield credits with every rejected take and picture counted. [Signal](films/signal/README.md),
30 seconds of night, rain and steam, is the one on which the method was worked out.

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
- **Cut sooner.** At 5.0 and 4.3 seconds a shot, both films were called slow. Feature films have been
  under 4 on average since 2000. The next film cut every 2.2 seconds.
- **A clip that looks finished is copied, faults and all. A clip that looks like a diagram is
  interpreted.** Sparks drawn by code and sent as a guide came back as the same dots of light. Plain dots
  on flat grey shapes, with two pictures for the look, came back as fire, within 0.2 seconds of the
  times asked for.
- **Plan for two takes a shot.** Of 26 takes ten were used. The others looked just as real and had one
  thing wrong: a man turned away, a light behind a wall, a cut a second early, a word that meant nothing.

## From an idea to a film

Run these inside `previs/`.

| Step | Command | Result |
|---|---|---|
| 1. Write the film file | copy [films/template/film.js](films/template/film.js), read [WRITING.md](WRITING.md) | shots, cast, places, action |
| 2. Check it | `node cli.mjs check film.js` | faults, in seconds |
| 3. Look at it | `node cli.mjs still film.js --review` | one frame of each shot |
| 4. Draw it | `node cli.mjs render film.js`, then `pieces` and `keys` | draft films, clips to send, a board, prompts |
| 5. Reference sheets | `prompts/sheet-*.txt` into an image model | one sheet for each character, vehicle, place |
| 6. Key pictures | `prompts/key-NN.txt` with `keys/key-NN.draft.png` and the sheets, then `python finish/match.py output/signal key.png --shots 3` | one realistic picture per shot, checked for size, place and eyes |
| 7. Takes | `prompts/shot-NN.draft.txt` with `pieces/shot-NN.mp4`, the key picture and the sheets | two takes or more per shot |
| 8. Check the takes | `python finish/match.py output/signal --takes a.mp4 b.mp4 --shots 3` | what is wrong, and which take is closest |
| 9. Join | `python finish/splice.py edit.json --takes takes --draft output/signal --out film` | the film, with sound, label and a report |

Look at the pictures after steps 3, 6 and 8. The programs find what is measurably wrong, and a wrong
story or a dead performance is not.

After a change draw only that shot again: `render film.js --shots 3`, then `pieces` and `keys`. Every
tool refuses a shot that changed after it was drawn, so an old clip never goes out with a new request.

The prompts are written for Muse Video 2, whose rules are in
[research/01-muse-video-2.md](research/01-muse-video-2.md). The `words` form works with any model that
takes a picture. [FORMATS.md](FORMATS.md) describes every file.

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
```

If Playwright is already installed for the whole machine, leave out the second line and set
`NODE_PATH=$(npm root -g)`.

It needs Node 22.15 or newer, Python 3.11 or newer and `ffmpeg`. Drawing uses the processor only, so
every machine draws the same picture: six minutes for the 30 seconds of Signal on two cores. The
two detectors (YOLOX-s, Apache 2.0, and YuNet, MIT) are fetched on first use and checked by hash.

Tests: `npm test` and `python -m pytest tests`. Set `PREVIS_CACHE` to say where the detectors live.
Without them the tests that need them are skipped.

## What is where

| Folder | |
|---|---|
| `kit/` | What a film file is made of: shapes, figures, cameras, and the page that draws |
| `lib/` | Facts, draft rules, prompts, plan, rendering |
| `finish/` | Python: cuts, detectors, camera reading, the film checker, style reader, sound, joining |
| `films/` | One folder per film |
| `moves/` | Recorded movement of real people, and whose it is |
| `research/` | Ten reports with sources, on which the rules and limits rest |

## Limits

- Tried on two finished films with one video model, and on single shots with a second one.
- Both films were judged stiff in their movement, slow in their cutting and bare in their finish. The
  first two have an answer here. Colour, lens, grain and layered sound do not yet: `splice.py` cuts,
  carries sound over a cut and lays a bed under it, and that is all.
- The model guesses how far away the background is. In Signal's last shot it took three takes and a
  better picture to get it to move as drafted.
- Hands, faces and lip movement come from the video model. The draft does not steer them.
- Recorded movement covers a run. A walk or a gesture needs a recording first, see
  [WRITING.md](WRITING.md).
- The checker misses what nobody asked it about. [CHECKING.md](CHECKING.md) says what, with numbers.
- Nobody has listened to the two films. Their sound was measured, and their speech was recognised by a
  program.
- Rules on labels and rights are in [research/09-rights-and-release.md](research/09-rights-and-release.md).
  It is research, not legal advice.
