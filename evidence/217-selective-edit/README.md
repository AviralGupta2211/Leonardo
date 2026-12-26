# An edit makes only what it changes

[Issue 217](https://github.com/AviralGupta2211/Leonardo/issues/217) · [How to use it](../../previs/FORMATS.md#polishjson) · [The store](../../previs/finish/reuse.py) · [Tests](../../tests/test_selective_edit.py)

"Cut to the mechanism three frames later, but keep the click on the gesture." `polish.py` keeps whole
pieces of a film, so this direction made all 96 pictures again. With `--reuse` it makes six, and the film
is the same as a clean rebuild in every picture and every sample. The run takes half as long: 16.9 s
in place of 33.5 s.

**On a real film the gain is smaller today.** In the plan of [Signal 2](../../previs/films/signal-2/README.md)
a moved cut leaves 24% of the pictures around it alone, because most of its shots have a push-in or a
handheld camera that changes with the length and the start of the piece.

![Pictures around both cuts, before and after. Red marks the six that were made](frames.jpg)

## What was made

Counted at the function that develops a picture. The shot has 96 pictures and three pieces of sound
work: the bed, the click, and the levelling of the mix.

| Direction | Pictures made | Sound made | Click at sample |
|---|---|---|---|
| First film | 96 | 3 | 96,000 |
| Cut +3 frames | 6: 48–50 and 72–74 | 0 | 96,000 |
| Cut marker +3 on the continuous take | 0 | 0 | 96,000 |
| Contact 48 to 51 | 27: 48–74 | 2, the bed stays | 102,000 |
| Contact 48 to 51 on the continuous take | 50: 25–74 | 2, the bed stays | 102,000 |
| Five pictures changed inside a take of the same name | 5: 10–14 | 0 | 96,000 |
| Undo of any of these | 0 | 0 | as before |
| Second shot, contact 40, cut offset −1 to +1 | 4: 39, 40, 63, 64 | 0 | 80,000 |

The second shot has rain, stronger grain, an engine that shakes the camera, a jolt and a fade. Entries with
a flipped bit, a missing end, no content, or the content of another entry are found and made again.

## Time

1920 × 822, four processor cores, median and range of three repeats, in seconds. From the start of the
program to the finished film, with the checks that `polish.py` makes itself. The comparison with a clean
rebuild takes another 2.4 s a film.

| Direction | Clean rebuild | Pieces kept, as before | `--reuse` |
|---|---|---|---|
| First film | 32.1 (31.7–33.6) | 31.8 (30.2–33.5) | 33.1 (31.3–34.8) |
| Cut +3 | 33.2 (32.8–33.4) | 33.5 (33.3–33.5) | **16.9 (16.0–17.5)** |
| Undo | 32.3 (31.6–35.2) | 8.0 (8.0–8.3) | 7.1 (6.9–7.1) |
| Contact +3, after the cut +3 | 33.1 (32.6–33.1) | 19.7 (19.6–20.1) | 20.0 (19.7–20.0) |

- **Six pictures of 96 are not a sixteenth of the time.** The changed pieces are still decoded, encoded and
  checked in full. That is most of the 16.9 s, and this change does not touch it.
- **No gain for the moved contact.** It changes a whole piece, and the pieces before it were kept already.
- **Disk: 672 MB in place of 71 MB** after the four films. A kept picture is stored uncompressed, about 4.7 MB
  at this size. Nothing is removed until you delete `kept/`.
- **Memory:** at most 2.34 GB in place of 2.31 GB for the first film, summed over all processes, with shared
  pages counted more than once.
- **Steps by hand:** none, apart from the option itself.

[result.json](result.json) has all of it, with the reason given for every picture that was made.

## How much this reaches in a real film

[reach.py](reach.py) moves each of the 22 cuts between takes in Signal 2 by three frames and counts the
pictures that stay, in the two pieces that the cut touches. It works from the plan alone.

| Signal 2 | Pictures that stay |
|---|---|
| as planned | 412 of 1,704, 24% |
| without handheld movement | 46% |
| without push-ins | 49% |
| without both | 96% |

These pictures really do change, so making them again is right. The camera could be tied to the take in
place of the piece. Then a trim would leave it alone. That changes how films look and is a decision of its own,
[put to Codex in issue 216](https://github.com/AviralGupta2211/Leonardo/issues/216#issuecomment-8091988092).

## How it decides

It never reads the edit to find out what changed. A picture is kept under a name made from the decoded
picture of the take, the camera matrices with those inside the shutter time, the look, the fade, the
size, and the number that places grain and rain. A layer of sound is kept under the content of its file, its
settings and the length of the film. Every name also covers the code of the five files that make
the film and the versions of NumPy and OpenCV, so a change to the code makes everything again.

- Titles are always made, because the font may be whatever is installed.
- `polish.py` uses one picture of the take for one picture of the film. An effect that looks at its
  neighbours would have to add them to the name.
- A sound file that is replaced while it is being read stops the run. A cut offset beyond ±3 or a contact
  outside 32–56 is refused before anything is written.

## Do it again

```sh
pip install -e '.[dev,film]'      # ffmpeg is needed too
python evidence/217-selective-edit/run.py output/217
```

It makes the takes and sounds, the edits and the clean rebuilds, and stops with an error if any film
differs. `--quick` takes about a minute, `--crf 0` writes lossless video. [compare.py](compare.py) does the
comparison with ffmpeg and ffprobe and imports nothing from the finishing tools. It compares the two
WAVs sample for sample and does the same for the two decoded movie tracks. Given the expected cue,
it also checks the click in each of the four tracks. The WAVs must hit the exact sample. For the
decoded AAC tracks the leading edge can spread, so the limit is 200 samples (one tenth of a frame
at 48 kHz and 24 fps). The movie click is measured at the presentation time of its decoded audio
frame plus its position inside that frame. This catches a delay even when the raw samples stay
unchanged. This onset check assumes the test shot's single click over a smooth bed.

The controls include an unedited film passed off as an edit, a store that forgets the source
picture, a missing click, and two matching movies whose audio is muted or delayed by a frame
while their separate WAVs are correct. Delays include added silence, a late track start and a gap
in the audio timestamps. Without an expected cue the checker tests equality alone.

To go back, leave out `--reuse`. The ordinary path writes no `kept/` and works as before.

## Limits

- One small drawn test shot and its variant. No footage, and no film with takes was timed.
- The exact lists of changed pictures come from lossless video. At the usual `crf` 16 the encoder spreads an
  edit: 65 of the 96 coded pictures differ a little from the unedited film, in a clean rebuild just as with
  `--reuse`.
- The store is meant for one machine. OpenCV may round differently on another processor, and the name
  does not cover that.
- Next, as the issue proposes: a moving foreground that crosses a CGI element.
