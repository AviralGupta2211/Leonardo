# Solstice · learning a point-light rig

The [first wing](../../experiments/README.md) used a distant light. With a nearby point lamp a rigid part can slide along one ray while its edges cast a different silhouette. We asked a bounded program search to find two ways of moving a part while keeping its projection fixed.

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
