# Nocturne · solving a moving mechanism from the requested reduction

[Watch the repaired motion at 1080p](Nocturne.mp4) · [Three compact requests](../../experiments/transmission/requests.json) · [Measured projects](trial.json) · [Media checks](media.json) · [Lighting iteration](highlights.json)

![Brass, tempered steel and bronze train](nocturne.png)

A small solver finds an exact speed reduction in a prescribed space. It makes the tooth profiles, keys each rotation and builds a machined desk mechanism in Blender. The softbox moves and changes power as the camera travels. The meshes use procedural finishes, dial relief, knurled hubs and recessed fasteners. No catalog mesh or externally generated footage is involved.

## Observed results

| Goal | Feasible layouts | Selected teeth | Measured reduction | Envelope | Minimum continuous bound |
| --- | ---: | --- | ---: | --- | ---: |
| 7/4, same direction | 29 | 24 / 26 / 42 | 1.74999998 | 3.76 × 1.76 | 0.00046949 |
| 7/4, reverse output | 2 | 24 / 42 | 1.75000009 | 2.72 × 1.76 | 0.00047660 |
| 9/5, smaller mechanism | 12 | 20 / 29 / 36 | 1.79999998 | 3.48 × 1.52 | 0.00046732 |

The table uses scene units. The requested bounding boxes were 3.76 × 1.85, 3.76 × 1.85 and 3.48 × 1.60. Bounds in the last column are rounded down. Each design passed the reopened geometry and motion checks. The second and third rows are explicit development changes. They earn no sealed-test or unannounced-edit credit.

![Reversing the output removes an idler](edit.png)
![Smaller 9 to 5 reduction](variation.png)

The fault hit all 161 sampled configurations of the idler-output pair. The repaired plan equaled the original, with zero sampled collisions and a maximum measured phase discrepancy below 0.000002 tooth pitches. Repaired RGB error from the original at frames 1, 48 and 96 fell from 2.200, 2.838 and 4.322 codes for the faulty copy to 0.011, 0.016 and 0.013 codes. The tiny image differences remain measurable even when the design matches. The corrected scene kept at least 6% image margin around each wheel. This study deliberately introduced a single known class of defect.

[Slipped output](fault.png) · [Corresponding repaired frame](repair.png) · [Earlier lighting](pilot.png)

## Independent review and stronger checks

Review found that checking only vertices missed a long chord across a flank and that short rotations could be extrapolated beyond their stroke. The revised checker limits extra measured samples to the shorter of one tooth period and the actual stroke. It bounds tangential error along every flank segment using the endpoints and stationary angular offsets. For signed distance s along a chord from the perpendicular foot and axis distance q, equating angular slopes gives |s| equal to the base radius. Multiplying the maximum angular deviation by the larger endpoint radius bounds the tangential error. Circular root and tip subdivisions are outside this flank metric. A regression removes outer samples and exposes the bad chord.

The [second audit](recheck.json) verified ordered mesh connectivity and these bounds on all five unchanged project copies after review. Maximum segment deviation was below 0.000064 against the 0.0005 limit. Measured plan hashes and all previous diagnostics matched. The initial trial receipt records vertex errors. A fresh replay also reports the edge bound in each wheel entry. The additional audit is outside the original timings. Compare [pilot frame 96](pilot96.png) with [revised frame 96](repair96.png).

## Costs and interventions

The coordinator chose both light setups, including a second pass after inspecting excessive highlights. Reducing the softbox power and widening the lens from 62 to 59 mm lowered the share of pixels with display luminance at least 250 on frame 96 from 1.694% to 0.105%. That signal measures bright coverage, without judging aesthetic quality. The detector and correction ran without manual wheel edits. There was no blind viewing panel.

On the 18 GB M3 Pro, generating, reopening and checking the five projects took 8.31 s initially and 8.24 s on the final setup. Each pass rendered 15 probes at 360p and 16 samples on Metal, taking 20.19 and 19.58 s respectively. A separate 96-frame final render of the repaired copy at 1920 × 1080 with 32 samples, GPU denoising requested and AgX took **261.96 s**. Peak Blender process RSS was approximately 688 MiB. The verification and H.264 viewing copy took another 7.54 s including 2.96 s of encoding. The movie decoded to 96 frames at 24 fps, with no consecutive duplicate source frames. It is a lossy preview. This run has no performance control, no acoustic track and no independently accepted delivery time. CPU development and tests continued during rendering.

## How the loop works

1. Enumerate exact rational reductions and, when required, a single idler. Retain tooth counts from 18 to 84 at a fixed module of 0.04, constrained by the envelope. Prefer larger total pitch disk area. Generate [involute flanks](../../src/leonardo/involute.py) at a 20° pressure angle with radial root joins, tips and a small allowance for backlash. Geometry and rotation keyframes remain editable.
2. Reopen each saved project in a fresh Blender process. Inspect both rings of every gear body, perspective framing, evaluated poses across all 96 frames, travelling camera and changing key light. Preserve the model's tooth counts, nominal request and module, but export **measured** vertex coordinates, centers, initial angles and angular travel for separate analysis.
3. The [independent check](../../src/leonardo/gear_check.py) reads actual profile radii, counts pitch crossings, checks involute offsets and phase, verifies the design contact ratio and tests polygon interference on 96 frame times plus 65 tooth-period samples. The injected error rotates the output by half a tooth in a saved copy. A successful authoring audit of this deliberately faulty file means it matches the faulty plan. The mechanism checker must reject it. Only a phase and interference diagnosis together authorize rephasing. The repair regenerates ideal phases from counts and writes only the output track to a new copy. The recovered design must equal the original and all previous project hashes must survive.
4. A [second numerical check](../../experiments/gear_clearance.py) looks between frames. For each wheel pair it tests 256 midpoints over a tooth period, using bounding boxes and edge normals to establish a 0.001-unit sample gap. It subtracts the sum of the largest half-cell arc lengths, twice each wheel's measured symmetry error, possible relative speed drift over the full stroke and a rounding allowance. Widely separated pairs use disjoint disks. A positive lower bound requires simple centered outlines, fixed axes, uniform angular velocity between measured endpoints and the stated floating-point tolerance. This covers nominally interpolated gear bodies. It cannot certify arbitrary Blender animation curves, decorations, bearings, load-bearing contact or physical manufacture.
5. Each project gets independent three-frame Cycles probes. The repaired image must be closer in display RGB to the original than the slipped image at every probe. This comparison uses a known original. It cannot find an arbitrary fault in an unknown movie.

The outcome is a reusable, constrained animation technique. The teeth have clearance and kinematically prescribed movement. Motion is not driven by simulated torque. The structural edit is a new synthesis from a revised goal. It does not preserve arbitrary manual changes to the generated meshes. The title plate and base are decorative. The camera intentionally cuts into the edge of the base while keeping the wheels in frame.

## Replay

Use Python 3.11+ with Pillow, Blender 4.5.18 LTS with Metal and FFmpeg with ffprobe. Choose a fresh root path. These commands recreate both the diagnostic and final light rigs, inspect projects, reproduce the deliberate failure, render probes and verify the 1080p repaired take.

~~~sh
export PYTHONPATH="$PWD/src"
B="/Applications/Blender.app/Contents/MacOS/Blender"
R="$HOME/leo-nocturne"
mkdir "$R"
python3 -m experiments.gear_trial "$R/pilot" --blender "$B" --pilot
python3 -m experiments.gear_trial "$R/final" --blender "$B"
for G in "$R/pilot" "$R/final"; do
  for key in original fault repair edit variation; do
    python3 -m experiments.meridian_run "$G/$key.blend" "$G/$key-probe" \
      --blender "$B" --gpu-denoise --samples 16 --probe
  done
done
python3 -m experiments.gear_highlights "$R/pilot" "$R/final" "$R/highlights.json"
G="$R/final"
python3 -m experiments.meridian_run "$G/repair.blend" "$G/motion" \
  --blender "$B" --height 1080 --samples 32 --gpu-denoise
python3 -m experiments.gear_media "$G" "$G/verified" --height 1080 --samples 32
python3 -m pytest -q tests/test_gear*.py tests/test_transmission.py tests/test_involute.py
~~~

The trial issues a plan, a project, a read-only audit and the measured geometry per state. Files are bound by SHA-256. Rebuilt Blender files can have different hashes. The original and faulty projects stay intact. Restore either by opening its own file. Revert the squash commit to remove this research skill.
