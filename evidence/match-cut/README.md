# Keep the eye on the part through a change of scale

[Issue #263](https://github.com/AviralGupta2211/Leonardo/issues/263) · [Continuity controls](../contact-film/README.md) · [Camera, edit and tests](../../experiments/match_cut)

A close-up can make a tiny change visible or hide the very action that matters.
Compare two timings for a mechanical insert. Keep the full crossing available
for technical review even when the edit ends earlier. These are shot-specific
experiments. Passing a frame test cannot establish that viewers understand the
mechanism.

## What changes in the cut

All ranges below are one-based and inclusive at 24 fps. The mix uses exactly
2,000 sample pairs per picture. The first onset is zero-based in each channel.

| Cut | Source path | First accent | Duration |
|---|---|---|---|
| Before | Live 1–27, long detail 5–44, Live 28–129 | Frame 59, sample 116000 | 169 frames |
| After | Live 1–31, new detail 1–27, Live 59–129 | Frame 28, sample 54000 | 129 frames |

Before expands time. Its first click follows the trip in the insert. The
immediate return to a depressed key has no second attack. After keeps the
actual first impact and replaces part of a hold with a move into the same
object. The high angle reveals the face. The artist chooses how far to travel
and where to return. The animation uses a changing view, perspective, focus,
occlusion and shutter integration in an editable Cycles scene.

The optional inlay treatment keeps the filmed front rim. It places the CGI face
into the original surface instead of fabricating a second lip. A narrow filter
preserves the red highlight, with additional vertical softness during a jolt.
A second, wider estimate takes over when too little metal remains visible.
Only fully clear pixels can contribute colour to a neighbour. A gradient in
the confidence near a blurred hand limits hard seams. The colour approximation
is specific to this plate. Test the unmodified face alongside it. A recessed
treatment can lose information in shade.

## Public controls

Run from the repository root using Python 3.11 with the film environment
(NumPy, OpenCV, pytest) and Node 18 or newer. Check for skipped tests.
The fixtures contain no production media.

```sh
python -B -m pytest -p no:cacheprovider -q -rs tests/test_match_cut*.py
node --test experiments/match_cut/test_editor.cjs
```

The tests cover independent source schedules, moving targets, contaminated
colours, a line at an occluder, missing handles, shifted digital sound, wrong
owners, timing slips and malformed inputs. Mocked headers and hosts cannot
prove real decoded pictures or native application behaviour.

## Private exercise

Use the read-only, verified original and the independent controls from
[CONTACT](../contact-film/README.md). It uses LGR's
[Clicking a 1959 Cherry mechanical keyboard switch](https://commons.wikimedia.org/wiki/File:Clicking_a_1959_Cherry_mechanical_keyboard_switch.webm)
under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), trimmed,
conformed and re-edited with original CG and effects. Original audio omitted.
Keep the changes, author, source and license beside every viewing copy. Keep
footage, identities, measurements and votes private. No performer release,
endorsement, client approval or commercial clearance is implied.

Use a trusted local workstation, Blender 4.5.18 LTS, the tested FFmpeg and
FFprobe, and a fixed environment. Only use files produced by this trusted
build. No other writers. Keep separate, verified backup media. Set these
variables in a private terminal.

- `W` is a new, existing physical work directory. Use absolute paths.
- `SOURCE` is the original, `B` the trusted Blender executable.
- `LIVE` is the verified full assembly including controls, five matte and
  lighting layers, 142 pictures and its independent assembly pin `L`.
- `MACRO` is the initial 74-frame insert owner with its owner pin `M` and
  external receipt digest `R`. Keep the original direction, not a retime.
  Use the same underlying mechanism for each camera.

Render the new angle once. `--device cpu` is available when Metal is absent.
On a partial run use `--owner "$D"` with the trusted original owner receipt.
To check the saved camera without rendering, supply both `--verify` and
`--owner "$D"`. The command rejects an absent or empty verification receipt
before creating any files. Check the separate roll ledger for the exposures.
An interrupted roll must pass the full inventory and device check before
any missing exposure is added. Keep the shooting code with each take. A new
version can change a receipt even if it leaves the images untouched. Test
an older build on a disposable copy. Keep lost or mismatched receipts for
diagnosis and start any fresh shoot elsewhere.

```sh
"$B" --background --factory-startup --disable-autoexec --python-exit-code 1 \
  -P experiments/match_cut/shoot.py -- "$W/Detail" --width 1920 --samples 192
# Retain DETAIL as D. Retain LEDGER from this independent roll check as P.
python -B -m experiments.match_cut.roll "$W/Detail" "$D"
```

Build in fresh directories from the original owners. Each successful command
prints a RELEASE digest. Keep the digests separately. Assign them to `F`, `G`
and `H` in order before the verification step. Preserve each attempt and its
code revision. The optional treatment reuses the same detail exposure ledger.

```sh
cutcheck() { python -B -m experiments.match_cut.finish "$@"; }
cutcheck make "$LIVE" "$L" "$MACRO" "$M" "$R" Before "$W/Before" --blender "$B"
cutcheck make "$LIVE" "$L" "$W/Detail" "$D" "$P" After "$W/After" --blender "$B"
cutcheck make "$LIVE" "$L" "$W/Detail" "$D" "$P" After "$W/Inlay" --blender "$B" --inlay "$SOURCE"
cutcheck verify "$W/Before" "$F" --blender "$B"
cutcheck verify "$W/After" "$G" --blender "$B"
cutcheck verify "$W/Inlay" "$H" --blender "$B"
cutcheck restore "$W/Before" "$F" "$W/Restored"
cutcheck verify "$W/Restored" "$F" --blender "$B"
```

The project uses relative paths. Leave writable space next to the film for
verification scratch. Reopen the exact camera project and cut.
Check both sides of every join, each exposed stem alone, the audible mix and
both deliveries. A native floating mix can have silent tail padding. Keep the
external integer master and the exact presentation interval. Require the
decoded impacts to agree with the exposure trace in each movie. This test
checks presentation timing. It cannot date a physical contact between two
exposures. The lossless timeline and the exported picture decisions are
checked separately from the six native sequence editor probes.

For one unresolved blade exposure, inspect the gap between the contact pads.
The detector follows the upper jaw vertically and looks for a bright slot
between dark pads across three neighbouring strips. An open slot requires
consistent position and contrast in all three. Fit brightness and positive
gain to each registered profile. Reject openings explained by a brighter
stationary feature, including during vertical recoil. If the slot is visible anywhere
in the bracket, both endpoint states must agree with the observed movement
and the middle state must resolve. Reject partial traces. Only if all three
exposures lack pad readings can the [shared detector](../contact-film/README.md)
use a blade blend. In that case,
a two-strip blend must fit both sides better than a stationary contrast
change. Reject ambiguous or high-residual mixtures. These regions and
thresholds describe this HD switch only. Re-establish them on new footage.

### Measure before choosing

```sh
python -B - "$W" <<'PY'
import json, sys
from pathlib import Path
from experiments.match_cut.gaze import measure

work = Path(sys.argv[1])
for name, mode in (("Before", "Long"), ("Before", "Before"),
                   ("After", "After"), ("Inlay", "After")):
    folder = work / name
    result = measure(folder / "Live", folder / "Detail", mode)
    print(name, json.dumps(result, allow_nan=False))
PY
```

Use the red patch as a possible target. The dominant patch can switch between
two stationary objects. The result measures screen displacement. Eye
movements remain unknown. Inspect ambiguity flags, apparent
axis changes, scale and the velocity estimates on both sides. A nearly
circular patch need not have a stable axis. Sweep the intervening integer
thresholds as well as the endpoints. When fitting motion blur across strips,
require a strip that supports both the proposed displacement and trail.
Check the original and new foreground against
the same independent marks. Look for abrupt changes in sharpness and wear at
contact, under the shadow, on recoil and through the full crossing. Keep
the comparison against the untouched photo. Record wall times, device,
failed trials and operator choices separately from the camera costs.

Compare the full cuts in randomized order. Ask which action a viewer saw
before naming the intended effect. Record whether the person or agent
watched synchronized playback. A clearer mechanism can justify retaining
the earlier timing even when the estimated target jumps farther. Preserve
the full 142 frames and the complete detail in either case.

### After Effects rehearsal

After includes a copy of the reviewed `editor.jsx` as `Contact.jsx`. In an
authorized native test, use a new disposable, empty project and an isolated
working copy. Verify the package before running the script and keep the
original closed. It proposes two opaque picture sequences with full handles,
three picture layers, the stereo master and five silent, editable stems. No
download, project save or application preference change is requested.

Inspect frame rate, scaling, alpha and colour handling. Check all 129 source
addresses, the two joins and exact 258,000-sample stereo clock. Save a separate
test project, reopen, revise a timing, render the result and compare decoded
samples and images. Undo the group or discard the copy. The Node recording
model exercises the planned import decisions. Native execution, saves,
playback, colour parity and returned media all still require the application.
