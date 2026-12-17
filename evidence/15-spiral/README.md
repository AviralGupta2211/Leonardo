# Seven light responses for a moving product reflection

The original system [rejected the soap request](../11-drafts/README.md) in both modes. This study implements the disclosed p2 brief explicitly. A fixed overhead camera sees an open tin of mint soap, a spiral formed by the surface geometry, and a separate aluminum lid. The gap measures 10 mm. The hybrid path packs the existing [licensed wood scan](../../src/leonardo/studio/resources/SOURCES.md) into the scene. The procedural path synthesizes the wood.

[Full HD control](soap-hd-control/preview.mp4) · [HD synthesis](soap-hybrid/preview.mp4) · [Later finish experiment](soap-turned/preview.mp4)

![Revised lid at frame 45](soap-turned/frame_0045.png)

## Why seven responses

For fixed geometry and materials, incoming radiance from independent light sources adds before the nonlinear display transform. Place seven vertical softboxes at 15 mm intervals over the lid. Let t = (frame − 1)/95. Give strip j power proportional to exp(−0.5 ((j − 6t)/0.82)²), normalized so the seven weights sum to one. This is an array of stationary lamps with a traveling intensity envelope.

The full reference traces all 96 exposures. The experimental path traces each lamp separately at full power, with the same base lighting in every response. A convex blend preserves that base lighting exactly once in the linear model. It combines the seven 32-bit Linear Rec.709 EXRs using Blender's bundled NumPy and writes frames through the same AgX display transform. This is an application of light transport superposition. Sampling noise and nonlinear denoising can break equality. The editable project is saved **before** removing light animation in the disposable worker. Reopening it gives 96 keyed frames for normal rendering.

## Failed setup, repair and transfer

The [first attempt](soap-pilot/summary.json) lost .437 s calling an unavailable Blender shader socket. The compatible worker uses the local Anisotropic socket. The [first complete version](soap-16/summary.json) took 14.955 s. The glint traveled correctly but peak white clipping was 4.47%. A controller verified the prior attempt and reduced only the array power, from .13 W to .0325 W. It created a [new project](soap-tune/repair/summary.json), repeated the checks and protected the original. Peak clipping fell to .60%. The [repair search](soap-tune/tuning.json) took 16.826 s including 12.740 s producing the new take. It retained a [setting](soap-tune/skill.json) for this rig.

The numerical measurements below use the retained power. The initial HD pair received the recorded scalar. The later finish run used the new skill loader to verify the local repair and load the same value, spending an additional 1.426 s on verification. All saved scenes retain real geometry and light curves. The independent scene check measures bounds, spacing, transforms, timing, camera and light powers. The frame-only test looks for a broad bright region traversing the lid with a stronger local signal than the soap and surrounding wood.

## Measured results

| Pair | Full wall s | Seven responses wall s | Full / response CPU s | EXR bytes | Worst block SSIM | Separate audit s |
|---|---:|---:|---:|---:|---:|---:|
| [Procedural, 640 × 360, 16 samples](soap-pair.json) | 73.371 | 12.740 | 70.49 / 14.21 | 18,754,161 | .97516 | 6.806 |
| [Hybrid, 1280 × 720, 24 samples](hd-pair.json) | 279.756 | 41.706 | 242.45 / 47.54 | 75,105,456 | .86978 | 16.093 |

**Neither comparison earns a matched-quality speedup.** The smaller pair passed the numerical tests, yet both [blind reviewers](reel08.json) preferred the full render (B) over synthesis (A) for fine lid detail. They inspected every frame but could not certify real-time playback. Their separate reviews took about three minutes in parallel. The HD pair already failed the .92 local floor at frame 42 despite .99616 mean SSIM. It has no independent visual qualification. The reduced path ran first in each pair. Results are single observations with cache and order effects possible.

### Looking for lost texture

An additional [Pillow diagnostic](../../src/leonardo/studio/brushing.py) samples nearby radial arcs inside the lid, removes low-frequency gradients and compares concentric detail with four displaced centers. It needs support in at least four sectors for at least 48 frames. Thresholds were exercised on synthetic controls before running on the product. This diagnostic was added after the first runs and is reported separately from their original technical gates.

Both small takes showed zero supporting frames. The HD full render had 14 and the HD synthesis had zero. A follow-up changes radial wear, reflectance, roughness and bump. Its [grain score](soap-turned/grain.json) passed on 96 frames and the moving reflection still passed. The rings look pronounced. Painted rings can also pass this test. This finish has no matched full-render control and remains a creative draft. The [transfer](soap-turned/transfer.json) including the new finish took 36.719 s.

All recorded attempts, paired checks and six grain diagnostics total **497.309 s** using unrounded timers, counting the repair inside tuning and the final take inside transfer once. Blender 4.5.18 LTS on an M3 Pro with 18 GPU cores, Cycles Metal, network access denied to the running shots. No human edits inside the loops. Agents wrote code and interpreted results between runs. Diagnostics, review preparation outside the timed scripts, off-machine inference and CI are outside the render timings. GPU utilization, memory peaks, energy and total external compute are unknown.

## Reproduce the study

Use the development environment with Blender, ffmpeg and ffprobe. Use fresh output paths below an absolute O. These independent commands intentionally return 4 on a technical pass with creative acceptance incomplete, 3 for unresolved results. Keep the entire local trees for audits. Selected frames, movies, hashes, settings and observations are committed. Local originals include the projects, EXRs and all PNGs.

```sh
export PYTHONPATH="$PWD/src"
# Failed socket pilot at 7ca08dee8394315293a0162ff9b4e8480f1c3775
# Compatible initial take at 92502adab3f1a9571941558ee2c8f46891b0edb5
python -m experiments.spiral "$O/soap-16" --basis --samples 16 --device METAL
# Tuning and control pairs at c2207bc0e295f1621f63bd04c03cc15ea52cb2c6
python -m experiments.strip_tune "$O/soap-16" "$O/soap-tune"
python -m experiments.spiral "$O/soap-control" --watts .0325 --samples 16 --device METAL
python -m experiments.spiral "$O/soap-hybrid" --watts .0325 --basis --assets hybrid --width 1280 --samples 24 --device METAL
python -m experiments.spiral "$O/soap-hd-control" --watts .0325 --assets hybrid --width 1280 --samples 24 --device METAL
# Later material experiment at 448015294fd5aabeb482d202cffea6c05132bba2
python -m experiments.spiral "$O/soap-turned" --basis --turned --assets hybrid --width 1280 --samples 24 --skill "$O/soap-tune" --device METAL
# Audit on the integrated revision
python -c 'from experiments.spiral import compare_runs; import sys; print(compare_runs(*sys.argv[1:]))' "$O/soap-control" "$O/soap-tune/repair" "$O/soap-pair.json"
python -c 'from experiments.spiral import compare_runs; import sys; print(compare_runs(*sys.argv[1:]))' "$O/soap-hd-control" "$O/soap-hybrid" "$O/hd-pair.json"
python -c 'from pathlib import Path; from leonardo.studio.brushing import inspect; import sys; print(inspect(Path(sys.argv[1])))' "$O/soap-turned/frames"
```

The current tuning implementation does extra integrity checks. The retained power may differ on different hardware or versions. Reuse is restricted to trusted outputs of the original fixture, with the finish variant reserved for a separate transfer experiment.
