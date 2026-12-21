# Offline take review

Give reviewers access only to `blind/`. Keep the input JSON, the enclosing set directory and `owner.json` private. Record decisions by set and numeric ID before opening the owner file.

## Prepare the inputs

Use the checkout's Python with Pillow and the local FFmpeg installation with `ffprobe`. The tool runs offline and reads finished takes directly. Create a private UTF-8 file at `/path/to/reviews/takes.json`. Replace the sample paths with absolute paths to your take folders. Use unique, nonblank keys.

```json
{
  "first": "/path/to/reviews/source-a",
  "second": "/path/to/reviews/source-b"
}
```

Each folder must contain exactly `frame_0001.png` through `frame_0096.png` in its numbered sequence. Supply single, opaque 8-bit RGB PNGs and a matching FFmpeg `preview.mp4` with 96 frames at the same size. Use regular files and keep the inputs stable. Other sidecars stay behind.

Default size is 640 × 360. To review HD inputs add `--size 1280x720` or `--size 1920x1080` to each standalone preparation command. All inputs in that set must match. The contact sheets keep their original layout. The legacy take runner and optical shortcut still require 640 × 360.

Use the same encoding settings for all previews. Supply video only, without custom metadata, identifying overlays or chapters. The tool checks frame count, dimensions, streams, chapters and tags with `ffprobe`. It permits standard FFmpeg technical fields and rejects unexpected tags. The movie is copied byte for byte. The check cannot detect identifying content in pixels or arbitrary embedded payloads, or prove that the movie matches the stills.

## Build independent sets

Set `LEONARDO` to the absolute checkout path and `REVIEW_ROOT` to the absolute directory containing the private JSON. Choose an unused output directory under an existing private parent outside the source folders. Run once per set. Each invocation shuffles with operating system randomness. Independent orders can coincide, especially for two takes.

```sh
LEONARDO=/path/to/checkout
REVIEW_ROOT=/path/to/reviews

"$LEONARDO/.venv/bin/python" -B "$LEONARDO/experiments/take_blind.py" \
  --input "$REVIEW_ROOT/takes.json" \
  --out "$REVIEW_ROOT/set-01"

"$LEONARDO/.venv/bin/python" -B "$LEONARDO/experiments/take_blind.py" \
  --input "$REVIEW_ROOT/takes.json" \
  --out "$REVIEW_ROOT/set-02"
```

Success is silent with exit code 0. Invalid inputs or an existing destination return 2. The tool stages the entire set privately before publishing `blind/`. Existing destinations stay untouched.

## Review and decode

Each ID folder such as `001` holds exactly 12 files.

- Watch `preview.mp4` in full.
- Read `sheet_01.png` through `sheet_06.png` left to right, top to bottom. Each 1280 × 720 sheet holds 16 consecutive 320 × 180 tiles in a 4 × 4 grid. The first page starts at frame 1 and the last ends at frame 96.
- Inspect `frame_0001.png`, `frame_0024.png`, `frame_0048.png`, `frame_0072.png` and `frame_0096.png` at the requested resolution.

Pillow writes fresh PNGs from pixels. Review files and directories receive a common modification time. The sibling `owner.json` has mode `0600`. Find the reviewed ID among the values of `key_to_id` to recover its original key. Use that set's own file. The `prep_seconds` object records elapsed seconds by ID for source checks, movie copying and verification, PNG decoding, resizing and writing. It excludes the shared final publication step.

## Local verification

The tests generate synthetic takes using FFmpeg with libx264. Use the same shell variables as above.

```sh
cd "$LEONARDO"
TOOL="$LEONARDO/experiments/take_blind.py"
TEST="$LEONARDO/tests/test_take_blind.py"
TMPDIR="$REVIEW_ROOT" "$LEONARDO/.venv/bin/python" -B -m pytest -p no:cacheprovider -q "$TEST"
"$LEONARDO/.venv/bin/ruff" check --no-cache "$TOOL" "$TEST"
"$LEONARDO/.venv/bin/ruff" format --check --no-cache "$TOOL" "$TEST"
```
