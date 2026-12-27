# Recut rehearsal · A strike between two cameras

We froze [the editor](https://github.com/AviralGupta2211/Leonardo/commit/643cd6302c8ae71b1a5589a82ffdc1dc41a5b4d1)
and two private takes. A separate Codex agent acting as director then saw only the clock,
available cameras and sound events. We asked for a feasible change different from the
[previous three-frame edit](../forge-control/README.md). This tests a new combination of
constraints on familiar material. Its scope is a single overlap. No human has rated this cut.

**The request** was to keep the strike at sample 73,071 in the wide, then show at least two
full close-up frames before the frame containing 80,988. Preserve Drive at frame 73 and
the sound. Prefer the cut one third of the way from the first strike to the next. The
[translation](direction.json) was made by the operator. The editor accepts structured
direction. It does not parse prose or detect strikes.

**The decision** was frame 39. The two legal choices were 38 and 39. At 48 kHz their distances
from the preferred start at sample 75,710 are 1,710 and 290 samples. Survey now owns
frames 1–38, Contact 39–72 and Drive 73–96. Only frames 37 and 38 changed. Every mix byte
and the remaining 94 pictures matched the approved sources. Undo recovered all 96.

**The repair** started with another copy of the same inputs. We deliberately repeated
Contact frame 37 at 38 and sealed it as a new source. Detection found that one repeat,
without a direction file. Holding Survey through frame 38 covered it. The repair and the
director's request happened to select the same pictures. Count this as one overlap. Requiring
Contact to start at 37 while excluding 37, and separately locking the faulty picture, produced
two explicit refusals and no output directories.

## Measurements

[Results with exact revisions, digests and process times](results.json). One run per task
on Apple M3 Pro with 18 GB, Python 3.11, NumPy 2.2.6, OpenCV 4.11 and FFmpeg 9.1.
Other rendering and checks were in progress. These are observations under load. No speedup
is claimed. The shell clock covers a fresh process and any requested export and in-process
checks. A separate verification reopened each result. The receipt's internal timer starts
inside the command. No service, human intervention during a command, 3D render or sound
synthesis was needed. An operator prepared the package, translated the direction and
ran the checks.

| Task | Wall seconds | User + system CPU seconds | Separate verification seconds |
| --- | ---: | ---: | ---: |
| Direction with viewing movie | 14.20 | 33.60 | 2.78 |
| Repeat scan and repair with viewing movie | 18.20 | 37.66 | 2.93 |
| Restore sequence and PCM | 5.96 | 5.84 | 1.37 |

Accessing handles avoids a scene render. All 96 destination PNGs are still written and
verified for each edit. The two viewing copies are full encodes. The timings exclude
the earlier shoot, the package and fault preparation, and the independent comparison.
Use a shot with different motion, titles and more than one movable boundary before
generalizing. Exact repeats cannot detect near-freezes, poor performances or bad lighting.

Independent review of the first candidate found four additional failure paths. Two
directions could silently replace one another. The filesystem could accept another
capitalization of a source path, and an undo inside a saved take invalidated that
take. WAV cue markers could also introduce an unexpected chapter track in a viewing
file. The command now rejects duplicate options, checks physical parent directories,
keeps new output outside earlier deliveries and excludes chapters from the MP4.
The table records the original frozen run. The planner and its requested direction
are unchanged.

## Reproduce

Use a clean checkout and [the editor setup](../../docs/RECUT.md). Set `FORGE` to a trusted
local [Forge rebuild](../forge-control/README.md) containing `Studio` and `Show`. The source
folder and outputs stay private. Use fresh paths under the ignored output folder.

```sh
set -eu
mkdir -p output
T=output/recut-case
mkdir "$T"
D=evidence/recut
GOOD=$(python "$D/prepare.py" "$FORGE" "$T/Original")
BAD=$(python "$D/plant.py" "$T/Original" "$GOOD" "$T/Repeat")
leonardo recut "$T/Original" --sha256 "$GOOD" --direction "$D/direction.json" \
  --out "$T/Strike" --review > "$T/strike.json"
leonardo recut "$T/Repeat" --sha256 "$BAD" --repair \
  --out "$T/Rescue" --review > "$T/rescue.json"
recut_receipt() { python -c 'import json,sys; print(json.load(sys.stdin)["receipt"])' < "$1"; }
KEY=$(recut_receipt "$T/strike.json")
leonardo recut "$T/Original" --sha256 "$GOOD" --verify "$T/Strike" "$KEY"
leonardo recut "$T/Repeat" --sha256 "$BAD" --verify "$T/Rescue" "$(recut_receipt "$T/rescue.json")"
leonardo recut "$T/Original" --sha256 "$GOOD" --undo "$T/Strike/Recut.json" "$KEY" \
  --out "$T/Restored" > "$T/undo.json"
leonardo recut "$T/Original" --sha256 "$GOOD" --verify "$T/Restored" "$(recut_receipt "$T/undo.json")"
python "$D/check.py" "$T/Original" "$T/Repeat" "$T/Strike" "$T/Restored" "$T/Rescue"
leonardo recut "$T/Original" --sha256 "$GOOD" --direction "$D/conflict.json" \
  --out "$T/Impossible" && exit 1 || test "$?" -eq 2
leonardo recut "$T/Repeat" --sha256 "$BAD" --repair --direction "$D/locked.json" \
  --out "$T/Locked" && exit 1 || test "$?" -eq 2
test ! -e "$T/Impossible"
test ! -e "$T/Locked"
python -m pytest -q tests/test_recut*.py
```

The [independent check](check.py) reconstructs expected sources and repeats from the
two original sets. It never imports the planner or trusts the edit receipts. Compare
each run to its own sources. Independent Cycles renders can differ in low bits.
