# Daylight and six unfamiliar briefs

No matched speedup. Across seven briefs, neither asset path has a qualifying pair. The [six new prompts](initial/sealed.json) were written independently after the [freeze](PROTOCOL.md). The planner rejected **6 of 6** unchanged prompts in both modes, before either sampling arm could render. [Reasons and measured costs](initial/summary.json) include ordinary words such as “seconds” and “turn”. The only rendered brief in this test was the known daylight showcase. Its two comparisons failed the local image criterion. Time per accepted shot is undefined.

## Daylight

All four 96-frame, 1280 × 720 takes at 24 fps completed the original technical checks and reopened as editable Blender projects. Their [actual paired run](daylight/summary.json) took 864.776 wall seconds and 941.61 CPU seconds including comparisons. Each arm started in a separate process. The OS could cache files. Filtering a rotated three-setting order put the control first in **both** pairs, a possible timing bias. Current code balances the retained pairs. Timings below are descriptive only.

| Assets | Samples | Wall s | Rendering s | CPU s | Child peak MiB | Lowest frame mean SSIM | Weakest 16 × 16 SSIM |
|---|---:|---:|---:|---:|---:|---:|---:|
| Procedural | 12 | 228.733 | 220.201 | 235.67 | 1131 | control | control |
| [Procedural movie](daylight/takes/daylight-procedural-4.mp4) | 4 | 189.217 | 180.479 | 231.23 | 1131 | .98914 | [.50888](blocks/procedural.json) |
| Hybrid | 12 | 229.561 | 220.295 | 233.40 | 1098 | control | control |
| [Hybrid movie](daylight/takes/daylight-hybrid-8.mp4) | 8 | 206.958 | 198.043 | 231.30 | 1055 | .98983 | [.58470](blocks/hybrid.json) |

The frozen implementation used the minimum of frame **means**. It missed the registered local floor of 0.92. A later checksum-verified replay found failing blocks at frame 84 (720, 416) and frame 43 (672, 192). Original summaries remain intact. Use `protocol_passed` in the block records for the corrected decision. The corrected search also checks local headroom. The old sample schedule is a historical artifact.

[Five independent 64-sample stills](anchor/anchor.json) for the procedural shot took another 28.909 s. At frames 1, 25, 49, 73 and 96 mean luma errors against those stills were .00317 for the control and .00456 for the challenger, averaged across the five frames. These sparse checks used the older frame means. They cannot certify convergence, contact or motion across the whole sequence.

[Procedural ballots](reel02.json) used A = 4 samples, B = 12. [Hybrid ballots](reel03.json) used A = 12, B = 8. Both independent pairs called the results comparable after inspecting every decoded frame and details. Reviewers reported small reflection, shadow and cloth issues. None could confirm real-time playback. Both verdicts remain inconclusive under the original rules. The earlier [asset comparison](reel01.json) concerned different shots from the [first Studio run](../08-studio/README.md) and cannot qualify any timing.

## Separate optical experiment

For a horizontal lens shift, perspective rays can coincide across the frames if the entrance pupil, view direction, scene and lighting are fixed. For desired horizontal offsets dᵢ, choose integer offsets xᵢ minimizing Σ(xᵢ − dᵢ)² subject to xᵢ₊₁ ≥ xᵢ + 1 and a finite border. Subtract the index, pool decreasing adjacent means, round and clip to the common feasible interval, then add the index back. Test small cases against exhaustive search. Both arms use the same fitted animation. The experimental renderer checks actual projection matrices and samples a wider physical sensor once. Native editable keyframes remain in each saved project. The auditor independently verifies the crop of every frame.

This applies to a static tabletop lens scan. A translating camera, changing light, moving geometry, parallax or arbitrary imported scene is outside the method. Coincident rays do not guarantee identical Monte Carlo samples or denoised pixels. This experiment makes no claim of historical priority.

| Test | Full Cycles wall s | Reuse wall s | Pair incl. checks s | Traced pixel positions | Output pixels | Worst block |
|---|---:|---:|---:|---:|---:|---:|
| [12 frames at 640 × 360, 8 samples](scan-probe/pair.json) | 9.367 | 3.607 | 13.170 | 262,800 | 2,764,800 | [.73549](blocks/scan-probe.json) |
| [96 frames at 1280 × 720, 12 samples](scan-96/pair.json) | [225.204](scan-96/takes/full.mp4) | [16.773](scan-96/takes/reuse.mp4) | 246.955 | 1,051,200 | 88,473,600 | [.55538](blocks/scan-96.json) |

Maximum projection error was below .000047 pixels. The full-length comparison had minimum frame-mean SSIM .98742 but failed at frame 74 (208, 320). Both optical trials fail the local floor. Pixel positions exclude paths, bounces and denoising. The result is a useful workload reduction in this constrained case with visibly testable residuals.

[Two additional ballots](reel04.json) for the scan (218 and 239 s) both favored A, the reuse arm. Both noted a small highlight flicker around frame 61 of B. The full manifest check rejected an extra macOS .DS_Store file. A separate check found that every expected media hash still matched. Leave the integrity warning and the missing real-time confirmation in place. This pair has no qualifying blind verdict.

## Costs and reproducibility

The seven-brief panel, calibration and search used about 938.06 s on this Mac before optional reference work, external review and post-hoc checks. The six unsupported prompts account for .007 s of this. They were rejected before arm assignment, with no cost-free replacement. Add the original setup and [development costs](../08-studio/README.md) separately. No model inference, human edits or manual retries occurred inside these measurements. The table reports the waited child's OS peak, which cannot estimate combined system or GPU memory. CPU seconds include waited child processes. Energy, GPU seconds, remote reviewer compute, engineering time and a complete human time ledger are unavailable. No total compute reduction follows from the elapsed times.

The three daylight review pairs took approximately 221/227, 229/231 and 223/227 seconds per judge respectively, in parallel within each pair. These are independent remote assessments outside the offline measurement. Add 6.234 and 6.610 s for block replays of daylight, .378 and 6.304 s for the two exploratory replays. File export, review preparation, and CI overhead were outside those timings.

Use Blender 4.5.18 LTS with the repository dev environment, ffmpeg and ffprobe. Run in clean source exports with dependencies installed, the relevant source on PYTHONPATH, fresh output paths and network denied. Set E to this evidence directory and O to a fresh, writable absolute output directory. Run the three phases below from their respective exports. Use CPU in place of METAL away from the measured M3 Pro if needed and report those results separately.

```sh
# Original study at 8983c2b0828a843a8d1022f6c5d136c35daa2769
export PYTHONPATH="$PWD/src"
python -m experiments.study "$O/calibration" --device METAL
python -m experiments.study "$O/initial" --briefs "$E/initial/sealed.json" --samples 8 --width 640 --frames 12 --device METAL
python -m experiments.study "$O/daylight" --briefs "$E/daylight.json" --model "$E/calibration/selection.json" --width 1280 --frames 96 --device METAL

# Optical trials at 023aed6be3fde3b900a3e510373a5d384562919f
export PYTHONPATH="$PWD/src"
python -m experiments.scan_study "$O/probe" --width 640 --frames 12 --samples 8 --reverse --device METAL
python -m experiments.scan_study "$O/scan" --width 1280 --frames 96 --samples 12 --device METAL

# Reference at 7c8fe33f5aadcf6d4e36eda4c4a2dba1608b79ce
export PYTHONPATH="$PWD/src"
python -m experiments.anchor "$O/daylight/daylight-procedural-12" "$O/daylight/daylight-procedural-4" "$O/anchor" --device METAL --samples 64

# Recheck at this revision, including archived manifests and the stricter floor
export PYTHONPATH="$PWD/src"
python -m experiments.block_audit "$O/daylight/daylight-procedural-12" "$O/daylight/daylight-procedural-4" "$O/procedural.json"
python -m experiments.block_audit "$O/daylight/daylight-hybrid-12" "$O/daylight/daylight-hybrid-8" "$O/hybrid.json"
python -m experiments.block_audit "$O/probe/full" "$O/probe/reuse" "$O/probe.json"
python -m experiments.block_audit "$O/scan/full" "$O/scan/reuse" "$O/scan.json"
python -m experiments.studio_evidence "$O/recheck" "$O/scan/full" "$O/scan/reuse"
```

Original reports predate explicit evaluation labeling. Never fit a model on them. The pinned schedule, textual inputs, settings and checksums are available here. Machine timings, .blend serialization and stochastic samples may differ on replay. Large projects and PNG sequences stay on the render machine. See [blind review](../../experiments/blind_reels.py) for independent rerandomization.
