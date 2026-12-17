# Optional offline shot planner

Import this experiment from the checkout root with Leonardo installed. The regular Studio
planner and CLI are unchanged. Pass a trusted, already installed model directory to enable
cue normalization. Passing `None` keeps the call entirely on the host.

```python
from pathlib import Path
from experiments.local_planner import Abstention, plan
from leonardo.studio import language

models = Path.home() / "Leonardo-models"
try:
    shot = plan("A blue vase and mug. The lens eases nearer at daybreak.", models)
except Abstention as exc:
    print(f"Cannot plan this brief faithfully. {exc}")
else:
    shot["seed"] = 17
    language.validate(shot)
```

## Contract

The result is a single editable Studio shot dictionary. It retains the exact input string,
including whitespace. Use a nonempty English brief up to 1,500 UTF-8 bytes. Studio supplies
the defaults, subject order and limits of three distinct tabletop objects, four landscape
features or one kinetic action. The shot seed defaults to 41.

Ordinary supported briefs require no model files. For an unfamiliar camera, lighting or
pace phrase, the planner checks for a bounded phrase in `_CUES` and parses the **whole**
candidate with Studio. Only the matching phrases go to Qwen. Each gets a required enum
with an explicit abstain option. A model answer must agree with the phrase and the parsed
field. For example, “eases nearer” requires push and “daybreak” uses Studio's sunset
preset for dawn. The model cannot supply subjects, prose, numbers, code or extra keys.
The original brief is restored and validated, including any supported ball count.

An `Abstention` is a `ValueError`. It covers unsupported or mixed subjects, generic pottery
without an object, unrecognized words, ambiguous or conflicting cues, unsupported counts,
disabled normalization, invalid model output and disagreement. There is no retry with
constraints removed. Runtime verification errors, OS errors, nonzero exits and timeouts
propagate separately. No partial shot is returned.

This is a limited English vocabulary. It can reject valid paraphrases. Studio has one
palette, one lighting preset and one camera path. Speed controls camera travel, not
kinetic timing. The planner issues a Python warning for recognized family details such
as ceramic or misty. They remain in the brief without editable material or weather
parameters. Review the brief for other style or layout requirements before using a
shot. The experiment depends on Studio's internal cue patterns.

## Runtime and checks

The experiment reuses the runner path, model names and runtime check in
`experiments/local_critic.py` (executable SHA-256 and both GGUF sizes). It uses macOS
arm64 llama.cpp b13404, Qwen3VL-2B-Instruct Q8_0 and its F16 projector. This build of
llama-mtmd-cli requires the projector even for text. It receives one line on stdin
and EOF in chat mode, with no media arguments. The child uses an isolated temporary
directory, a restricted environment, offline mode, CPU device selection, zero GPU layers,
no projector offload, six threads, fit off and no warmup. Context is 4,096 tokens,
temperature 0, sampling seed 42, prediction limit 64, timeout 240 seconds. The JSON
schema restricts keys and values. The host checks the response again for malformed,
duplicate, missing or extra fields.

Run `python -m pytest -q tests/test_local_planner.py` for host-only checks with a simulated
runner. Small development probes confirmed text-only JSON output from the native CPU
runner. An early prompt reversed a camera move and another misclassified daybreak.
The agreement check rejects such answers. A later run exceeded 120 seconds and the
retry was stopped under memory pressure. End-to-end native success with the final
prompt remains unverified. No holdouts, rendering or quality benchmark were used.
