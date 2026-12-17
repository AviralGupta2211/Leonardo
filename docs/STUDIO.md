# Studio

The `studio` command is the offline shot builder. The earlier robot planner and improvement loop remain separate so existing briefs and experiments can be replayed.

## One editable take

Install the repository with Python 3.11 or newer. Make Blender 4.5 LTS, ffmpeg with libx264 and ffprobe available. Supply `--blender /path/to/blender` if discovery fails. The default is CPU. On a supported Mac add `--device METAL` to request the GPU. A missing Metal device stops that job.

```sh
python -m pip install -e '.[dev]'
leonardo studio 'A slow orbit around a blue teapot and mug' --plan-only
leonardo studio 'A slow orbit around a blue teapot and mug' --assets hybrid \
  --width 640 --frames 12 --samples 4 --out output/first
leonardo studio --plan output/first/take-00/plan.json --speed 0.3 --assets hybrid \
  --width 640 --frames 12 --samples 4 --out output/slower
```

Each output directory must be new. For a four-second review use the defaults of 1280 × 720, 96 frames, 24 fps and 12 samples per pixel. Frame count changes duration. Speed changes the extent of camera movement over that duration. A saved plan can be edited directly. The allowed controls are listed below.

| Field | Interpretation |
|---|---|
| family, subjects | Up to three distinct tabletop vessels from mug, bowl, teapot, vase and bottle. Any combination of forest, mountain, lake and river. One kinetic action from bounce, roll, pendulum and domino. |
| camera, speed | push, pull, orbit, pan, locked. Extent is a floating point number from 0.2 to 2.0. |
| light, moving_light | daylight, overcast, sunset or moonlight. A Boolean switches sun movement. |
| hue, seed | default, blue, amber, green, red, white or black. Integer variation seed from 0 to 1,000,000. |
| count, direction | One to three bouncing balls or one to two rollers. Left pans carry direction −1. Omit these fields on other shots. |
| version, brief | Schema number 1 and original text. The explicit count of bouncing or rolling balls is parsed separately from speed. |

The planner recognizes a controlled English vocabulary. It can reject unfamiliar phrasing, contradictory moves and unsupported subjects. It does not guarantee every modifier or direction. It maps material families and palettes to existing shaders, chooses the first recognized hue, and supports distinct tabletop subjects only. A pendulum is staged as a cradle. Rolling uses curved tracks. Water motion is procedural shader animation. Contact and motion are approximations with editable baked keys. A technical pass cannot certify the subject count, artistic intent or physical realism.

Procedural mode creates all surfaces, geometry and lighting locally. Hybrid mode packs the [CC0 sky and tabletop wood](../src/leonardo/studio/resources/SOURCES.md) into each applicable project. The rig, backdrop, materials and animation curves are editable. No account or model call is part of rendering. To repeat the restricted-network test on macOS, prefix the command with `sandbox-exec -p '(version 1)(allow default)(deny network*)'`. This may incur substantial graphics startup costs.

## Reading a run

Open `report.json` to find the selected take. Each completed take includes the plan, settings, `shot.blend`, lossless frames, review MP4, independent scene and decoded image measurements, process logs and SHA-256 manifest. Copy the whole take before rerendering in Blender. The project's relative output points at its frames folder.

The controller inspects a freshly reopened Blender file with auto-execution disabled. It projects evaluated hero surfaces on every frame, measures clipping and motion, then checks decoded display pixels for anomalies. A projected surface can be occluded. Only tagged meshes contribute to framing, which excludes intentional landscape overflow. Exact repeated frames during expected motion can trigger a freeze even for an intentional hold. Noise can conceal a freeze.

The first complete take is the incumbent even if a check fails. A correction widens the frame or adjusts exposure. A retry replaces the incumbent only if it removes a defect without adding one. A fresh process creates each take. The controller rehashes the artifacts before returning. A technical pass exits 0. Unresolved defects exit 3. Errors during rendering leave a partial run and an error record. Use `--repairs 0` for a single attempt. The default is one retry.

```sh
python experiments/studio_evidence.py output/verified output/first output/slower
```

The exporter verifies the checksums and movie stream, decodes every frame again and checks the decisions against the saved reports. It records previous diagnostics if a newer measurement adds fields. A disagreement in the decision stops export. See the [trial record](../evidence/08-studio/README.md) and the [optional local vision experiment](LOCAL_CRITIC.md) and the [experimental cue normalizer](LOCAL_PLANNER.md).

## Research acceptance

Use both asset paths and a conventional Cycles control on the same device. Before exposing evaluation briefs, freeze the engine, assets, model versions, gates and any candidate selector. Include failures and retries. Measure prompt-to-output time, processor seconds, peak memory when observed, setup and independent verification separately. Use two products, two landscapes, two physical interactions and one moving-light showcase. Retire disclosed briefs.

Check the complete frame sequence, compare matched imagery and present anonymized pairs with the brief to independent critics. Require agreement on acceptable motion, fidelity and realism at comparable quality. Missing evidence or disagreement is inconclusive. Never extrapolate a speedup from a rejected output, a single step, a short pilot or unobserved remote compute. Targets of 2×, 10× and 100× are milestones to test.
