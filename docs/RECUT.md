# Direct a cut with the pictures already on disk

Use this when two cameras cover the same moment and you need a different cut, a clean
alternative to a faulty frame, or a cut near an audio cue. The output is a new PNG sequence
and a copy of the locked stereo mix. A viewing MP4 is optional. All original handles remain
in the source. The shot order, speed, duration, sound, canvas and title clock stay fixed.

[See the gear rehearsal and measured results](../evidence/recut/README.md).

## Give direction

Use Python 3.11 on macOS or Linux. See [installation](../README.md#start-with-a-shot).
A dry decision requires the base package. Scanning and exporting require the `film` extras.
Install FFmpeg with libx264 and ffprobe for `--review`. There is no model or service call.

Use a private, stable local folder, owned footage and an independently trusted SHA-256 of
`Manifest.json`. Pass that value as `$HASH`. A matching digest checks a copy. It cannot
establish authorship, clearance or safety. Keep the source read-only while working. Use
physical paths with no links. No supplied script is opened or executed.

```sh
leonardo recut Reel --sha256 "$HASH"
leonardo recut Reel --sha256 "$HASH" --direction direction.json
leonardo recut Reel --sha256 "$HASH" --direction direction.json --out Take2 --review
```

Omit `--out` for a decision before export. For example, keep frame 35 on the approved
camera and bring shot 2 in as near as possible to a mechanism click. In `direction.json`,
`73071` means sample 73,071 measured from zero on the 48,000 Hz mix.

```json
{"cue":[[2,73071]],"lock":[35],"min_hold":12}
```

Each key is optional. Use one direction document per decision. Repeated `--direction`,
`--sha256`, `--out`, `--undo` and `--verify` options are errors. Frames and shots start
at 1. Ranges include both ends.

| Key | Value | Effect |
| --- | --- | --- |
| `cue` | `[[2,73071]]` | Prefer the start of shot 2 at that audio sample. Positive reported offsets land late. |
| `start` | `[[2,39]]` | Require frame 39 to be the first picture of shot 2. |
| `avoid` | `[[2,37,38]]` | Forbid shot 2 on those two frames. Another camera may cover them. |
| `lock` | `[35,72]` | Keep the approved camera at each named frame. |
| `min_hold` | `12` | Each shot needs at least 12 pictures. The default is one. |

`--repair` scans every plate including unused handles. It excludes each all-zero image and
each image with exactly the same decoded pixels as its predecessor in that source. The
first frame of a run of repeats stays eligible unless black. Declare an intentional freeze
or black interval with `--allow 2 37 39`. Repeat the option for other intentional holds.
It affects the scan only. Explicit exclusions still apply. Editors must check for softened
details, false color, near-repeats, unsuitable motion and poor storytelling separately.

## Review and undo

The command prints the edit receipt digest. Keep it with the take. Use that value as
`$RECEIPT`. Reopen the result or restore the original timeline into a fresh directory.

```sh
leonardo recut Reel --sha256 "$HASH" --verify Take2 "$RECEIPT"
leonardo recut Reel --sha256 "$HASH" --undo Take2/Recut.json "$RECEIPT" --out Restored
```

- `Recut.json` records the source digest, approved starts, previous and selected starts,
  absolute change spans `[first,last,old_shot,new_shot]`, and file digests. It includes
  the direction and complete scan findings for a revision. The console lists up to 50 findings.
- `Pictures/0001.png` onward keep original bytes outside title intervals. A straight-alpha
  title is blended over the display codes at the source depth with nearest rounding.
  No new grade, interpolation or scene-linear conversion takes place. Title frames are
  recompressed without preserving ancillary PNG metadata. `Mix.wav` stays byte-identical.
- `Review.mp4` uses H.264 4:2:0, limited-range BT.709 code mapping, AAC and a 48 kHz movie
  clock. The checks cover decoding, stream format, track spans and every picture timestamp.
  WAV metadata and chapters stay with the lossless mix and are excluded from the viewing
  copy. Use the PNGs and PCM for mastering. Retain the original overlay and muted stems in Reel.
- Conflicting hard direction stops the export. A failure after writing starts may leave
  a partial folder. Require a successful exit and verified receipt. Retry in a new folder
  outside the source and all previous deliveries.
  Undo reconstructs the approved cut from the sealed inputs, even if a revision is damaged.
  On a deliberately faulty source, undo also restores the fault.

## Prepare another production

Write a trusted `Plan.json` and `Manifest.json` in the root of Reel. Here is a small
two-camera layout with six frames of overlap. The `revised` field in exchange packages
is optional and ignored. The approved edit in `cuts` always owns the baseline.

```json
{
  "film": "Valve", "size": [1920,1080], "fps": 24, "frames": 60,
  "shots": [
    {"name":"Wide","folder":"Shots/01","first":1,"last":33},
    {"name":"Detail","folder":"Shots/02","first":28,"last":60}
  ],
  "cuts": [1,31],
  "title": {"name":"End","folder":"Titles","first":49,"last":60},
  "audio": ["Mix.wav","Room.wav"]
}
```

Each shot folder holds exactly the absolute numbered frames from `first` through `last`,
including handles. The first Detail file above is `Shots/02/0028.png`. Use RGB PNGs
of one common depth, 8 or 16 bits. The even canvas may be up to 4096 × 2160. Set
`title` to null or provide full-frame straight RGBA8 PNGs under `Titles/`. Put stereo
integer PCM16 or PCM24 WAVs in `Sound/`, exactly 2,000 samples per channel per frame.
Use simple ASCII names. The current limits are 99 shots and 9,999 frames. Each media
file is limited to 128 MiB.

Write the manifest as a flat JSON object mapping each required relative POSIX path,
including `Plan.json`, to its lowercase SHA-256. Seal its digest outside the package.
See [the example packager](../evidence/recut/prepare.py). Unrelated documents and 3D data
are outside this command's checks. Recheck those separately before importing in any host.

## How the editor selects a result

A backward pass over the source ranges finds a legal start for every shot. Inside each
unbroken run of clean frames it updates the best eligible next cut as the start moves
one frame earlier. This accounts for a later shot that also needs handles. The order of
priority is hard constraints, total absolute cue error in samples, number of timeline
frames changing camera, total cut displacement and earliest starts. A valid cut with
no new direction therefore stays fixed. This optimizes measurable instructions. It
does not infer what a director wants to say.
