# Development on retired panels

## Repairs to study 2

The first engineering pass resolved the turning mug's hidden handle, activated a lamp, added a flower and shoreline, and gave the camera a two-leg motion. The early lamp lacked a legible warm pool. The flower stem was hard to see with the original angle. Domino faces still had dots. A reflection strip could intersect the floor near the dispenser. The second pass changes the beam and strip, camera height for flowers, sand detail, tile finish and camera travel along the row. The dispenser pump follows the requested finish. The [mug](g-revised.mp4) and [dispenser](h-revised.mp4) now travel horizontally and vertically. These are engineering examples with no independent acceptance claim.

| Pass | Six sets of three general previews | Two complete optical takes |
| --- | ---: | ---: |
| Intermediate | [26.56 s](general-first.json) | [32.06 s](optics-first.json) |
| Frozen | [24.35 s](general-final.json) | [28.12 s](optics-final.json) |

The times include startup. The intermediate code is not versioned separately. To reproduce the final pass from [the freeze](https://github.com/AviralGupta2211/Leonardo/tree/7a18cfd5b23362078cc3a4fbd64de6d25afd32e4), use the [study environment](../../../docs/TAKE_STUDY_3.md) and these commands on fresh paths. Both use procedural assets. General probes use the preview settings, optical movies use the default 64 samples per pixel. Study 2 used 128 in its scored optical comparison. Do not infer a timing improvement from this change.

```sh
E="$PWD/evidence/21-atelier"
offline -m experiments.take_run "$E/general.json" "$OUT/rechecked-general" --blender "$BLENDER" --assets procedural --modes probe
offline -m experiments.take_run "$E/optics.json" "$OUT/rechecked-optics" --blender "$BLENDER" --assets procedural --modes aperture
python -m experiments.take_record "$OUT/rechecked-general" "$E/general.json" "$OUT/general-final.json"
python -m experiments.take_record "$OUT/rechecked-optics" "$E/optics.json" "$OUT/optics-final.json"
```

## Local model experiment

The [DeepSeek and Kimi relay](../../../docs/TAKE_RELAY.md) used retired study 1 requests and preview images. None of its answers changed the scored study. A joint rule picked an intended preview 8/8 times and got 21 of 23 individual decisions right. Always selecting the revision tied the selection result. There is no evidence of a selection advantage here.

## Optical discovery

See the [five-view fit and directional screen](../../../docs/TAKE_APERTURE.md) and [independent replay](../../../docs/TAKE_APERTURE_CHECK.md). All fitting and screening used earlier frames. Neither the new author nor either of the new requests influenced search.
