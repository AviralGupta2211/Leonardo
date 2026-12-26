# Roadmap

This early checklist records the initial plan. For current direction, read the
[shared project brief](LEONARDO.md) and [verified capabilities](../README.md).

## M0 — Reliable execution spine
- [x] Structured scene specification and deterministic planner baseline
- [x] Persistent skill experiment ledger
- [x] Render artifact integrity checks
- [ ] Complete Blender execution backend and real integration render

## M1 — Perception and repair
- [ ] Reference ingestion with provenance
- [ ] Frame sampling and vision-model adapter
- [ ] Defect taxonomy: geometry, lighting, motion, composition, continuity
- [ ] Bounded repair loop with change tracking and human acceptance

## M2 — Scene intelligence
- [ ] Provider-neutral LLM planner and structured tool calling
- [ ] Semantic scene graph and asset relationships
- [ ] Procedural mechanical asset grammar
- [ ] Kinematics, pivot frames, and collision-aware articulation

## M3 — Measured graphics optimization
- [ ] Hardware capability discovery and benchmark harness
- [ ] Instancing, LOD, visibility and render-budget optimization
- [ ] Cache policy and incremental rendering
- [ ] Compare rendering backends on identical scenes
- [ ] Neural denoising/reconstruction experiments with temporal-quality gates
- [ ] Custom shader/GPU kernel experiments only where profiling justifies them

## M4 — Autonomous production
- [ ] Shot planning and continuity tracking
- [ ] Multi-shot orchestration and render scheduling
- [ ] Simulation and compositing backends
- [ ] Validated skill promotion and rollback
- [ ] Distributed workers (Mac host + NVIDIA render nodes)

Every milestone needs repeatable benchmarks, saved inputs, measured quality/runtime/cost, documented failure modes, and tests.
