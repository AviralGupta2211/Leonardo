# Optical · Fresh diaphragm builds and full delivery clocks

[Four fresh projects, archive hashes and numerical comparisons](study.json) · [Original recipe and saved-scene tests](../60-iris/README.md) · [Projection method](../61-prism/README.md)

The projected mesh and parallel verifier path passed the existing numerical gates for both 1920 × 1080 films. Each run generated a fresh editable Aster, reopened it in a separate Blender process, traced all 96 exposures, streamed the lossless RGB movie and verified it before child exit.

| Request | Full frame s | Selective s | Ratio | Minimum local SSIM | Worst temporal error | Maximum channel difference |
|---|---:|---:|---:|---:|---:|---:|
| Nine leaves | 89.78 | 47.87 | 1.88× | .98585 | .00298 | 29 |
| Twelve leaves | 87.00 | 48.31 | 1.80× | .98676 | .00334 | 41 |

The selective path uses two film dimensions and the existing Prism margin and context settings. It submitted 40.52% of the pixels for both variants. All 192 selective frames were compared with independent native deliveries. Archive RGB readback preserves every submitted byte. Different OIDN context and sky reconstruction can alter the actual renders. A peak difference of 41 codes warrants visual inspection. The matched eight-sample controls cannot certify convergence or visual acceptance.

The continuous clocks include process launch, build, save, reopen, plan, rendering, archive validation, receipt and exit. Separate scoring, artistic selection, pilot work and reviews are outside them. One observation per route on Apple M3 Pro, with varying AC and battery status, swap and concurrent offline CPU checks. The order was selective before native on the original and the reverse on the edit. This comparison charges both construction paths. Fixed borders were tested previously from saved stages only. The ratios are to the matched full-frame control. No fastest conventional production or tenfold claim follows.

## Replay

Use Blender 4.5.18 LTS on Metal, arm64 Python 3.11 with Pillow, FFmpeg including libx264rgb and ffprobe. Set B and Y to those executable paths. Use a new root on each run and keep each arm intact. The scorer preserves failed comparisons and exits with an error if a candidate misses any gate. For rollback choose native or revert the scoped change.

```sh
set -e
export PYTHONPATH=src
R=output/optical1
for arm in prism-original native-original native-edit prism-edit
do
  "$Y" -m experiments.optical_run "${arm#*-}" "${arm%-*}" "$B" "$R/$arm"
done
"$Y" -m experiments.optical_record "$R" "$R.json" --routes native prism
python -m pytest -q tests/test_optical.py
```
