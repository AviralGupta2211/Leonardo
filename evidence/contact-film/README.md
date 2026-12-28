# CONTACT · put a working part into a photographed switch

[Issue #260](https://github.com/AviralGupta2211/Leonardo/issues/260) · [Readiness](../../docs/PRODUCTION_READINESS.md) · [Source](../../experiments/contact_film)

An operator can move an impact after assembly and keep the camera original intact.
The test has two distinct cuts. The continuous 24 fps shot keeps the full pre-flip
action including the foreground crossing. The other cut opens up time for a
74-frame view inside the mechanical idea. It delays the return to the same
photograph. It does not claim that the original device contained this mechanism.

This package contains the method and synthetic tests. Keep the film, measurements,
observations and viewing decisions outside the repository. A good result on
this particular bracket would not establish general tracking or permission to
release a film.

## Attribution and limits

The private exercise uses LGR's [Clicking a 1959 Cherry mechanical keyboard
switch](https://commons.wikimedia.org/wiki/File:Clicking_a_1959_Cherry_mechanical_keyboard_switch.webm)
under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
Trimmed, conformed and edited with original CG and new sound effects. Original
audio omitted. Keep the credit, changes and license with every viewing copy.
No endorsement, performer release, client approval or commercial clearance is
implied. The repository does not fetch footage. Keep the licensed original
read-only and preserve a verified separate backup.

## Evidence to retain

1. Freeze sparse disks from the original only before viewing the composite.
   Include protected foreground, exposed metal, blur uncertainty, an unaffected
   control, occlusion onset and recovery. In an independent observations JSON
   give `rights.sha256` the original SHA-256 and `samples` an array of objects with
   `frame` (native zero-based), `x`, `y`, `radius` (pixels, integers) and `label`
   (`foreground`, `exposed`, `uncertain`, `unchanged`). Record its digest separately.
   Provide real overlap with the element on both sides of the crossing. A
   sparse disk does not establish fractional opacity along a moving edge.
2. The framing, time range, reference, search regions, actuator design,
   optical prior and rejection limits are authored inputs. The camera proxy
   uses the bracket. A second detector measures the brass for comparison
   with a fixed pose, plane motion and a height correction. Keep measurements
   against visible observations separate from tracking confidence. Report
   missing observations and disagreements. Exclude calibration and never
   score inferred positions through the thumb as observed truth.
3. Composite the projected RGBA16 element in an approximate display-linear
   space. Compare with fixed placement. Keep the visibility, foreground,
   coverage, light and shadow layers. Inspect the complete full-size image,
   including the edge in motion. Rim sharpness, reflected light and texture
   are local estimates. The motion integral assumes half of a source period.
   The macro uses real shutter rendering. There is no calibrated light field.
4. Score the lossless plates against the original. Inspect the returned
   `witness_coverage`, missing samples, actual foreground and exposed overlap,
   changed protected pixels, visibility error, unaffected controls, reacquisition
   and uncertain zones. Reject leakage or unjustified disappearance. A
   self-mask test is only a consistency check. Keep annotations independent.
5. Observe the action in both decodes, including motion of the vanes and the
   press/release transients in each channel. Compare lossless frames, ProRes,
   review AVC and PCM separately. A compressed frame can change outside an
   edit. Do not infer collateral scene damage from that alone.
6. Give unlabelled alternatives to independent viewers. Check recognition
   of the part, focus, weight, continuity across the insert, readable contact,
   specular flashes and the ending. Record objections even on technical success.
   Reserve aesthetic and release approval for actual authorized reviewers.

## Run the public controls

Use the trusted project environment with Python 3.11+, NumPy, OpenCV and pytest.
Check the skip count. These tests use generated inputs and no movie assets.

```sh
python -B -m pytest -p no:cacheprovider -q -rs tests/test_contact_film*.py
```

The controls exercise misleading movements, incomplete camera histories, edge
contamination, swapped or missing pictures, channel changes, incomplete shutter
probes, muted cues, chronology, permissions on the original, and rollback.
They do not launch Blender.

## Local replay

Use a trusted private workspace without other writers, Blender 4.5.18 LTS,
FFmpeg and ffprobe with the project codecs. All directories below are physical,
absolute and distinct. Run from the checkout with a fresh existing `W`, the
read-only original `SOURCE` accepted by `plate.py`, the frozen `MARKS`, its
`MARKS_PIN`, and the trusted Blender executable `B`. Keep the environment fixed.
Commands are staged. Set each uppercase digest variable from the indicated
stdout before continuing. Archive the exact source revision, tool versions,
receipt hashes, attempt logs, operator inputs, wall times and peak memory.
Never load projects or manifests from untrusted sources. Digests identify
approved local inputs and cannot establish their provenance on their own.

```sh
contact() { python -B -m "experiments.contact_film.$1" "${@:2}"; }
expose() {
  "$B" --background --factory-startup --disable-autoexec --python-exit-code 1 \
    -P "experiments/contact_film/$1.py" -- "${@:2}"
}
# Bash. SURVEY -> S, OBJECT -> O, INSERT -> I.
contact fitting "$SOURCE" "$W/Solve"
expose element "$W/Solve" "$S" "$W/Object" --width 384 --samples 64
expose bench "$W/Macro" --width 1920 --samples 192
```

Use `--device cpu` on each exposure command if Metal is unavailable. Keep the
same device throughout each shot. To resume a partial capture use `--owner`
with its pinned scene digest. Every existing picture and receipt is checked
before filling a gap. A mismatch or an orphaned receipt requires investigation.
Keep the original and use another folder for a fresh attempt. The source
fingerprint includes the inventory code. Keep the exact build with the shoot.
Always inspect older versions on a separate working copy.

For a read-only camera check, repeat the original `element`, `bench` or
`recut` command with `--verify --owner "$PIN"`. Use the original receipt
for that camera, distinct from the study or parent receipt. Verification
refuses missing or malformed owners before accessing a study or output.
It checks the editable project. Check the separate roll inventory too.
Omit both flags only when you intend to build a new owner in a fresh folder.

The timing check uses the same movement evidence for the continuous take,
the delayed performance and the [shorter edits](../match-cut/README.md).
Look at the reported bracket and missing observations. The action must
remain measurable through live frame 129. The finger can conceal the
blade after that point. A covered interval cannot certify an unseen event.

For every jump, even between consecutive resolved exposures, reject a
stationary blade explained by a change of gain and offset in either half.
Saturated highlights can defeat a linear fit. Also fit a lookup table from
each observed green level to the mean corresponding level in the other
exposure, then repeat in reverse. If this explains the change, do not date
the jump. This can withhold a decision on an edge with too little texture.
Each observable pad state must agree with the direction of travel.
When one exposure loses the blade trace, look for an opening between the
contact pads relative to the upper jaw. Check three neighbouring strips
against a stationary feature with changed gain and brightness. Reject
inconsistent pad states. If all three exposures lack pad readings, require
an endpoint mixture with spatial evidence in both halves of the blade patch.
Uniform brightness samples cannot establish movement. This calibration is
specific to this switch, framing and resolution. Keep signed waveform checks
separate from the exposure-level decision about the visible action.

Write inspection reports outside the assembly. Verification needs writable
scratch space beside the film so an interruption cannot leave temporary
probes inside the sealed inventory. On a complete shoot record `receipts`
from the first and second rows below as `RO` and `RI` respectively.

```sh
python -B - "$W" "$S" "$O" "$I" <<'PY'
import sys
from pathlib import Path
from experiments.contact_film import stock
root, survey, obj, insert = sys.argv[1:]
print(stock.camera(Path(root) / "Object", obj, study=survey))
print(stock.camera(Path(root) / "Macro", insert))
PY

# ASSEMBLY -> A. Inspect the result before progressing.
contact weave "$SOURCE" "$W/Solve" "$S" "$W/Object" "$O" "$RO" "$W/Seat"
contact inspection "$SOURCE" "$W/Seat" "$A" "$MARKS" "$MARKS_PIN" "$W/Audit.json"

# PROJECT -> P0, P1, P2. REVISED -> R. RECEIPTS.receipts -> RR.
contact project "$W/Seat" "$A" "$W/Continuous"
contact project "$W/Seat" "$A" "$W/Directed" --insert "$W/Macro" "$I" "$RI"
expose recut "$W/Macro" "$I" "$W/Later"
contact project "$W/Seat" "$A" "$W/Revision" --insert "$W/Macro" "$I" "$RI" \
  --alternate "$W/Later" "$R" "$RR"

# FILM -> F0, F1, F2. Each fresh output has its own Cut.blend and rights record.
contact screen publish "$W/Continuous" "$P0" "$W/Live" --blender "$B"
contact screen publish "$W/Directed" "$P1" "$W/First" --blender "$B"
contact screen publish "$W/Revision" "$P2" "$W/Second" --blender "$B"

replay() {
  contact screen verify "$1" "$2" --blender "$B" &&
  contact evaluate "$1" "$2"
}
replay "$W/Live" "$F0"
replay "$W/First" "$F1"
replay "$W/Second" "$F2"
contact screen restore "$W/First" "$F1" "$W/Undo"
contact delta "$W/First" "$F1" "$W/Second" "$F2" "$W/Undo"
```

The variant reopens the lens owner and retimes three channels with smooth
entry and exit. A separate fine grid includes both shutter shoulders. Only
local shutters 28–46 are eligible for replacement. The first pictured
trip and the corresponding effect move by two frames. Preserve the other
live events and room tone. The one-based film clock starts at audio sample
zero, with 2,000 stereo pairs per frame at 48 kHz. The timeline uses a
separate master mix and editable muted stems. Keep the original owners and
full exposure rolls, including any interrupted attempts. Restore into a
new destination and recheck it against the original film digest. Revert
the integration commit to withdraw the code without touching the shoots.
