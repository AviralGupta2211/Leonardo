# previs: a rough 3D draft, then a realistic film

A film is staged first as grey shapes in 3D, where every position, lens and cut is a number and a
change costs nothing. Then a video model turns each shot into realistic footage while following the
draft. The tools here write, check and draw the draft, compile it into prompts, compare what comes
back with what was asked, and join the chosen takes into a finished film with sound.

![Six shots of Signal: the draft on the left, the film on the right](films/signal/draft-and-film.jpg)

The film above is [Signal](films/signal/README.md): 30 seconds, six shots, 91 Higgsfield credits with
every rejected take counted.

The idea comes from a tutorial, [How to use Claude for realistic AI films](https://www.youtube.com/watch?v=8DVWyRjdcXA),
in which Claude writes a draft in Three.js and Muse Video 2 makes the film. We tried its method, its
opposite and a few things in between, and measured the result.

## What we found

- **Send the draft clip.** The tutorial says never to upload it. With the clip, a finished picture
  and the reference sheets, 87 and 94 of 100 points in the film moved exactly as the draft's camera
  and depth say they should. With the same pictures and the draft described in words, 12 did.
- **Make one realistic picture per shot first.** Give an image model the draft frame, the character
  sheets and one finished picture for the light. It keeps the draft's framing. This picture decides
  the look, and the clip decides the movement.
- **Generate each shot on its own.** It costs the same per second and its length is exact. When two
  shots shared a clip, the cut between them came up to a second early.
- **Do not name what cannot be seen.** "The train is coming" puts a train in the picture, on the
  wrong side. Say only where its light comes from.
- **Check the draft harder than the film.** Faults in the draft arrive in the film in perfect detail.
- **Plan for two takes a shot.** Of ten takes with the draft clip six were used. The others looked just
  as real and had one thing wrong: a man turned away, a light behind a wall, a cut a second early.

## From an idea to a film

| Step | Command | Result |
|---|---|---|
| 1. Write the film file | copy [films/template/film.js](films/template/film.js), read [WRITING.md](WRITING.md) | shots, cast, places, action |
| 2. Check it | `node cli.mjs check film.js` | faults, in a second |
| 3. Look at it | `node cli.mjs still film.js --review` | one frame of each shot |
| 4. Draw it | `node cli.mjs render film.js`, then `pieces` and `keys` | draft films, clips to send, a board, prompts |
| 5. Reference sheets | `prompts/sheet-*.txt` into an image model | one sheet for each character, vehicle, place |
| 6. Key pictures | `prompts/key-NN.txt` with `keys/key-NN.draft.png` and the sheets, then `python finish/match.py output/signal key.png --shots 3` | one realistic picture per shot, checked for size and place |
| 7. Takes | `prompts/shot-NN.draft.txt` with `pieces/shot-NN.mp4`, the key picture and the sheets | two takes or more per shot |
| 8. Check the takes | `python finish/match.py output/signal --takes a.mp4 b.mp4 --shots 3` | what is wrong, and which take is closest |
| 9. Join | `python finish/splice.py edit.json --takes takes --draft output/signal --out film` | the film, with sound, label and a report |

Look at the pictures after steps 3, 6 and 8. The programs find what is measurably wrong, and a wrong
story or a dead performance is not.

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
| `research/` | Ten reports with sources, on which the rules and limits rest |

## Limits

- Tried on one finished film and one video model. The numbers above come from one shot with three takes.
- Backgrounds far behind a close subject still slide wrongly: in Signal's last shot about 1.6 times too
  far.
- People can come out up to 1.5 times too large.
- Hands, faces and lip movement come from the video model. The draft does not steer them.
- The checker misses what nobody asked it about. [CHECKING.md](CHECKING.md) says what, with numbers.
- Rules on labels and rights are in [research/09-rights-and-release.md](research/09-rights-and-release.md).
  It is research, not legal advice.
