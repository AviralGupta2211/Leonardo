# Recover · which turned parts can we replace safely?

[Per-frame comparisons, geometry counts, rejection evidence and timing](study.json) · [Originals and four edited projects](../40-finish/README.md)

![Worst reconstruction frame, Nightshift 57](frame57.png)

The first input to the geometric solver is a list of 3D points and polygon indices from an editable Blender project. The extractor shuffles the point and face orders and drops names and material data from those lists. It separately records instance identities, mesh references and rigid world transformations evaluated at 96 frames. We still supply camera, lighting, material functions and object-to-material assignments from the original design. Emitting meshes are excluded and their identities checked against the lighting list.

## Fit and check

The fitter follows opposite edges through quadrilateral strips and checks circular rings and optional triangle fans. It estimates a common axis, radii, height profile and rigid coordinate system. A separate verifier maps every point to an angular slot, checks winding and connectivity against the implied bands, and bounds vertex errors. These checks apply to the tessellation. They do not promise pixel equivalence at a silhouette or during a specular reflection.

All four files came from a generator with regular 192-sector rings. Reconstruction retained all 301 mesh records across the files, with 811,052 vertices and 851,712 faces, and rebuilt 43,104 poses. Maximum vertex error after local alignment was 5.60 × 10⁻⁸ of the model scale or less. Each of twelve copies with one deliberate fault failed validation. On each project's largest part we tried moving one point, removing a polygon and reversing a face.

| Project | Meshes | Placed parts | Fit and verify (s) | Restore local frame (s) |
|---|---:|---:|---:|---:|
| Nightshift | 96 | 112 | 2.89 | 2.07 |
| Single | 96 | 114 | 2.21 | 1.57 |
| Satsuma | 50 | 107 | 2.54 | 1.89 |
| Trio | 59 | 116 | 3.11 | 2.39 |

Independent review found that a fitted triangular prism could grow outward by half its circumradius at the midpoint of a side when replaced. Replacement now requires **192 sectors**. The corresponding ideal angular facet gap is at most 1 − cos(π/192), about .0134% of the local radius. The check for thin walls also uses the polygon apothem and two vertex error allowances. A synthetic 192-sector sleeve with crossing walls and a disconnected two-shell profile now fail validation. The motion check compares every extracted world pose against the audited design before composing a fitted offset. Maximum observed position and quaternion chord differences are below 3 × 10⁻⁷. A changed translation or rotation at frame 57 fails the check.

The stricter checks were timed on the same extractions. The rebuilt input files for both arms matched the originals byte for byte. We reused the existing renders and recomputed the comparisons.

Timings include reading the extraction and assembling the proposal. Blender extraction, negative controls, separate revalidation and rendering are outside these columns. We keep the original file on every path. Unsupported transforms, modifiers, shape keys and incompatible topology stop automatic replacement. A failed fit leaves the original as the route. A failed alignment stops replay before rendering the candidate. This is a whole-scene decision. We haven't implemented automatic separation of arbitrary mixed topology, transparent materials or deforming surfaces.

## Why preserving the coordinate system matters

A turned part admits many axial origins and rotational phases. The geometry can match even when local roughness patterns shift. The first fit failed three probe groups. The second looks for the original positive-X meridian, preserves the native Z origin, and verifies all points and faces again. This repair depends on an aligned object-local axis and an exactly sampled meridian. It refuses incompatible frames.

Worst 16 × 16 block SSIM over frames 1, 48 and 96, against the same native renderer using the original design. Both sides used Color 8 and the same seed.

| Scene | Free frame | Restored local frame |
|---|---:|---:|
| Nightshift 360p | .98028 | .98629 |
| Single 360p | .98089 | .99948 |
| Satsuma 360p | .84687 | .99955 |
| Trio 360p | .88567 | .99961 |
| Nightshift 1080p | .97138 | .99781 |
| Satsuma 1080p | .87179 | .99885 |

Both restored 96-frame 1080p timelines passed the [image protocol](../../experiments/take_metrics.py). The weakest block on Nightshift scored **.92439** at frame 57 near (512, 768), only .00439 over the floor. Satsuma reached **.99671** at frame 68. Maximum temporal MAE was .000098 or lower. The candidate took 50.24 s and 76.99 s respectively to render to PNG on the M3 Pro. The control is the original Leonardo render. These are fidelity checks of a representation change. The [differences from Cycles](../40-finish/README.md) remain, and no conventional speedup or sealed benchmark credit is claimed.

## Repeat

Complete [Finish replay](../40-finish/README.md) first with Blender 4.5 and native Python on Apple Silicon. Keep the same checkout, paths, binary, display transform and OIDN library. From the root, with BLENDER and OIDN still exported, run the following with a fresh second directory.

```sh
python3 -m pytest -q tests/test_recover*.py
PYTHON=python3 bash experiments/recover_replay.sh /tmp/finish-replay /tmp/recover-replay
```

The study was collected from already rendered frames. Replay also renders them, so the collector's own time will differ. Hashes identify each run's inputs and outputs. Tool versions and floating-point behavior can change them. Reverting this study's squash commit removes only the optional reconstruction path, tests and evidence.
