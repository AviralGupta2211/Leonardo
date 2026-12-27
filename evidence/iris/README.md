# IRIS · A 15-second product film under revision

[Brief #241](https://github.com/AviralGupta2211/Leonardo/issues/241) · [Reproduction and recovery](REPLAY.md) · [Measurements](measurements.json) · [Production path](../../docs/PRODUCTION_READINESS.md)

**Verdict — ready for supervised creative review.** A single Mac produced
an editable 1080p24 commercial, recovered an interrupted build, took a late
timing note, and revised the movement, light and sound. All media remains
private. This is one purpose-built production with a known subject. Its
checks cannot rate arbitrary footage.

A cool strip of light finds the name on a black 50 mm prime. The focus scale
travels to 1.5, nine steel leaves stop down and reopen, a collar locks and the
whole lens appears beside its wordmark. Five separately adjustable noise-based
effects tracks carry the action. There is no dialogue or music. The lens, stage,
rig, animation, titles and sound were authored for this experiment. The
[operator sample](REPLAY.md) comes from a CC0 dataset.

## Run it

Use a private output directory, trusted local tools and the [film environment](../studio-exchange/README.md).
The initial render takes hours. The compact evidence check uses Python 3.11
and the standard library. It checks internal consistency, without rendering or
requesting any of the private files.

```sh
python evidence/iris/check.py
python -m pytest -q tests/test_iris_*.py
python -m experiments.iris build output/Iris --blender "$BLENDER"
python -m experiments.iris verify output/Iris "$RELEASE_SHA" --blender "$BLENDER"
python -m experiments.iris.inspection output/Iris Cut "$RELEASE_SHA" output/inspection
```

Set `BLENDER` to the absolute binary path and use the production record digest
printed by your own build as `RELEASE_SHA`. Retain the scene digest too. Both
identify a particular run. See [the complete instructions](REPLAY.md) for
resume, the late changes, Apple decoding, controlled failures and rollback.

## What changed

| Take | Change | Evidence |
|---|---|---|
| Cut | Five shots start on 1, 61, 133, 205 and 277 | 360 full frames and 32 extra exposures for trimming |
| Revision | Extend the opening by four pictures | Only 61–64 change in the lossless sequence. Undo matches all 360 |
| Directed | An independent editor supplied a timing note after lock | Enter the blades at 130 and leave at 208. Six pictures change. Both the editor and disk methods restore the original |
| Candidate | Rebalance the rotation of the actual 156-ridge grip | Replace 38 exposures. Preserve contact frames, original sound and every other picture of Directed |
| Follow | Drive one friction layer with the new grip motion | Same picture digest as Candidate. 72,949 stereo sample frames change, confined to the focus event |
| Polish | Rebalance the mechanical mix and relight the coated glass independently | 39 pictures change in shot 3. All other lossless pictures match Candidate |

The note requested the nearest legal edit to sample 258,600. Frame 130 starts
at 258,000. The solver reported the 600-sample difference (12.5 ms) and
preserved the audio clock. Each release has 720,000 stereo sample frames.
All edit decisions refer to one-based picture numbers and zero-based samples.
The [constraint solver](../recut/README.md) and
[blind comparisons](../screening/README.md) are independent of the lens scene.

The recovery exercise removed shot 2's unused frame 57 and its receipt in a
copy before finishing. One resume command regenerated the missing pair.
The other 784 files retained their hashes and modification times. The rebuilt
frame differed by at most one 16-bit code. Both original edits' four movie
files matched byte for byte. This exercises a missing handle. An interrupted
**used** frame can change a release. Verify that case separately.

## What a future production can reuse

**Treat the camera operator as a choice.** [The intake review](../production-intake/README.md)
kept executable plug-ins out of Blender. A dedicated transform received 80
numeric samples from Camera Shakify at gain 0.012. Render all 72 frames of
the focus shot again at zero gain. Track movement across the two versions.
On the MP4, peak measured displacement was 2.29 px, RMS error from the
predicted median motion was 0.161 px and the 95th percentile error was
0.303 px. The zero and reversed controls failed. There was no compelling
creative advantage at this amplitude. Keep the control accessible.

**Measure a landmark and the event independently.** Across 29 sampled times
the largest leaf radius error in the rig was 0.00069 mm. This is a geometric
check, without tolerancing a physical lens. A [separate rule](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8130207764)
measured the pupil in 57 consecutive images. The worst original relative
error was 1.95% at frame 180. The opening and closing estimates each had
zero lag. One-frame offsets and a frozen interval failed. The scale detector
tracked about 890 px of movement and verified seating. The mix check tests
both channels of all five attacks using the corresponding stems.

**Change the part before smoothing the image.** The camera, grip and
reflections can move differently. A repeated pattern confuses flow even when
an individual ridge is stable. At the same decoded screen points the original
mean absolute change was 34.46 display codes. Following the actual surface
gave 1.085 codes. Use both measurements. A low residual on a visible subset
cannot clear hidden areas.

| Measured over the focus movement | Original | Retimed |
|---|---:|---:|
| Maximum projected pitch per step | 0.660 | 0.469 |
| Steps over half a pitch across visible features | 19,821 / 128,959 | 0 / 129,048 |
| Mean decoded change following the surface | 1.085 | 1.083 |
| Unresolved image-phase pairs out of 64 | 6 | 1 |
| Confident apparent phase wraps | 2 | 2 |

[The constrained fit](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131145473) redistributed
37 increments under local bounds while keeping total travel. Reopening the
new scene confirmed the geometry. A finer reflection repeats roughly three
times per ridge. **Apparent motion remains a risk.** The peak geometrical
step alone would have missed it. A future shot should test the material
pattern as well as displacement. Keep extra braking time when the cut allows.

**Retain unsuccessful treatments.** A [0.88-frame shutter](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131528667)
reduced median fine-band amplitude to 18% of the baseline, but the unchanged
scale test lost the 1.5 marking at frame 100. A different experiment used the
projected motion to estimate two half-exposures over the upper grip. We
[froze the 38 predictions](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8131978698) before rendering four new
0.84-frame references. The median ratio of crop errors was 0.207, fine-band
amplitude 0.203 and broader contrast 0.904. Every protected row stayed
identical. In motion, **31 of 64 pairs were inconclusive** and a horizontal
softness boundary was visible. Both treatments were rejected.

**Separate the light seen by the glass from illumination of the blades.**
Moving the strip cleared the glare but left only 42–49% of the original
surrounding brightness. [Two receiver groups](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8132386769) retained
92–98% of it at frames 160, 168 and 176. No pixel inside 90% of the estimated
radius exceeded the bright threshold at these three samples. They are reused
development frames. The split is deliberately art-directed. It makes no claim
about a manufactured coating or a physically equivalent studio.

**Listen after a timing repair.** A modeled shift of up to 105 ms in
intermediate grip positions motivated the Follow variant. This is a trajectory
difference, independent of the measured onset timing. More detailed contact
modeling did not establish an audible advantage. The bigger concern was the
weight of the collar and lock. The [separate mix pass](https://github.com/AviralGupta2211/Leonardo/issues/241#issuecomment-8132533382)
keeps the focus texture of Candidate, reduces the seating click by 2 dB, and
lowers the collar travel and lock by 4 dB. In the isolated audition the
compressed picture stream was unchanged. Integrated loudness moved from
−18.7 to −19.7 LUFS. These values describe this review copy only.

## Verification and limits

All six edits passed verification again after relocation. FFmpeg and Apple
AVFoundation decoded both deliveries for each version. In each file we checked
360 pictures and 720,000 stereo sample frames. In the FFmpeg decode, the
five mechanical attacks on both channels matched the expected samples
across all twelve exports.

The final aperture pass cost a further 2,489.1 seconds of rendering for 39
exposures, including the three linked pilot frames. In the revised shot the
worst relative pupil error reached 2.24% at frame 181. Both aperture events
kept zero frame lag. A small red reflection returns abruptly around frame
182 (7.54 s). Review frames 181–185 at normal speed. Keep Candidate available
to compare the original reflection and louder mix.

- In Blender the timeline comparison allows at most one 8-bit code for
  rounding. The disk conform checks 16-bit pictures. The editor can emit a
  silent tail, measured separately from the sample-exact master. Use a fresh
  encode to test a compressed file, since changed inter-frame predictions can
  affect pixels beyond an edit.
- The delivery is display-referred SDR with limited-range BT.709. The
  converter checks a neutral ramp and 144 tiles on every frame. The MP4 uses
  CRF 8 because less expensive settings exceeded a test tolerance. Fine edge
  quality and calibrated viewing still matter. A high source-to-codec PSNR
  cannot tell whether a lens looks real.
- The [stage rehearsal](../studio-exchange/README.md) carries cameras,
  rigid parts and timelines. A separate 24-frame Blender USDA gauge returned
  within 0.00013 px in projection. Native Unreal, After Effects, materials,
  edge parity and display calibration remain open.
- Reviewers inspected randomized clips as ordered frames, full-size samples
  and separate audio auditions. Automated review is vulnerable to bias and
  untested real-time perception. No human approval, calibrated screening or
  public distribution is recorded.

## Cost and next decision

One M3 Pro with 18 GPU cores and 18 GB unified memory ran Blender 4.5.18 LTS
Cycles on Metal. The cap was 144 adaptive samples at threshold 0.012.
The 392 original exposures, including handles, totalled **10,101.6 seconds**
(2 h 48 min 22 s). The aperture accounted for 4,706.2 seconds. The resumed
385-exposure process peaked at 6.41 GB. First finish including the two
exports, undo and checks took another 1,412.7 seconds. The 72 zero-gain
controls took 1,392.2 seconds. The physical focus change needed 655.9 seconds
of rendering. See [measurements](measurements.json) for the other runs.
Concurrent wall times overlap. Setup, scheduling, failed look development,
agent effort and electricity were not completely metered. No additional paid API or application
was needed to make the film.

The director supplied the quality objective and the objection to an earlier
flat study. The production, subsequent notes and operational recovery used
agent work, scripts and existing local tools. No manual keyframe or frame
painting pass was recorded. This was a supervised research run with several
agent decisions and interventions. It has no matched conventional control
for the full workflow and earns no 10× claim.

At the next screening, check the fast knurling in motion, the colored reflections,
the camera settling after the lock and the apparent mass of the contacts.
A convincing next test is a different subject with a moving obstruction, a
reveal and a surprise edit handled by a second operator. Keep one version
frozen for the [six-brief protocol](../../docs/LEONARDO_III.md).
