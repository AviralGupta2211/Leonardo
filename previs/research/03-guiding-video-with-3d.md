# Guiding generated video with a 3D scene

Research date: 25 December 2026. Claims are marked **measured** (numbers from a paper or published run), **documented** (the maker says so), **claimed** (stated without data) or **inferred** (our conclusion).

In the last three months several groups published tests of exactly our setup: a plain 3D scene written by a coding agent, rendered to video, then turned into realistic film. The results say three things. A clean version of the draft is worth sending. Text alone is the weakest way to set a camera. Metres and millimetres belong in the exported camera file, not in the prompt.

## What to do

1. **Send a clean render of the draft as a motion reference, and compare it with text only.** ByteDance documents this for Seedance 2.5, and in a published example we measured, all ten blackouts landed within 0.05 seconds of the draft.
2. **Render that version as simple blocks with no labels, paths, grids or camera icons.** ByteDance asks for basic primitives without overlays, and block-outs scored equal to or better than detailed proxies on all five hosted models tested.
3. **Use neutral grey for places and one flat colour per character, close to the real costume colour.** A draft colour that contradicted the prompt survived in 27 to 42 percent of checks on hosted models.
4. **Give a realistic first frame made by repainting the draft's frame 0, and reject it if anything moved.** It is the strongest control over the look, and a shifted one fights the motion reference.
5. **Name the draft video as the only source for camera, rhythm, blocking and motion paths, and say its look must not appear.** Tested wording: "guidance for motion, timing, framing and camera placement, not final appearance".
6. **Attach only the sheets a shot needs.** Adding image references to a guided run cut the strict structure score by 10.4 points on average.
7. **Spend the words on what blocks cannot show: materials, light, weather, faces, clothing, sound.** Fuller text raised the score of every model tested.
8. **Write one camera move, its size and speed in words, and the first and last framing.** Text-only models treat 20 and 30 degrees alike, and combined moves often come out nearly still.
9. **Put cuts on whole seconds, and allow half a second of slack around small actions.** Seedance 2.5 reads whole-second times in text, and a finger snap landed 0.5 to 1 second late in one documented production.
10. **Without a draft attached, ask for four shots or fewer per request.** From text alone, only 60 percent of four-shot scripts came back with the right number of shots.
11. **Export one master package per shot (camera, metric depth, object IDs, tracks, cut list) and convert it per model.** Every repository uses a different convention, and a wrong one fails without an error.
12. **Check the film with a pose estimator and point tracks, not a video language model.** Language models answer camera questions near chance.

## What transfers from a rough render

| Information | Does it transfer? | Evidence |
|---|---|---|
| Layout, order, occlusion | Mostly | "Preserve" score 0.73 to 0.77 of 1 for Seedance 2.5, Kling 4.0, Wan 3.0 (measured) |
| Shot order and cut times | Yes | Cross-shot spatial score 0.833 without draft, 0.952 with it (measured) |
| Large body and object motion | Yes | Action transitions 0.894 without, 1.000 with (measured) |
| Camera path | Direction yes, exactness no | Wan 3.0 missed the move in two of three scenes shown, Seedance 2.5 in one (measured) |
| Who is who | Mostly, with swaps | Identity match 0.90, but some faces swapped while costumes stayed (measured) |
| Contact, hands, small props | Weak | Action to right object 0.64, sound to picture timing 0.51 (measured) |
| Real scale in metres | Only as size in the picture | Some models divide travel by its longest distance (from code) |
| Look | Unwanted, but leaks | See rule 3 |

**One worked example, measured by us.** ComfyUI's official Seedance 2.5 template ships its block-out, prompt and result (21 seconds, one block-out, four images). All ten blackouts, some only 0.12 seconds long, landed within 0.05 seconds. The two largest pans matched within 2 percent, smaller ones less closely, and horizontal camera motion correlated at 0.80 with no delay. Blue block benches became red and yellow as in the reference image. The model also added one blackout nobody asked for. This is a chosen result, so treat it as a best case.

Expect several takes. In ProxyGenBench all twelve critical structure checks passed in only 7 to 17 percent of outputs. Guided results still beat unguided ones in 35 of 50 matched pairs, scored by an AI judge.

| Hosted model | Structure kept (0 to 100) | Requested look delivered | Contradicting draft colour survives | Preserve | Strict, then with images added |
|---|---|---|---|---|---|
| Seedance 2.5 | 58.7 | 75.6 | 41.6% | 0.774 | 0.454, 0.391 |
| Kling 4.0 | not tested | not tested | not tested | 0.746 | 0.449, 0.347 |
| Wan 3.0 | 44.4 | 80.4 | 27.4% | 0.732 | 0.438, 0.352 |
| MiniMax H3 | 50.7 | 76.4 | 28.6% | 0.639 | 0.392, 0.290 |

Columns two to four are WorldDraft, the rest ProxyGenBench. Preserve averages checks on space, motion, camera and timing. Strict multiplies overall quality by the squared share of critical structure checks passed. No test found for Seedance 2.6, Kling 4.5 Preview or Muse Video 2.0; a Muse Video 2.0 guide says a reference clip can supply motion.

The sources disagree on MiniMax H3. WorldRender gives it the lowest point-track error of the hosted group (0.336 of the frame diagonal; Kling 0.355, Seedance 0.369, Wan 0.455) yet says it ignored the camera move in all three scenes shown. Trust ProxyGenBench: its AI judge agreed with people on 92.9 percent of 3,199 checks, and a calm video can score well on track error.

## What the control video should look like

- **Settings.** 24 fps, the final aspect ratio, exactly the length of the request, 30 seconds at most. In the ComfyUI example 960x540 was enough.
- **Detail.** Detailed meshes raised structure by 0.03 and lowered completeness by 0.06 (ProxyGenBench). In WorldDraft, denser drafts raised structure by 7 to 19 points and lowered the look by 1 to 14 in all ten open models. Seedance 2.5 is the exception there (up 10.9 and 2.5), though its maker says simple models work better. Start simple: it is cheaper.
- **Colour.** Grey avoids conflict but loses identity: with a grey fleet of twelve boats, models mixed up which was which. So grey places, coloured people. EdenLive's own samples use colours near the final materials.
- **Light.** Keep it neutral with fixed exposure, as WorldRender does. Seedance 2.5 can copy light changes from the draft, so animate light only when you want it copied, and say so.
- **Smallest visible thing.** EdenLive reads the draft at 832x480 in 16 pixel patches, a 52 by 30 grid, on every fourth frame. A gaze marker or prop under about 2 percent of the frame width, or a beat under about 0.2 seconds, may not be seen at all (inferred from code).
- **Timing in text as well?** ComfyUI's template says never to restate it. ByteDance's own example does, and ProxyGenBench scored a full timeline best. Our compiler knows the exact cut times, so state them.
- **First frame.** EdenLive, SolarRenderer, Diffusion as Shader and WorldRender all take a repainted first frame. SolarRenderer's guide (Apache 2.0) has a ready prompt for the repaint and says to compare character count, facing and horizon.

| Signal | Evidence | Use |
|---|---|---|
| Plain shaded blocks | Taken by all models above | Default |
| Depth | Adding it raised Voyager's camera score from 75.0 to 85.0 | Export for open models |
| Strict edge or shape control | Wan2.1-Fun control scored 0.048 on coarse input, a model trained for coarse input 0.342 (VQAScore) | Avoid on blocks |
| Colour-coded 3D points | Rotation error 0.12, as good as true camera poses | Good for one long move |
| Warped noise, normals | No released code for the 3D route; no test on coarse scenes found | Skip for now |

## Text against camera control

| Test | Text only | With a camera path |
|---|---|---|
| CT-1, 100 prompts, share judged right by two experts | LTX 45.5, CogVideoX 34.9, Wan2.1 51.3, Wan2.2 64.9 | 81.6 |
| CamPrompt, 1,000 clips, translation / rotation error (units not stated) | Wan2.1 0.70 / 0.24 | ReCamMaster 0.48 / 0.13, Diffusion as Shader 0.55 / 0.12 |
| CamPrompt, failures per 1,000 clips | 143 | Path only 108, path and text together 60 |
| CamProbe, rotation error over short windows | Wan2.1 2.23, HunyuanVideo 2.24 | ReCamMaster 1.37, CamProbe 1.71 |

Hosted models on text alone (MSBench, camera score 0 to 100): Seedance 2.0 58.1, Kling 3.0 57.8, MiniMax H3 56.2, Veo 3.1 39.5. By request: eye level 76.0, static 73.6, tracking 26.6, tilted frame 14.3. CamProbe also found sideways moves followed better than vertical ones, and travel better than rotation.

So a real path cuts rotation error by a quarter to a half, and words on top of the path still help. EdenLive drifts 11.6 to 12.7 degrees over long runs, so start the checker's tolerance near 10 degrees for long shots and tighten it from our own takes (inferred).

## Numbers in the prompt

| Number | Helps? | Evidence |
|---|---|---|
| Seconds for cuts | Yes, partly | Scripts with start and end seconds scored 82.4 for cut timing on Kling 3.0, 70.0 Seedance 2.0, 59.8 MiniMax H3, 51.0 Veo 3.1 (measured, 0 to 100). With a draft attached, one Seedance 2.5 production got cuts at 7.1, 12.2, 16.4 and 24.0 s (claimed) |
| Degrees | No | "20 degrees" and "30 degrees" gave similar turns (measured) |
| Lens in millimetres | Barely | Requested against achieved zoom, 24 to 70 mm: correlation 0.24 for SD3, 0.20 FLUX, 0.26 AnimateDiff with text; 0.97 when the lens is a real input (measured, 2024 models) |
| Metres, camera height | No support found | MiniMax's camera vocabulary has only move, small or large, slow or fast (documented) |

From text alone, 81 percent of two-shot and 60 percent of four-shot scripts came back with the right number of shots; models mostly added extra ones. Cuts inside one location are dropped most (13 to 47 points fewer in six systems). Requested dissolves became hard cuts in 46 percent of cases, so make dissolves in the edit.

Compile numbers into words: 24 mm becomes "wide view, strong perspective", a 1.2 m camera height becomes "camera at the seated person's eye level", a 12 degree pan becomes "small slow pan that ends with the door at right third".

## What to export

Master format per shot: camera-to-world 4x4 per frame, OpenCV axes (x right, y down, z forward), metres; intrinsics `fx fy cx cy` in pixels; width, height, fps; cut frames. Plus float depth in metres along z (EXR), an object ID mask with a fixed palette, and 2D tracks with visibility.

Three.js looks down minus z with y up, so (checked numerically against the Three.js projection, agreement to 1e-12 pixels):

```
c2w_cv = matrixWorld * diag(1, -1, -1, 1)
w2c    = inverse(c2w_cv)
fy     = 0.5 * H / tan(0.5 * vertical_fov);  fx = fy
```

`setFocalLength` assumes 35 mm film width, not 36. Set `camera.filmGauge = 36` for full-frame numbers, and call it again after changing the aspect ratio.

| Repository | What it reads |
|---|---|
| EdenLive | Proxy MP4 1280x704, 24 fps; first frame PNG; timed prompts in JSON |
| SolarRenderer | Structure MP4 1344x768, 24 fps, 158 frames; first frame; six-part prompt |
| CameraCtrl, VideoX-Fun | Text line per frame: index, fx/W, fy/H, cx/W, cy/H, 0, 0, then 3x4 world-to-camera by rows |
| ReCamMaster | JSON, Unreal axes, centimetres, row vectors, every fourth of 81 frames |
| GEN3C | `w2cs` 4x4 and `Ks` 3x3 in pixels, plus depth and mask of key frames |
| SANA-WM | `.npy` camera-to-world (F,4,4) in metres; intrinsics in input-image pixels |
| LingBot-World | `poses.npy` camera-to-world, `intrinsics.npy` (F,4); rescales travel, so metres are lost |
| VACE | Depth video, near is white, each frame stretched to 0 to 255; mask white means generate; grey 127 means missing |
| Cosmos 3 | Depth, edge or class-colour video; resize masks with nearest neighbour |
| Diffusion as Shader | Points coloured once from frame 0: red x, green 1 - y, blue inverse depth between 2nd and 98th percentile |
| Wan-Move | `tracks.npy` (1,81,N,2) pixels, `visibility.npy` (1,81,N) |
| HoloCine, MultiShotMaster | Cut positions as frame numbers (`shot_cut_frames`), or frames per shot |

Two frame counts fit most models: 121 frames at 24 fps (5 seconds) and 158 at 24 fps (6.6 seconds). Preset names mislead: VideoX-Fun's "Pan_Left" file slides the camera sideways and "Zoom_In" is a dolly.

Safe ranges, from ReCamMaster's training set: pan 5 to 45 degrees, tilt 5 to 30, arc 15 to 75, travel a quarter to all of the subject distance, and lenses equal to 27 to 76 mm full frame (its files say 18 to 50 mm on a 23.76 mm wide sensor).

**For the checker.** Recover poses with ViPE (needs an NVIDIA card; its December version reports under 0.3 degrees of frame-to-frame error on test sets) and compare rotation in degrees, travel after fitting scale. Then follow the draft's own tracked points through the film and divide the mean 2D distance by the frame diagonal, as WorldRender does.

## What runs on one rented card

| Model | Takes | Memory | Five seconds at 720p | Licence |
|---|---|---|---|---|
| EdenLive 5B | Greybox, first frame, text | 25 GB on a 32 GB RTX 5090 | About 5 s (FP8), 18 s (full precision), from published frame rates | Apache 2.0; encoder under DINOv3 licence |
| SolarRenderer on MiniMax H3 | Greybox, first frame, text | 14.5 GB plus 64 GB system memory | 6.6 s clip: 3.5 min sampling, 4 min encoding on one GPU; low-memory mode about double | Excludes EU, UK, South Korea and US |
| Wan2.2-Fun 5B, 14B | Depth, pose, edges, camera path | 5B fits 24 GB; 14B wants 80 GB or offload | Not published for control versions | Apache 2.0 |
| Cosmos 3 Nano transfer | Depth, edge, class colours | 35 GB with offload, so a 48 GB card | About 12 min on a 96 GB RTX PRO 6000, frame count not stated | OpenMDW 1.1 |
| LTX 2.3 with control LoRA | Depth, edges, pose, tracks | 32 GB with low-memory loader | Not found | Paid licence from $10M yearly revenue |
| SANA-WM | First frame, camera path | 29.4 GB (4-bit) | About real time claimed | Check weights |

EdenLive is the first to try: same input as ours, permissive licence, one 32 GB card.

## The tutorial's claims, checked

- **"Never send the draft."** Wrong as a rule. The maker of Seedance 2.5 documents it and three benchmarks used it. The risk is real, so clean the render and state its job.
- **"Eight shots in one 30 second request."** Plausible, not proven. ByteDance's guide shows a nine-shot, 30 second example on whole seconds; the measured success rate stops at four shots.
- **"Give the exact lens and height."** Little support. Keep them for the export and the checker, and send framing words.
- **"Give exact seconds."** Supported, at whole seconds.

## Not settled

- **Does the draft help on the newest hosted models?** One shot, four takes each: text and sheets; plus clean draft; plus repainted first frame. Score with tracks.
- **Grey or coloured people?** Same shot, two renders, count identity swaps and colour leaks.
- **Do millimetres do anything in 2026 models?** One prompt at 18, 35 and 85 mm, three seeds, measure field of view with ViPE. The only controlled study found is on 2024 models.
- **How many sheets are too many?** Repeat a guided shot with 0, 2 and 6 images.
- **Can one 30 second request hold eight guided shots?** Published tests stop at 15 seconds.

## Sources

- ProxyGenBench, Nov 2026, https://arxiv.org/pdf/2611.34457: hosted models given agent-built proxies; detail, text and image tests.
- WorldDraft, Nov 2026, https://arxiv.org/pdf/2611.16217: 432 code-built drafts, 12 models, colour leakage.
- WorldRender, Dec 2026, https://arxiv.org/pdf/2612.11702: same proxy video sent to hosted models, point-track error.
- Seedance 2.5 prompt guide, https://docs.byteplus.com/docs/en/modelark/seedance-2-5-prompt-guide.md: clay-model reference, timestamps.
- EdenLive, Dec 2026, https://arxiv.org/pdf/2612.11880 and https://github.com/VAST-AI-Research/EdenLive: greybox to video, input format, licence.
- LightX2V port of EdenLive, https://github.com/ModelTC/LightX2V/blob/main/scripts/edenlive/README.md: RTX 5090 speed and memory.
- SolarRenderer, Oct 2026, https://github.com/Enderfga/SolarRenderer: grey-box prompts, first-frame recipe, timing, licence.
- Coarse-to-Real, Jan 2026, https://arxiv.org/pdf/2601.22301: coarse input against ControlNet.
- Muse Video 2 guides, https://runware.ai/docs/models/meta-muse-video-2/guides: a reference clip can supply motion.
- MSBench, Nov 2026, https://arxiv.org/pdf/2611.29417: cut timing, shot count, camera scores.
- CT-1, Apr 2026, https://arxiv.org/pdf/2604.09201: text against camera path, judged by people.
- CamPrompt, Dec 2026, https://arxiv.org/pdf/2612.09374: text, path, both; degrees not enforced.
- CamProbe, May 2026, https://arxiv.org/pdf/2605.14815: rotation error, direction differences.
- Generative Photography, CVPR 2025, https://arxiv.org/html/2412.02168v3: millimetres in text.
- Camera motion in video language models, Mar 2026, arXiv 2603.13119: near-chance answers.
- MiniMax H3, https://github.com/MiniMax-AI/MiniMax-H3: official camera and timing vocabulary.
- Seedance previz account, 24 Oct 2026, https://higgsfield.ai/@baltao/blogs/block-it-in-blender-first-direct-a-seedance-2-5-scene-from-a-previz: one detailed production, self-reported.
- ComfyUI template, Dec 2026, https://github.com/Comfy-Org/workflow_templates (`api_seedance2_5_blockout_to_video`): block-out, prompt and result we measured.
- ViPE, https://github.com/nv-tlabs/vipe: pose estimator, output format.
- HunyuanWorld-Voyager, https://github.com/Tencent-Hunyuan/HunyuanWorld-Voyager: depth ablation, table 4.
- Conventions read in source code on GitHub: ali-vilab/VACE, IGL-HKUST/DiffusionAsShader, aigc-apps/VideoX-Fun, KwaiVGI/ReCamMaster, nv-tlabs/GEN3C, NVlabs/Sana, Robbyant/lingbot-world, ali-vilab/Wan-Move, yihao-meng/HoloCine, KlingTeam/MultiShotMaster, NVIDIA/cosmos, Lightricks/LTX-2, Wan-Video/Wan2.2, mrdoob/three.js.
