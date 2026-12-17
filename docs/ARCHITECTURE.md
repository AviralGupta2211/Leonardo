# Leonardo architecture

Leonardo separates the host-side control plane from tool-specific execution backends. The host owns briefs, validated scene plans, manifests, benchmarks, and skill evidence. Blender runs as a separate background process and consumes a versioned JSON scene plan.

## Core design

- **Scene truth before pixels:** retain editable scene descriptions and source assets.
- **Hybrid computation:** choose exact meshes, procedural geometry, instancing, LOD, caches, or learned approximations per asset and shot.
- **Backend independence:** planner and scene contracts must not depend on Blender's Python runtime.
- **Measured optimization:** every speed/quality claim needs reproducible input, quality metrics, runtime, hardware/software context, and known limitations.
- **Temporal coherence:** evaluate sequences, not isolated stills.
- **Safe skill acquisition:** generated code is untrusted until sandboxed, tested, benchmarked, reviewed, and promoted.

## Intended interfaces

1. Planner: brief and constraints -> validated ScenePlan.
2. Backend: ScenePlan -> editable scene and render artifacts.
3. Evaluator: artifacts and references -> structured defects and metrics.
4. Repair policy: defects -> bounded, auditable changes.
5. Skill registry: versioned procedures, tests, evidence, and promotion state.
6. Compute scheduler: device capabilities and estimated costs -> execution placement.

A large swarm of loosely coordinated agents is intentionally deferred until a reliable scene contract and measurable task boundaries exist.
