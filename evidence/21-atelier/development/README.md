# Development observations on the retired first panel

No observation here earns a point in either study. The new parsers, constrained camera and optics code were developed with the eight [old requests](../../20-studio) available. These receipts predate the second freeze. Development used the 64-sample default for optical runs, before it became an explicit command-line option.

## Rerun old directions

Use the offline launcher, pinned dependencies and environment variables from [the protocol](../../../docs/TAKE_STUDY_2.md) with fresh output directories. All eight procedural plans reached the end of the three-frame preview. Both sets of four-second films below use G and H only. All four passed the automated checks. No independent acceptance is implied. See the [reframed kettle](g-reframed.mp4) and [reframed bottle](h-reframed.mp4). The recorded outer times are 28.23 s for general probes, 8.55 s for optical probes and 82.21 s for the four optical films.

```sh
D="$PWD/evidence/20-studio"
offline -m experiments.take_run "$D/general.json" "$OUT/preview-general" --blender "$BLENDER" --assets procedural --modes probe
offline -m experiments.take_run "$D/optics.json" "$OUT/preview-optics" --blender "$BLENDER" --assets procedural --modes probe
offline -m experiments.take_run "$D/optics.json" "$OUT/gate-dev" --blender "$BLENDER" --assets procedural --modes adaptive phase4
```

For the separate `retired-*.json` metrics use the original study 1 procedural kettle layout, its original frame sequence and aligned captures. See [phase search](../../../docs/TAKE_PHASE.md), [adaptive reconstruction](../../../docs/TAKE_ADAPTIVE.md) and [consensus](../../../docs/TAKE_CONSENSUS.md). The newly composed G above has different framing and cannot be used as the reference for those files. Linear and phase denote the four-capture bank, consensus its revised positive filter, plate the revised single capture, fusion both. Adaptive uses the old learned weights with bounded diffusion. The best minimum block scores of 0.920525 and 0.922360 came from plate and fusion. Both are close to the 0.92 threshold.

To reproduce the separate noise sensitivity check, open the original study 1 procedural G direct scene, run on Metal with persistent data, set frame 70 and iterate over the sample counts and seeds in [sampling.json](sampling.json) in order. Call `bpy.ops.render.render(write_still=True)` with a new PNG destination each time. Only this call is timed. Compare with the original frame 70 via `experiments.take_metrics._measure(70, original, image, None)[0]` using RGB Pillow images. Repeating 64 samples with the original seed yielded a worst block score of 0.999934. Changing the seed at 64 samples yielded 0.955702. The 512-sample check scored 0.970713. One frame cannot supply a distribution or guarantee the quality of a complete movie.

## Can two local models identify an incorrect subject?

Study 1 included a splash in place of a wax impression. Test the actual local adapters on seven original procedural previews. B produced no preview. The models never see the other model's answer. The model IDs and prompt digests are in the summaries. These additional jobs took 28.25, 23.93 and 26.90 s inside the controller. The measurements include model startup and verification. No hosted calls or corrections to scored attempts.

| Job | DeepSeek text task | Kimi visual task | Observation |
| --- | --- | --- | --- |
| [cc1](cc1-summary.json) | Classify requested subject | Classify pictured subject | All seven pairs disagree with separate shuffled menus |
| [cc2](cc2-summary.json) | Is this subject requested? | Is this subject pictured? | 9/14 expected text answers, 14/14 expected picture answers |
| [cc3](cc3-summary.json) | Same with four examples | Unchanged | 6/14 text answers, 14/14 picture answers |

Each concrete question has a companion with the next distinct subject, cycling in ID order. Suffix 0 tests the proposed subject and suffix 1 the foil. The expected text answer is yes for six proposals and no for F and all seven foils. The pictured answer is yes for every proposal, including the wrong splash, and no for the foils. In cc2 the text model accepted the splash for F as well as four foils. With examples it accepted everything. Both versions would let the incorrect splash through. The visual adapter's small development result does not qualify a semantic acceptance rule. Keep this advisory experiment separate from the earlier independent motion qualification and the blind review.

For replay follow the local [model setup](../../18-models). Set OLD to the original study 1 output directory containing general and optics subdirectories and MODELS to the parent containing DeepSeek and Kimi. Keep mappings with machine paths local. The letter-to-mode mapping below selects the physical attempt when an identical plan was shared.

```sh
export OLD OUT
python - <<'PY'
import json, os
from pathlib import Path
source = Path("evidence/20-studio")
old, out = (Path(os.environ[k]).resolve() for k in ("OLD", "OUT"))
modes = dict(a="off", c="off", d="on", e="off", f="on", g="direct", h="direct")
items = {}
for panel in ("general", "optics"):
    for row in json.loads((source / (panel + ".json")).read_text()):
        k = row["id"]
        if k not in modes:
            continue
        root = old / panel / f"{k}-procedural-{modes[k]}"
        plan = json.loads((root / "result.json").read_text())["plan"]
        items[k] = dict(brief=row["brief"], image=str(root / "probe_48.png"),
                        subject=plan["spec"]["subject"])
with (out / "roles.json").open("x") as stream:
    json.dump(items, stream)
PY
offline -m experiments.take_concordance "$MODELS" "$OUT/roles.json" "$OUT/cc1"
offline -m experiments.take_semantic "$MODELS" "$OUT/roles.json" "$OUT/cc2"
offline -m experiments.take_semantic "$MODELS" "$OUT/roles.json" "$OUT/cc3" --examples
```

The classification job ignores the subject field. Its original mapping omitted it. Exact pixels and model timing can vary between runs.
