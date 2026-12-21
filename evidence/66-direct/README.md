# Direct · Faster full-frame control for the metal close-up

[Two continuous deliveries with full frame metrics](study.json) · [Dispatch inputs and earlier controls](../50-dispatch/README.md) · [Parallel archive verification](../58-duet/README.md)

**Both 96-frame close-ups passed the numerical checks with a maximum channel difference of one code.** A fresh editable project and verified movie took 116.07 s and 116.81 s. The full-frame receiver leaves no known uniform exterior. The entire surface was traced in Cycles on every frame, with all moving geometry, changing lights and moving camera intact.

| Request | Earlier PNG control s | Raw TGA and Duet s | Saved s | Lowest local SSIM | Worst temporal error | CPU s |
|---|---:|---:|---:|---:|---:|---:|
| Original | 129.45 | 116.07 | 13.38 | .99840 | .0000703 | 50.27 |
| Edit | 134.91 | 116.81 | 18.10 | .99849 | .0000783 | 49.17 |

## Interpretation

Native Metal Cycles with eight samples, guided OIDN and the same display settings is a stronger speed baseline with raw scratch images. This method combines two changes. Raw RGB TGA files replace retained PNG intermediates. Duet verifies movie timing and frame RGB in parallel. Both delivery paths overlap encoding with rendering. The repeat runs spend 110.81 and 112.53 s respectively in the Blender frame loop. The remaining time alone cannot deliver an order of magnitude. No attempt to assign individual savings to encoding or file format was made.

No frame hash was identical between the two separately rendered paths. Both delivery archives exactly match the RGB sent to their respective encoders. The six numerical checks compare same-seed renders, without proving convergence or human acceptance. This makes the **unqualified** Rapid preview times of 12.29 and 10.71 s even less compelling on the original. Every Rapid frame fails the local floor. The fastest fully accepted conventional workflow remains an open benchmark.

## Scope and replay

One new observation per request on Apple M3 Pro. The new measurements ran in edit then original order. Energy source changed between AC and battery. CPU activity including independent offline audits overlapped parts of the runs. Earlier Dispatch controls were collected separately. Each parent times the fresh child through solve, Blender build, independent reopen, geometry and clearance checks, rendering, conversion, lossless libx264rgb archive, full decoded verification, receipts and exit. External scoring, creative selection and review follow the timed work.

The default replay needs the original archived Dispatch Cycles8 folders and retained PNGs at their recorded paths. Use Blender 4.5.18 LTS, arm64 Python 3.11 with Pillow and the same FFmpeg installation. D is the delivery directory. Use a new destination for each new render. The verifier pins the earlier controls by receipt. To roll back select the Dispatch cycles8 route.

```sh
set -e
export PYTHONPATH=src
for shot in edit original
do
  "$Y" -m experiments.direct3_run "$shot" "$B" "$D/direct3/direct3-$shot"
done
"$Y" -m experiments.direct3_record "$D/fresh" "$D/direct3" "$D/direct3.json"
python -m pytest -q tests/test_direct3.py
```

On another installation regenerate both Dispatch controls and the corresponding study by following [the earlier replay](../50-dispatch/README.md). Set S to that independent study JSON and PIN to its SHA-256 digest recorded before the new comparison. Keep the regenerated folders intact. Run the same Direct rendering loop above, then substitute the following command for its comparison. It requires both controls and labels the resulting report as a replication. It cannot be used to amend the original evidence.

```sh
"$Y" -m experiments.direct3_record "$D/fresh" "$D/direct3" "$D/reproduction.json" --replication "$S" "$PIN"
```
