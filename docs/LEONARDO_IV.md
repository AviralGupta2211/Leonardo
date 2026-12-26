# Leonardo IV · Rendering and film editing

[First film study and replay](../evidence/151-calibre/README.md) · [Issue 151](https://github.com/AviralGupta2211/Leonardo/issues/151)

This roadmap separates the December 2026 editing study from the upcoming renderer experiments. All targets and protocols below describe proposed work. The linked evidence records which steps have actually been run.

Leonardo IV will pursue 10× faster rendering, editable CGI production and finished filmmaking in stages. The first test combines real human movement with editable CGI. After reset, the technical challenge is to reuse lighting work without carrying a wrong shadow or reflection into the next frame.

## In scope

- Combine native image reconstruction, light transport reuse and defect-aware sampling. Use Astra 6.3 for engineering, C++ for the native worker and Metal for GPU work. Retain Blender as the editable source.

- The [current restart plan](LOCAL_RECONSTRUCTION.md) supersedes the earlier 80% proposal.
  Follow the owner's current ceiling across the account and reserve room for verification
  and reporting. See the [shared project brief](LEONARDO.md) for the wider product goals.

- Compare rendering with matched Cycles and complete CGI production with the fastest qualifying conventional workflow. Establish cinematic quality and an editing baseline before pursuing the third 10× result.

- Establish and independently validate the reference images before scoring. Keep all six numerical thresholds. Report the old reference comparison separately. Award no speed credit where reference quality is unresolved.

- Before the weekly reset, find free footage of people, verify the terms for editing and sharing, and invent an original concept around it. Ask the creator for a specific clip only if suitable material is missing.

- Make a working cut between live footage and editable CGI. Match the action, with sound, speed ramps and motion blur supporting the transition.

- Once the cut works, spend the rest of the editing study on seamless CGI integration in the same shot. Compare both versions independently and refine the effect while preserving natural human movement.

- Start with controlled footage shot at a high frame rate. Then test everyday phone videos with camera shake, low light and unexpected human movement.

- Let Leonardo adapt timing and transitions when movement is uncertain. Preserve the performance. Keep human review optional and label automated judgments separately.

- Preserve originals and rollback. Use local open source tools and existing hardware at no added service cost. Keep private footage and unseen test material out of public evidence.

## When each phase runs

The editing study uses the remaining allowance before the scheduled reset on December 28, 2026 at 5:55 a.m. IST. Check that the weekly meter has reset before the larger run. Recheck before each batch or addition of agents. Leave enough room inside the 80% ceiling for review and a verified checkpoint.

Develop independent parts in parallel. Reserve the Mac for one timed workflow at a time. Publish reproducible GitHub evidence for successes and failures. Merge only after independent review of the current commit, passing CI and all acceptance checks.

## Before reset · Two versions of the same shot

Choose the subject after reviewing available footage. To illustrate the two stages, imagine a hand turning a watch crown, a mechanism responding and a return to the wrist. Compare versions with the same take, CGI, timing and sound where possible.

| Transition | What viewers should see | What it tests |
|---|---|---|
| Cut on the click | The first gear turns in the same direction as the fingers. | Timing, changes of speed, blur, color and sound |
| Stay on the wrist | The dial turns transparent and the gears stay behind the moving fingers. | Tracking, [foreground masks](https://docs.blender.org/manual/en/4.1/movie_clip/masking/introduction.html), reflections and shadows |

For the first proof, try a four-second cut at 24 fps. Keep the click within one frame of contact. Reopen the timeline and move the cut by three frames. Verify that the sound follows the event and that the edit reverses cleanly.

In the continuous version, check the last clear frame, the crossing and the first frame after the hand moves away. The mechanism must stay hidden behind the fingers, keep moving and reappear under the current light. A good cut earns credit only for the cut.

Retain both films, editable layers, a deliberately broken control and the repair. Judge natural movement, tracking, sound and storytelling independently. Verify that changing a CGI part preserves the interaction with the footage.

[Mixed footage, sound and reversible editing](LEONARDO_IV_FILM.md)

## What the existing evidence tells us

[Fieldbook](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/fieldbook.py#L38) joins rendered clips without audio. [Duet](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/experiments/duet.py#L8-L10) checks timing and decoded frames. Mixed editing still needs proof of synchronized sound, tracking and editable effects.

In [Fluxfilm](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/74-fluxfilm/README.md#L5-L14), GPU work alone took 14.15–14.43 seconds per 96-frame film. The provisional budget for the entire delivery was 11.61–11.68 seconds. All 192 frames failed local quality checks. The two measured runs used historical controls, so we need a fresh comparison.

## After reset · Technical roadmap

**1. Share one set of samples.** A [separate preview](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/77-priority/README.md#L19) took as much as 12.29 seconds. Start with the existing Metal worker. Test whether the first lighting samples can guide more work and contribute to the final image. Keep Direct Cycles available for fallback. Develop editable components and new procedural shapes alongside rendering.

[Native rendering and scene ownership](LEONARDO_IV_NATIVE.md)

**2. Separate noise from persistent defects.** More rays may resolve noise. A stale reflection, misaligned object or missing light path needs a different repair. Test a rule that directs extra work toward the worst predicted region while fresh samples protect every pixel.

[Anchor](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/69-anchor/README.md#L3) matched about 81% of pixels to earlier surfaces yet failed local color checks. Let prior frames suggest where to sample. Test current visibility and lighting again. Keep randomized skipping experimental and compare against always taking fresh samples.

| Development test | What must remain correct |
|---|---|
| Cover an object and change the light while it is hidden | The first visible frame shows its current position and lighting with no trace of its old appearance. |
| Reverse a moving light and blocker | The contact shadow and its soft edge follow both changes without delay. |
| Move the camera past polished moving parts | Reflections travel across the surface without sticking or flickering. |

[Light transport and defect-aware sampling](LEONARDO_IV_MATH.md)

**3. Isolate the gains, then test transfer.** Compare all eight on/off combinations of the three methods on two disclosed layouts. Repeat contenders with independent random seeds, reverse their order and test a new variation. Freeze the method before opening the independent benchmark.

Use [six unfamiliar briefs](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/docs/LEONARDO_III.md#L18-L24), two each for familiar behavior, new interactions and new effects. Each pair includes one stationary and one moving camera. All six require moving geometry, changing light and a surprise edit timed separately.

Score every 1080p film across 96 frames and 95 transitions. Retain the six numerical checks, two independent blind approvals, technical and physical checks and a transfer test before retaining a new technique. Each original must meet both CGI speed targets independently.

## How to measure the three 10× goals

Measure elapsed time on the same hardware and report human involvement separately. Count retries and required reviews. Time each workflow independently and never multiply the speedups. If no conventional workflow passes, report quality, completion and elapsed time until there is a valid comparison.

| Goal | What the clock covers | Conventional comparison |
|---|---|---|
| CGI rendering | The same saved scene through final frames, including preparation and reconstruction | Matched Cycles render |
| Complete CGI production | Brief through accepted, editable CGI project and movie | Fastest conventional delivery meeting the brief |
| Finished film | Same footage, starting assets and brief through accepted film and editable timeline, including tracking, CGI, sound, color and export | Fastest conventional edit meeting the same creative and technical requirements |

Fix the action, required transition, duration range and quality checks before timing both editors. Include preparation, retries, verification and required review. The benchmark chapter includes timing equations, division of work among agents and rules for retaining a successful method.

[Benchmark, acceptance and release](LEONARDO_IV_EVIDENCE.md)

## How Leonardo IV will validate its references

In [Witness](https://github.com/AviralGupta2211/Leonardo/blob/2f36b5f3ba38473314f0de857634fc93a88360ee/evidence/46-witness/README.md#L3-L16), changing the random seed made Cycles disagree with itself in each of six test views. A patch may fail because of noise in the reference, an actual defect or both.

| Cycles sample cap | Patches below the existing 0.92 similarity floor | Views with a failure |
|---|---:|---:|
| 8 | 3,010 of 48,960 | 6 of 6 |
| 64 | 921 of 48,960 | 6 of 6 |

Use independently validated references for the quality verdict. Keep the historical score for comparison with Leonardo III. A disagreement with an old, noisy image prompts investigation and has no separate veto over a validated result.

Freeze the scene, camera, lighting, display transform, sample levels and cost limit first. Compare independent Cycles renders, confirm stability with fresh samples and check for shared errors using known lighting examples. Freeze the references before either workflow is scored.

Compare both renderers against the same validated images. If the reference remains uncertain, report the shot as inconclusive and award no speed credit. Compute speed only against the fastest qualifying conventional workflow. Track the cost of making the reference separately.
