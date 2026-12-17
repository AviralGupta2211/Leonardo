# 06 · Apply the frozen policy to First Light

The original 1280 × 720 plan was loaded directly. It is identical to the unmodified `original` fixture at the same settings. No deliberate defect was added. Both takes were freshly rendered with EEVEE on the same Apple M3 Pro. No existing Blender project was overwritten.

![Original framing and grade](before.png)
![Wider frame with exposure compensation](after.png)

Both images are unmodified frame 48 from this run. See [measurements and cost](report.json). The approved quality criteria used by the program are **engineering choices** for a full-body studio shot. A closer frame or darker exposure could be intentional. There was no blind artistic preference test.

| Across 96 frames | Initial | Revised |
|---|---:|---:|
| Narrowest normalized margin | 3.33% | 9.50% |
| Minimum subject height | 84.29% | 73.15% |
| Median displayed p95 in the subject rectangle | 0.571 | 0.653 |
| Peak white fraction | 0.105% | 0.212% |
| Contact error | <0.00001 | <0.00001 |

The agent widened the lens from 55 to 47.73 mm, raised exposure by 0.6285 stops and added the curved studio floor to protect the newly exposed area. This trades subject size for breathing room. No geometry or animation for the robot was altered. The controller used the existing four-skill training set plus the isolated sensor correction learned in stage 5. Only three settings were used here.

After [training](../03-transfer/README.md), run the following. To reproduce the exact five-entry ledger first, run the stage 5 challenge with the same memory path.

```sh
leonardo improve --case original --width 1280 --frames 96 --samples 48 --limit 3 --frozen --memory output/validated.sqlite3 --out output/original
```

Two complete runs through the renderer and independent checks took 128.12 s in total. The initial and final MP4s each decoded to 96 frames at 24 fps. The original saved project SHA-256 remained `7a56e2eee1ce84bb45394b62d4e1d451aa60c727b0a7a45935632af4962a25e1`. That file's hash differs from the freshly generated baseline, as expected for separate Blender exports.
