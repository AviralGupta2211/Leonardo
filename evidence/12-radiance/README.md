# Revising a moving shot using scene-linear frames

Can a laptop apply exposure direction after tracing a moving, changing scene? This test saves 32-bit RGB OpenEXRs in Linear Rec.709 with lossless ZIP compression. A revised Blender project has real exposure keys and retains the scene. The fast path reads each captured frame, checks its digest and uses Blender's own display transform. The control traces every frame of the same edit in Cycles. No crop, temporal interpolation or still-frame substitution is involved.

**Both edits passed the numerical comparisons. Matched quality remains unverified.** No seven-brief performance credit. Changing camera, lights, materials, visibility, geometry or render settings requires a new capture. The scripts only accept trusted, local, ungraded Studio sources of this type.

## Two edits on the same capture

We used the [hybrid daylight control](../09-study/README.md), a four-second shot at 1280 × 720, 24 fps and 12 samples. The source already existed. Its measured production run took 229.410 s inside the original study. This experiment adds a new capture, even for an existing shot. Hardware was an M3 Pro with 18 GPU cores, Blender 4.5.18 LTS on Metal. Network access was denied to the experiment processes. No manual edits inside the runs.

| Edit | Full stage s | Replay stage s | Minimum block SSIM | Whole experiment s | CPU s |
|---|---:|---:|---:|---:|---:|
| [Exposure ramp](light-96/summary.json) | 226.017 | 25.796 | .99252 | 514.241 | 550.78 |
| [Measured correction](regrade-96/summary.json) | 225.707 | 29.641 | .99226 | 287.158 | 312.83 |

The first experiment includes **248.326 s** to capture **1,005,813,809 bytes** of EXRs. At the stage level one capture plus one replay cost 274.122 s, more than the first full edit. For two edits, capture and both replays totaled **303.763 s** against **451.724 s** for both full edits. These are sums of stage timers. The experiments together consumed **801.399 s** including source checks, planning, both arms, comparisons and other overhead. No single-arm end-to-end timings were taken. We ran replay first for the ramp and full first for the correction. One pair per direction gives no variance estimate. CPU includes child times. GPU work, memory peaks and energy were not independently metered for these revisions.

### Exposure ramp

For frame fraction t, apply 3t² − 2t³ − 0.5 stops. [Full](light-96/full.mp4) and [replayed](light-96/replay.mp4) PNGs differed in all 96 file hashes. The comparison covers every frame and the local 16 × 16 structural similarity floor of .92. We also compare the sign and amplitude of changes against the **same frame** of the [ungraded capture](light-96/capture.mp4). All nonzero edits passed. The [blind ballots](reel05.json) rated A (full) and B (replay) comparable. Reviewers noted stiff linen and dense shadows. They reviewed frame sequences but could not attest to complete real-time playback. Their separate remote assessment took approximately 234 and 235 s in parallel.

### Automatic correction

The second edit aims for a frame mean of .44 in normalized display luma. The target and approximate response of .14 per stop are design choices for an underexposed shot. Let yᵢ be the measured mean of the ungraded capture. Clip (.44 − yᵢ)/.14 to [.125, .75] to get a requested lift dᵢ. Solve (I + 8 DᵀD)e = d for the exposure curve using tridiagonal elimination, where D is the first difference. The endpoints have one neighbor each. This standard smoothing method limits rapid variations in the correction. It does not estimate creative intent.

Mean absolute error from target fell from .06697 to .00221 for both [full](regrade-96/full.mp4) and [replay](regrade-96/replay.mp4). Every frame gained at least .03036 in mean luma. The gate requires an improvement in mean absolute error and a lift of at least 1/255 on every frame. The separate numerical and scene checks still apply.

Both [independent reviewers](reel06.json) rated A (replay) and B (full) comparable after inspecting all numbered frames and verifying the decoded movies. Neither saw obvious exposure pumping. They again noted the linen and spoon. Neither attested to continuous playback, leaving the pair inconclusive. Reviews ran remotely in parallel for about three minutes.

The timed correction used the retained artifact checks. The revised implementation additionally recomputes the complete prior comparison and its verdict before using the capture. Allow for this extra cost when reproducing. It also clamps roundoff at the requested exposure limits and allows one unit in the last place at the brighter measured value for the minimum lift test.

## Integrity and costs outside the table

Fresh Blender processes reopen the original and each copy. The observer compares camera, evaluated meshes, lights, materials, transforms, timing and render settings throughout the shot, allowing the requested exposure keys. This is a scoped check of generated scenes. Arbitrary Blender files, external dependencies and edits between sampled frames are outside the experiment.

- The [first five-frame pilot](light-pilot/summary.json) failed during setup after .580 s on an empty sequence editor check. The [corrected pilot](light-pilot2/summary.json) took 11.122 s including 4.264 s and 7,486,789 bytes for capture. These development tests predate the frozen run.
- The first two successful runs used an earlier observer. Their summaries lack a separate original observation hash and predate the additional normal checks. Later [pilot](light-pilot2/recheck.json) and [full](light-96/recheck.json) audits used retained records and files, adding .642 and 27.000 s respectively. They verify recorded observations and recompute the display response. They cannot retroactively establish missing fields. The second edit used the expanded observer.
- Local projects, full PNG sequences, EXRs and logs remain on the render machine. The committed summaries carry hashes, parameters and cost records. The MP4s are viewing copies. Export, review preparation, remote reviewer inference and CI are outside the experiment timings. Total external compute is unknown.

## Reproduce

Follow [the study recipe](../09-study/README.md) through the daylight run to generate a fresh source. Use the repository dev environment with ffmpeg and ffprobe. Work in a clean export and point O to an absolute output root. The original ramp ran at `5b16505c2bead091c990b1c8f4d833578da9772e`. The correction ran at `0c71e0b92ffdd6eab55b2cbb4288113c7fbf4346`. The current commands include strengthened checks. Use fresh directories on every attempt.

```sh
export PYTHONPATH="$PWD/src"
SOURCE="$O/daylight/daylight-hybrid-12"
python -m experiments.radiance "$SOURCE" "$O/light-96" --reverse
python -m experiments.regrade "$SOURCE" "$O/light-96" "$O/regrade-96"
python -m pytest -q tests/test_radiance*.py tests/test_regrade.py
```

The capture source identity, files and previous summary must remain intact. Re-rendered Monte Carlo samples, project serialization and machine timings may vary.
