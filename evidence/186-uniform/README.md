# Fixed 4,096 across the six Hero views

[Extension protocol](https://github.com/AviralGupta2211/Leonardo/issues/186) ·
[Measurements](panel.json) · [Earlier subset](../173-reference-pair/README.md)

**All six seed pairs passed all five spatial agreement checks** at 1920 × 1080.
The lowest local luma SSIM measured 0.931952 against a 0.92 floor. The two scenes
are the original and an edit of the same Hero project. These are six still views
of one subject. Shared error can survive agreement. No temporal, unfamiliar-subject,
delivery or speed result is implied.

## Preserve the split

The first study selected three views by failure at fixed 2,048. The extension was
declared after seeing their 4,096 results and before rendering the other three.
Each view now has two full 4,096 renders with seeds 16001 and 18013, fixed sampling,
identical settings and inputs, no patch replacement or change of seed. The full
panel is exploratory. The prior failure at 2,048 remains.

| View | Frame | Set | Lowest block SSIM |
|---|---:|---|---:|
| Original | 1 | Earlier | 0.943178 |
| Original | 48 | Earlier | 0.959936 |
| Original | 96 | Additional | 0.976305 |
| Edit | 1 | Additional | 0.952459 |
| Edit | 48 | Additional | 0.974220 |
| Edit | 96 | Earlier | 0.931952 |

Each set includes 24,480 blocks and six images. The worst additional block was
x = [1088, 1104), y = [672, 688) on edit frame 1. The weakest in the complete
panel was x = [704, 720), y = [576, 592) on edit frame 96. All 48,960 blocks
cleared the floor. First-set wall time was 1,607.96 s. Added time was 1,481.91 s.
Total 3,089.86 s sums eight sequential Cycles jobs including setup, on an M3 Pro.
Background CPU work overlapped some renders. Costs exclude earlier references,
scene creation and audit. Full computational independence is unverified.

| Earlier setting | Matched views | Failures across four pairings | Locations failing all four | Both settings agree internally |
|---|---:|---:|---:|---:|
| 256 | 6 | 157 / 195,840 | 23 | 1 |
| 1,024 | 2 | 9 / 65,280 | 2 | 0 |
| 2,048 | 6 | 6 / 195,840 | 1 | 0 |

The last column restricts the preceding count to internally stable locations.
Index 4151 of edit frame 1, x = [1136, 1152), y = [544, 560), is the one such
case at 256. The four cross-pairings share images. This is evidence that agreement
at a lower setting alone can miss a discrepancy. Neither result establishes truth.

## Reproduction

From the checkout root use Python 3.11 with the project test dependencies.
The public replay combines the original three grids with three [new grids](grids).
Six integer moments per block independently recover the luma SSIM failing indices,
minimum locations and means. The color and timing records still require raw input
for independent validation.

```sh
export PYTHONPATH=src
python -m pytest -q tests/test_reference*.py
```

For native replay first complete [the earlier capture](../173-reference-pair/README.md#capture-replay).
Stop after producing the earlier `panel.json`. Export its optional grids to a sibling
folder such as `$OUT/earlier-grids`. Use its `D`, `OUT`, `BLENDER` and `panel.json` in the same shell. Only capture
directories belong within either batch root. Keep exported grid folders elsewhere.
Use matching Blender 4.5, Metal, OIDN, AgX, box filtering and no dither. The
additional jobs ran original then edit at the first seed and in reverse at the second.

```sh
C="$OUT/additional-4096"
mkdir "$C"
capture_extra() {
  python -m experiments.alloy_control "$OUT/forge/hero/design" "$2" \
    "$C/4096-$1-$2" "$BLENDER" --height 1080 --frames "$3" \
    --samples 4096 --seed "$1" --adaptive 0
}
capture_extra 16001 original 96
capture_extra 16001 edit 1,48
capture_extra 18013 edit 1,48
capture_extra 18013 original 96
python -m experiments.reference_uniform "$D" "$C" "$OUT" "$D/panel.json" "$C/uniform.json"
python -m experiments.reference_uniform "$D" "$C" "$OUT" "$D/panel.json" "$C/repeat.json"
cmp "$C/uniform.json" "$C/repeat.json"
python -m experiments.reference_uniform_grid "$C" "$C/uniform.json" "$OUT/additional-grids"
```

Two audits of the retained inputs produced identical bytes. New renders can change
times, file metadata or pixels. Keep the native captures private. Revert the isolated
squash to remove the extension. No change to the previous report or the renderer.
