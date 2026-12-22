# Native rendering and scene ownership

[Leonardo IV roadmap](LEONARDO_IV.md) · Research protocol

Proposed engineering design for the first run after reset. Keep Blender authoritative for the editable scene. Put a new C++ and Metal path behind a switch, starting with a shot the existing worker understands. Direct Cycles remains available for recovery and comparison.

## What to build on

The [current extractor](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/rapidbuild_reopen.py#L120-L138) checks the reopened Blender project before exporting it. The [native batch format](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/alloy_run.py#L47-L70) carries triangle data, rigid transforms, a camera, four lights and a sky. It cannot yet represent every Blender material or deformation.

[Fusion already imports Metal buffers](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/fusion_oidn.h#L83-L139) into Open Image Denoise. Preserve the explicit copy route for comparison. A shared allocation does not by itself reduce tracing cost. [Lumen4](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/70-lumen4/README.md#L3-L18) removed 51.1% of shadow queries in one eight-sample study and saved only 10.1% of GPU time. Every tested frame still failed local quality.

## From an unfamiliar brief to a scene

Start with a retired practice request, such as the [unsupported telescoping luggage handle](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/23-field/README.md#L7-L16). Turn the words into named parts, contacts, allowed motion, an event order and visible camera requirements. A handle must slide inside its guides and stop at the requested extension. A mesh with a plausible silhouette alone cannot establish that.

Develop two routes in parallel. One assembles licensed components with units, attachment points and source records. The other generates the part geometry and motion procedurally. Measure both against the same constraints. Record whole-object retrieval separately. If a relationship cannot be expressed, return the missing capability and a small failing case.

Validate motion and geometry independently on the reopened project. Inject a broken contact or an impossible travel distance to check the detector. Change one relation, regenerate its dependents and compare the result to a clean build. Retain user changes and report conflicts on copies. Promote a new construction skill only after an unrelated use and a rollback test.

## Follow one frame through the proposed worker

Imagine a polished component turning behind an obstruction. A light shifts before the part reappears. The editor supplies the time and the renderer evaluates the current scene. A previous image is useful for finding a surface, but its color can already be wrong.

| Order | Responsible component | Result passed forward |
|---|---|---|
| 1 · Author and reopen | The host retains the brief, timeline and scene revisions. Blender evaluates the original and independently reopens it. | Measured camera, shutter, world transforms, materials, mesh revisions, light state and stable IDs. Unsupported features trigger a logged fallback. |
| 2 · Prepare visibility | C++ validates a versioned binary layout. Metal updates the acceleration structures used to find ray intersections. | Current geometry, surface and instance IDs, depth, normals and motion in documented coordinates. |
| 3 · Trace initial samples | Metal shades a fixed number of fresh paths at each pixel. | Scene-linear radiance, signed detail, guide images, cost counters and uncertainty signals. No separate preview film. |
| 4 · Decide where to spend more | A GPU pass checks the current surface, illumination and prior samples. | Valid light proposals, forced refresh flags and a compact list of extra work. |
| 5 · Finish lighting | Fresh random samples complete the chosen allocation. New visibility is always tested for reused light proposals. | A raw radiance estimate and guide images. Save enough information to audit the sampling rule. |
| 6 · Reconstruct | Apply the selected native filter, restore signed detail, reject nonfinite data and transform to display once. | Linear layers for the composite and RGB frames for the existing CGI comparison. |
| 7 · Verify and release | The host streams output, verifies decoded images, sound and timing where applicable, and stores results. | A checked movie, editable project, run receipt, defects and recovery record. |

Each handoff records shot and revision, time and shutter interval, size and stride, coordinate space, color and alpha convention, sample stream and buffer ownership. A mismatched layout or stale revision fails before shading. Compare a clean rebuild with a resumed run after every invalidation rule.

## What can survive a change

| Change | Retain | Recompute or discard |
|---|---|---|
| Same rigid part moves | Mesh data and object-local surface coordinates. | Current transform, visibility, motion, view response and shadows. |
| Light moves or changes power | Surface correspondence and valid proposal coordinates. | Current source probability, radiance, geometry, scattering and occlusion. Reset any stale weighting. |
| Part reappears or crosses a silhouette | Current geometry and any independently verified static inputs. | Fresh local shading and guides. Reject old screen color and unverified neighbors. |
| Material, mesh or topology changes | Only demonstrably independent inputs. | Affected surface data, reflected and shadowed dependencies. Rebuild broadly where dependencies are unknown. |
| Cut, seek, camera jump or incompatible revision | Source scene and immutable assets. | Clear image history. Rewarm from a documented checkpoint or render fresh and charge the cost. |

For moving geometry, compare per-frame instance rebuilds with [Metal refits](https://developer.apple.com/documentation/metal/mtlaccelerationstructureusage/refit) where eligible. Measure traversal and build together. For deforming meshes, test constant topology with updated vertices and normals before adding topology changes. A refit must agree with a rebuild on independent rays and silhouettes.

## Reconstruction and temporal stability

Preserve the [existing film planes](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/fusion_shader.py) for smooth HDR color, signed detail, camera-space shading normal and albedo. Start with the current filter. Compare a native edge-aware filter that avoids smoothing across depth, material and normal changes. Restore the signed layer before the [AgX display transform](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/relay_filter.metal#L48-L79).

Inspect shadow edges, narrow specular highlights and thin parts in raw linear light as well as display space. [Open Image Denoise](https://www.openimagedenoise.org/documentation.html) cautions that its RT filter lacks temporal stability. Never mark noisy guides as clean. Check every transition for shimmer, ghosting, brightness drift and lost detail.

First test spatial reconstruction with temporal color feedback disabled. If raw errors come from missing light transport, correct that model before changing the filter. Permit temporal filtering as a separate, measurable experiment only after the independent spatial result is known.

## Memory and execution on the M3 Pro

At 1920 × 1080, one 12-byte RGB float plane is 23.73 MiB. Four existing planes use 94.92 MiB. Two proposed 32-byte history records per pixel add 126.56 MiB and a 16-byte motion, depth and ID record adds 31.64 MiB. Their sum of about 253 MiB is an estimate for those buffers alone.

Measure actual peak allocations, process memory, swap change, queue waits, power and thermal state on the 18 GB Mac. Include geometry, acceleration structures, filter scratch, the encoder and Blender. Reduce in-flight work before reducing fidelity. Keep large model inference outside timed graphics runs unless it is part of the measured workflow.

Start with one frame in flight. Then test two output slots using [explicit CPU and GPU completion signals](https://developer.apple.com/documentation/Metal/synchronizing-cpu-and-gpu-work). Allow encoding frame k while the GPU computes frame k+1 only after its history is valid. Never overwrite a slot before all consumers finish. Preserve [Duet’s independent decode checks](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/duet.py#L207-L280).

## Reversible milestones

1. Freeze the original source, generated shader, scene, display and output identities. A new worker with all switches off must reproduce the old contract. Reject unsupported features explicitly. Restore Direct by selecting its original route.

2. Add depth, ID, motion and light diagnostics without changing color. Replace [the six-pose camera lookup](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/priority_shader.py#L58-L86) with decisions derived solely from current input and legal history. Test cold start, seeking, a cut and an edited light.

3. Enable each rendering method independently. Verify full-plane sizes and signed values on the copy and shared paths. Switch off any method that introduces unexplained drift, invalid memory access, missing geometry or loss of local detail.

4. Extend beyond rigid parts only after the training layouts work. On disclosed alternatives, test deformation, textured materials, changing visibility and indirect lighting. If a feature cannot be represented, route the affected shot through Cycles and record the complete elapsed time. No shortcut receives a native success label.
