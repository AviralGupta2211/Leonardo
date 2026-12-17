# Moving daylight

![First frame of the hybrid take](records/03-hybrid.png)

Watch the [hybrid movie](records/03-hybrid.mp4) or the [procedural movie](records/03-procedural.mp4). Each shows an original editable scene rendered in Cycles at 1280 × 720 with 96 frames, 24 fps and 12 samples per pixel. The [two surface sources](../../src/leonardo/studio/resources/SOURCES.md) are packed into the hybrid file. The second take generates the world, grain and other materials entirely from shaders.

> A slow push in on a glazed ceramic mug, brushed metal spoon and linen under moving daylight

## Observations

Both shots passed the technical checks. The hybrid lighting and darker grain give the glaze more contrast. The procedural wood looks noticeably regular. The physical scale of the glaze pattern, cloth and small prop contacts still merit work. The [local model](records/advisory.json) identified the objects in [four sampled frames](records/advisory.png) and missed the camera move. Its CPU inference took 231.292 s. It could not establish the lighting change. The reopened project's camera travelled 55.55 mm, with the active Sun changing direction on every frame. See the [independent replay](reopen/03-hybrid.json).

| Path | End-to-end controller | Rendering | CPU seconds | Frames |
|---|---:|---:|---:|---:|
| [Hybrid](records/03-hybrid.json) | 530.66 s | 507.06 s | 333.00 | 96 |
| [Procedural](records/03-procedural.json) | 435.03 s | 423.79 s | 252.92 | 96 |

MacBook Pro, M3 Pro, 18-core GPU, 18 GiB unified memory, Blender 4.5.18 LTS. CPU seconds include waited children. Elapsed controller time starts after interpreting the prompt and includes scene construction, render, reopening, decoded checks, encoding and hashes. CLI totals were 530.658 and 435.035 seconds. There were zero human edits inside either run. Development included code changes after two four-frame studies. Those studies took 11 s and 14 s rounded. Earlier hand-tuned choices and separate reviews are outside the controller. The runs overlapped other probes and local inference, with severe memory contention. Neither energy nor peak resident memory was recorded for these takes. **No speedup or photorealism milestone is established.**

## Decision tests

- The [requested revision](records/04-revision.json) halves camera travel to 27.77 mm. It used the original plan with speed 0.3 at preview resolution. Its six-frame duration cannot establish perceived speed at four seconds.
- [Negative control](records/04-underexposed.json) started at −5 EV. The automatic −3 EV retry remained dark. Both were retained and the original remained selected.
- [Positive control](records/05-repair.json) started at −3 EV. A −1 EV retry cleared the defect and became the selection. Exposure correction is still a technical decision.
- [Valley](records/04-valley.mp4) and [teapot](records/04-pot.json) test the other subjects and camera paths. The [first ball study](records/04-motion.json) produced three balls for a singular request. Its technical pass missed that failure. The [revised study](records/05-single.mp4) renders one. Legacy reports preserve the original plan, even when the later schema requires a count.
- [Contact evidence](records/05-single.json) uses sampled evaluated bounds. The single bounce and [roller](records/05-roll.json) were consistent with the tested motion equations. The short [cradle](records/05-cradle.json) and [domino](records/05-domino.json) did not establish a complete interaction. Supports are inferred. Spin, friction, occlusion and collisions between samples are unresolved.

## After independent engineering review

The checker now verifies the embedded plan digest, packed resources, per-frame sun direction, settings and expected subjects. It includes grouped accessories in framing. A separate exporter replays every selection decision. The updated constructor distinguishes ball counts from speed and ends the cascade on the final pose.

Network-denied follow-ups passed for a [grouped pair of vessels](records/06-assembly.json), [one bouncing ball at camera speed 2](records/06-ball.json), a [left pan](records/06-left.json) and [96 domino frames](records/06-domino.mp4) at 320 × 180. The [longer domino audit](records/06-domino.json) passed the tested sequence and support checks. The four original files rechecked in [reopen](reopen) are stored locally. Git retains their independent observations.

## Reproduction

See [Studio setup](../../docs/STUDIO.md). The showcase was generated with the original vessel geometry before transform grouping. Commit `dff4e5d` preserves that builder. The final checkout adds stricter observation, a direction fix, grouped vessel parts, count handling and a longer domino cascade. Reproduction targets the declared shot, measurements and checks. Different Blender builds, kernels and metadata can change file hashes.

```sh
brief='A slow push in on a glazed ceramic mug, brushed metal spoon and linen under moving daylight'
leonardo studio "$brief" --assets hybrid --device METAL --repairs 0 --out output/03-hybrid
leonardo studio "$brief" --assets procedural --device METAL --repairs 0 --out output/03-procedural
leonardo studio --plan output/03-hybrid/take-00/plan.json --assets hybrid --device METAL \
  --width 640 --frames 6 --samples 4 --speed 0.3 --repairs 0 --out output/04-revision
leonardo studio "$brief" --device METAL --ev -3 --width 480 --frames 4 --samples 3 \
  --repairs 1 --out output/05-repair
python experiments/studio_evidence.py output/verified output/03-hybrid output/03-procedural \
  output/04-revision output/05-repair
```

The numbered [records](records) contain exact prompts, validated plans, per-take settings, native timings, movie metadata, independent measurements and hashes. Reproduce each with the plan and initial settings from its record. Runs 04 through 06 were launched with the macOS network denial profile in the setup guide. Historical export needs `--allow-legacy-count` only for the three original, digest-pinned reports. Studio writes fresh output directories. Reverting this PR's merge on a new branch restores the earlier CLI. Keep local outputs for inspection.
