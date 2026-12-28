# Keep a director's note on the intended exposure

[Issue #267](https://github.com/AviralGupta2211/Leonardo/issues/267) · [Code](../../experiments/cut_notes) · [Independent screening](../screening/README.md) · [Reversible edit](../recut/README.md)

One person may say “soften the glint here” at frame 51. Take ten pictures off
the front and the glint could now be at 41. A light change might have removed
it, or the editor might have reused the exposure twice. Give the next operator
a source address, the status of the picture and the sound that were actually
reviewed, and a clear reason to stop when a match would be a guess.

## Try an edit without a movie

From the repository root with Python 3.11 or newer, run the synthetic example.
The handoff uses the standard library. Tests also use pytest.

```sh
python -B -m experiments.cut_notes.example
python -B -m pytest -p no:cacheprovider -q tests/test_cut_notes*.py
```

The example uses stand-ins for input identities. Each mark refers to the last
sample in a picture interval. The output columns show the old frame, decision,
candidate frame, sample, occurrence count in the revision and permission to
reuse a *reference*. The small example gives these results.

| Old frame | Result | Revised frame | Sample per channel | Direct reference |
|---:|---|---:|---:|---|
| 1 | unchanged | 1 | 1999 | yes |
| 2 | missing | — | — | no |
| 3 | moved | 2 | 3999 | yes |
| 4 | ambiguous, two occurrences | — | — | no |
| 5 | substituted source | 5 | 9999 | no |
| 6 | changed picture | 6 | 11999 | no |
| 7 | changed sound | 7 | 13999 | no |
| 8 | unchanged | 8 | 15999 | yes |

The command below also reports separate change flags. A substituted source can
have an unchanged finished picture. A single address with changed content is a
**candidate for inspection**. A direct reference requires exactly one occurrence
in each cut with identical asset, final picture and audio interval bytes.
A different approved reviewer still has to decide whether the note matters.
There is no code path here for granting approval, changing media or launching
another worker. No text from the note is included in the command's output.

## Capture the owner's record

Run on a trusted, stationary, private POSIX workspace. The operator must supply
the verified edit list, never infer it from filenames or the note. Use a stable
roll name for one source and its revisions. Give a different angle a new roll.
The primary exposure is the anchor. The complete picture after all titles,
grades and compositing is the comparison. For example, this two-picture layout
uses the same first shot as the longer program.

```py
from pathlib import Path
from experiments.cut_notes import ledger, observe

root = Path("/absolute/private/trusted/short-cut")
rows = [
    ("view-one", f, root / f"Plates/{f:04}.png", root / f"Pictures/{t:04}.png")
    for t, f in enumerate((11, 12), start=1)
]
index = ledger.check(observe.capture(
    "practice", "first", root / "Review.mp4", root / "Mix.wav", rows
))
note = ledger.anchor(index, 2, "Check the small bright edge.", offset=185)
for filename, data in (("first.json", index), ("mark.json", note)):
    with (root / filename).open("xb") as stream:
        stream.write(ledger.canonical(data))
    print(filename, ledger.digest(data))
```

Keep the printed SHA-256 receipts separately in approved custody. Repeat for the
revision with a new cut identifier and its own inputs. Recheck the cut against
the approved owner and the screened movie whenever work resumes. Always validate
the delivery, licenses and decoded picture and audio clocks independently.
The capture step reads the bytes supplied by the operator. It cannot establish
that an MP4 actually contains those pictures or that the cut list is honest.

For comparison, supply three independently held receipts and physical paths.

```sh
python -B -m experiments.cut_notes.ledger \
  "$FIRST" "$FIRST_PIN" "$MARK" "$MARK_PIN" "$SECOND" "$SECOND_PIN"
```

An error or missing receipt holds the reference. Keep the private record and
original edit. To undo a switch, compare against the original index and an
independently checked original package. Never recompute a trusted receipt from
an unexpected return. These records have hashes, no signatures.

## Time and trust limits

- Exactly 24 whole frames per second, one through 1,440 pictures per cut.
  Frame numbers start at one. Sampling is 48 kHz PCM16 little endian stereo,
  in a simple RIFF WAVE with a 44-byte header. Each interval contains 2,000
  sample pairs. The sample for an observation at frame `f` and offset `p` is
  `2000 * (f - 1) + p`, where `0 <= p < 2000`. A visual mark defaults to the
  first sample. Subframe physics and synchronization are separate checks.
- Use distinct physical files for asset, picture, movie and mix roles.
  Repeated references to a path within one role are permitted. Absolute local
  paths only, without symlinks or hard links. Limits are 64 MiB per still,
  512 MiB per movie and 8 GiB total. The stamp checks are not an atomic snapshot.
- Keep show, cut and roll names in the ASCII vocabulary defined by
  [the validator](../../experiments/cut_notes/ledger.py). Each document is
  compact, sorted UTF-8 JSON terminated by a single LF. Review text can use
  newlines. Control and directional formatting characters are rejected.
  Treat even a validated comment as untrusted plain text.
- The matching unit is the primary exposure. A dissolve, generated in-between,
  mixed time bases or a note about multiple interacting layers needs the full
  editorial record and a new review. Browser seeks are approximate. Confirm
  frame numbers against an exact still. A different PNG encoding or dither
  can hold the result for review even when it looks the same.
- Tests include sample boundaries, repetitions on both sides, changed inputs
  during capture, aliases, document limits, conflicting source maps, stale
  review keys and edits that preserve one component but replace another.
  Keep all actual media, cue sheets, digests and decisions local.
