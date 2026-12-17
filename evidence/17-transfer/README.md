# Transfer after the specialist studies

**Zero projects for six unfamiliar briefs in either asset mode.** The [frozen engine](https://github.com/AviralGupta2211/Leonardo/tree/0601fcd662cfc8fa31d67bb9d0b574c3fd5a1e08) was tested after the exposure, fabric, product and dune work had merged. Those experiments add explicit controls and scene generators. They did not expand general coverage to the subjects in this test.

A fourth independent author received the categories, duration, frame rate and device constraint without code or earlier prompts. Their [requests](briefs.json), [visible criteria](required.json) and [protocol](PROTOCOL.md) were committed at `bd4831cef4f10308b07b1ab372ea9b5c70efeb01` before execution. These prompts are now disclosed development material.

| Brief | What prevented rendering in both modes |
|---|---|
| Butter-yellow toaster | No supported subject recognized |
| Mechanical pencil on charcoal paper | Unsupported primary subject before a setting or prop |
| Basalt headland and sea | No supported subject recognized |
| Orb web with dewdrops | No supported subject recognized |
| Toy car and a six-cube pyramid | Unsupported primary subject before a setting or prop |
| Brass cylinder pressing memory foam | Unsupported primary subject before a setting or prop |

The [12 job records](summary.json) contain the exact messages. All twelve ended in the draft compiler. Zero Blender calls, editable files, technical passes or creative passes. Physics and image quality are unmeasured. The selected Metal device, 640 × 360 dimensions, eight samples and 12 frames were never exercised. The engine spent 0.00614 s inside the panel and reported 0.01 CPU s at process clock resolution. These numbers cover early rejection. No cost per accepted shot or speedup is defined. Process startup, the independent author's time and CI are outside the timer. There were no human changes, external model calls or network access inside the experiment.

The [previous author](../11-drafts/README.md) got five drafts out of six prompts per mode and zero complete creative results. Different prompts prevent inferring a regression rate. The original [seven-brief benchmark](../09-study/README.md) remains unchanged. The next test of generality should measure whether an unfamiliar subject can be decomposed into editable parts, relationships and motions before adding another dedicated generator.

## Reproduce

Use the development environment from the repository root in a clean export of the frozen engine. Set E to this evidence directory in the later checkout and O to a fresh output location. Disable networking for the process.

```sh
export PYTHONPATH="$PWD/src"
python -m experiments.draft_panel "$O" --briefs "$E/briefs.json" --device METAL
python - "$O/summary.json" "$E/summary.json" <<'PY'
import json, sys
from pathlib import Path
a, b = [json.loads(Path(s).read_text()) for s in sys.argv[1:]]
assert a["input_sha256"] == b["input_sha256"]
assert a["jobs"].keys() == b["jobs"].keys() and len(a["jobs"]) == 12
for name, row in a["jobs"].items():
    assert row["status"] == "unsupported"
    for field in ("brief", "status", "reason", "creative_acceptance", "human_edits_inside_loop"):
        assert row[field] == b["jobs"][name][field]
PY
```

The panel command can finish successfully even when every request is unsupported. Inspect the individual results.
