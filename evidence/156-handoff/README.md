# Handoff pilot and film audit

[Issue #156](https://github.com/AviralGupta2211/Leonardo/issues/156) · 26 December 2026 · [Operating guide](../../docs/HANDOFF.md)

The pilot recovered a saved revision after a simulated lost acknowledgment, blocked duplicate
work and reserved a shared allowance once under contention. Live GitHub reads identified a
new revision during testing. The exercise does not establish two-way model dispatch, a speedup
or independent approval by Claude.

## Reconstruct the public work

| Work inspected | What the record establishes | What was still open |
|---|---|---|
| [#153](https://github.com/AviralGupta2211/Leonardo/pull/153) at [f5babeb](https://github.com/AviralGupta2211/Leonardo/commit/f5babeb76dbe9502331babc96c9a4b04178161fb) | Merged. [CI](https://github.com/AviralGupta2211/Leonardo/actions/runs/51760796533) ran the test and Blender jobs. Claude reported 12 of 12 public briefs checked | No task claim or review recorded. The first traffic-light take passed visibility with the red lens mostly outside the picture. Creative quality remained open |
| [#154](https://github.com/AviralGupta2211/Leonardo/pull/154) at [4c70433](https://github.com/AviralGupta2211/Leonardo/commit/4c70433b05f9867e440971953a3d652054b1e935) | Merged. [CI](https://github.com/AviralGupta2211/Leonardo/actions/runs/51763915447) ran both jobs. Added explicit whole-frame requirements and crop notes | No task claim or review recorded. [#157](https://github.com/AviralGupta2211/Leonardo/issues/157) checks single-frame events, dense geometry and occlusion |
| [#155](https://github.com/AviralGupta2211/Leonardo/pull/155) at [c911de2](https://github.com/AviralGupta2211/Leonardo/commit/c911de2dd97c01a39546098a55c3657b04243866) | Open at audit. [CI](https://github.com/AviralGupta2211/Leonardo/actions/runs/51886701755) passed test, create and previs. Locally 58 Node and 71 Python tests passed on this revision | Three concrete failures below. The public checkout lacks the finished takes. A later head [be0eb1f](https://github.com/AviralGupta2211/Leonardo/commit/be0eb1f25f004f73e19de7e1db90f5845113d643) added captured motion. Earlier verdicts cannot transfer automatically |
| [Film kit at 7d58685](https://github.com/AviralGupta2211/Leonardo/commit/7d58685f02146d1a9054ddf46e9e7b3a4b7ba03d) | Ten commits ahead of the same base. No open feature PR or CI run found for this revision | 12 of 13 C++ programs and 21 of 25 Python tool tests passed locally. The EXR comparison converted half channels through a clamping path. The half cache also had a separate rounding error |

This is a dated record. Recheck both branch tips before using the results. No feature branch
was merged by this pilot. Both features append different ignore rules. Preserve both sets
when resolving a combined integration.

## Reproduce the four focused probes

Use inspected local worktrees and the film dependency extra. The script refuses a dirty tree
or a different head. It imports the selected Python code and compiles a local C++17 program.
Review those inputs before running. It has no GitHub or model client.

```sh
git worktree add --detach ../audit-pre c911de2dd97c01a39546098a55c3657b04243866
git worktree add --detach ../audit-film 7d58685f02146d1a9054ddf46e9e7b3a4b7ba03d
python experiments/handoff_film_audit.py --previs ../audit-pre --films ../audit-film
git worktree add --detach ../fixed-pre 5952428c4557f55d3115939762d8cc61f0857247
git worktree add --detach ../fixed-film 999b792098f52e80948840668c846760791aa842
python experiments/handoff_film_audit.py --previs ../fixed-pre --films ../fixed-film \
  --previs-head 5952428c4557f55d3115939762d8cc61f0857247 \
  --films-head 999b792098f52e80948840668c846760791aa842
```

| Probe | [Original](original.json) | [Repair snapshot](repairs.json) |
|---|---:|---:|
| Missing mandatory cut, one take | keep | redo |
| Requested exclusive end at 24 fps, available end 94 | 95 | 94 |
| Peak after an impulse and a cut to silence, reflection disabled | 0.454025 | 0 |
| Cache round trip of 1.9999, −1.9999 and 7.9999 | 1, −1, 4 | 2, −2, 8 |

The first two probes supply controlled upstream observations to the actual ranker. They do
not test perception. The third uses actual audio arrays. The fourth compares both C++ half
implementations. [#161](https://github.com/AviralGupta2211/Leonardo/pull/161) adds decoded
video tests and [#162](https://github.com/AviralGupta2211/Leonardo/pull/162) exercises native
HDR, cache integrity and explicit delivery modes. The pinned snapshots remain independently
reproducible if those PRs advance.

## Exercise the private protocol without a model

```sh
python -m pytest -q tests/test_coordination_*.py
python -m leonardo.cli coordinate replay evidence/156-handoff/request.json
```

[Request](request.json) and [simulation result](replay.json) use the real starting revision of
the public framing task. The example is a reconstruction. No historical claim, approval,
usage reading or agent receipt was inferred from the public commits. The test harness supplies
invented account windows and creates an isolated temporary database.

Tests cover duplicate deliveries, changed revisions, two simultaneous claims, pause, sleep,
replayed receipts, an expired writer, reallocation after stop, contributor overlap, skipped CI,
malformed inputs and missing meters. The live read-only adapter detected that the original #155
revision differed from the current PR head. No additional model was launched by the harness.

A trusted operator still supplies route observations, process-stop evidence, billing settlement
and CI verdicts. A fresh reading from every applicable window and an authenticated worker
receipt are prerequisites for a live trial. Until then, use the manual GitHub board. The offline
scheduler has no measured weekly advantage yet. No sealed benchmark inputs are used.
