# Directed shots and protected edits

The new planner can stage all six [previously exposed requests](../09-study/initial/sealed.json). On [six different prompts](fresh.json) from a second independent author it rejected **6 of 6** on both asset paths. No new brief qualified. See the [registration](PROTOCOL.md) and the [complete failure record](fresh-test/summary.json). The fresh run used 0.022 seconds on the Mac before any render. Requests containing ordinary terms such as “CGI” can fail before more substantive issues are exposed. Widening a vocabulary alone cannot create the missing effects or infer spatial intent.

## Regression previews

The 24 [development trials](regression/summary.json) took 264.724 s wall and 281.76 s CPU on the same M3 Pro, including failed attempts. Each of six disclosed shots received 12 and 8 samples per pixel in both asset modes, without retries. All are **12-frame previews at 640 × 360**, half a second at 24 fps. They cannot meet the four-second brief. These original samples use the earlier frame-mean comparator. No matched-quality conclusion follows.

| Disclosed brief | Technical checks | Inspection and limits |
|---|---:|---|
| [Cobalt mug](replay/p1-hybrid-12.mp4) | 4/4 | Right handle, cobalt glaze and pale grain are visible. The even glaze speckle looks repetitive. |
| [Bowl and vase](replay/p2-procedural-12.json) | 4/4 | Ivory bowl left, rust vase right, separate outlines. No guarantee of a precise overhead lighting match. |
| [Pine forest](replay/n1-procedural-12.json) | 2/4 | Long shadows and low light. Both procedural settings failed exposure. |
| [Lake](replay/n2-procedural-12.mp4) | 4/4 | Dark mountains and a peach reflection are visible. The water is almost a perfect mirror. |
| [Bounce](replay/k1-procedural-12.json) | 4/4 | Too short to certify successive rebounds. |
| [Dominoes](replay/k2-procedural-12.mp4) | 4/4 | Too short to certify the entire cascade. |

The [automatic forest repair](replay/forest-repair.json) started a fresh 12-sample run with a budget of two retries. The first take failed for low exposure. A single change from 0 to +2 EV raised median p95 from .1804 to .4549. The [second take](replay/forest-repair.mp4) passed without manual edits. Both takes were retained and rehashed. This additional run took 26.002 s.

## A requested revision

The independent author requested a lavender sky and reflection. The [revision](replay/revision.mp4) changed one plan field and took [15.123 s](edit.json). The original project, all frame hashes and render settings survived. Camera poses, projection, lens, sun directions and subject bounds stayed fixed. Blue minus red rose by at least .396 in the sky and .083 in the water over every frame. Looking at both images confirms a cooler sky and lake at the same viewpoint. These fixed regions alone cannot prove reflection identity or quality.

| [Original movie](replay/n2-procedural-12.mp4) | [Edited movie](replay/revision.mp4) |
|---|---|
| ![Peach sky and lake](replay/n2-procedural-12.png) | ![Lavender sky and lake](replay/revision.png) |

Each generated take ran offline with no learned model, human edits or external calls. The creative request and independent authorship were external inputs. Inspection, source setup and development are separate. Energy and complete external compute remain unknown. This is a restricted scene language with optional direction. Subject ordering, exact quantities, surface detail and unstated artistic choices can still be imperfect. The original edit script reported the render verdict separately from its measurements. The current verifier additionally requires the prescribed lake composition and both color changes with protected geometry before returning success.

## Reproduce

Use the [Studio prerequisites](../08-studio/README.md), fresh output directories and network denial. E points to this evidence directory and O to a new absolute output area. Run each group from the indicated clean source export. Set the active Python environment to that export each time. Do not reuse exposed text in future blind trials.

```sh
# Regression only, b369526f5538d8a8930b25f61146175ea0fd4609
export PYTHONPATH="$PWD/src"
python -m experiments.study "$O/regression" --briefs "$E/../09-study/initial/sealed.json" --directed --samples 8 --width 640 --frames 12 --device METAL

# Second evaluation and separate edits, 7129724c4ec77d6bcb8c19e753678964a93f0b4e
export PYTHONPATH="$PWD/src"
python -m experiments.study "$O/fresh-test" --briefs "$E/fresh.json" --directed --samples 8 --width 640 --frames 12 --device METAL
python -m experiments.art_revision "$O/regression/n2-procedural-12" "$O/revision"
brief=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["n1"])' "$E/../09-study/initial/sealed.json")
leonardo studio "$brief" --directed --device METAL --width 640 --frames 12 --samples 12 --repairs 2 --out "$O/forest-repair"
```

In the current checkout, use `leonardo studio --directed --plan-only "A blue mug on a pale wood table"` to inspect the plan. Retain the JSON and use `--plan` on a copy for revisions. Edit controls are deliberately narrow. The current revision checks and parser fixes postdate the frozen measurements.
