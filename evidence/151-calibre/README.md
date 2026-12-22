# Calibre · Leonardo IV editing study

[Roadmap](../../docs/LEONARDO_IV.md) · [Benchmark protocol](../../docs/LEONARDO_IV_EVIDENCE.md) · [Issue 151](https://github.com/AviralGupta2211/Leonardo/issues/151)

Two four-second films share a real watch performance, an original geared movement, a clock and a score. A six-second version adds a tracked display on an iPhone street shot, then combines both transitions. The editable projects and footage are built locally. This study measures editing behavior. Perceptual equivalence, generalization, complete autonomy and the three 10× targets remain unqualified.

## What was measured

| Evidence | Result on this Mac |
|---|---|
| [Cut, restoration, decoded exports and hashes](study.json) | 1920 × 1080 at 24 fps. Cut and continuous versions each have 96 frames. All four-second movie deliveries placed the attack at stereo sample 96,000 of 192,000 per channel. |
| [Street lead-in](sign.json) | 48 consecutive 720p frames from an edited 30p phone film become two seconds at 24p. The six-second delivery has 144 pictures. Both the MP4 and ProRes/PCM movie put the attack at 192,000 of 288,000 samples. |
| [Watch tracking](inspection.json) | 553 of 576 withheld point observations, at least four per frame. RMS 0.2985 px, peak 0.9525 px at 1080p. All 475,056 sampled red core pixels remained identical before compression. |
| [Finger crossing](thumb.json) | A separate, manually keyed shot places the mechanism on a switch rivet. Six fully occluded frames 338–343 had no pixel changes. The leaking control changed over 500 pixels in each. Reappearance and preceding visibility were checked on 349 and 332. |
| [Tooth contact](clearance.json) | 150 pairs across 30 macro frames, zero XY rim boundary intersections. An independently shifted half-pitch control was detected for every pair. Smallest sampled gap 0.0009303 scene units. |
| [Repair and revision](inspection.json) | 32 planted faults and eight clean controls. Correct classification on all 40. Repairs restored every compared picture and the mix. Replacing five spokes by seven and increasing driver speed by 30% changed 70,268 pixels on frame 75. No protected pixel or mask changed. |
| [Retiming test](retime.json) | Average absolute error improved with optical flow. Worst hand-region patch error worsened. Keep uncertain human motion native. |
| [Stage samples](times.json) | Blender reported 275.20 s for 30 macro renders with handles and 214.88 s for 96 dial renders. The single revision frame took 3.55 s. |

Frame and sample numbers here are zero-based. Blender displays frame one for source zero. The six-second edit opens on a fictional moving display beneath the street name. It goes to the continuous wrist shot at 48, enters the mechanism for 108–119 and returns to the same advancing wrist action at 120. Its street audio is a synthesized pass-by. Source audio and music are excluded.

## Why the edit changed

The [first pilot](https://github.com/AviralGupta2211/Leonardo/tree/e35c5e265ca142e4cce94a6ab71d53ce6fce5840) used a growing projected aperture, four sound stems and several adjacent brass wheels. Two independent AI reviewers inspected all 96 pictures of each movie as ordered contact sheets, detail crops and decoded mono audio. They saw anonymous versions in opposite orders and each preferred a different transition. Both reported an artificial expansion, apparent tooth intersections and too little clockwork detail.

The diagnostic in [iv_clearance.py](../../experiments/iv_clearance.py) read the saved mesh walls. Neither the pilot nor the revision showed intersections in the suspected poses. The check is limited to the driver's raw rim against five satellites at integer poses, before modifiers. It cannot establish subframe contact, bearing clearances or manufacturability. To separate silhouettes, the revision uses contrasting metals, a small axial offset, a shorter virtual exposure and deeper macro focus. Two three-dimensional enamel leaves now slide under a fixed retainer. A fifth stem follows the individual tooth times by inverting the retimed driver motion.

The same reviewers assessed the revision in reversed orders, again with all frame sheets, detailed crops and decoded audio. Both found the reveal, tooth readability and clicks improved. One preferred the uninterrupted transformation. The other narrowly preferred the macro cut. Both mentioned a brief overlap of the photographed white hands. One found the opening long and the gears slightly dark. The other found the impact oversized and the hand jump at the return distracting. No real-time playback approval, human rating or independent six-second preference was recorded. The results do not meet the renderer's two-blind-approval gate.

## Checks, limits and negative evidence

* The red needle's first sustained angular change is recorded frame 98, local 48. This is a visible trigger. The physical instant of finger pressure remains unmeasured. The click remains attached when moving only the cut. A +3 trim moves the insert from [48,72) to [51,75). Only pictures 48–50 and 72–74 change. The MP4 restoration was byte-identical on this host.
* A fresh Blender process reopened the geometry, read 96 angular samples per variant, checked rotation ratios, restored original IDs and the original animation, and reopened three edits. All 288 strip mappings and 30 rendered picture comparisons passed. The street project separately rechecked all 144 mappings and six sound strips. The 4 s and 6 s Blender PCM mixdowns add 512 and 256 trailing zero samples respectively. The program differs from the digital mix by at most one 16-bit quantization step. The first street mixdown placed the attack one sample late. Prepending two seconds of explicit silence to the five stems in that project restored sample 192,000. Deliveries use the unpadded PCM source.
* The plate was decoded at its original cadence. Six independent check points were excluded from the planar fit by a 52 px radius. Forward–backward rejection removed 23 observations. This is agreement between two optical measurements on the same take, without surveyed ground truth. The photographed red hand crosses moving gears. The fingers stay at the crown. The [switch fixture](../../experiments/iv_crossing.py) tests a real thumb separately, in a native 660 × 408 crop played at 24 fps. Its stud and feathered edge were keyed by hand. The underlying render advances while hidden. Its lighting is an approximation sampled from the bracket.
* The image is composited in approximate display light. The watch uses inverse BT.709 and AgX PNG values use inverse sRGB. The result is encoded once to the watch transfer. Exposure, focal falloff, matte, local reflection and shadow are editable approximations. The plane was fitted to this lens without a calibrated camera model. Coverage, foreground and shadow are saved as separate 16-bit masks. There are no scene-linear depth or motion AOVs. The street material has no transfer tag and uses a dim display-code blend. The 720p street source is enlarged for the 1080p master.
* The [phone solve](../../experiments/iv_street.py) matches the street name by translation, checking four separate corners below it. It measured 0.350 px RMS and 0.632 px peak at 720p on 192 observations. Maximum movement was 3.70 px. No pixel outside the assigned region changed before scale and encode. This shaded take has limited shake. Low-light capture, strong shake, rolling shutter, faces under effects and variable-cadence footage remain open.
* A single threshold on the red control contour falsely flagged frame 51 at 4.266 px. Averaging the centroids at five chroma levels reduced that reading to 0.340 px at the same 4 px tolerance. The pilot's [before and after measurements](study.json) remain available. The check compares shadow buffers against the source, without proving light transport. The randomized controls include track errors of (+9, −5) and (−3, +2) px, omitted foreground, six- and four-frame shadow delays and 6,000-sample audio offsets. The second set uses different times on the same take. The observer has the measured transforms and buffers. It is a deterministic diagnostic and has no independent blind certification. Restoration selects retained clean inputs for each flagged layer.
* [High-rate study](../../experiments/iv_holdout.py) takes every second decoded picture of a reported 240 fps capture as a virtual 120 fps camera, then every fourth of those for 30 fps. Only 31 anchors enter prediction. The 90 withheld pictures are scored separately. A 32 × 32 patch MAE above 32 on a 0–255 scale in the fixed hand, contact or ignition boxes flags a failure. These are exploratory regions. The endpoint warning rule flagged 84, caught all 48 flow failures and raised 36 false alarms. Flow lost to linear in the hand region on 34 of 90 frames. Repeating the test returned identical scores.

| Method | Mean RGB MAE | Hand MAE | Contact MAE | Worst hand patch |
|---|---:|---:|---:|---:|
| Hold | 5.055 | 7.374 | 6.679 | 184.76 |
| Linear | 3.583 | 5.092 | 4.428 | 189.60 |
| Optical flow | 3.077 | 4.407 | 3.473 | 207.06 |

## Inputs and permission

Acquired December 22, 2026. [Source checksums](study.json) identify the exact encodes. Source files were kept read-only. Download each from its source under the listed terms. The repository contains numerical records and original code. The footage remains subject to its own terms. No affiliation with a visible brand, person or location is implied.

| Local name | Source, permission and use |
|---|---|
| watch.mp4 | [Mixkit 28896](https://mixkit.co/free-stock-video/watch-on-a-mans-wrist-in-a-very-close-shot-28896/), no separate creator listed. [Stock Video Free License](https://mixkit.co/license/modal/videoFree/). [1080p file](https://assets.mixkit.co/videos/28896/28896-1080.mp4). Trimmed, retimed CG, composited, scored and edited. |
| switch.webm | LGR, [Clicking a 1959 Cherry mechanical keyboard switch](https://commons.wikimedia.org/wiki/File:Clicking_a_1959_Cherry_mechanical_keyboard_switch.webm), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Original file](https://upload.wikimedia.org/wikipedia/commons/1/17/Clicking_a_1959_Cherry_mechanical_keyboard_switch.webm). Cropped, conformed without audio and composited for the crossing comparison. |
| strike.webm | Jeffrey Beach, [Vertical Match Strike in Super Slow Motion](https://commons.wikimedia.org/wiki/File:Vertical_Match_Strike_in_Super_Slow_Motion_-_%28Free_to_Use_HD_Stock_Video_Footage%29.webm), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Original file](https://upload.wikimedia.org/wikipedia/commons/d/d0/Vertical_Match_Strike_in_Super_Slow_Motion_-_%28Free_to_Use_HD_Stock_Video_Footage%29.webm). Used for numerical analysis of retiming. |
| tokyo.webm | Kentaro, [Marunouchi, Tokyo shoot by iPhone 5s](https://commons.wikimedia.org/wiki/File:Marunouchi,Tokyo_shoot_by_iPhone_5s.webm), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Original file](https://upload.wikimedia.org/wikipedia/commons/e/ed/Marunouchi%2CTokyo_shoot_by_iPhone_5s.webm). Trimmed, slowed to 80% speed, enlarged, composited and given new sound. |
| Generated | Leonardo's original involute geometry, materials, motion, panel graphic and synthesized sounds. No downloaded music, generative service or added paid inference. |

## Replay on a fresh local output path

Use Python 3.11, FFmpeg with ffprobe, Blender 4.5.18 LTS and a filesystem supporting relative symlinks. From the repository root, set `MEDIA` to the input folder and `BLENDER` to the executable. Omit `--metal` for CPU Cycles. The exact environment and derivative identities are recorded in [study.json](study.json).

```sh
python3.11 -m venv output/film-env
. output/film-env/bin/activate
python -m pip install -e '.[dev,film]'
python -m pytest -q tests/test_iv_*.py
ruff check .
FILM=output/calibre-local
python -m experiments.iv_film "$MEDIA/watch.mp4" "$FILM" --blender "$BLENDER" --metal --switch "$MEDIA/switch.webm"
python -m experiments.iv_holdout "$MEDIA/strike.webm" "$FILM/high-rate"
python -m experiments.iv_street "$MEDIA/tokyo.webm" "$FILM" --blender "$BLENDER"
```

Open `edit.blend` for the two watch films and the +3 revision, `marunouchi.blend` for the six-second edit, `dial.blend` for the sliding cover and `insert.blend` for macro geometry. Keep the media folders adjacent. The VSE uses rendered sequences. Regenerate dependent layers after a geometry or track change. The timeline JSON is an export recipe. Arbitrary editor-to-recipe conflict resolution remains future work. Inspect `inspection.json`, `clearance.json`, the two controls folders, `crossing/thumb.mp4` (fault left, repair right), `high-rate/study.json`, and the movie/PCM checks. A new check should compare observations and decoded frames. Blender saves and codec hashes can differ across builds.

## Cost, ownership and rollback

This was an assisted development run on the existing M3 Pro with no footage supplied or manually edited by the requester. Agent work included shot choice, anchor and mask setup, lighting, sound design, intervention after memory pressure, two visual iterations and diagnostic tuning. The first macro pass was stopped after 12 saved frames under heavy memory pressure, then continued in batches of four. The redesign rebuilt all 30 frames. GPU and CPU development work sometimes overlapped. The [stage timings](times.json) describe the revised run and omit compilation, some setup, earlier attempts, review and creative work. They must not be added into a claimed wall time. No conventional editor was timed. No speed credit is awarded.

The CLI combines the same stages used during development. Here the stages were run individually in small batches, with decoded plates and tracking reused across revisions. Preserve the original, pilot and revised outputs in separate directories. The pilot commit above reproduces the first approach. The parent before this branch is [2f36b5f](https://github.com/AviralGupta2211/Leonardo/commit/2f36b5f3ba38473314f0de857634fc93a88360ee). Revert the integrated PR as one change to remove the opt-in experiment. Existing production entry points are unchanged.

After the reset, verify account usage before opening the [native worker](../../docs/LEONARDO_IV_NATIVE.md) study. Stop within the agreed 80% total weekly ceiling. Freeze references and restrictions before timing. Keep the six unseen subjects sealed until the combined method passes independent development tests.
