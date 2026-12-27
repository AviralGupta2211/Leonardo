# Screen two cuts and return a note on the right frame

[Task #246](https://github.com/AviralGupta2211/Leonardo/issues/246) · [Editorial control](../recut/README.md) · [Earlier silent review](../../docs/TAKE_BLIND.md)

Use an independent pair of eyes after checking timing and fidelity. Start at normal
speed, with sound. Keep an eye on where the cut leads your attention and whether
the motion and mechanical accents agree. Score against the brief before opening
the owner's key. A technically correct edit can still look bad.

## Rehearse

Use Python 3.11, Pillow and local FFmpeg with ffprobe. For the example, build the
[Forge reel](../recut/README.md) and retain the trusted digest of its clean input.
Run these commands from the repository root with fresh output names. Pick focus
frames that bracket the change. The example uses the merged
[edit command](../../docs/RECUT.md) with both copies encoded on one machine.

```sh
S=experiments.screening.room
T=output/recut-case
D=evidence/recut
leonardo recut "$T/Original" --sha256 "$GOOD" --out "$T/Before" --review
leonardo recut "$T/Original" --sha256 "$GOOD" --direction "$D/direction.json" \
  --out "$T/After" --review
python -m "$S" prepare "$T/Before/Review.mp4" "$T/After/Review.mp4" \
  output/Pair --focus 36 37 38 39 73
```

Keep the printed receipt SHA-256 separately as `$ID`. Preparation requires trusted,
stationary MP4s, each with a single H.264 avc1 4:2:0 track and stereo AAC.
Both must have the same even raster up to 3840 × 2160 with square pixels (explicit
or implicit), identity display matrices, 2–1,440 frames at 24 fps,
and exactly 2,000 presentation samples per picture at 48 kHz. Use comparable
encoders, tags, levels, color pipeline and mix. The verifier checks the declared
presentation clock, packet continuity, allowed metadata, priming and decoded lengths.
Use simple FFmpeg exports with version-zero movie, media and track headers, a single
unit-rate edit per track or no edit without delay, and no fragments or stream side data.
The checker reads these headers directly because a decoder can normalize a false duration.
It permits final decoder padding within the last AAC block. This cannot prove semantic
sync, equal grades or identical image content. Use the separate master checks too.

```sh
python -m "$S" verify output/Pair "$ID"
python evidence/screening/check.py output/Pair "$ID"
```

The first command rechecks the owner's receipt and every distributed byte. The second
compares the stored stills against a sequential RGB decode of **both complete movies**.
Reject any failed or interrupted preparation. Start over in a new directory.

### What the reviewer sees

Open `Watch/index.html` from disk. The player has no server, external scripts, fonts,
tracking, upload or account. Choose A or B. Play at normal speed, then inspect points of
interest. Keys A and B switch, space plays, arrows step, and N pauses for a note when
focus is outside form controls. Use **Loop 1 s** to repeat a section around the current
frame. Half and quarter speed help locate defects. Looping and motion seeks are approximate
in a browser. Use a numbered focus still to inspect a precise decoded frame. The clock is
zero-based. Frame numbers start at one. Sample numbers start at zero.

Entering a note pins it to that cut and moment even when the playhead moves before
**Add note**. Select an existing note to revisit its position. Enter a choice, including a
tie or rejection of both cuts, give a reason and attest to viewing. Identify a simulated
or automated reviewer as Agent. **Save review** downloads one JSON file. Check the file
before closing the tab. Unsaved work lives only there. A review cannot execute an edit.

### Keep the mapping private

Make only a copy of `Watch/` available to a reviewer with local permission for the footage.
Keep `Owner.json`, `Receipt.json`, the trusted digest, sources and votes outside that copy.
A CSS or JavaScript change requires a new screening. The review page embeds a commitment to
the exact owner key, including a random nonce. A change to the key, receipt, movie, stills
or page invalidates verification. Keep the ballot outside `Watch/`. With the original job,
recover which input was first and second at preparation time.

```sh
python -m experiments.screening.room decode output/Pair "$ID" /absolute/path/to/Review.json
```

The owner can see the mapping. A person with access to both folders can learn it too.
Pictures, audio, encoder differences, file sizes or prior knowledge can identify a version.
The player hides source names and randomly assigns sides. It copies movies byte for byte.
It cannot remove hidden payloads, authenticate reviewers, establish full viewing, prove
independence or verify the files on a reviewer's machine. Keep media and notes private.
Prepare a fresh assignment for each viewer. Independent assignments can coincide.

## Evidence

On an Apple M3 Pro with Python 3.11, FFmpeg 9.1 and Chrome 159 in an isolated headless
profile, we rehearsed the original and the frame-39 cut from [Forge](../forge-control/README.md).
Inputs came from the local three-camera handoff. The lossless source edits differ at
frames 37 and 38, with unchanged PCM. The compressed copies are independent encodes.

| Check | Observed |
|---|---|
| Movie contract | 2 × 96 frames at 1920 × 1080 and 192,000 samples per channel in each movie |
| [Sequential decode](check.py) | 192 pictures decoded, ten of ten requested stills matched exactly |
| Playback | Both files played. Switching reported 0.376549 s before and after in one run. Browser reports do not measure actual display or audio latency. |
| Loop | Frames 25–48 around 37 repeated. Switching preserved half speed. Quarter speed and reset worked. |
| Feedback | Two fresh draws gave opposite orders. A simulated note stayed at frame 37 and sample 72,000 after stepping. The decoder associated it with the correct source for each order. |
| Layout | 320, 360, 390, 768, 1024 and 1440 CSS pixels wide without horizontal overflow. Chrome emulation only. |

Reproduce the interaction by switching during motion, pinning 37 in A, starting a note,
stepping one frame and adding it. Reopen that note, exercise the loop, switch to B,
then save and decode. An earlier scripted key event targeting the document failed
because it had no element ancestry. The handler now handles that target as well.

Run `python -m pytest -q tests/test_screening_*.py` for synthetic movie, ballot and
package controls. They cover source changes, malformed and reordered votes, one-sample
length errors, damaged tracks, metadata and replacement files. The downloaded examples
were simulated form tests in a muted browser. No human vote, listening pass or aesthetic
approval is claimed. Keep a trusted original and screen another subject before relying
on this review in production.
