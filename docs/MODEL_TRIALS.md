# Autonomous motion trials

This experiment compares two locally dispatched decision makers with the motion checks in [Leonardo 4eb1d1b](https://github.com/AviralGupta2211/Leonardo/tree/4eb1d1b86ba48df422825bef9129115ad607dd8f). It leaves the production engine unchanged. Start with [model setup](MODEL_SETUP.md) and the independent [fixture and scoring specification](MOTION_CASES.md). No service client, model download or credential lookup runs in the experiment.

## What the models decide

A separate author supplied the deterministic renderer, cases and scorer. Each panel has eight fault sequences and four controls. Each sequence contains seven frames. The controller creates the same observations for every arm. It runs the old horizontal detector for up to six passes, measures two-axis translation by matching background detail in the border region, and builds an unlabeled contact sheet. A frame number identifies time only. Projected box peaks, pixel confirmations and legacy repairs stay out of the model requests.

- **DeepSeek** gets seven camera samples. It chooses which one or two adjacent interior keys should be replaced, or chooses no change. The controller interpolates only those keys between the exterior neighbors. The model selects the interval. The interpolation formula is supplied.
- **Kimi** gets the image sheet and seven translations estimated from those pixels. It selects suspect frames and cannot issue new edits. This measures localization with visual preprocessing. It cannot establish reliance on the sheet alone.
- **Both** requires agreement to propose a repair. The controller reuses the same two responses, with no extra inference, retries or hints from one model to the other. Existing confirmed detections and repairs have priority in all assisted arms.
- **Additional controls** expose each model without that priority, the legacy detector's unconfirmed suspicions, and a model-free geometric method. The latter marks translation residuals exceeding 12 pixels in Euclidean norm and applies the same interpolation. It is a strong alternative whenever the linear pan assumption holds.

All ten actions use the same vocabulary. Raw inputs use positions. Residual inputs subtract the chord between the two boundary observations. Neither supplies a thresholded mask or chosen action. Prompt construction is in [motion_policy.py](../experiments/motion_policy.py). The two model adapters use constrained greedy decoding and an empty reasoning prefix. Invalid outputs fail the batch.

## Scoring contract

Every arm gets exactly the same sequences and one decision per sequence. Each model gets a ceiling of 1,200 seconds per panel including weight verification and startup. The shared two-model arm pays both costs. Single calls are never retried for credit. Diagnostic runs use separate directories. No operator selects answers or repairs.

On **each** panel, DeepSeek assistance must repair strictly more faulty sequences than the baseline. Kimi assistance must localize strictly more faulty sequences exactly than both the confirmed and the suspected legacy detections. Neither may increase false-positive frames, clean false alarms, collateral edits, edited clean cases or missed frames over the confirmed baseline. Both positive directions at 48 pixels must work in the baseline and every clean control must pass. The two-model arm cannot qualify either model. Compare against geometry separately before deciding what to deploy.

## Repeat on two fresh panels

Run in the checkout with the project environment active. Use a fresh absolute path outside Git under a trusted local directory without quotes in its name. Keep the entire directory private. This macOS example assumes both runtimes are siblings so they share a single GPU lock.

```sh
set -eu
R="$HOME/Leonardo-models"
T="$R/Trials/repeat-01"
trial() { python -m experiments.motion_trial "$@"; }
seal="$(trial seal "$T" --representation residual)"
printf '%s\n' "$seal"
```

Record the seal and source revision independently before inference. The seal binds the code, observations, image and key digests, devices, limits and secret seed commitments. A trusted controller creates and checks it. The seal detects later changes when compared to the original commitment. It is not remote attestation.

```sh
profile="(version 1)(allow default)(deny network*)(deny file-read* file-write* (subpath \"$T/reserved\"))"
for panel in A B; do
  for role in deepseek kimi; do
    case "$role" in
      kimi) model=Kimi ;;
      deepseek) model=DeepSeek ;;
    esac
    sandbox-exec -p "$profile" python -m experiments.motion_trial predict \
      "$T/$panel" "$role" "$R/$model" --seal "$seal"
  done
done
trial qualify "$T" --seal "$seal" > "$T/aggregate.json"
```

The key and seeds live in `reserved`. The trusted scorer regenerates the cases, requires different seven-frame sequences across both panels, recomputes observations and requests, and replays the recorded responses. A completed comparison exits 0 on a joint pass or 3 on a miss. Any missing or inconsistent input is an error. Responses and attempt markers are created exclusively. Preserve failed trials and use two fresh panels after changing anything. Publish aggregate receipts only. New seeds reproduce the protocol. Only the private archive can reproduce an exact scored panel.

The OS profile here blocks networking and access to the key directory during prediction. Only trusted local adapters and pinned data run. This is not sufficient isolation for executing model-generated code. A stale GPU lock after an interrupted process requires checking that the worker has exited before releasing it.

## Development

Use `python -m experiments.motion_cases generate "$R/pilot" --seed 131` followed by `trial prepare "$R/pilot" "$R/job" --representation raw`. Substitute the job directory for the panel above, deny access to the pilot directory and omit the seal argument. Run `trial evaluate "$R/pilot" "$R/job"` for diagnostics after both responses. A development result cannot qualify. Run `python -m pytest -q tests/test_motion*.py` with no model files for the contract checks.
