# Leonardo

**New: [create a shot from any brief](docs/CREATE.md).** A language model writes the scene as code, and Leonardo builds, measures and repairs it. [Twelve unseen briefs, every take included](evidence/79-create/README.md).

**New: [a 3D draft that a video model follows](previs/README.md).** A film is staged as grey shapes, and a video model turns each shot into realistic footage with the same framing, camera and timing. [Two finished films, every take recorded](previs/films/high-pass/README.md).

[Leonardo III research plan](docs/LEONARDO_III.md) · [Watch Meridian](evidence/25-meridian/meridian.mp4) · [Dynamic rendering and assembly results](evidence/25-meridian/README.md)

[Watch the brass press](evidence/19-press/mint-preview.mp4) · [See the fitted recovery law, alternative controls and editable project instructions](evidence/19-press/README.md)

[Local DeepSeek and Kimi trials](evidence/18-models/README.md) cover 24 new motion sequences. Both models improved on the previous detector. Geometry matched their best scores without inference.

## Leonardo v1 research run

[Watch the daylight shot](evidence/08-studio/records/03-hybrid.mp4) · [Ball on fabric](evidence/13-membrane/flex-hd/preview.mp4) · [Reflection sweep](evidence/15-spiral/soap-turned/preview.mp4) · [Windblown sand](evidence/16-particles/dust-hd/preview.mp4)

The original [seven-brief comparison](evidence/09-study/README.md) produced **0 of 7 qualifying pairs in each asset path**. Failed prompts and visual defects count. A subsequent [direction test](evidence/10-direction/README.md) and [draft test](evidence/11-drafts/README.md) increased editable coverage on disclosed requests. In the third independent panel five of six prompts per path produced files. None met every creative requirement. A [fourth independent panel](evidence/17-transfer/README.md) then produced zero projects for six new subjects in either mode. All twelve requests stopped before rendering.

| Question | Evidence and reproduction |
|---|---|
| Can the engine revise exposure without retracing? | [Two edits from a retained linear sequence](evidence/12-radiance/README.md) |
| Does a moving support really deform under a ball? | [Solver search and saved geometry checks](evidence/13-membrane/README.md) |
| Which frames of a locked shot need rendering? | [A 47-frame schedule, a 96-frame reference and two realism rejections](evidence/14-dune/README.md) |
| Can fewer illumination samples preserve a moving reflection? | [Seven light responses, automatic clipping repair and lost lid texture](evidence/15-spiral/README.md) |
| Did the dune critiques change the result? | [Two particle densities and a visual follow-up](evidence/16-particles/README.md) |

The experiments on fabric, desert and shaving soap are opt-in studies of retired prompts. They have their own entry points. The general planner still has limited coverage. Each evidence page records which checks passed, failed or remain unverified.

[Studio](docs/STUDIO.md) turns a bounded English brief into an editable Cycles shot, reopens the project and checks rendered frames offline. [Daylight study](evidence/08-studio/README.md) records the production trials, including a rejected repair.

[Solstice](evidence/07-solstice/README.md) shows how a bounded arithmetic search derived two motion controls and a shadow reuse test. Run `python -m leonardo.discovery --out output/search` after installation to reproduce the host experiment. The editable Cycles scene and verification steps are linked there.

**Autonomous graphics intelligence and production research engine.**

Leonardo is an experimental system for planning, constructing, animating, rendering, inspecting, and improving editable 3D scenes. Its long-term direction is a hybrid neural–procedural graphics pipeline: use explicit geometry, constraints, simulation, and deterministic rendering where they matter; use learned models, approximations, caching, and adaptive computation where they can reduce cost without compromising the target image.

Blender is the first production backend—not the architecture's boundary. The project keeps planning, scene data, execution, evaluation, and skill measurement separate from any single DCC application or rendering engine.

> **Prototype / milestone 0.1.** This is an engineering foundation, not a claim of autonomous studio-quality VFX. It includes a deterministic brief planner, structured scene schemas, a Blender background execution boundary, a procedural articulated-mechanical demo, render artifact checks, and a SQLite ledger for benchmarking reusable techniques. The original mechanical planner remains available. Studio adds three families of generated scenes. A local vision model can supply optional observations, with separate technical checks and no automatic certification of artistic quality.

See the [engineering plan](docs/Leonardo-engineering-plan.md), [review prompts](docs/PARALLEL_REVIEW.md), [first render evidence](docs/FIRST_LIGHT.md) and [the wing experiment](experiments/README.md).

## Run a verified improvement loop

After installation, run `leonardo improve --case studio --out output/studio --memory output/repairs.sqlite3`. To apply the same controller to an existing First Light plan, replace `--case studio` with `--plan path/to/scene-plan.json`. Use a new output directory. The [six-stage experiment log](evidence/README.md) includes matched comparisons and measured limitations.

The controller reopens each editable project and measures actual foot clearance, support, camera bounds, PNG brightness, a studio horizon seam and isolated horizontal jumps. It proposes a bounded change, renders another take and evaluates the result again. A successful controller run returns 0. An unresolved constraint or exhausted budget returns 3 and retains the original. Validation or setup errors are failures. Read `report.json` for the selected take, rejected candidates, costs and remaining defects.

The default limit is six proposals. Set `--limit 0` for baseline measurement only, `--cold` to isolate a benchmark from training, `--frozen` to read verified settings without recording any more, and `--serial` to test one control at a time. Use separate output folders for each run. The SQLite ledger stores scalar parameters paired with code in the repository. No model download or external API is needed.

## First vertical slice

The first target is a short, editable mechanical cinematic: interpret a brief, generate a structured plan, construct an articulated assembly in Blender, animate it, render a reviewable sequence, and record the run. The initial goal is reliable autonomous execution and measurable iteration—not immediate photorealistic parity with a major VFX studio.

## Quick start

Use Python 3.11+ and Blender 4.5 LTS. The runner checks BLENDER_BIN, PATH, and both the user and system Applications folders on Mac.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
leonardo doctor
leonardo plan "A cinematic mechanical robot powering up in a dark hangar" --out output/robot-plan.json
leonardo render "A cinematic mechanical robot powering up in a dark hangar" --out output/robot
python -m pytest
```

Choose a new output folder per run. The built-in brief planner currently creates one robot fixture. Text labels the shot and does not imply general subject support. A successful run requires decodable RGB/RGBA frames, matching completion metadata and a clean Blender reopen that verifies the final world poses. Use `LEONARDO_RENDER_TEST=1 python -m pytest` with Blender installed to include the native smoke test.

The render command saves a `.blend` project and numbered PNG sequence. If `ffmpeg` is available, it also assembles an MP4. Blender's Metal, CUDA, or OptiX support depends on the installed build, hardware, and drivers. Leonardo does not assume one hardware backend.

## Design principles

1. **Scene truth before pixels.** Preserve editable structured scenes, not just final video.
2. **Hybrid computation.** Use exact geometry and physics where required; use instancing, procedural methods, caching, approximations, and learned methods where they preserve target quality.
3. **Measured improvement.** Record quality, execution time, memory/compute metadata, and reproducibility. Faster but visibly worse is not automatically better.
4. **Backend independence.** Blender is the first execution backend, not the intelligence layer.
5. **Safe experimentation.** Generated scripts run in a project workspace. New skills must be sandboxed, tested, benchmarked, and explicitly promoted.
6. **Reproducibility.** Save scene plans, script versions, software versions, render settings, asset provenance, and outputs.
7. **Temporal coherence.** Improvements must remain stable across frames, not merely improve isolated stills.

## Repository map

```text
src/leonardo/
  cli.py                  Command-line interface
  planner.py              Brief -> structured scene plan
  schemas.py              Validated, serializable scene data
  backends/               Backend interface and Blender adapter
  blender/                Blender process runner and scene builder
  learning/               SQLite ledger for benchmarked techniques
  evaluation.py           Render artifact integrity checks
tests/                    Host-Python tests; Blender not required
docs/                     Architecture and roadmap
```

## Multi-agent collaboration

Leonardo uses [GitHub issue #1](https://github.com/AviralGupta2211/Leonardo/issues/1) as its coordination hub. Codex, DeepSeek, Kimi, Grok, and human collaborators use task issues, structured claims, comments, handoffs, and pull requests to work in parallel.

Read [docs/AGENT_COORDINATION.md](docs/AGENT_COORDINATION.md) before claiming work. The agent roster is documented in [docs/AGENT_REGISTRY.md](docs/AGENT_REGISTRY.md).

## Development

```bash
python -m pytest
ruff check .
```

Host-side tests do not require Blender. A real Blender integration render must be run on a machine with Blender installed. Do not mark a render benchmark as passing until artifacts have actually been produced and inspected.

## Roadmap

- [x] Structured scene specification and deterministic planner baseline
- [x] Blender background execution boundary
- [x] Procedural articulated-mechanical demonstration scene
- [x] Persistent skill experiment ledger with benchmark-based ranking
- [x] Render artifact integrity checks
- [ ] Provider-neutral LLM planner and tool-use policy
- [ ] Reference-aware vision-based frame critic
- [ ] Bounded iterative repair loop with change tracking
- [ ] Sandboxed procedural skill authoring, regression tests, and promotion
- [ ] GPU profiling, adaptive representation, and quality/compute benchmarks
- [ ] Additional rendering and simulation backends
- [ ] Neural rendering experiments against deterministic baselines

## Licensing and assets

Leonardo's code is MIT-licensed. Third-party models, textures, HDRIs, datasets, and other assets retain their own licenses. Record provenance and license metadata; do not assume an asset is commercially usable merely because it is downloadable.
