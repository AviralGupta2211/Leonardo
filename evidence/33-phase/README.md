# Can the pixels reveal a slipping gear?

[Nocturne inputs](../32-transmission/README.md) · [Frozen rule and registration](https://github.com/AviralGupta2211/Leonardo/issues/57) · [All wheel decisions](scores.json) · [Post-test repair results](repairs.json)

This study tests a single observable property of a known mechanism. The estimator receives RGB, a calibrated perspective matrix and a nominal compact mechanical request. It uses no object IDs from the renderer, masks, depth passes, measured wheel transforms or fault labels. Camera calibration comes from the known clean project. A fixed center and known tooth count are strong assumptions. This is a test of motion, not general scene understanding.

## What was held back

A separate coding agent designed four project mutations. Before seeing those assignments we [registered the observer and thresholds](https://github.com/AviralGupta2211/Leonardo/issues/57#issuecomment-7899038306) using SHA-256. The development set comprised synthetic polygons and the original and half-pitch fault probes. The coordinator had already seen the clean studio images. An input-label mismatch was corrected in the challenge generator [before scoring](https://github.com/AviralGupta2211/Leonardo/issues/57#issuecomment-7899050139). It used “input” for the part called “driver”. The observer, camera reader, offsets and selected projects remained fixed. No sealed brief was used.

| Group | Wheel checks | Slips present | Missed | False alarms | Abstained | Worst angular error in pitches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development probes | 18 | 3 | 0 | 0 | 0 | 0.01952 |
| Clean repaired, revised and second-ratio probes | 24 | 0 | 0 | 0 | 0 | 0.01842 |
| Four independent copies | 33 | 9 | 0 | 0 | 0 | 0.01849 |
| 96 clean frames at 1080p | 288 | 0 | 0 | 0 | 0 | 0.01185 |
| One-frame phase lag | 285 | 285 | 0 | 0 | 0 | 0.01185 |

Errors are absolute, wrapped to the closest tooth and rounded upward. Repeated wheels and frames from one shot are correlated. The 285 positives reuse the first 95 clean images and their matching cameras while requesting the following frame's wheel angles. This tests motion lag in isolation. It does not simulate a dropped video frame with stale camera and lighting.

## What the observer sees

Project an annulus at the machined top surface (z = 0.15) and sample 24 equally spaced angular positions per tooth. Skip neighboring wheel contact regions. At each angle compare two colors near the pitch radius with the inner alloy and the external background. Weight the portion facing away from the camera more heavily to reduce contamination from visible side walls. Form a complex sum of normalized contrast times $e^{i n \theta}$ for the nominal tooth count $n$. Its argument divided by $2\pi$ estimates phase in pitches, without reading the nominal angle. Compare the resulting phase to the expected motion only after estimation.

If fewer than eight samples per tooth remain on average, or normalized magnitude falls below 0.07, abstain. A wrapped error strictly greater than 0.16 pitches triggers a slip. For a 42-tooth output that threshold is about 1.37°. This is a decision threshold, not evidence of sensitivity to barely detectable errors. An exact one-tooth displacement aliases to zero. The synthetic tests demonstrate this limitation and abstention on a blank image. Different materials, occlusion, defocus, blur, unknown geometry, changing lens distortion and poor calibration all need separate tests.

## After scoring, try repairing the original copies

The follow-up controller gets three fresh decisions from frames 1, 48 and 96 of each case. It requires the same unambiguous wheel assignment at all three probes. Multiple faults, disagreement or a weak signal block repair. It restores only the selected 96-key rotation from the nominal plan on a new file, leaves the input unchanged, then renders and measures again. The scoring labels are excluded from the proposal. The project lookup uses recorded source hashes. This uses an existing correct motion specification. It cannot invent an unknown intended motion.

| Copy | Injected displacement | Selected track | Largest error before | Largest error after |
| --- | --- | --- | ---: | ---: |
| A | Clean | None | 0.0185 | Unchanged |
| B | −0.317 on the smaller train | Output | 0.3212 | 0.0123 |
| C | +0.462 on the reversal | Driver | 0.4650 | 0.0072 |
| D | −0.389 on the original train | Idler | 0.3982 | 0.0185 |

These maxima include all wheels at the three probes. All three copies cleared the same image check after repair. A [separate geometric audit](cross.json) then reopened each repaired file, inspected all 96 poses, ran the Nocturne interference and continuous separation checks and reproduced each corresponding clean measured plan hash exactly. The observer received none of those measurements. This follow-up on known results has no blind approval of appearance. The numerical clearance bounds inherit the assumptions of the Nocturne study.

## Two stress tests after the frozen run

**Compression and scale.** We decoded the [actual delivered H.264 movie](../32-transmission/Nocturne.mp4) and downsampled directly from the original with FFmpeg's area filter. The unchanged observer made all 288 clean and 285 lag decisions correctly at each of 1080p, 360p, 180p and 90p. The largest clean wrapped error rose from 0.0111 to 0.0391 pitches over those sizes. At 80 × 45 it **abstained on 262 of 288 clean and 260 of 285 lag checks**. The remaining decisions were correct. These are repeated measurements of the same movie. The [five passes](delivery.json) took 14.55 seconds together. They reuse each measured angle to score lag, with a separate nominal phase.

**What a repeated shape hides.** We then [rendered eight more deliberate shifts](alias.json) of the 42-tooth output. Each used three 360p probes. The detector classified all 0.10-pitch offsets as aligned. At the strict 0.16 threshold it flagged two of three, and at 0.20 all three. A shift of one, minus two or three whole teeth went completely undetected by the frozen tooth observer. They have identical tooth silhouettes, though the spokes visibly move. This is an orientation check. A whole pitch preserves tooth engagement.

To test a remedy, we measured a second angular harmonic using the bronze spokes' red-minus-blue contrast against the dark web. We sampled four radii at the authored web height. Six evenly spaced spokes repeat every seven teeth. For fine wrapped error e and coarse spoke error c in pitches, the tentative correction is e + round(c − e), wrapped to seven pitches. This identifies all nine of the one, minus two and three pitch shifts on this development wheel. A seven-tooth shift still aliases to zero for both signals. The new estimator uses the known six-spoke finish, calibrated radii and a confidence floor of 0.08. It has no independent transfer credit. It did not participate in the frozen evaluation or repairs. The 24 extra renders took 32.14 seconds in Blender, with 0.88 seconds for measurement.

## Cost and replay

The separate challenge batch took 10.32 s on one M3 Pro, including 8.34 s in Blender render processes for 12 frames. The complete scored study took 9.10 s including 6.33 s in the observer. The follow-up repair study took another 9.82 s including nine new probes. Rechecking the repaired meshes in fresh Blender processes took a further 3.54 s. These figures exclude the original studio work, camera export, test and development costs. No human intervened in selecting or changing a track during the run.

Recreate the final Nocturne folder first. It must contain the five saved projects and probes plus the 1080p motion frames and verified/Nocturne.mp4. Use Python 3.11+ with Pillow, FFmpeg and Blender 4.5 LTS on Metal. Set G to the final Nocturne folder and D to a fresh location. Run from the repository root.

~~~sh
export PYTHONPATH="$PWD/src"
G="$HOME/leo-nocturne/final"
D="$HOME/leo-phase"
B="/Applications/Blender.app/Contents/MacOS/Blender"
mkdir "$D"
for key in repair edit variation; do
  "$B" -b --factory-startup --disable-autoexec "$G/$key.blend" --python-exit-code 1 \
    --python experiments/phase_camera.py -- "$D/$key.json"
done
python3 -m experiments.phase_batch "$G" "$D/cases" --blender "$B"
python3 -m experiments.phase_study "$G" "$D" "$D/scores.json"
python3 -m experiments.phase_loop "$G" "$D" "$D/repairs" --blender "$B"
python3 -m experiments.phase_cross "$G" "$D" "$D/cross" --blender "$B"
python3 -m experiments.phase_delivery "$G" "$D" "$D/delivery.json"
mkdir "$D/offsets"
for i in 0 1 2 3 4 5 6 7; do
  "$B" -b --factory-startup --disable-autoexec "$G/repair.blend" --python-exit-code 1 \
    --python experiments/phase_offsets.py -- "$i" "$D/offsets/$i.blend"
  python3 -m experiments.meridian_run "$D/offsets/$i.blend" "$D/offsets/$i" \
    --blender "$B" --gpu-denoise --samples 16 --probe
done
python3 -m experiments.phase_alias "$G" "$D" "$D/alias.json"
python3 -m pytest -q tests/test_phase*.py
~~~

Revert the squash commit to remove the observer experiment. Discarding a derived copy leaves each source intact. No production renderer or default acceptance path uses this detector.
