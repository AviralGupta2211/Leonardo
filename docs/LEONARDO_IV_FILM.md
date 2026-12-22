# Mixed footage, sound and reversible editing

[Leonardo IV roadmap](LEONARDO_IV.md) · Research protocol

Before the reset, the editing study has one priority after the first cut works. Make a moving CGI element look as though it belongs in footage of a real person. Keep both edits so a reviewer can tell what improved.

## Choose the action first

Leonardo should find free material that permits the intended edit and release. Record the original link, creator, terms, credit, acquisition date, source checksum and intended use of every shot, sound and asset. Keep the originals read-only. Keep private footage local and out of published evidence.

Look for a visible contact, a surface with trackable detail, a foreground crossing and a clear reveal. Avoid a shot whose key action disappears into blur. Pick the concept around the strongest cleared take. If no candidate supports an essential action, ask the creator only for the missing shot, with framing, light, duration and capture rate.

Use [Alloy’s editable mechanism](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/43-alloy/README.md) if it suits the shot. A [CC0 finger snap](https://commons.wikimedia.org/wiki/File:Snapping_fingers.ogv) at 640 × 480 could test timing. [UVG’s 120 fps sequences](https://ultravideo.fi/dataset.html) have noncommercial terms. Keep a research clip separate from any showcase unless its use and publication are cleared.

## An illustrative four-second edit

Start with a 720p working copy. Check the composite at native detail and target 1080p when the footage supports it. A wristwatch is an example. The finished concept can change with the footage.

| Frames at 24 fps | Version A · Matched cut | Version B · Continuous shot |
|---|---|---|
| 1–24 | Establish the gesture and direction. | Keep the same starting performance. |
| 25–48 | Let the action lead into the click. | Follow the object and line up the internal mechanism. |
| 49–60 | Cut on contact to a rendered close-up. | Reveal the mechanism within the live object at the same beat. |
| 61–80 | Slow the CGI movement and preserve its direction. | Keep the mechanism moving behind the crossing fingers. |
| 81–96 | Return to the original performance. | Reveal the new rotation, correct reflection and shadow as the hand clears. |

These ranges illustrate a timing decision. Fit the cut to the recorded event. If the intended interaction is absent, choose a different shot before solving motion. A clean cut can stand on its own when the composite fails.

## Build one editable timeline

Use a versioned timeline manifest alongside a reopenable Blender project. The manifest maps each output time to a source timestamp, scene revision and sound cue. Import changes from the editor as a new revision. Flag conflicts if an external edit and a planned change touch the same curve.

| Handoff | Save and verify |
|---|---|
| Source to timeline | Original timestamps, frame cadence, orientation, color interpretation, audio start, source IDs and spare frames on both sides of the cut. Preserve variable frame timing. |
| Timeline to tracking | The shot ID, source-time curve, lens and camera, object anchors, foreground masks and check points excluded from the solve. |
| Tracking to CGI | Camera, scale, contact plane, light direction, focus and the current scene revision. Preserve object IDs across edits. |
| CGI to composite | Linear color, alpha convention, depth, motion, shadow and reflection layers. Package the masks, tracking solution, transforms and grading nodes separately. |
| Composite to delivery | Editable timeline, mix stems, cue list, full-resolution master, viewing copy, source manifest, change record and results. |

Use source seconds s(t) = s₀ + ∫ v(u) du for a speed curve v over output time. Evaluate the camera, mechanism, masks and cues from the same mapping. Invert it separately on each monotone segment for recorded events. Tag holds and cuts explicitly so they never blend unrelated moments.

At 48 kHz, four seconds of PCM audio contain 192,000 samples per channel. At 24 fps each frame spans 2,000 samples. Frame 49 begins at sample 96,000 on a zero-based audio clock. A three-frame change moves an attached cue by 6,000 samples if the action also moves. A cue tied to the action stays with the action when only the cut changes.

Keep room tone, mechanical clicks and sound design on separate tracks. Inspect the [decoded timestamps](https://ffmpeg.org/ffprobe.html) and measure the audible transient after export. Account for codec delay and padding. Use [sample-based delay](https://ffmpeg.org/ffmpeg-filters.html#adelay) where needed. Proposed tolerance for the click is one output frame.

Start with the photographed shutter. A 180° shutter at 24 fps would cover 1/48 second. Sample the CGI path across the retimed exposure, stop at cuts and avoid applying blur twice to real footage. Where finger movement is uncertain, keep captured motion and move the deeper slowdown into CGI.

## Make the crossing believable

Use a planar track only where the surface is locally flat and perspective supports it. Use a [rigid object solve](https://docs.blender.org/manual/en/4.5/animation/constraints/motion_tracking/object_solver.html) or moving camera solve for parallax. Track deforming fingers separately using [editable foreground masks](https://docs.blender.org/manual/en/4.1/movie_clip/masking/introduction.html). Keep check points on the visible rigid surface outside the fit.

Composite in a documented common linear color space. Correct lens distortion, match scale and exposure, place contact shadows on the receiving surface, add the CG element and retain the original foreground with soft edges. Restore lens distortion, match grain and focus, then apply the output transform once. Log approximations for footage with unknown tone mapping.

First inspect the ungraded composite. A proposed warning threshold at 1080p is 1 pixel RMS or 2 pixels peak on independent visible check points. Scale with resolution and report missing observations. Reacquire the track after a full obstruction. A low mean error cannot excuse a slipping contact or a bright seam.

| Test | Rejection signal | Next repair |
|---|---|---|
| Position and depth | Object drifts, turns rigidly with a finger or leaks through the hand. | Refit the correct surface, separate the hand mask and inspect the reveal. |
| Light and edges | Contact floats, a highlight lags or bright pixels follow a moving edge. | Revisit the receiving geometry, lighting, alpha and exposure. |
| Motion and sound | A doubled fingertip, abrupt speed change or delayed click breaks the action. | Reduce the speed change, re-evaluate exposure and align the cue. |
| Revision | Moving the cut or changing a gear breaks alignment, masks, audio or reversibility. | Invalidate dependent frames and rebuild the affected layers from source. |

## Evidence that earns the result

Keep the high-rate originals out of tracking and tuning. Feed every fourth frame of a 120 fps capture into a 30 fps test, reconstruct intermediate times and compare to withheld frames. Check faces, hands and contact regions separately. Genuine phone clips need a second test because [camera blur and rolling shutter](https://openaccess.thecvf.com/content/ICCV2023/papers/Ji_Rethinking_Video_Frame_Interpolation_from_Shutter_Mode_Induced_Degradation_ICCV_2023_paper.pdf) differ. Flag uncertainty where no original exists.

Inject an offset track, a leaking finger edge, a delayed shadow and a displaced click into separate copies. Mix them with clean controls. Measure which mistakes the reviewer finds, which it misses and where a repair damages a formerly clean region. Preserve a failed example and a verified repair.

Extend the [blind review](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/TAKE_BLIND.md#L41-L47) to include sound. Two independent reviewers see anonymous versions in reversed order at playback speed, then inspect the crossing frame by frame. Judge each version before recording preference or a tie. Report whether the reviewers actually saw motion and heard sound. Keep human input optional and label human feedback separately.

Reopen from a clean process, shift the cut by three frames, revise the CGI motion, then restore the first version. Verify source identities, audiovisual alignment and unchanged regions. Archive both versions, elapsed time, retries, interventions and limits. A shortcut to a cut earns only the cut result. Without an eligible real clip the mixed result remains open.
