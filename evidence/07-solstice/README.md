# Solstice · learning a point-light rig

The [first wing](../../experiments/README.md) used a distant light. With a nearby point lamp a rigid part can slide along one ray while its edges cast a different silhouette. We asked a bounded program search to find two ways of moving a part while keeping its projection fixed.

![The twelve sectors in motion](frame_0049.png)

Compare [the resting pose](frame_0001.png) with frame 49. Watch the gap between the tips and the dial while following the darker points of the shadow on the right.

## Search and replay

Run with Python 3.11 or later from an editable installation. Use fresh output paths.

```sh
python -m leonardo.discovery --out output/search
python -m leonardo.discovery --replay evidence/07-solstice/recipe.json --out output/replay
cmp output/search/animation.json output/replay/animation.json
```

[Search](search.json) and [replay](replay.json) record observations and controls. The [portable recipe](recipe.json) holds two arithmetic programs. On the measured host both produced identical animation bytes. On other platforms compare the physical tolerances as floating-point library differences can change operation counts or the spelling of equivalent programs.

The search tries four directions and grows postfix scalar programs with arithmetic, square root, distance, height, a unit constant and the requested control. Up to two binary operations can be added to a leaf. Programs that agree exactly on eight training inputs share one representative. The center is fitted against travel or inverse-square response and a pinhole measurement. Its scalar coefficient then becomes available to a second search for the scale that preserves three additional film points. Both stages choose short passing expressions. Invalid arithmetic is discarded. The interpreter has no code execution operation.

The two objectives evaluated **38,984** direction and expression combinations across the stages. We supplied the transform family, measurements, score thresholds and motion curves. The search selected the formulas, with zero manual edits during selection. This is a rediscovery of projective geometry within an authored search space. No claim of priority follows.

## What the programs mean

Write the lamp position as L, center as C and distance as d. The chosen motion is C′ = C + t(C − L). Both searches selected uniform scale s = 1 + t.

| Input | Generated t, simplified | Independent test |
|---|---|---|
| Signed travel u in metres | u / d | 64 random tilted receivers and 512 vertex pairs. Worst projection error below 1e-6 mm. Rigid motion reached 123.51 mm. |
| Desired irradiance ratio g | 1 / √g − 1 | 64 triangles and 192 vertex pairs. Worst direct diffuse ratio error below 1e-9. The rigid control exceeded 0.05. |

For any vertex P, the result is P′ = L + s(P − L). Positive s preserves its direction from the light. The light path stays blocked when the surface remains between lamp and receiver. A similarly transformed face keeps its normal, so direct irradiance changes by 1/s² in the absence of intervening blockers. A displaced light breaks the premise. The scene permits uniform dilation of each ornament. This would be unsuitable for rigid manufactured parts. No guarantee applies to soft shadows, additional lights, reflections or final pixel values.

## Animation processing

Six sectors request displacement and six request illumination. The baker measures signed radial distance after evaluating each program. On this family a linear segment between poses stays radial and interpolates the scale consistently. That permits one scalar error test for six transform channels. The shortest-path routine keeps the minimum number of **original** knots subject to a 1.5 mm bound at integer frames. Feasible slopes are intersected using integer arithmetic. The search costs quadratic time and linear space per track.

| Schedule | Transform keys | Maximum error |
|---|---:|---:|
| All 96 samples on 12 sectors | 6,912 | 0 mm |
| Uniform per track at matched counts | 2,610 | 4.241 mm |
| Minimum feasible subsequences | 2,610 | 1.498 mm |

All twelve equal-budget uniform tracks exceeded tolerance. The 62.24% reduction is in keys. It does not measure rendering speed. On the M3 Pro, the complete host experiment through baking took 2.00 s with search and 0.047 s with replay in one pair of runs. Both timings exclude JSON output and Blender. The requested flux ratio is exact on the mathematical program, while the baked scene bounds position error and tracks the shadow. Inter-frame acceleration and collisions are outside these tests.


## Render and check the saved project

Run the host commands above first. Use Blender 4.5 LTS, FFmpeg and a new output folder. The command below uses Metal on Apple Silicon. Omit `--metal` to run Cycles on CPU. The verifier scripts read the saved project in separate processes. The cache experiment changes one part in memory without saving.

```sh
B="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
D=output/solstice
"$B" -b --factory-startup --disable-autoexec --python-exit-code 1 -P experiments/solstice.py -- output/search/animation.json "$D" --metal --width 1152 --samples 12
"$B" -b --factory-startup --disable-autoexec "$D/solstice.blend" --python-exit-code 1 -P experiments/check_solstice.py -- "$D/verify.json"
"$B" -b --factory-startup --disable-autoexec "$D/solstice.blend" --python-exit-code 1 -P experiments/solstice_mask.py -- "$D/mask.json"
"$B" -b --factory-startup --disable-autoexec "$D/solstice.blend" --python-exit-code 1 -P experiments/solstice_cache.py -- "$D/benchmark.json"
ffmpeg -v error -n -framerate 24 -start_number 1 -i "$D/frames/frame_%04d.png" -c:v libx264 -crf 15 -pix_fmt yuv420p -movflags +faststart "$D/solstice.mp4"
ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=codec_name,width,height,nb_read_frames,duration,r_frame_rate "$D/solstice.mp4"
python experiments/audit_solstice.py output/search "$D"
```

The first preview cut off the lower shadows. The builder now searches 22 camera azimuths and fits the dial, motion bounds and projected hulls. The final [render log summary](render.json) covers Blender 4.5.18 LTS, Cycles, 12 samples, Metal on an Apple M3 Pro, 279 objects and 96 frames at 1152 × 720. Construction took 1.00 s and rendering took 190.11 s. FFprobe decoded four seconds at 24 fps. The [audit](audit.json) identifies local binaries and the two published PNGs. Binary hashes identify this run and can vary across machines. Development, scouting frames, encoding and checks are outside the render time.

The independent [mesh observer](verify.json) measured 350,208 vertex samples from 228 evaluated child meshes over the saved animation. The largest center displacement was 604.37 mm. Maximum projection drift was 0.000402 mm. Shifting the source 400 mm produced 63.39 mm of drift. A second [observer](mask.json) traced 20,736 segments per frame against the twelve sectors alone. All 96 masks matched the first. The displaced source changed 615 samples between poses 1 and 49. This measures binary occlusion at a finite grid with a single point source. Fills and the fixed pedestal are excluded.

## Searching for a cheaper shadow test

The [cache experiment](benchmark.json) tries all 192 two-operation arrangements of position, lamp coordinate and local size, each used once. Eighty training pairs are labeled from projected segment endpoints. Two expressions discriminate all pairs. The selected expression is (lamp − position) / size.

The 3D experiment applies that expression per coordinate to each child transform. It checks the light, normalized basis, local vertices, triangle indices and depth interval too. A candidate compares to the last fully traced pose with a numerical tolerance of 1e-5. Approximate equality can fail near a silhouette. The benchmark explicitly compares every output byte with dense traversal. This experiment has no effect on Cycles or the production renderer.

For stress testing, the source moves 400 mm on frames 21 and 76 and one child moves laterally on frame 49. Each edit and its return required a fresh mask. The cache traced seven frames including the first, reused 89 and matched all 1,990,656 binary samples. Both runs repeated exactly. The training search took 0.022 s separately.

| Local mask pass | First run | Second run | Mean |
|---|---:|---:|---:|
| Rebuild and trace every frame | 6.77 s | 6.67 s | 6.72 s |
| Test the generated key, then trace misses | 3.45 s | 3.44 s | 3.44 s |

The order was dense, cached, cached, dense in one Blender process. This small trial measured a 1.95× speedup for the mask pass on this shot. It excludes Blender startup, the beauty render and search. Timings are observations, never CI thresholds.

## Rollback

The pre-experiment main commit is `04f958621f97f1042d9bd9c83db04257956264cf`. Replay the pinned JSON to use the recorded recipe without a search. For code rollback, create a branch from main and run `git revert -m 1 <PR-merge-SHA>` followed by the tests and a reviewed PR. The isolated command creates a fresh output directory on each run and does not update prior Blender scenes or the repair ledger.
