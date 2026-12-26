# Why we are building Leonardo

**Leonardo should be able to take a creative brief, make a finished film, and make the next
direction easier to execute.** The ambition is an autonomous studio for any kind of video,
from a photoreal creature in live footage to a stylized short, a product demonstration or
an impossible visual effect. A person can direct as much or as little as they want. Leonardo
should eventually be able to do the work and judge the result independently.

This is the shared product brief for Claude, Codex and contributors. The [README](../README.md)
describes what runs today. The [pinned conversation](https://github.com/AviralGupta2211/Leonardo/issues/1)
tracks current work. Read this brief on first entry, after a change to it, or when taking
over a different part of the project. For routine work, follow the relevant links below.

## The idea that started it

Seconds of convincing CGI can take days of modeling, rigging, lighting, animation, effects,
compositing and editorial work. What if a machine could practice those crafts continuously
using open tools, see why an image feels wrong, fix the cause and remember what worked?
The bigger opportunity is to discover better ways to do the work itself.

The [original wing experiment](Leonardo-engineering-plan.md) captures the idea. Brass vanes
open above a sheet of paper. The director asks for a startled recoil in the brass while the
shadow continues opening calmly. A useful system knows which motion to change, which outline
and timing to preserve, and which controls should remain available in the next take.
Compare two equally good first takes by revealing that direction only after both are frozen.
Which construction makes the revision cheaper without losing the illusion?

Carry that test into every medium. If a cut moves six frames earlier, what happens to a
footfall, a reflection and a sound bridge? If the actor's hand must stay untouched, can we
change the object behind it and preserve the contact shadow?

## What a finished job should give back

- **A film that works.** Judge story, performance, composition, light, material, motion,
  continuity and sound together. Photorealism matters when the brief calls for it. For
  stylized work, preserve the intended visual rules across shots.
- **An editable production.** Keep original sources, rights, scene relationships, camera,
  animation, lighting, masks, timeline, sound layers and versions. Record what changed,
  what must stay fixed and how to roll back. Reopen the project and test a real revision.
- **Evidence and a better method.** Return the checks, worst failures, time, memory, service
  cost and human interventions. Leave the next production a tested technique or a clear
  account of what failed and when.

## How the pieces fit together

1. **Direct and construct.** Translate intent into observable beats and constraints. Build
   procedural geometry and rigs when control matters. In parallel, find and assemble
   permitted assets with provenance. Reject a wrong subject even when its pixels look good.
   See [scene programs](CREATE.md), [Studio](STUDIO.md) and the [architecture](ARCHITECTURE.md).
2. **Stage and render.** Use [previs](../previs/README.md) to test timing and camera choices
   cheaply. Keep Blender scenes editable. Use the [C++ film kit](../films/ARCHITECTURE.md)
   for code-driven shots and the [native research plan](LEONARDO_IV_NATIVE.md) for C++ and
   Metal experiments. Define what passes between tools and test the round trip. These paths
   still need integration.
3. **Edit and composite.** Work with fully synthetic scenes, real people in cleared footage,
   and combinations of both. Start with a convincing match cut. Then place an editable
   element inside a moving shot and check tracking, contact, occlusion, motion blur, grain,
   lighting and sound. Use speed ramps when they serve the action. Adapt the cut when the
   source cannot support the effect. Preserve the performance. See [mixed footage](LEONARDO_IV_FILM.md)
   and the [Signal 2 production notes](../previs/films/signal-2/README.md).
4. **Own the production decisions.** Prefer local open-source tools and existing hardware.
   External intelligence, renderers and editors can extend the system through replaceable
   adapters. A future Unreal or After Effects integration must explain what remains editable,
   how to recover without the service and what each accepted take costs. Paid generation
   requires separate authorization. Keep private media and hidden briefs out of public work.

## How Leonardo should improve itself

Start with a measured baseline. Freeze the brief, controls and evaluator. Render, decode and
inspect the result independently. Locate a defect in space and time. Propose competing causes,
change one factor, rerender with matched inputs and check the whole sequence for regressions.
Keep the control and failed attempts. An apparent repair on a few frames can
[fail elsewhere in the shot](../evidence/29-repair/README.md).

Go beyond parameter tuning. Invent representations, sampling laws, light estimators,
reconstruction methods, compositing techniques or processing schedules when evidence suggests
a bottleneck. State a prediction and a way to disprove it. Test a simple case with a known
answer, compare against the strongest conventional method, remove each new component in turn
and measure the actual time saved. Check prior work before claiming novelty.

Keep generated code isolated from production and from the evaluator. Promote a reusable skill
only after independent reproduction and a withheld variation. Record the inputs it supports,
the warning signs, measured gains, failures, fallback and exact revision. Keep learning on a
separate branch while a blind benchmark is open. Never let a candidate silently change the
test that decides whether it wins.

## Where the evidence leaves us

| Observation | What it means for the next decision |
|---|---|
| An [early transfer study](../evidence/17-transfer/README.md) rejected six subjects. [Create](../evidence/79-create/README.md) later checked 12 of 12 different briefs with the same author building the engine and requirements. | Technical coverage improved. The independent six-subject challenge is still open. |
| [Fluxfilm](../evidence/74-fluxfilm/README.md) measured a 5.75× aggregate time ratio while failing local quality on 192 of 192 frames. | A faster failed delivery earns no speed credit. |
| [Two 4,096-sample references](../evidence/186-uniform/README.md) agreed on all 48,960 blocks in six views of one mechanical project. The [earlier 2,048 controls](../evidence/185-allocation/README.md) identified 541 locations failing across two seeds and three sample counts. | These are separate measurements. The 541 locations are diagnostic data. Neither panel proves transfer or motion quality. |
| The [33-second procedural cut](../previs/films/signal-2/foley/README.md) and the [40.75-second production recipe](../previs/films/signal-2/README.md) use different inputs. The latter needs private assets. | Demonstrate what another person can actually reproduce. Keep production dependencies explicit. |

## What comes next

**After the owner resumes the research run**, follow the [541-location protocol](LOCAL_RECONSTRUCTION.md).
Freeze paths and isolate lost reconstruction detail from missing light transport. Test each
change alone, then all eight combinations of reconstruction, light reuse and adaptive sampling.
Check newly exposed surfaces, moving geometry, changing light and edits. Keep reference pixels
and the failure coordinates away from the candidate. The [math plan](LEONARDO_IV_MATH.md)
gives starting hypotheses.

The [qualification target](LEONARDO_III.md#scoring) is six unfamiliar editable subjects, two
at each difficulty, with three stationary and three moving cameras. Each original is 96 frames
at 1080p with motion and lighting changes. Require a surprise edit on every subject, independent
blind review and the [full quality gates](LEONARDO_IV_EVIDENCE.md#protect-the-quality-claim).
Measure **10× rendering** against matched Cycles and **10× brief-to-accepted-delivery** against
the fastest successful conventional workflow on each original. Charge setup, transfers, retries,
verification and human effort where incurred. Pursue a third 10× result for complete cinematic
filmmaking once a comparable end-to-end baseline exists. Continue improving after those milestones.

## How to choose work

Pick the smallest experiment or production change that resolves an important uncertainty.
State which capability it advances, the control, the acceptance test and what the next person
can reuse. For example, a cache change should demonstrate which edit invalidates it, which work
survives, and whether the decoded result still passes. A reliability fix should identify the
false success or lost work it prevents.

Use [one shared conversation and a thread per task](COORDINATION.md). Either agent can propose,
build or review. Split independent work by capability and available capacity. Name a single
integrator. Check the current claim, exact revision and owner instructions. Report only coarse
availability on GitHub and hold new assignments when a worker's limits are unknown. Historical
plans describe earlier experiments. The latest confirmed owner direction and active run plan
govern scheduling. Reading this brief starts no task.
