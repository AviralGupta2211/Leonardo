# A synthetic memory-foam response

[Mint foam and cord](mint-preview.mp4) · [Procedural film](procedural-preview.mp4) · [Packed sky film](hybrid-preview.mp4) · [Selections and search traces](selected.json) · [Validation](validation.json)

A knurled brass tool presses 16 mm into an ivory pad and lifts. The dent recovers to about 2.03 mm below the original surface by the final frame. This four-second pilot adapts the indentation effect in [an earlier disclosed request](../17-transfer/briefs.json). The first two versions omit the specified cord and use ivory. The revised mint variant includes a thin three-strand cord, turned ferrule and wider view. None earns credit on the unseen panel.

## What Leonardo learned

A separate author supplied [a synthetic six-mode relaxation reference](../../docs/RELAXATION_CHECK.md). The automated search only saw 33 calibration samples. It assembled positive terms from powers of time and saturating terms, fitted small supports in reciprocal space, then dispatched bounded arithmetic to a fresh worker. Selection minimized worst training error plus 0.25 times RMS error plus 0.00001 per arithmetic operation. The [selection commitment](https://github.com/AviralGupta2211/Leonardo/issues/30#issuecomment-7803108754) preceded validation.

The retained offline expression for normalized remaining depth is

```text
r(x) = 1 / (1 + 0.930906466 x/(1 + x/8)
              + 0.501957940 x/(1 + x)
              + 0.028789239 x/(1 + 8x)
              + 0.248707967 x²)
```

Use the full precision reverse Polish program under `arms.offline.selection` in the selection file. The two time endpoints are shared with calibration. The other 160 validation positions are new. Every arm considered 192 admissible programs. The controller searched four arms in 0.618 seconds including worker construction, checks and fitting the exponential baseline. This counts repeated programs across arms. It excludes model calls and subsequent validation.

| Policy | Validation RMSE | Peak error | Decision |
|---|---:|---:|---|
| Instant reset | 0.571956 | 1.000000 | Reject |
| Single exponential, fitted rate 0.778 | 0.059493 | 0.084064 | Reject |
| Offline search | 0.000177 | 0.000304 | Retain |
| DeepSeek prior | 0.000177 | 0.000304 | Same selection |
| Kimi prior | 0.000189 | 0.000286 | Lower peak, higher RMSE |
| Both priors | 0.000189 | 0.000286 | Same as Kimi |

The instantaneous control resets at release, including the origin of the validation curve. Its animation holds the full depression through frame 36. The two local models received only the calibration table or plot. DeepSeek chose mixed terms in 9.56 s. Kimi chose extra early weighting in 7.30 s. The offline formula was designated for the renders before validation. The online expense for both models was zero. Additional inference time bought no clear advantage. Codex agents wrote the mathematical grammar, controller, solver, evaluator and art direction. The computer chose the support and coefficients. This is a fitted approximation, with no claim of mathematical priority or measured real-world foam properties.

**Reuse limits.** One compression, a dwell and one free release with normalized time in [0,4]. The 96-frame path uses x = (frame − 36) / 15 after release. The synthetic material has no permanent set. Changing stiffness, thickness, loading history or rate requires fresh calibration. The shape keys provide an editable spatial approximation. The scalar response does not predict lateral stresses, adhesion or repeated load cycles.

## Isolation and independent checks

[The capsule](../../docs/CAPSULE.md) accepts only literals, one input and four arithmetic operations. No generated source is compiled. A trusted C interpreter is built with system clang. The macOS profile denies file access outside its executable and necessary system locations, networking, writes and process creation. It probes a local canary and runtime policy before reading requests. A fixed buffer, stack and batch sizes bound storage. RSS checks report excess memory. macOS does not enforce a separate address-space ceiling here. Do not use this worker for arbitrary native code.

The [initial frozen implementation](https://github.com/AviralGupta2211/Leonardo/tree/80175aeb07df4b42a367f5d5ab68e79a3de5fed6) supplied the committed selection. The integrated worker adds individual probe flags, tightens the input bound and batches result writes. A complete replay matched all four candidate traces and selections exactly. Clock samples, probe metadata and their enclosing checksums differ on replay.

The [independent geometric observer](../../docs/PRESS_AUDIT.md) reopened each actual project with automatic scripts disabled. It evaluated the animated surfaces on every frame. Maximum center error was 0.00000128 cm. Maximum sampled overlap was 0.00000811 cm. Sampled contact tests do not prove a continuous collision bound. A developmental trajectory with a late start was rejected. All three final projects passed. All 288 PNGs had the expected size, contrast and motion outside the dwell. No independent blind realism or matched-speed claim is made for this pilot.

| Asset mode | Build | Reopen | Render | Inspect and encode | Total | Records |
|---|---:|---:|---:|---:|---:|---|
| Procedural | 0.83 s | 2.60 s | 71.15 s | 1.15 s | 75.74 s | [Run](procedural-receipt.json) · [Geometry](procedural-audit.json) |
| Hybrid | 0.99 s | 2.59 s | 76.76 s | 1.09 s | 81.44 s | [Run](hybrid-receipt.json) · [Geometry](hybrid-audit.json) |
| Hybrid with mint and cord | 0.73 s | 2.44 s | 64.73 s | 1.00 s | 68.91 s | [Run](mint-receipt.json) · [Geometry](mint-audit.json) |

Blender 4.5.18 LTS, Cycles Metal, 18-core Apple M3 Pro GPU, 16 samples, OpenImageDenoise, 640 × 360 at 24 fps. The hybrid file packs the [licensed sky](../../src/leonardo/studio/resources/SOURCES.md). Run totals exclude the separate discovery study, development previews, other concurrent development work and human time. Energy and total development time attributable to the pilot are unknown. Zero human edits occurred between selection and the final frames.

## Replay on macOS

Use the native [arm64 model environment](../../docs/MODEL_SETUP.md) for the recorded priors. Rosetta math rounding can produce a different calibration digest and the loader will then reject these hints. The offline search also runs without hints using the project Python and Pillow. Set `BLENDER` to Blender 4.5 and put ffmpeg with libx264 on PATH. Choose a new absolute output folder outside the checkout. From the checkout root run

```sh
set -eu
D="$HOME/press-replay"
mkdir "$D"
python -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["hints"]))' \
  evidence/19-press/selected.json > "$D/hints.json"
seal="$(python -m experiments.relax discover "$D/run" --hints "$D/hints.json")"
python -m experiments.relax validate "$D/run" --seal "$seal"
for mode in procedural hybrid; do
  sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    python -m experiments.press_run "$BLENDER" "$D/$mode" "$D/run/validation.json" --asset "$mode"
done
```

Omit `--hints` to run the offline arm only. To replace the first command that creates hints with live local inference, run

```sh
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python -m experiments.relax_hints "$HOME/Leonardo-models" "$D/hints.json"
```

Add `--mint` to the hybrid command with a fresh destination for the suspended press. Use `--device CPU` to render without Metal. The [scene guide](../../docs/PRESS.md) covers editing. The press is opt-in and the existing production path is unchanged. Revert the merge relative to parent one for a full rollback.
