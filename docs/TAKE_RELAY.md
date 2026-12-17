# Two local models selecting subject previews

DeepSeek reads a brief and returns one noun from a fixed 28-word grammar. Kimi sees each candidate and a question about that noun. Only a bounded label crosses between models. A controller chooses the earliest positive image in the supplied order or abstains. No inference occurs during a scored take. This diagnostic does not approve, edit or promote a scene.

## Development panel

Reuse the eight [retired first-study briefs](../evidence/20-studio) with 23 small procedural previews. For each, present the old render if it exists, the next brief's revised render as a decoy, then the revised render for this request. Wrap H to A. The first engine produced no preview for B. The old F depicts a water splash instead of the sealing-wax scene. F's revised frame shows the wax impression after the tool has lifted. Score the broad subject or action, without judging other requirements. Count all eight revised previews and six original previews as positive. The old splash and eight deliberately swapped scenes are negative. The perfume bottle is a hard negative for the water bottle because both satisfy the predicted word “bottle.”

| Kimi question | Intended selection | Correct preview decisions | DeepSeek s | Kimi s |
| --- | ---: | ---: | ---: | ---: |
| [Short noun](../evidence/22-foundry/development/relay-test.json) | 6/8 | 20/23 | 11.36 | 16.92 |
| [Descriptive](../evidence/22-foundry/development/relay-more.json) | 7/8 | 20/23 | 12.24 | 17.64 |
| [Require both](../evidence/22-foundry/development/relay-joint.json) | 8/8 | 21/23 | 10.54 | 20.46 |

The first wording let a leaf through as a fan and a kettle as a stamp. The descriptive wording let the water splash through. Joint selection avoided both misroutes, but still called the perfume bottle compatible with the water bottle and rejected the revised grass image. The earlier grass image was accepted. Requiring agreement was chosen after seeing complementary errors. Always selecting the latest preview also achieves 8/8 here. No independent gain or production reliability is established. The methods share the same model, so two answers are not two independent judges.

The controller repeats DeepSeek and verifies both models for each run. Runtime includes weight checks, model load and dispatch, excluding final serialization and outer interpreter startup. See [model provenance](../evidence/18-models) and the weight hashes in each report. Only local adapters are used. In the joint run the two vision answers for each preview are adjacent in the record, short first. The chosen preview index is zero-based.

## Replay

Use the model environment and offline helper from the study protocol. MODELS is the local parent of DeepSeek and Kimi. Use the mapping of original physical previews in [the preceding development study](../evidence/21-atelier/development/README.md), with REVISED pointing to the parent of preview-general and preview-optics from that same study. Do not publish the machine-local mapping. Only the first-study published requests and retired preview imagery were used.

```sh
export OUT REVISED
python - <<'PY'
import json, os
from pathlib import Path
p = Path(os.environ["OUT"])
revised = Path(os.environ["REVISED"]).resolve()
old = json.loads((p / "roles.json").read_text())
rows = []
for panel in ("general", "optics"):
    for row in json.loads(Path(f"evidence/20-studio/{panel}.json").read_text()):
        k = row["id"]
        image = revised / f"preview-{panel}" / f"{k}-procedural-probe" / "probe_48.png"
        rows.append((k, row["brief"], old.get(k, {}).get("image"), str(image)))
items = {}
for i, (k, brief, original, current) in enumerate(rows):
    foil = rows[(i + 1) % len(rows)][3]
    items[k] = dict(brief=brief, previews=[v for v in (original, foil, current) if v])
with (p / "local.json").open("x") as stream:
    json.dump(items, stream)
PY
offline -m experiments.take_relay "$MODELS" "$OUT/local.json" "$OUT/short"
offline -m experiments.take_relay "$MODELS" "$OUT/local.json" "$OUT/long" --descriptive
offline -m experiments.take_relay "$MODELS" "$OUT/local.json" "$OUT/both" --both
```
