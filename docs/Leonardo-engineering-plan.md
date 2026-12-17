# Leonardo  |  A CGI engine that designs for the next direction

**Leonardo · Research and build plan · 17 December 2026**

**Build update** · The first implementation is available. See [First Light and the Blender reopen checks](FIRST_LIGHT.md) and [the paired wing experiment](../experiments/README.md). The proposal below records the original baseline and hypotheses.

Prepared with an independent Astra design review. Snapshot of [AviralGupta2211/Leonardo at 9217f70](https://github.com/AviralGupta2211/Leonardo/tree/9217f7020023537e27929bc951c71b785d29f533). This is a design proposal. Measurements below come from the current Python code and two small analytic experiments. No production frames have been rendered for this report.

## The decision

**Build a system that creates editable shots and invents useful controls for them.** The first time a director likes a take, a generator has done half the job. What happens when they ask for a different performance while keeping the part they loved?

Give Leonardo three inputs for every revision. What should change? What must survive? How much time, memory and artist attention can it spend? Have it produce a control an artist can actually scrub in Blender, the resulting shot, and evidence of where that control works. The durable output is a way to direct a world again.

The most ambitious experiment is one step earlier. **Can Leonardo choose how to construct the world today so that a direction it has never seen will be cheaper to fulfill tomorrow?** Compare rigs that look equally good on the first take. Let an independent director reveal the second brief only after both rigs are frozen. This is the test I would fund.

| Order | Deliverable | Decision it earns |
|---|---|---|
| 1 | Reopened Blender project, verified poses and decoded frames | We can trust a run |
| 2 | Four seconds of an original mechanical transformation, then a protected revision | We can preserve one observable and change another |
| 3 | A second, unfamiliar mechanism and a hidden direction | The technique can transfer |
| 4 | A blind comparison at matched quality, charging all search and render work | The technique can save real effort |
| 5 | Twelve-second short, forest fly-through, then a live plate | The approach extends beyond a curated mechanical shot |

**Operating assumption.** Aim for zero additional service spend on owned hardware. Local compute, electricity, storage, existing subscriptions and human review still have costs. Milestones and numerical gates below are proposed experiments, not delivery promises or benchmarks already met.

## 1 · The first film

### The Wing That Escaped Its Shadow

An ivory sheet of paper. A quiet click. Seven tapered brass vanes open from a stack like a wing. The paper carries its dark twin. Midway through the opening, a gust startles the metal. The top vanes flinch first. The mechanism hangs for a beat, then settles one plate at a time. **The shadow keeps opening calmly.** A low side view eventually gives away how it works.

> Keep the shadow’s timing and outline. Make the brass recoil as if something passed just above it, then let it recover reluctantly.

The four-second test contains the whole movement at 24 fps. The twelve-second film gives an audience time to see what changed.

| Film time | Direction | What to inspect |
|---|---|---|
| 0–4 s | Calm opening, stationary camera, hard key | Read materials, pivots, overlapping outlines and shadow together |
| 4–8 s | Match cut to the same take with the recoil | Same opening angles, lens, timing, key and paper. Add travel on the rails only |
| 8–10 s | Repeat a short section with a separate receiver difference view | Show actual error with its scale and a deliberately broken example |
| 10–12 s | Cut low across the mechanism | Reveal the guide, stops and nested collars. Show what the frontal view concealed |

Use original geometry. Give every visible detail a job. Vary bevel width with sheet thickness. Orient brushed highlights along the vanes. Place wear at stops and bearing edges, keep fasteners captive, separate moving parts with visible gaps, and use a narrow reflection to reveal curvature. A single well-timed hold matters more than fifty decorative gears. Compare three timing curves using the same shape, light and camera. Choose by watching at speed before inspecting stills.

**Review change from Astra.** My initial plan prioritized a procedural mechanism generator and automated scoring. Astra’s strongest objection was that a large number of mediocre variants would tell us little about artistic control. Start by hand-authoring one excellent reference and one surprising revision. Preserve specific visible properties. Object identity alone cannot tell us whether a hero part still reads.

### A physically plausible starting rig

1. Seven overlapping horizontal plates rotate about parallel vertical axes at staggered heights. Each pivot rides an inclined carriage. At rest align the pivots along the light ray so they project to a common pivot. Start with simple plates. Add collars and rails only after testing clearance.
2. For the planar test use 1.4 mm layer spacing, plate thickness at most 0.6 mm, and a 32 mm travel limit. Higher layers lift earlier, move farther and settle later. Monotonically ordered vertical offsets preserve at least 0.8 mm face clearance in this ideal stack. Thick hubs, bevels, supports and a curved wing need separate checks.
3. A fixed guide can cast a fixed shadow. Every moving opaque addition must preserve its own projection or be independently checked against the union. Never hide a caster just to pass the test. If the design needs a different lighting trick for beauty, label that take separately.
4. A fixed key with a single ideal direction gives an exact geometric test. A fill, brushed brass, bounce, extended emitters and motion blur make the beauty shot a harder problem. Keep a distinct witness view of the receiver. A camera can lose sight of a real shadow when the wing occludes the paper.

**Deliberately impossible direction.** Ask for 40 mm of displacement in the camera plane with a 32 mm rail. Return the reachable range, the binding stop, and a preview of the nearest feasible version. Offer longer travel or a smaller gesture. Never silently alter the approved shadow or the lens.

## 2 · What the repository can prove today

| Evidence | Consequence |
|---|---|
| [Python CI passed](https://github.com/AviralGupta2211/Leonardo/actions/runs/49947063394). The backend test parses Python and the workflow does not run a Blender binary. | Keep these fast checks. Add a separately identified render test on actual hardware. |
| I ran [BriefPlanner](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/planner.py) on a mechanical robot, a drifting forest canopy and a porcelain teacup. All three returned identical component arrays of 36 meshes and one root. | Keep the robot as a named regression fixture. Add a second constructor and explicit unsupported responses before scoring brief adherence. |
| I put two eight-byte PNG signatures named `frame_0001.png` and `frame_0003.png` and an empty `wrong.blend` in a temporary run. [inspect_render](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/evaluation.py#L16-L38) passed it for two expected frames. | Every learning result is suspect until output identity, decoding and reopen checks pass. Keep this failure as a permanent regression test. |
| The [builder](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/blender/build_scene.py#L52-L103) sets positions then parents objects. With world-space intent, zero rest rotations and identity parent inverse, my transform calculation predicts changed centres for 29 of 36 meshes. The visor’s planned z of 4.08 becomes 8.10. | A prediction to test in Blender. Declare coordinates and compare evaluated world matrices. Never infer this fault solely from an ugly frame. |
| The [render setup](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/blender/build_scene.py#L147-L169) does not apply the plan’s sample count. The [runner](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/blender/runner.py) can reuse an output directory. | Report effective settings and use a fresh, exclusive run directory. A changed plan field alone is no evidence of a speed improvement. |

**Available machine.** The local check found a 12-core M3 Pro and 18 GiB unified memory. Python, FFmpeg and the GitHub CLI were available. Blender was absent from PATH and the standard Applications location. Treat the possible office RTX 4080 and 3060 as future workers until hardware, memory and an actual render are verified.

### First integration gate

- Pin one exact Blender 4.5 LTS patch for the [existing Blender 4.x task](https://github.com/AviralGupta2211/Leonardo/issues/3). Pin OS, renderer, effective samples, camera, color transform, resolution, fps, seed, device, source revision and asset hashes in a manifest. Record actual fallback to CPU. [Blender release notes](https://developer.blender.org/docs/release_notes/4.5/cycles/)
- One run ID, one new folder. Launch in background with factory startup and `--python-exit-code 1` before the trusted builder. Require process success, matching completion record and manifest, then validate outputs independently. [Command-line manual](https://docs.blender.org/manual/ko/4.5/advanced/command_line/arguments.html)
- Validate exact requested frame IDs, including sparse probes. Decode every expected image and check dimensions and channels. Reject extra, stale, truncated, wrong-size or duplicate-ID output. A deliberate hold may repeat pixels. Check motion only against a motion requirement. [Pillow image loading](https://pillow.readthedocs.io/en/stable/reference/Image.html)
- Reopen the named project in a clean process. Read actual camera, lights, persistent component IDs, frame range, evaluated poses and mesh bounds. Use parent-local transforms for new plans. For old world rest poses compute `local = inverse(parent_world) × child_world` once with an identity parent inverse. Test a rotated parent, a chain three levels deep and a nonuniform-scale exception. [Blender parenting](https://docs.blender.org/manual/th/4.5/scene_layout/object/editing/parent.html)
- First render frames 1, 48 and 96 at 480 × 270, inspect a contact sheet and a native-resolution detail. Then run the actual 96-frame 960 × 540 reference. Archive project, passes, log, manifest and review locally. A missing renderer must report **unverified**. No synthetic pass counts toward this gate.

## 3 · A test we can run today

The supplied [Python experiment](leonardo_probe.py) runs with `python3 leonardo_probe.py` and the standard library. Its [measured results](probe-results.json) come from synthetic, noise-free geometry. Six plus/minus measurements of one point’s shadow determine two derivative rows. Their cross product recovers a translation direction invisible to those two coordinates. The solver receives a measurement function. It never reads the light vector directly.

For a receiver plane `n·x = h` and a ray direction `l`, with `n·l` nonzero,

```text
P(x) = x − l (n·x − h) / (n·l)
P(x + d l) = P(x)
camera-plane displacement = |d| √(1 − (l·v)²)    for unit l and orthographic view v
```

The cancellation holds for every vertex and every time if the rigid offset is parallel to the rays, the caster stays upstream of the receiver, and illumination is parallel. This protects a direct binary shadow footprint. The statement does not extend to reflected light, visibility from the camera, finite emitters or the final beauty pixels.

| Synthetic experiment | Measured maximum error on receiver |
|---|---:|
| Pure world-vertical lift, same timing | 41.291 mm |
| Discovered direction, 7 vanes × 4 landmarks × 96 frames | 3.63 × 10⁻¹⁴ mm or less |
| Rotate the light azimuth 18°, retain old direction | 7.914 mm |
| Solve again under the rotated light | 5.13 × 10⁻¹⁴ mm or less |
| Infer from one anchor under a point lamp | 16.224 mm |
| Worst of 100 seeded parallel-light configurations, fresh solution per light | 3.43 × 10⁻¹³ mm or less |

The tiny values are floating-point residuals. The visible projected travel in this setup is at most **31.65 mm** and falls to zero with a camera looking exactly along the rail. The point lamp is the important failure. One anchor can stay perfect while the rest drifts badly. A changed light requires a new validity check. Reorienting physical rails is a redesign. When the lamp changes, the comparison is between calm and edited poses *under that same changed lamp*.

### Transfer check with no shadows

I reused the same six-probe operation on the three joint angles of a planar arm. The protected property was the two-dimensional tip position. The requested edit was a 15° change in tool orientation. For link lengths 55, 42 and 28 mm, a single tangent step missed contact by **1.482 mm**. A 96-step path with explicit nonlinear correction kept sampled errors below **10⁻⁷ mm** on all three tested link sets.

Only the derivative and null direction routine was shared. The observations, heading target and correction were hand-coded. Neither case establishes automatic artistic understanding, actual contact between frames, successful rendering, GPU savings or novelty. The same mathematical model generated and checked the measurements. A separate renderer and held-out mechanisms are the next tests.

## 4 · The research bet

### Design for directions you have not seen

Separate the construction program `g` from its editable controls `q`. Examples of construction choices are pivot positions, guide orientation, which objects share a driver, where geometry is instanced, and how a camera is supported. Examples of controls are stroke, delay, aperture, focal length and spring return.

A rig can have hundreds of sliders and almost no useful freedom. Give it a cheap audition **before** finalizing the asset.

1. Pick several kinds of future direction from a training set. Examples include sharper attack, wider opening, slower recovery, moving the highlight, or changing camera parallax. Reserve separate briefs and objects for the final exam.
2. Compare construction candidates at an equivalent first-take quality floor. Reject those that solve future edits by making a worse first shot.
3. Estimate likely useful changes with a small matrix per rig. Discard invisible, redundant or unstable directions. Test the most promising ones with finite edits, joint stops, clearances and images.
4. Keep the simplest construction whose measured improvement pays for its extra build time. Save its validated ranges, failures and reversible Blender controls.

**Example.** A vertical lift and an inclined carriage can sit beneath the exact same resting wing. Under a locked directional shadow, the vertical guide has no usable lift. The inclined guide has up to 31.65 mm in the proposed camera. If the camera moves onto the ray, the second guide loses its advantage too. Evaluate the mechanism together with the lens, light and promised edits.

### From geometry to invented controls

Use analytic identities first. When no exact rule is known, work in units normalized by permitted control ranges. Let `q = q₀ + S u`, with positive diagonal `S`. Let `P` measure protected properties in tolerance units, and `A` measure desired changes in perceptually meaningful units. At the current pose compute `J = ∂P/∂u` and `B = ∂A/∂u`. Use small symmetric probes where measurements are smooth. Check both step size and half step. If the result changes abruptly, treat the mode as untrusted.

```text
N = orthonormal basis for null(J)
candidate matching an edit e       Δu = N Nᵀ e
discover an expressive direction   maximize ‖B N w‖²
                                   subject to wᵀ Nᵀ C N w ≤ 1
```

Here `C` is a positive definite penalty on control effort, rough timing or expensive changes. Solve a small generalized eigenproblem. The top independent directions become candidate handles. Rank a handful using actual finite motion and cost. This approximation can miss useful motion at singularities or contacts. An exact zero in the linearization is not proof at production scale.

For a specific target, solve a small constrained least-squares problem in that subspace. Include mechanical bounds, acceleration, continuous timing and exclusion zones. Stack constraints over time using a few spline coefficients instead of independent frame variables. Correct nonlinear drift, halve failed steps, re-evaluate the worst frame and stop after a fixed budget. At changes of visibility or topology, switch to bounded discrete alternatives. If nothing passes, return the violated property and the closest verified alternative. Expose a rejected movement as a ghost trajectory.

**Control discovery needs a real test.** Hide the light direction, use unfamiliar control names, change the mechanism hierarchy, add distractor controls and vary the camera. Give the solver observable functions and legal ranges. Compare exact hand-authored rules, numerical search and blind random search at equal evaluation budgets. The generated control must be useful to someone who did not build it.

### A stronger processing idea to test

A frame affected by a geometry change can still contain a quantity we can reuse exactly. In the wing example, cache the direct receiver visibility for the protected key **at each matching time**. Key its reusable value by projected caster shapes, receiver geometry, light, material opacity, time, visibility rules and sampling definition. A rail-only change can preserve that quantity even though all seven world matrices changed.

Begin by reusing this mask for diagnostics and proposal scoring. Production rendering continues to compute complete reference frames. Only move reuse into rendering if an independent full render agrees. Softening the key, introducing a translucent vane, changing support geometry, moving the receiver or invalidating a proof forces recomputation. Never paste a previous shadow into the beauty frame to satisfy the requirement.

Do the same analysis for surface detail. If a small bevel changes, ask where it affects silhouette, reflection and shadow. Treat those regions as priorities for checking. A small screen-space box cannot bound indirect light. Keep a random sample outside the forecast region and a full-frame audit. A missed visible change expands the dependency set. Charge the cost of that mistake.

### Prior art and scope of the claim

- [Shadow Art](https://www.graphics.stanford.edu/~niloy/research/shadowArt/shadowArt_sigA_09.html), [Ballistic Shadow Art](https://www.cs.mcgill.ca/~sandre17/bashart/) and [Interactive Cinematic Shadow Design](https://doi.org/10.1145/566570.566617) establish a substantial history of designing and manipulating shadows.
- [Computational Design of Mechanical Characters](https://eth-cdl.github.io/publications/2013/CompDesignMechCharacters/), [tangent-space animation control](https://cgl.ethz.ch/Downloads/Publications/Papers/2019/Cic19a/Cic19a.pdf) and [inverse kinematics methods](https://www.cs.cmu.edu/~15464-s13/lectures/lecture6/iksurvey.pdf) cover related mechanical design and constrained motion. [Differentiable 3D CAD programs](https://arxiv.org/abs/2110.01182) are relevant to preserving structure under edits.
- [WorldSmith](https://arxiv.org/abs/2611.38609) and [BlenderWorld](https://github.com/QwenLM/BlenderWorld) are useful comparisons for agents that build and inspect editable worlds. [4DCodeArena](https://arxiv.org/abs/2612.22564) motivates testing evolution of a scene after construction.
- [Residual path integrals](https://arxiv.org/abs/2406.16302) and [prioritization for re-rendering](https://www.cg.tuwien.ac.at/research/publications/2025/ulschmid-2025-apc/) provide alternatives to naive full recomputation.

No claim of new mathematics or a world first follows from these demonstrations. A credible contribution would be **choosing a construction for its measured capacity to satisfy unseen artistic directions, then using the same property tests to decide which computations can be reused**. Publish the negative cases as well as the wins.

## 5 · Build the engine around a small set of records

Keep one local Python process in charge of a shot. Let models suggest structured edits at decision points. Let the scene compiler, geometric solvers, renderers and checks do repetitive work. A shot must remain playable with every model offline.

| Record | Essential contents | Existing integration point |
|---|---|---|
| Brief | Subject, beats, desired change, protected properties, tolerances, budget, unresolved choices | Extend the existing planner with supported constructors and explicit refusal of unknown geometry |
| Scene plan v2 | Stable object IDs, units, axes, rest transforms, pivots, limits, materials, dependencies, seeds, camera and lighting | Migrate the [current schema](https://github.com/AviralGupta2211/Leonardo/blob/9217f7020023537e27929bc951c71b785d29f533/src/leonardo/schemas.py). Specify millimetres in the mechanism and convert once at export |
| Reversible edit | Parent plan hash, typed operations, admissible interval, intended observable, inverse operation, expected dependencies | Materialize a new immutable plan. Preserve the accepted take |
| Run | Input and build hashes, expected shots and frame IDs, effective settings, outputs, time, memory, machine and failure state | Extend the Blender runner. One adapter owns Blender API calls |
| Finding | Property, frame interval, camera, object or region, severity, evidence, candidate causes and confidence | Split file integrity, geometric validity, image measurement and subjective review |
| Skill | Versioned executable rule, prerequisites, counterexamples, untested cases, matched baselines, cost distribution and rollback | Extend the SQLite ledger with links to runs and review decisions |

Proposed example for a **revision**, separate from the scene data. This is a design sketch for the next interface.

```json
{
  "base": "take-A",
  "change": {"property": "vane_7.projected_peak_mm", "range": [23, 28]},
  "protect": [
    {"property": "key.receiver_footprint", "reference": "take-A", "max_edge_px": 1},
    {"property": "hinge.angle_curves", "mode": "unchanged"},
    {"property": "paper.clearance_mm", "min": 1}
  ],
  "allowed": ["rail.stroke_mm", "rail.attack", "rail.delay", "rail.release"],
  "frames": [1, 96],
  "budget": {"proposals": 12, "repair_rounds": 2},
  "on_failure": "keep_base_and_report"
}
```

Here the two frame numbers are an inclusive interval. The shadow threshold applies at 960 × 540 with a specified receiver camera and mask definition. The measured upper bound for the mechanism is a limit, not the desired artistic peak.

### First autonomous repair

Inject one known fault into a valid take. Rotate the intended rail axis by 18° in a fixture where the guide orientation is explicitly editable. The first detector sees shadow drift despite correct opening. It proposes a direction change in the rig, checks all prior constraints, renders a before/after pair, then either commits a reversible candidate or keeps the previous take. Repeat on a physically fixed rail. The correct outcome may be a conflict.

Use the same pattern for a cropped tip, lost contact, a highlight blowing out across a bevel and a timing discontinuity. A successful change is evidence for a remedy. It does not uniquely identify a cause. Cap proposals and store failed ones. A model cannot promote its own change, override a hard test or rewrite the benchmark.

### What continuous learning means here

Keep distinct records for geometry, timing, lighting, materials and scheduling. Learning can start by retrieving validated applicability conditions, reusing a solver, predicting the cheapest successful action and improving a cost model. Keep failed attempts as examples of where a skill should abstain.

For example, store “directional shadow slide” with a parallel opaque key, enough rail travel, visible camera gain and measured clearances as prerequisites. Store the point lamp and aligned camera as counterexamples. A new asset can request the *effect* without copying a feather. Re-run its preconditions on each new scene.

Promote only after independent review and previously unseen tests show a repeatable gain without protected regressions. Revalidate after renderer, model or hardware changes. Keep versioned fallbacks. Split examples by object family and shot, never by adjacent frames. Defer weight training until retrieval fails on a documented class of tasks with enough licensed examples.

## 6 · Free and open-source first

Use the smallest working set. Each addition has to improve a measured outcome. Verify exact versions, model weights, code, plugins, shaders and asset permissions independently before redistributing anything.

| When | Open technology | Job and adoption test |
|---|---|---|
| Now | Python standard library, SQLite, existing pytest and Ruff, [Pillow](https://pillow.readthedocs.io/en/stable/reference/Image.html) | Run manifests, contracts, tests, image decoding. No model or external service required |
| First actual shot | [Blender](https://developer.blender.org/docs/release_notes/4.5/cycles/), Geometry Nodes, editable curves and drivers, Cycles, [FFmpeg](https://www.ffmpeg.org/) | Use simple geometry and fast previews for framing. Verify shadows and polished frames in Cycles. Leave native controls behind |
| First multi-control solver | [NumPy](https://numpy.org/about/), [SciPy](https://github.com/scipy/scipy), [trimesh](https://github.com/mikedh/trimesh) | Host-side matrix operations, constrained solves and mesh inspection. Keep Blender’s bundled Python separate |
| Clearance beyond simple plates | [Tight Inclusion](https://github.com/Continuous-Collision-Detection/Tight-Inclusion) or a validated continuous collision implementation | Add only when exact bounds and conservative sweeps become inadequate. Bound curved paths when using linear segment tests |
| Appearance and compositing | [OpenEXR](https://github.com/AcademySoftwareFoundation/openexr), [OpenColorIO](https://opencolorio.org/), [OpenImageIO](https://github.com/AcademySoftwareFoundation/OpenImageIO) | Preserve linear data, ID masks and depth. Record the display transform. Compare values in the intended space |
| Optional perception | [ColorVideoVDP](https://github.com/gfxdisp/ColorVideoVDP), [llama.cpp](https://github.com/ggml-org/llama.cpp) with a compatible local vision model such as [Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) | Test temporal quality only on matched-content references. Benchmark a quantized local model on curated defects and check runtime compatibility and memory before adoption |
| Later research | [Mitsuba 3](https://www.mitsuba-renderer.org/), [Infinigen](https://github.com/princeton-vl/infinigen) | Try a tiny inverse-lighting case and a procedural forest tile in isolated environments. Only port results that survive a Blender retest |

**Buy nothing for the first milestone.** No paid API is required. Use the existing desktop agent subscriptions only where access is already available and desired. An open-weight model, its serving code and an online chat subscription have different terms. Keep a completely deterministic route from a structured brief to a verified shot.

### How to spend less compute

1. **Reduce work before optimizing instructions.** Use one resident scene per job with reversible deltas. Restart cleanly at acceptance to catch leftover state. Group identical mesh data and cache geometry by construction inputs. Use time curves and instance transforms before baking per-frame vertices.
2. **Stage the evidence.** Check all 96 transforms and cheap analytic bounds. Render the endpoints, maximum travel, largest acceleration, closest approach and a random holdout. Inspect fine highlights at native resolution. Add probes where a decision could reverse. Finish accepted candidates with full-sequence checks. A sparse preview cannot certify flicker.
3. **Compare like with like.** Use matched seeds for exploratory pairs, independent seeds and separate frames for acceptance, and a full-render control. Count cold starts, all discarded attempts, inference, data transfer, cache construction, final renders and review. Include the initial cost of finding a reusable control.
4. **Guard this Mac.** Start one Blender job at a time. Aim below 10 GiB peak for the workload initially, measure memory pressure and swap, and queue optional model inference separately. If pressure rises, shrink preview size or batch size before compromising validation. Keep the solver and render queues independent.
5. **Add the office worker only after profiling.** Ship immutable scene bundles plus hashes, reproduce the same small shot, inspect effective backend and memory, then dispatch whole shots or frame ranges. Reject incompatible manifests. Compare visual tolerances across GPUs. No bit-identical assumption.
6. **Go down to bits when the profile justifies it.** After a stage repeatedly takes at least 20% of a job, compare compact transform arrays, packed visibility masks and vectorized intersection tests with the reference. If 20% of the time becomes 10× faster, the whole job improves by only 1.22×. Test float32 against float64 at large coordinates, grazing light and near-contact before accepting it. Keep final predicates at sufficient precision.

The economic test is simple. If enhanced rig construction costs an extra 12 minutes and each accepted direction saves 3 minutes, it breaks even on the fourth edit and wins on the fifth. These are illustrative inputs. Record actual wall time, artist minutes, CPU/GPU time and incremental service spend separately. A speedup that quietly adds artist cleanup fails.

## 7 · Make Codex, DeepSeek, Kimi and Grok useful in parallel

Keep [GitHub issue 1](https://github.com/AviralGupta2211/Leonardo/issues/1) as the shared room and follow the [existing claim protocol](https://github.com/AviralGupta2211/Leonardo/blob/main/docs/AGENT_COORDINATION.md). At inspection the only visible check-ins there were from Codex. No other provider has demonstrated live repo access here. The agent names below are proposed assignments. The machine can run every deterministic task without them.

| Owner | First independent assignment | Handoff |
|---|---|---|
| Codex + Astra review | Integrate the run contract, Blender bridge and transform tests for [issue 3](https://github.com/AviralGupta2211/Leonardo/issues/3) | Verified project, fresh-run manifest and evaluated poses |
| DeepSeek | Separate branch for artifact validation, including the malformed PNG fixture. Independently check [issue 2](https://github.com/AviralGupta2211/Leonardo/issues/2) against the successful run | Valid and invalid fixtures, decoder and a short failure matrix |
| Kimi | Draft the visual checklist, 96-frame beat sheet and receiver-mask evaluator for [issue 4](https://github.com/AviralGupta2211/Leonardo/issues/4) | Independent reference definition now. Calibrate against real frames after issue 3 |
| Grok | Own held-out briefs, point light, camera alignment, hard stop and stale-cache cases | Freeze challenge cases and checks before seeing solver output. Review failure evidence |
| Aviral | Direct the first take and judge two anonymous edits | Which moment reads as fear? Which detail was lost? Which take should become the reference? |

### Connect once and verify

- Use a repo-limited GitHub integration in the actual agent host. Where supported, the [official GitHub MCP server](https://github.com/github/github-mcp-server) is a shared interface. [Kimi Code CLI](https://www.kimi.com/code/docs/en/kimi-code-cli/customization/mcp) and [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/mcp.md) document MCP support. A desktop chat app alone does not prove the coding host is configured.
- Start with read access to Leonardo. Verify it by fresh data. For approved contributors add issue comments and later narrowly scoped branch and PR access. Avoid shared secrets, account-wide access and default-branch writes. A model name typed into a comment is self-identification. Use distinct actor identities when attribution matters.
- Use this same first instruction in each coding host.

> Use your GitHub connection to read the private repo AviralGupta2211/Leonardo. Read docs/AGENT_COORDINATION.md, issue 1 and the newest comments on issues 3 and 4. Return the live short SHA of main, the latest coordination comment link and one acceptance criterion from issue 3. State which operations are available. Make no changes. If you cannot read the repo, report the missing capability and stop.

- Once verified and authorized, each worker posts a STATUS on issue 1, then claims exactly one task on its own issue with a scope, branch and expiring lease. Create separate bounded issues for the validator and challenge cases before concurrent writes. Check for a winning claim after posting. Keep fixture and schema changes behind one integrator. One independent reviewer per substantive PR. Never run overlapping writes in a shared checkout.
- An issue comment does not wake a model. Start with manual sessions. If handoffs become a bottleneck, add one local dispatcher that reads new comments at intervals, tracks a cursor in SQLite, deduplicates job IDs and sends only eligible tasks to configured workers. Restrict it to the one repository. If a host lacks an integration, use reviewed file bundles and local patches. No automatic merge.
- A custom MCP service earns its cost only if multiple clients repeatedly need the same operations. Expose list, claim, report, retrieve manifest and submit candidate. Resolve competing claims with a single writer. Keep render execution separate. Store large frames locally. GitHub holds checksums, summaries, decisions and PRs.

**Development agents and the film engine have different jobs.** Humans and coding agents build and challenge the tools. A single production controller runs a versioned shot plan, schedules local solvers, and asks for human taste only at defined creative checkpoints. Running a committee of models on each frame defeats the compute goal.

## 8 · Experiments and stopping rules

### What counts as a useful revision

Pre-register the director’s requested change, reference, allowed controls and protected quantities. Save the original and evaluate the result with a second implementation wherever possible. A motionless copy fails the change requirement. A dramatic shot that loses the approved property also fails.

| Test | Proposed acceptance gate | What would change our mind |
|---|---|---|
| Run integrity | All valid fixtures pass. Every seeded invalid fixture fails. A clean reopen reproduces expected poses within 0.01 mm on the wing | A single false pass blocks learning from the run |
| Shadow | Same-time direct mask, receiver-only orthographic camera, sufficient resolution for a 1 px edge test. Require worst boundary displacement ≤1 px and IoU ≥0.995 on every nonempty frame. Both empty only if expected. Require requested travel too | If finite rendering noise exceeds the threshold, measure repeatability and report unverified. Keep the geometric and image verdicts separate |
| Mechanical validity | Zero limit violations, positive specified clearances and conservative swept checks. Report unresolved subframe collisions explicitly | If clearance cannot be certified, simplify the support, constrain the range or label it a visual concept |
| Performance | Show matched pairs with order randomized to five independent viewers. Ask which wing seems startled, what the shadow did and whether anything looks broken. Seek at least four correct readings | A technical pass with weak recognition sends the team back to timing and craft. Five people are a pilot |
| Generalization | Freeze 12 feasible hidden revisions across three asset families plus 6 deliberately conflicting cases. Initial target ≥9 of 12 verified, zero falsely accepted conflicts. Report all abstentions | A pass only on the authored wing is a useful specialist control and insufficient evidence of a general engine |
| Cost | Target ≥2× lower median end-to-end machine time on matched accepted revisions, no worse acceptance and no increase in median human minutes. Also report total cost per accepted edit including failures | If costs rise, retain only the creative advantage. If only preview cost falls, call it a preview improvement |

For a mask, intersection over union (IoU) means shared shadow area divided by the combined area. Use a fixed threshold on the direct visibility pass and a symmetric edge distance. Store the raw mask, the maximum-error frame and the difference image. The full render is the judge of final appearance.

**Fair comparison.** A is an experienced manual edit with standard Blender controls. B is the same automated planner with full-frame, uniform rerenders and a basic rig. C adds generated controls. D adds adaptive probes and validated reuse. For construction quality compare basic and optimized rigs with identical downstream solvers. For reuse compare identical edits with full renders. Include common random seeds for paired trials, new seeds for final evaluation, cold and warm timings and repeated runs. Publish all pairs and uncertainty, including failures and timeouts. Keep manual artist time separate from model runtime. Repeat on new assets before drawing broad conclusions.

**The hardest transfer test.** An independent builder supplies an unfamiliar folding lamp or mechanical iris. Hide the actuator names and reserve the second note. Ask for more nervous motion while the light spot remains on a mark, or for a new opening rhythm while the aperture area follows an approved curve. The solver gets measurements, limits and the shot. If a developer must write a new custom control for every hidden direction, the automatic discovery claim has failed.

### Sequence and decision dates

These are planning windows for a small team and a working local Blender install. Each exit condition controls the next investment.

| Window | Work | Stop or expand |
|---|---|---|
| First 48 hours | Reproduce broken fixtures, agree manifest v1, verify app and backend, fix transform semantics, render and reopen the robot, review the contact sheet | No autonomous scoring until issue 3 has real evidence |
| Days 3–7 | Hand-build the four-second wing, hard key and receiver witness. Save native animation handles and a deliberately broken take | If the effect is unclear, revise staging before more software |
| Week 2 | One typed direction, one bounded repair, one impossible request, before/after film and cost log | Proceed when a different person can scrub the control and see what stays fixed |
| Weeks 3–4 | Native arm and iris, numerical discovery, independent observations, held-out tasks, compare two rig designs | If only exact tricks work, release a small tested library and keep discovery experimental |
| Weeks 5–6 | Run cost comparison, ablate adaptive checks and reuse separately. Finish the twelve-second film if the shot reads | Add optional models only where they beat deterministic checks or improve judged art |
| Weeks 7–12 | Procedural forest tile, then an original live-action composite on footage cleared for use | Retain the same controller and contracts. Replace domain-specific observers and constructors |

### Preserve the original big picture

**Mechanical complexity.** Grow from seven vanes to an object that transforms between two functional states. A folding observatory that becomes a kinetic flower needs hinges, nested shells, stops and meaningful load paths. Scale the count of independently moving pieces separately from repeated fasteners. Measure build time, peak memory, contact failures, close-up quality and revision time at each scale.

**Forest.** Begin with one tile, deterministic instances and a continuous camera path. Change the wind and density while preserving the silhouette of one tree, the visible path and the exact first reveal of the clearing. Test temporal popping, parallax and shadows outside the camera. Only then increase distance and foliage variety.

**Live plate.** Start with a marked tabletop and a short original handheld clip. Solve the camera and lens, match focus, grain and exposure, reconstruct enough receiver geometry for contact and occlusion. Ask for a different unfolding while keeping the same contact point and foreground occlusion. Deliver layered linear passes, the tracking solve, editable project and review movie.

**Final investment rule.** If the film is beautiful but the math saves no time, keep the control as an artistic tool. If it is fast but viewers feel nothing, invest in timing, material and light. If it works on the wing and fails everywhere else, publish that limit internally. The highest-value outcome is an artist asking for the next change and discovering that the world Leonardo built is unusually ready for it.
