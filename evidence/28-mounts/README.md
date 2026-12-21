# Does the mechanism do its job?

A box can clear every other part and still move the wrong way. We tested a new mount search on three independently authored [development inputs](../../experiments/transfer/README.md). The solver and continuous collision verifier were frozen in `4d7060b2b343a43035a093eaebaa2f1ccea17957` before the coordinator examined those inputs. The author knew the grammar. No human scored the results. This was a small open study with structured part lists. The six final subjects and surprise edits remain unopened.

## First attempt and repairs

**Two of three plans passed the original geometric checks. None of the three earned complete functional acceptance on the first attempt.** The coordinator inspected the results, specified extra checks and reran them. The program did the placement and searched the proposed adjustments. No result here qualifies as autonomous comprehension of a natural language brief.

| Study | First pass | Intervention and measured outcome |
| --- | --- | --- |
| Gantry | Infeasible. A trolley path hits a support or the lift assembly hits the cargo stack or skid. | A separate counterproposal search tried 88 scalar changes. Raising the lift attachment 2 mm was the sole nearest feasible change. This alters the request. The original is still infeasible. |
| Vise | 16 parts fit without interference. Both shoes move away from the workpiece. | We translated the written requirement into two end-contact events. The search took 27 attempts. Each pad now starts 36 mm away and closes to within 10⁻⁹ m on its assigned face. |
| Bird clock | 16 parts fit. Two eye mounts pass the box test but float 3.713 mm from the spherical head. | An analytic seating step moves each eye 4.223 mm inward along its mounting axis. Ideal spheres are tangent throughout. This revision explicitly relaxes the original box-overlap prohibition for two proven spherical pairs. It does not measure contact on the tessellated Blender meshes. |

[First decisions](fits/decisions.json) · [Gantry proposal and cost](fits/alternatives.json) · [Vise and clock diagnostics](refined/repair.json) · [Original project audits](fits/study.json) · [Reopened revisions](refined/study.json)

![Revised crane route](fits/transfer1-proposed.png)
![Vise after restoring its intended motion](refined/vise.png)
![Bird after seating both eyes](refined/clock.png)

[Compare the reversed vise](fits/transfer2.png) and [the unseated eyes](fits/transfer3.png). These single-frame views cannot establish contact. The receipts include the measured trajectories and analytic checks.

## How the search works

The input specifies dimensions in millimetres, parts and admissible relationships. A part can choose a face, choose from offsets or ask the solver to sample a centered grid. It inherits the parent motion and adds its own displacement in the two tangent axes. The format is intentionally bounded. There is no branching on subject names in the search.

```text
ground bed box 350 300 10 oak
fit rail box 10 10 10 navy onto bed top 0 0 0 0
fit cursor box 10 10 10 brass onto bed top -100 0|20 200 0
```

The last four fields are the two offsets followed by the two travel distances, in x, y, z order with the face normal omitted. Use a vertical bar between choices or an asterisk for grid search. The cursor would hit the rail during the stroke at zero lateral offset. The solver rejects that placement and tries 20 mm. Failing all choices establishes infeasibility only in the declared finite domain. Budget exhaustion has a separate status. At most 64 parts are supported.

The [placement search](../../src/leonardo/fitting.py) works in quarter millimetres. For a pair of boxes, six affine functions measure signed separation along opposite normals. If their maximum is negative, the boxes overlap. A minimum of that convex envelope occurs at an endpoint or at a crossing of two lines. Integer cross multiplication tests these events without frame sampling. After assembly graph compilation, [an independent check](../../src/leonardo/swept.py) intersects open intervals using rational arithmetic on the supplied floating-point coordinates. Tests include an interference event that none of the 96 frames would detect.

The [face audit](../../src/leonardo/face_audit.py) distinguishes rectangular faces, disks, segments and points. Convex support regions and a common ease parameter make endpoint contact sufficient for these linear translations. [Spherical leaf repair](../../src/leonardo/curved_mount.py) solves the normal distance from the sum of radii and the fixed tangent offsets. Only independently proven spherical pairs can retain overlapping bounds. [Closure](../../src/leonardo/closure.py) requires an initially positive gap, terminal face coincidence and positive tangent overlap. The two explicit constraints in the development harness were added after observing the reversed motion.

## Keeping an artist edit

![Scanner with artist finish and two additional parts](fits/merged.png)

A scripted artist operation changes just the bridge of [a 16-part scanner](fits/scanner.png) from teal to ivory on a copy. The incoming plan adds a hood and indicator. A three-way comparison preserves the ivory override in the 18-part project. A separate request to change the same finish to brass conflicts. That attempt wrote no destination. The original hash remained unchanged. Reopening verified the finish identities and mesh bounds through the edit checks and full audit. This trial supports palette overrides and additive revisions. Arbitrary material graphs, changed topology and general external tool round trips remain untested.

## Cost and model decisions

The five first-pass solves took under 4 ms each on the M3 Pro. Generating the gantry counterproposal took 30.7 ms. Building, editing, reopening, checking and probing five projects took 19.03 seconds. The two later projects took 7.36 seconds. The seven project audits checked 96 frames each and the seven Metal probes rendered three 32-sample frames each. These are development costs. They exclude engineering, brief writing, artistic assessment and a full movie.

The [independent model trial](advice.json) ran pinned local models on 18 face-selection questions with networking disabled. A lexicon and motion rule scored 15/18. DeepSeek scored 8/18 and Kimi 5/18. They agreed three times and were correct once. Using agreement to override the rule fixed one answer and broke two, scoring 14/18. The trial took 33.70 seconds. Kimi saw diagrams and redundant text. Neither advisor received control of the solver. The small hand-authored panel cannot estimate general model capability.

## Reproduce

Use Python 3.11+, Pillow, FFmpeg, Blender 4.5 with Metal and a fresh external output path. The model trial is separate and optional. It requires the already pinned local model layout used by the Meridian experiment.

```sh
export PYTHONPATH="$PWD/src"
export R="$HOME/Leonardo-mounts-replay"
mkdir "$R"
B="/Applications/Blender.app/Contents/MacOS/Blender"
python -m experiments.fit_panel "$R/fits"
python -m experiments.fit_blender "$R/fits" --blender "$B"
python -m experiments.fit_refine "$R/fits" "$R/refined"
python -m experiments.fit_blender "$R/refined" --blender "$B" --repairs
python -m experiments.fit_advice "$R/control"
python -m pytest -q tests/test_mount_study.py tests/test_fitting.py tests/test_swept.py tests/test_fit_advice.py tests/test_assembly_reconcile.py tests/test_curved_mount.py tests/test_face_audit.py
# With the pinned model directories under MODELS and a compatible MLX environment
sandbox-exec -p '(version 1)(allow default)(deny network*)' python -m experiments.fit_advice "$R/models" --models "$MODELS"
```

The archived receipts identify one run. A fresh Blender save has its own project hash. Local tests recompute source and resolved plan hashes, compare the selected interventions and bind the published stills to the audit records. Revert the combined squash merge of PR #51 on main (including the earlier frozen solver commit) to remove the experimental modules, inputs and evidence. The earlier compiler and renderer remain intact.
