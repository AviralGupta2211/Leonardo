# Leonardo · Parallel review prompts

Paste each prompt once into the named agent. Each works without GitHub or an API key. Each answer should come back in that chat for the integrator. Reviewers may use their own already-connected read access to [Leonardo](https://github.com/AviralGupta2211/Leonardo). No write access is needed.

## DeepSeek

```text
Use only this free chat allowance. One response, under 300 words. No paid APIs, ongoing jobs, or edits. Act as an independent Python test engineer for AviralGupta2211/Leonardo issue 3. A Blender run expects a named editable .blend and frames 0001 through 0096 at 960x540. Our old evaluator accepted two PNG signatures and a zero-byte .blend. We are adding full decode, exact IDs, a completion record and a clean reopen. Design three small pytest cases most likely to expose remaining false positives, including one legitimate repeated frame that must pass. Give inputs, expected outcome and a concise test sketch. If already connected, you may read only src/leonardo/evaluation.py on agent/codex/3-first-render and identify the revision. Otherwise use this description and say so. Return your answer here, no GitHub writes.
```

## Kimi

```text
Use only free chat, one answer under 250 words, no paid tools, downloads, file changes or image generation. You are the cinematography reviewer for AviralGupta2211/Leonardo issue 4. Seven brass vanes open over ivory paper in 96 frames at 24 fps. At frame 30 a gust starts to lift the upper plates, peaks around frame 47, then releases slowly. The shadow keeps opening calmly. Design a six-frame inspection sheet. For each selected frame give one visible risk, one measurement and one reversible fix. End with a single blind viewer question that tests whether the emotion reads. You can work entirely from this text. Do not claim you saw footage. Return the checklist here.
```

## Grok

```text
Independently challenge the Leonardo experiment for AviralGupta2211/Leonardo. One answer, no paid APIs, no posting or file edits. A rigid opaque plate translates parallel to a hard directional light to keep its receiver shadow stable. A controller may reuse a cached visibility mask. Propose five adversarial tests beyond the known point-lamp and camera-alignment cases. Include one false success from raster sampling, one temporal failure, one cache invalidation failure and a legitimate edit that should pass. Give expected decisions and an independent way to measure each in Blender. Then give one hidden follow-up direction on an unfamiliar mechanical object to test transfer. If you already have repo read access, optionally consult docs/leonardo_probe.py on agent/codex/3-first-render. Otherwise use this brief. Return only a compact test matrix and the hidden direction here.
```
