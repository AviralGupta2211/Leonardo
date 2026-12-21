# Frameguard • repair a moving camera without changing the model

[Watch the four-second close-up](drive.mp4) · [Wheel solve](close.json) · [Whole product solve](overview.json) · [Source and earlier framing failure](../44-forge/README.md)

![Reframed full assembly, frame 48](overview.png)

## How the repair works

The original Forge camera moves with a fixed 59 mm lens. Some driver teeth pass out of shot. A constant local backward displacement d keeps the animated orientation and lens intact. For a centered perspective camera, a projected horizontal coordinate before the perspective divide is u, and positive forward depth is w. For screen margin m, framing requires |u| ≤ (1 − 2m)(w + d). Rearrange to bound d below for each vertex and each axis. Include the near plane and check the far plane. Take the largest bound over all 96 integer frames, then add .0001 scene units for roundoff. The camera remains fully keyed.

That maximum is the minimum feasible **constant axial displacement** under the modeled projection and sampled poses. The independent check starts over with exported triangle positions, object transforms and camera axes. It also projects the reopened result and checks every target's bounds. The two implementations agree on the required displacement to within .000002 scene units. The original triangles, lights, rigid transforms, mechanical measurements and lens are compared across the edit.

| Protected geometry | Cropped poses before | Below 3.5% before | Applied d | Binding part and frame | Minimum margin after |
|---|---:|---:|---:|---|---:|
| Original, 3 wheels | 18 | 37 | .682588 | Driver, 95 | 3.50065% |
| Edit, 2 wheels | 2 | 51 | .375578 | Driver, 95 | 3.50087% |
| Original, 23 product meshes | 96 | 96 | 2.517105 | Lower case, 1 | 3.50057% |
| Edit, 17 product meshes | 96 | 96 | 2.670684 | Lower case, 72 | 3.50066% |

**Zero remaining framing violations in all four repaired shots.** This concerns inclusion in the picture, without guaranteeing visibility behind other objects. The whole-product check excludes only the tabletop. The geometry is rigid. No subframe, motion blur or arbitrary camera-rig guarantee is implied.

![Wheel-only close-up at the limiting pose, frame 95](close.png)

An independent AI visual inspection of close-up frames 1, 48 and 95 found the steel, bevels, brass hardware and tooth engagement convincing. It flagged cropping of the base, dark metal in the center, bright highlights and possible shimmer. That led to the additional full-product version above. Both compositions remain available. Fine moving reflections still need motion review.

## Rendering and reproduction

All four films have 96 frames at 1920 × 1080 and 24 fps. They use the calibrated signed-detail sampler with 16 samples, three secondary surfaces and color denoising from [Alloy](../43-alloy/README.md). They are separate from the [fast preview study](../45-relay/README.md). No fidelity or speed qualification is claimed for these corrected compositions. Some driver timings overlap offline analysis. Reopened shots, independent geometry verification, frame hashes, lossless encode, decode and byte comparisons all completed. The published MP4 is a lossy viewing copy of the original close-up.

Follow the [Forge replay](../44-forge/README.md) including Alloy. From the repository root use the same native Python, Blender, NumPy, OIDN and FFmpeg installation. Supply fresh destinations.

```sh
export PYTHONPATH="$PWD/src"
bash experiments/frameguard_replay.sh output/alloy-replay output/forge-replay output/frameguard-replay
"$PYTHON" -m pytest -q tests/test_frameguard*.py
```

The third argument holds the wheel solution. A sibling with suffix -overview holds the full product. Both start from the same unchanged Forge camera. Each run writes two editable .blend files, per-frame audit data, an independent support calculation, two lossless movies and two H.264 viewing copies. Revert this experiment's squash to roll back.

## Related Leonardo III investigations

| Research question | Code, measurements and failures |
|---|---|
| Can an editable scene be decomposed automatically? | [Mesh recovery](../38-recover/README.md), [instanced assemblies](../43-alloy/README.md) |
| Where can analytic lighting replace samples? | [Halo](../35-halo/README.md), [Flux](../39-flux/README.md), [Balance](../42-balance/README.md) |
| Which errors can be predicted and repaired? | [Precision recovery](../36-prism/README.md), [selective region repair](../41-rescue/README.md) |
| What changed after independent critique? | [Lathe](../37-lathe/README.md), [Finish](../40-finish/README.md), [Forge](../44-forge/README.md) |
| What happens when delivery costs count? | [Aligned Cycles crops](../34-lumen/README.md), [GPU previews](../45-relay/README.md) |
